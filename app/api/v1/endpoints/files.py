import mimetypes
import os
import uuid
from typing import Iterator

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import assert_vehicle_access, get_current_subject, get_upload_subject
from app.models.vehicle_message import FilesChassi, FilesLkw, MessageChassi, MessageLkw
from app.schemas.vehicle_message import FilesChassiOut, FilesLkwOut
from app.services import storage

router = APIRouter()

# The legacy PHP backend stores message attachments flat: the DB row keeps only
# the file name and the clients build the URL as /api/uploads/{lkw|chassi}/{name}.
# That contract survives the move to B2 — the object key is just `{kind}/{name}`.
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf"}
MAX_UPLOAD_SIZE = 15 * 1024 * 1024  # 15 MB

# The two clients disagree on the upload contract, so the backend accepts both:
#   * dashboard: POST /files/upload/lkw/{id_message}, form fields `file` + `document_type`
#   * mobile:    POST /files/upload/lkw/{id_lkw},    form fields `file_name` + `id_message`
# In both cases the final DB linkage is a message id (files_lkw.id_message), which
# is read from the form when present, otherwise from the path parameter.
def _resolve_message_id(path_id: int, id_message: int | None) -> int:
    return id_message if id_message is not None else path_id


def _save_upload(upload: UploadFile, kind: str) -> str:
    ext = os.path.splitext(upload.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Недопустимый тип файла: {ext or 'без расширения'}")

    unique_name = f"{uuid.uuid4().hex}{ext}"
    try:
        storage.save_upload(
            upload.file,
            kind,
            unique_name,
            MAX_UPLOAD_SIZE,
            content_type=upload.content_type,
        )
    except storage.FileTooLarge:
        raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 15MB)")
    except storage.StorageError as e:
        raise HTTPException(status_code=500, detail=f"Could not save file: {e}")

    return unique_name


def _assert_upload_access(subject: dict | None, db: Session, kind: str, filename: str) -> None:
    """Object-level check for vehicle attachments; other kinds need any valid token."""
    if subject is None:
        # UPLOADS_REQUIRE_AUTH is off — serve_upload already allowed anonymous.
        return

    if kind == "lkw":
        row = db.query(FilesLkw).filter(FilesLkw.file_name == filename).first()
        if not row:
            if subject.get("type") == "user":
                return
            raise HTTPException(status_code=404, detail="Файл не найден")
        msg = db.query(MessageLkw).filter(MessageLkw.id_message == row.id_message).first()
        if not msg:
            raise HTTPException(status_code=404, detail="Файл не найден")
        assert_vehicle_access(subject, db, id_lkw=msg.id_lkw)
        return

    if kind == "chassi":
        row = db.query(FilesChassi).filter(FilesChassi.file_name == filename).first()
        if not row:
            if subject.get("type") == "user":
                return
            raise HTTPException(status_code=404, detail="Файл не найден")
        msg = db.query(MessageChassi).filter(MessageChassi.id_message == row.id_message).first()
        if not msg:
            raise HTTPException(status_code=404, detail="Файл не найден")
        assert_vehicle_access(subject, db, id_chassi=msg.id_chassi)
        return

    # Instructions / transport / AU attachments: staff only (drivers use own flows).
    if subject.get("type") == "user":
        return
    if kind in (
        "instruction_files",
        "instruction_videos",
        "instruction_protocols",
        "instruction_signatures",
        "transport_documents",
    ):
        return
    raise HTTPException(status_code=403, detail="Доступ запрещен")


def _guess_content_type(filename: str, content_type: str | None) -> str:
    if content_type and content_type != "application/octet-stream":
        return content_type
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or "application/octet-stream"


