import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import get_current_subject, get_current_user
from app.models.driver_instruction_file import DriverInstructionFile
from app.models.driver_instructions import DriverInstructions
from app.schemas.driver_instructions import DriverInstructionResponse
from app.services.storage import FileTooLarge, StorageError, delete, save_upload

router = APIRouter()

PDF_MAX = 50 * 1024 * 1024
VIDEO_MAX = 500 * 1024 * 1024
KIND_PDF = "pdf"
KIND_VIDEO = "video"
STORAGE_PDF = "instruction_files"
STORAGE_VIDEO = "instruction_videos"


def _assert_staff(user: dict):
    if user.get("type") == "fahrer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="У вас нет доступа для этого действия",
        )


def _storage_kind(kind: str) -> str:
    return STORAGE_PDF if kind == KIND_PDF else STORAGE_VIDEO


def _public_path(storage_kind: str, stored_name: str) -> str:
    return f"/portusAdminApi/api/uploads/{storage_kind}/{stored_name}"


def _basename(path: str | None) -> str | None:
    if not path:
        return None
    return path.rsplit("/", 1)[-1]


def _cleanup_uploaded(uploaded: list[tuple[str, str]]):
    """uploaded: list of (storage_kind, stored_name)."""
    for storage_kind, stored_name in uploaded:
        try:
            delete(kind=storage_kind, file_name=stored_name)
        except Exception:
            pass


def _save_one(
    upload: UploadFile,
    kind: str,
    uploaded_tracker: list[tuple[str, str]],
) -> tuple[str, str]:
    """Сохраняет один файл. Возвращает (stored_name, public_path)."""
    storage_kind = _storage_kind(kind)
    max_size = PDF_MAX if kind == KIND_PDF else VIDEO_MAX
    content_type = "application/pdf" if kind == KIND_PDF else "video/mp4"
    ext = os.path.splitext(upload.filename or "")[1].lower()
    if kind == KIND_PDF and ext != ".pdf":
        ext = ".pdf"
    safe_name = f"{uuid.uuid4().hex}{ext}"
    stored = save_upload(
        source=upload.file,
        kind=storage_kind,
        file_name=safe_name,
        max_size=max_size,
        content_type=content_type,
    )
    uploaded_tracker.append((storage_kind, stored))
    return stored, _public_path(storage_kind, stored)


def _merge_uploads(
    multi: list[UploadFile] | None,
    single: UploadFile | None,
) -> list[UploadFile]:
    """Объединяет новый multi-параметр и legacy single-файл."""
    result: list[UploadFile] = []
    for f in multi or []:
        # FastAPI может передать пустой UploadFile без filename при отсутствии файлов
        if f is None:
            continue
        if not getattr(f, "filename", None) and not getattr(f, "file", None):
            continue
        # Пустой placeholder: filename == "" 
        if f.filename is None or f.filename == "":
            continue
        result.append(f)
    if single is not None and single.filename:
        result.append(single)
    return result


def _next_sort_order(instruction: DriverInstructions, kind: str) -> int:
    existing = [f.sort_order for f in (instruction.files or []) if f.kind == kind]
    return (max(existing) + 1) if existing else 0


def sync_legacy_columns(instruction: DriverInstructions) -> None:
    """Первый PDF / первое видео → legacy-колонки для старых клиентов."""
    files = list(instruction.files or [])
    pdfs = sorted(
        [f for f in files if f.kind == KIND_PDF],
        key=lambda f: (f.sort_order, f.id or 0),
    )
    videos = sorted(
        [f for f in files if f.kind == KIND_VIDEO],
        key=lambda f: (f.sort_order, f.id or 0),
    )
    if pdfs:
        instruction.pdf_path = pdfs[0].file_path
        instruction.pdf_filename = pdfs[0].filename
    if videos:
        instruction.video_path = videos[0].file_path
        instruction.video_filename = videos[0].filename
    else:
        instruction.video_path = None
        instruction.video_filename = None


def _add_file_rows(
    instruction: DriverInstructions,
    uploads: list[UploadFile],
    kind: str,
    display_names: list[str] | None,
    uploaded_tracker: list[tuple[str, str]],
) -> None:
    names = display_names or []
    base_order = _next_sort_order(instruction, kind)
    for i, upload in enumerate(uploads):
        _, path = _save_one(upload, kind, uploaded_tracker)
        display = (names[i] if i < len(names) and names[i] else None) or upload.filename or f"{kind}-{i + 1}"
        row = DriverInstructionFile(
            kind=kind,
            file_path=path,
            filename=display,
            sort_order=base_order + i,
        )
        instruction.files.append(row)


def _delete_storage_for_file(file_row: DriverInstructionFile) -> None:
    name = _basename(file_row.file_path)
    if name:
        delete(kind=_storage_kind(file_row.kind), file_name=name)


