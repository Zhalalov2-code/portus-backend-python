from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
import os
import uuid

from app.core.database import get_db, safe_commit
from app.services.storage import save_upload, FileTooLarge, StorageError, delete
from app.schemas.driver_instructions import DriverInstructionResponse, DriverInstructionCreate, DriverInstructionUpdate
from app.core.security import get_current_user, get_current_subject
from app.models.driver_instructions import DriverInstructions


router = APIRouter()

@router.post('', response_model=DriverInstructionResponse, status_code=status.HTTP_201_CREATED)
def create_driver_instruction(
    name_instruction: str = Form(...),
    version: str = Form(...),
    is_active: bool = Form(default=True),
    pdf_filename: str = Form(None),
    video_filename: str = Form(None),
    pdf_file: UploadFile = File(...),
    video_file: UploadFile = File(None),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user)
    ):
    """Жаңы инструкция түзүү (файлдар менен)"""
    if user.get('type') == 'fahrer':
        raise HTTPException( status_code=status.HTTP_403_FORBIDDEN, detail='У вас нет доступа для создания инструкции')

    if not name_instruction:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Необходимо указать название инструкции')

    existing = db.query(DriverInstructions).filter(
        DriverInstructions.name_instruction == name_instruction
    ).first()

    if existing:
        raise HTTPException( status_code=status.HTTP_400_BAD_REQUEST, detail='Такая инструкция уже существует')

    pdf_name = None
    video_name = None

    try:
        pdf_ext = os.path.splitext(pdf_file.filename or "")[1].lower()
        pdf_safe_name = f"{uuid.uuid4().hex}{pdf_ext}"
        pdf_name = save_upload(
            source=pdf_file.file,
            kind="instruction_files",
            file_name=pdf_safe_name,
            max_size=50 * 1024 * 1024,  # 50MB
            content_type="application/pdf"
        )
        
        video_name = None
        if video_file:
            video_ext = os.path.splitext(video_file.filename or "")[1].lower()
            video_safe_name = f"{uuid.uuid4().hex}{video_ext}"
            video_name = save_upload(
                source=video_file.file,
                kind="instruction_videos",
                file_name=video_safe_name,
                max_size=500 * 1024 * 1024,  # 500MB
                content_type="video/mp4"
            )
        
        pdf_path = f"/portusAdminApi/api/uploads/instruction_files/{pdf_name}"
        video_path = f"/portusAdminApi/api/uploads/instruction_videos/{video_name}" if video_name else None

    except FileTooLarge:
        if pdf_name:
            delete(kind='instruction_files', file_name=pdf_name)
        if video_name:
            delete(kind='instruction_videos', file_name=video_name)
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail='Файл слишком большой')

    except StorageError as e:
        if pdf_name:
            delete(kind='instruction_files', file_name=pdf_name)
        if video_name:
            delete(kind='instruction_videos', file_name=video_name)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f'Ошибка хранилища: {str(e)}')

    new_instruction = DriverInstructions(
        name_instruction=name_instruction,
        pdf_path=pdf_path,
        pdf_filename=pdf_filename or pdf_file.filename,
        video_path=video_path,
        video_filename=video_filename or (video_file.filename if video_file else None),
        version=version,
        is_active=is_active
    )

    db.add(new_instruction)
    safe_commit(db, new_instruction)

    return new_instruction


@router.get('', response_model=list[DriverInstructionResponse])
def get_driver_instructions(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user)
):
    """Получить список всех инструкций"""
    instructions = db.query(DriverInstructions).all()
    return instructions


@router.get('/{instruction_id}', response_model=DriverInstructionResponse)
def get_driver_instruction(
    instruction_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user)
):
    """Получить конкретную инструкцию по ID"""
    instruction = db.query(DriverInstructions).filter(DriverInstructions.id == instruction_id).first()
    if not instruction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Инструкция не найдена")
    return instruction