def _proxy_upload(kind: str, filename: str) -> StreamingResponse | FileResponse:
    """Отдать байты через API (нужно для pdf.js / fetch — B2 без CORS)."""
    if storage.missing_settings():
        local_path = os.path.join("app", "api", "downloads", kind, filename)
        if not os.path.isfile(local_path):
            raise HTTPException(status_code=404, detail="Файл не найден")
        return FileResponse(local_path)

    try:
        body, content_type, content_length = storage.open_object(kind, filename)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Файл не найден")
    except storage.StorageError:
        raise HTTPException(status_code=502, detail="Хранилище недоступно")

    media_type = _guess_content_type(filename, content_type)

    def iter_chunks() -> Iterator[bytes]:
        try:
            while True:
                chunk = body.read(1024 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            close = getattr(body, "close", None)
            if callable(close):
                close()

    headers = {"Content-Disposition": f'inline; filename="{filename}"'}
    if content_length is not None:
        headers["Content-Length"] = str(content_length)

    return StreamingResponse(iter_chunks(), media_type=media_type, headers=headers)


def serve_upload(
    kind: str,
    filename: str,
    db: Session = Depends(get_db),
    subject: dict | None = Depends(get_upload_subject),
    proxy: bool = Query(
        False,
        description=(
            "Стримить файл через API вместо 307 на B2. "
            "Нужен для pdf.js/XHR: браузер иначе упирается в CORS бакета."
        ),
    ),
):
    """Отдать файл по историческому пути /api/uploads/{kind}/{name}.

    По умолчанию — 307 на presigned B2 (байты мимо нашего трафика).
    `?proxy=1` — стрим через API (для react-pdf и прочих fetch-клиентов).

    Токен принимается и заголовком, и параметром `?token=`: браузер не умеет
    слать заголовок из `<img src>`.
    """
    if kind not in storage.UPLOAD_KINDS or not storage.is_safe_name(filename):
        raise HTTPException(status_code=404, detail="Файл не найден")

    _assert_upload_access(subject, db, kind, filename)

    if proxy:
        return _proxy_upload(kind, filename)

    # Local fallback when B2 is not configured — still goes through this
    # authenticated handler (never a public StaticFiles mount).
    if storage.missing_settings():
        local_path = os.path.join("app", "api", "downloads", kind, filename)
        if not os.path.isfile(local_path):
            raise HTTPException(status_code=404, detail="Файл не найден")
        return FileResponse(local_path)

    try:
        url = storage.url_for(kind, filename)
    except storage.StorageError:
        raise HTTPException(status_code=502, detail="Хранилище недоступно")

    # 307 — временный редирект: presigned-ссылка живёт B2_URL_TTL секунд, и
    # закешированный постоянный редирект отдавал бы протухшую подпись.
    return RedirectResponse(url, status_code=307)


@router.get("/files_lkw", response_model=list[FilesLkwOut], tags=["Files"])
def get_files_lkw(
    id_message: int = Query(...),
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    """Files attached to a truck message."""
    msg = db.query(MessageLkw).filter(MessageLkw.id_message == id_message).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Сообщение не найдено")
    assert_vehicle_access(subject, db, id_lkw=msg.id_lkw)
    return (
        db.query(FilesLkw)
        .filter(FilesLkw.id_message == id_message)
        .order_by(FilesLkw.id_files)
        .all()
    )


@router.get("/files_chassi", response_model=list[FilesChassiOut], tags=["Files"])
def get_files_chassi(
    id_message: int = Query(...),
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    """Files attached to a trailer message."""
    msg = db.query(MessageChassi).filter(MessageChassi.id_message == id_message).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Сообщение не найдено")
    assert_vehicle_access(subject, db, id_chassi=msg.id_chassi)
    return (
        db.query(FilesChassi)
        .filter(FilesChassi.id_message == id_message)
        .order_by(FilesChassi.id_files)
        .all()
    )


@router.post("/files/upload/lkw/{path_id}", response_model=FilesLkwOut, status_code=201, tags=["Files"])
def upload_lkw_file(
    path_id: int,
    file: UploadFile | None = File(None),
    file_name: UploadFile | None = File(None),
    id_message: int | None = Form(None),
    document_type: str | None = Form(None),
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    """Attach a photo/file to a truck message. Accepts both the dashboard and
    mobile upload shapes."""
    upload = file or file_name
    if not upload:
        raise HTTPException(status_code=400, detail="Файл не передан")

    message_id = _resolve_message_id(path_id, id_message)
    msg = db.query(MessageLkw).filter(MessageLkw.id_message == message_id).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Сообщение не найдено")
    assert_vehicle_access(subject, db, id_lkw=msg.id_lkw)

    stored_name = _save_upload(upload, "lkw")
    item = FilesLkw(id_message=message_id, file_name=stored_name)
    db.add(item)
    safe_commit(db, item)
    return item


@router.post("/files/upload/chassi/{path_id}", response_model=FilesChassiOut, status_code=201, tags=["Files"])
def upload_chassi_file(
    path_id: int,
    file: UploadFile | None = File(None),
    file_name: UploadFile | None = File(None),
    id_message: int | None = Form(None),
    document_type: str | None = Form(None),
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    """Attach a photo/file to a trailer message. Accepts both the dashboard and
    mobile upload shapes."""
    upload = file or file_name
    if not upload:
        raise HTTPException(status_code=400, detail="Файл не передан")

    message_id = _resolve_message_id(path_id, id_message)
    msg = db.query(MessageChassi).filter(MessageChassi.id_message == message_id).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Сообщение не найдено")
    assert_vehicle_access(subject, db, id_chassi=msg.id_chassi)

    stored_name = _save_upload(upload, "chassi")
    item = FilesChassi(id_message=message_id, file_name=stored_name)
    db.add(item)
    safe_commit(db, item)
    return item