@router.post("", response_model=DriverInstructionResponse, status_code=status.HTTP_201_CREATED)
def create_driver_instruction(
    name_instruction: str = Form(...),
    version: str = Form(...),
    is_active: bool = Form(default=True),
    pdf_filenames: list[str] = Form(default=[]),
    video_filenames: list[str] = Form(default=[]),
    # Multi (новые клиенты)
    pdf_files: list[UploadFile] = File(default=[]),
    video_files: list[UploadFile] = File(default=[]),
    # Legacy single
    pdf_file: Optional[UploadFile] = File(None),
    video_file: Optional[UploadFile] = File(None),
    pdf_filename: Optional[str] = Form(None),
    video_filename: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Создать инструкцию с одним или несколькими PDF/видео."""
    _assert_staff(user)

    if not name_instruction.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Необходимо указать название инструкции")

    existing = (
        db.query(DriverInstructions)
        .filter(DriverInstructions.name_instruction == name_instruction)
        .first()
    )
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Такая инструкция уже существует")

    pdfs = _merge_uploads(pdf_files, pdf_file)
    videos = _merge_uploads(video_files, video_file)
    if not pdfs:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Нужен хотя бы один PDF")

    # Совместимость: одиночное pdf_filename / video_filename → списки
    pdf_names = list(pdf_filenames or [])
    video_names = list(video_filenames or [])
    if pdf_filename and not pdf_names:
        pdf_names = [pdf_filename]
    if video_filename and not video_names:
        video_names = [video_filename]

    uploaded: list[tuple[str, str]] = []
    try:
        instruction = DriverInstructions(
            name_instruction=name_instruction.strip(),
            # Placeholder до sync_legacy_columns
            pdf_path="",
            pdf_filename="",
            version=version,
            is_active=is_active,
        )
        db.add(instruction)
        db.flush()  # нужен id для FK, если не используем relationship append — но append ок

        _add_file_rows(instruction, pdfs, KIND_PDF, pdf_names, uploaded)
        if videos:
            _add_file_rows(instruction, videos, KIND_VIDEO, video_names, uploaded)

        sync_legacy_columns(instruction)
        safe_commit(db, instruction)
        db.refresh(instruction)
        return instruction

    except FileTooLarge:
        _cleanup_uploaded(uploaded)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Файл слишком большой",
        )
    except StorageError as e:
        _cleanup_uploaded(uploaded)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Ошибка хранилища: {str(e)}",
        )
    except Exception:
        _cleanup_uploaded(uploaded)
        raise


@router.get("", response_model=list[DriverInstructionResponse])
def get_driver_instructions(
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    query = db.query(DriverInstructions)
    # Drivers see only active instructions; staff sees everything.
    if subject.get("type") == "fahrer":
        query = query.filter(DriverInstructions.is_active.is_(True))
    return query.order_by(DriverInstructions.id.desc()).all()


@router.get("/{instruction_id}", response_model=DriverInstructionResponse)
def get_driver_instruction(
    instruction_id: int,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    instruction = db.query(DriverInstructions).filter(DriverInstructions.id == instruction_id).first()
    if not instruction or (subject.get("type") == "fahrer" and not instruction.is_active):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Инструкция не найдена")
    return instruction


@router.patch("/{instruction_id}", response_model=DriverInstructionResponse)
def update_driver_instruction(
    instruction_id: int,
    name_instruction: Optional[str] = Form(None),
    version: Optional[str] = Form(None),
    is_active: Optional[bool] = Form(None),
    pdf_filenames: list[str] = Form(default=[]),
    video_filenames: list[str] = Form(default=[]),
    pdf_files: list[UploadFile] = File(default=[]),
    video_files: list[UploadFile] = File(default=[]),
    # Legacy: добавление одного файла (не замена всех)
    pdf_file: Optional[UploadFile] = File(None),
    video_file: Optional[UploadFile] = File(None),
    pdf_filename: Optional[str] = Form(None),
    video_filename: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Обновить метаданные и/или добавить новые файлы."""
    _assert_staff(user)

    instruction = db.query(DriverInstructions).filter(DriverInstructions.id == instruction_id).first()
    if not instruction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Инструкция не найдена")

    if name_instruction is not None:
        instruction.name_instruction = name_instruction.strip()
    if version is not None:
        instruction.version = version
    if is_active is not None:
        instruction.is_active = is_active

    pdfs = _merge_uploads(pdf_files, pdf_file)
    videos = _merge_uploads(video_files, video_file)
    pdf_names = list(pdf_filenames or [])
    video_names = list(video_filenames or [])
    if pdf_filename and not pdf_names:
        pdf_names = [pdf_filename]
    if video_filename and not video_names:
        video_names = [video_filename]

    uploaded: list[tuple[str, str]] = []
    try:
        if pdfs:
            _add_file_rows(instruction, pdfs, KIND_PDF, pdf_names, uploaded)
        if videos:
            _add_file_rows(instruction, videos, KIND_VIDEO, video_names, uploaded)
        if pdfs or videos:
            sync_legacy_columns(instruction)
        safe_commit(db, instruction)
        db.refresh(instruction)
        return instruction
    except FileTooLarge:
        _cleanup_uploaded(uploaded)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Файл слишком большой",
        )
    except StorageError as e:
        _cleanup_uploaded(uploaded)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Ошибка хранилища: {str(e)}",
        )
    except Exception:
        _cleanup_uploaded(uploaded)
        raise


