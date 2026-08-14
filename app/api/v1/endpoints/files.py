import os
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_subject
from app.models.vehicle_message import MessageLkw, MessageChassi, FilesLkw, FilesChassi
from app.schemas.vehicle_message import FilesLkwOut, FilesChassiOut

router = APIRouter()

# The legacy PHP backend stores message attachments flat: the DB row keeps only
# the file name and the clients build the URL as /api/uploads/{lkw|chassi}/{name}.
UPLOAD_ROOT = "uploads"
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf"}
MAX_UPLOAD_SIZE = 15 * 1024 * 1024  # 15 MB

os.makedirs(os.path.join(UPLOAD_ROOT, "lkw"), exist_ok=True)
os.makedirs(os.path.join(UPLOAD_ROOT, "chassi"), exist_ok=True)

# The two clients disagree on the upload contract, so the backend accepts both:
#   * dashboard: POST /files/upload/lkw/{id_message}, form fields `file` + `document_type`
#   * mobile:    POST /files/upload/lkw/{id_lkw},    form fields `file_name` + `id_message`
# In both cases the final DB linkage is a message id (files_lkw.id_message), which
# is read from the form when present, otherwise from the path parameter.
def _resolve_message_id(path_id: int, id_message: Optional[int]) -> int:
    return id_message if id_message is not None else path_id


def _save_upload(upload: UploadFile, kind: str) -> str:
    ext = os.path.splitext(upload.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Недопустимый тип файла: {ext or 'без расширения'}")

    unique_name = f"{uuid.uuid4().hex}{ext}"
    target_dir = os.path.join(UPLOAD_ROOT, kind)
    file_path = os.path.join(target_dir, unique_name)

    total_written = 0
    try:
        with open(file_path, "wb") as buffer:
            while chunk := upload.file.read(1024 * 1024):
                total_written += len(chunk)
                if total_written > MAX_UPLOAD_SIZE:
                    raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 15MB)")
                buffer.write(chunk)
    except HTTPException:
        if os.path.exists(file_path):
            os.remove(file_path)
        raise
    except Exception as e:
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Could not save file: {e}")

    return unique_name


@router.get("/files_lkw", response_model=List[FilesLkwOut], tags=["Files"])
def get_files_lkw(
    id_message: int = Query(...),
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    """Files attached to a truck message."""
    return (
        db.query(FilesLkw)
        .filter(FilesLkw.id_message == id_message)
        .order_by(FilesLkw.id_files)
        .all()
    )


@router.get("/files_chassi", response_model=List[FilesChassiOut], tags=["Files"])
def get_files_chassi(
    id_message: int = Query(...),
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    """Files attached to a trailer message."""
    return (
        db.query(FilesChassi)
        .filter(FilesChassi.id_message == id_message)
        .order_by(FilesChassi.id_files)
        .all()
    )


@router.post("/files/upload/lkw/{path_id}", response_model=FilesLkwOut, status_code=201, tags=["Files"])
def upload_lkw_file(
    path_id: int,
    file: Optional[UploadFile] = File(None),
    file_name: Optional[UploadFile] = File(None),
    id_message: Optional[int] = Form(None),
    document_type: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    """Attach a photo/file to a truck message. Accepts both the dashboard and
    mobile upload shapes."""
    upload = file or file_name
    if not upload:
        raise HTTPException(status_code=400, detail="Файл не передан")

    message_id = _resolve_message_id(path_id, id_message)
    if not db.query(MessageLkw).filter(MessageLkw.id_message == message_id).first():
        raise HTTPException(status_code=404, detail="Сообщение не найдено")

    stored_name = _save_upload(upload, "lkw")
    item = FilesLkw(id_message=message_id, file_name=stored_name)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.post("/files/upload/chassi/{path_id}", response_model=FilesChassiOut, status_code=201, tags=["Files"])
def upload_chassi_file(
    path_id: int,
    file: Optional[UploadFile] = File(None),
    file_name: Optional[UploadFile] = File(None),
    id_message: Optional[int] = Form(None),
    document_type: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    """Attach a photo/file to a trailer message. Accepts both the dashboard and
    mobile upload shapes."""
    upload = file or file_name
    if not upload:
        raise HTTPException(status_code=400, detail="Файл не передан")

    message_id = _resolve_message_id(path_id, id_message)
    if not db.query(MessageChassi).filter(MessageChassi.id_message == message_id).first():
        raise HTTPException(status_code=404, detail="Сообщение не найдено")

    stored_name = _save_upload(upload, "chassi")
    item = FilesChassi(id_message=message_id, file_name=stored_name)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item
