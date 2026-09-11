from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict, field_validator

class DriverInstructionCreate(BaseModel):
    """Создание новой инструкции"""
    model_config = ConfigDict(from_attributes=True)

    name_instruction: str = Field(..., min_length=1, max_length=256, description='Название инструкции')
    pdf_path: str = Field(..., max_length=500, description='Путь к PDF файлу инструкции')
    pdf_filename: str = Field(...,min_length=1, max_length=255, description='Название пдф файла')
    video_path: Optional[str] = Field(None, max_length=500, description='Путь к видео инструкции')
    video_filename: Optional[str] = Field(None, max_length=255, description='Название видео')
    version: str = Field(..., max_length=20, description='Версия инструкции')
    is_active: bool = Field(default=True, description='Активна ли инструкция')

    @field_validator('pdf_path')
    @classmethod
    def validate_pdf_path(cls, v):
        if v is None:
            return v
        if not v.endswith('.pdf'):
            raise ValueError('Файл должен быть PDF формате')
        return v

    @field_validator('video_path')
    @classmethod
    def validate_video_path(cls, v):
        if v is None:
            return v
        if not v.endswith(('.mp4', '.avi', '.mov')):
            raise ValueError('Видео должен быть в формате: mp4, avi, mov')
        return v


class DriverInstructionUpdate(BaseModel):
    """Обновление инструкции"""
    model_config = ConfigDict(from_attributes=True)
    
    name_instruction: Optional[str] = Field(None, min_length=1, max_length=256)
    pdf_path: Optional[str] = Field(None, max_length=500)
    pdf_filename: Optional[str] = Field(None, max_length=255)
    video_path: Optional[str] = Field(None, max_length=500)
    video_filename: Optional[str] = Field(None, max_length=255)
    version: Optional[str] = Field(None, max_length=20)
    is_active: Optional[bool] = Field(None)

    @field_validator('pdf_path')
    @classmethod
    def validate_pdf_path(cls, v):
        if v is None:
            return v
        if not v.endswith('.pdf'):
            raise ValueError('Файл должен быть PDF формате')
        return v

    @field_validator('video_path')
    @classmethod
    def validate_video_path(cls, v):
        if v is None:
            return v
        if not v.endswith(('.mp4', '.avi', '.mov')):
            raise ValueError('Видео должен быть в формате: mp4, avi, mov')
        return v

class DriverInstructionResponse(DriverInstructionCreate):
    """Ответная модель"""
    id: int
    created_at: datetime
    update_at: datetime