@router.patch('/{instruction_id}', response_model=DriverInstructionResponse)
def update_driver_instruction(
    instruction_id: int,
    name_instruction: str = Form(None),
    version: str = Form(None),
    is_active: bool = Form(None),
    pdf_filename: str = Form(None),
    video_filename: str = Form(None),
    pdf_file: UploadFile = File(None),
    video_file: UploadFile = File(None),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user)
):
    """Обновить инструкцию (файлы или данные)"""
    if user.get('type') == 'fahrer':
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='У вас нет доступа для редактирования инструкции')

    instruction = db.query(DriverInstructions).filter(DriverInstructions.id == instruction_id).first()
    if not instruction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Инструкция не найдена")

    new_pdf_name = None
    new_pdf_path = None
    new_video_name = None
    new_video_path = None

    try:
        if pdf_file:
            pdf_ext = os.path.splitext(pdf_file.filename or "")[1].lower()
            pdf_safe_name = f"{uuid.uuid4().hex}{pdf_ext}"
            new_pdf_name = save_upload(
                source=pdf_file.file,
                kind="instruction_files",
                file_name=pdf_safe_name,
                max_size=50 * 1024 * 1024,
                content_type="application/pdf"
            )
            new_pdf_path = f"/portusAdminApi/api/uploads/instruction_files/{new_pdf_name}"

        if video_file:
            video_ext = os.path.splitext(video_file.filename or "")[1].lower()
            video_safe_name = f"{uuid.uuid4().hex}{video_ext}"
            new_video_name = save_upload(
                source=video_file.file,
                kind="instruction_videos",
                file_name=video_safe_name,
                max_size=500 * 1024 * 1024,
                content_type="video/mp4"
            )
            new_video_path = f"/portusAdminApi/api/uploads/instruction_videos/{new_video_name}"
            
    except FileTooLarge:
        if new_pdf_name:
            delete(kind='instruction_files', file_name=new_pdf_name)
        if new_video_name:
            delete(kind='instruction_videos', file_name=new_video_name)
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail='Файл слишком большой')

    except StorageError as e:
        if new_pdf_name:
            delete(kind='instruction_files', file_name=new_pdf_name)
        if new_video_name:
            delete(kind='instruction_videos', file_name=new_video_name)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f'Ошибка хранилища: {str(e)}')

    # Если новые файлы успешно загружены, удаляем старые
    if new_pdf_name:
        if instruction.pdf_path:
            old_pdf_filename = instruction.pdf_path.split('/')[-1]
            delete(kind='instruction_files', file_name=old_pdf_filename)
        instruction.pdf_path = new_pdf_path
        instruction.pdf_filename = pdf_filename or pdf_file.filename
    elif pdf_filename is not None:
        instruction.pdf_filename = pdf_filename

    if new_video_name:
        if instruction.video_path:
            old_video_filename = instruction.video_path.split('/')[-1]
            delete(kind='instruction_videos', file_name=old_video_filename)
        instruction.video_path = new_video_path
        instruction.video_filename = video_filename or video_file.filename
    elif video_filename is not None:
        instruction.video_filename = video_filename

    # Обновляем текстовые данные
    if name_instruction is not None:
        instruction.name_instruction = name_instruction
    if version is not None:
        instruction.version = version
    if is_active is not None:
        instruction.is_active = is_active

    safe_commit(db, instruction)
    return instruction


@router.delete('/{instruction_id}')
def delete_driver_instruction(
    instruction_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user)
):
    """Удалить инструкцию и все её файлы"""
    if user.get('type') == 'fahrer':
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='У вас нет доступа для удаления инструкции')

    instruction = db.query(DriverInstructions).filter(DriverInstructions.id == instruction_id).first()
    if not instruction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Инструкция не найдена")

    # Удаляем файлы из B2
    if instruction.pdf_path:
        old_pdf_filename = instruction.pdf_path.split('/')[-1]
        delete(kind='instruction_files', file_name=old_pdf_filename)
    
    if instruction.video_path:
        old_video_filename = instruction.video_path.split('/')[-1]
        delete(kind='instruction_videos', file_name=old_video_filename)

    # Удаляем запись из БД
    db.delete(instruction)
    safe_commit(db)
    return {"detail": "Инструкция успешно удалена"}