@router.post("/{instruction_id}/files", response_model=DriverInstructionResponse)
def add_instruction_files(
    instruction_id: int,
    pdf_filenames: list[str] = Form(default=[]),
    video_filenames: list[str] = Form(default=[]),
    pdf_files: list[UploadFile] = File(default=[]),
    video_files: list[UploadFile] = File(default=[]),
    pdf_file: Optional[UploadFile] = File(None),
    video_file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Добавить PDF/видео к существующей инструкции."""
    _assert_staff(user)

    instruction = db.query(DriverInstructions).filter(DriverInstructions.id == instruction_id).first()
    if not instruction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Инструкция не найдена")

    pdfs = _merge_uploads(pdf_files, pdf_file)
    videos = _merge_uploads(video_files, video_file)
    if not pdfs and not videos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Нет файлов для загрузки")

    uploaded: list[tuple[str, str]] = []
    try:
        if pdfs:
            _add_file_rows(instruction, pdfs, KIND_PDF, list(pdf_filenames or []), uploaded)
        if videos:
            _add_file_rows(instruction, videos, KIND_VIDEO, list(video_filenames or []), uploaded)
        sync_legacy_columns(instruction)
        safe_commit(db, instruction)
        db.refresh(instruction)
        return instruction
    except FileTooLarge:
        _cleanup_uploaded(uploaded)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Файл слишком большой",
        )
    except StorageError as e:
        _cleanup_uploaded(uploaded)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Ошибка хранилища: {str(e)}",
        )
    except Exception:
        _cleanup_uploaded(uploaded)
        raise


@router.delete("/{instruction_id}/files/{file_id}", response_model=DriverInstructionResponse)
def delete_instruction_file(
    instruction_id: int,
    file_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Удалить один файл инструкции. Последний PDF удалить нельзя."""
    _assert_staff(user)

    instruction = db.query(DriverInstructions).filter(DriverInstructions.id == instruction_id).first()
    if not instruction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Инструкция не найдена")

    file_row = next((f for f in (instruction.files or []) if f.id == file_id), None)
    if not file_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Файл не найден")

    if file_row.kind == KIND_PDF:
        pdf_count = sum(1 for f in instruction.files if f.kind == KIND_PDF)
        if pdf_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Нельзя удалить последний PDF",
            )

    _delete_storage_for_file(file_row)
    instruction.files.remove(file_row)
    sync_legacy_columns(instruction)
    safe_commit(db, instruction)
    db.refresh(instruction)
    return instruction


@router.delete("/{instruction_id}")
def delete_driver_instruction(
    instruction_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Удалить инструкцию и все её файлы из хранилища."""
    _assert_staff(user)

    instruction = db.query(DriverInstructions).filter(DriverInstructions.id == instruction_id).first()
    if not instruction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Инструкция не найдена")

    # Протоколы ссылаются на инструкцию (RESTRICT) — нельзя удалить, пока есть ссылки
    from app.models.driver_instruction_protocol import DriverInstructionProtocolItem

    used_in = (
        db.query(DriverInstructionProtocolItem)
        .filter(DriverInstructionProtocolItem.id_instruction == instruction_id)
        .count()
    )
    if used_in:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Инструкцию нельзя удалить: она есть в подписанных протоколах. "
                "Сначала деактивируйте её (is_active) или удалите связанные протоколы."
            ),
        )

    for file_row in list(instruction.files or []):
        _delete_storage_for_file(file_row)

    # На случай рассинхрона legacy без child-строк
    if not instruction.files:
        if instruction.pdf_path:
            name = _basename(instruction.pdf_path)
            if name:
                delete(kind=STORAGE_PDF, file_name=name)
        if instruction.video_path:
            name = _basename(instruction.video_path)
            if name:
                delete(kind=STORAGE_VIDEO, file_name=name)

    db.delete(instruction)
    safe_commit(db)
    return {"detail": "Инструкция успешно удалена"}
