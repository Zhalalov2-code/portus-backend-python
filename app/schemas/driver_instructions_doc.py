from datetime import datetime
from enum import Enum as PyEnum
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict, field_validator


class DocumentStatus(str, PyEnum):
    """Статус документа"""
    PENDING = 'pending'
    SIGNED = 'signed'


class DriverInstructionDocCreate(BaseModel):
    """Создание нового документа инструкции"""
    model_config = ConfigDict(from_attributes=True)
    
    id_instruction: int = Field(..., gt=0, description="ID инструкции")
    first_name: str = Field(..., min_length=1, max_length=100, description="Имя")
    lastname: str = Field(..., min_length=1, max_length=100, description="Фамилия")
    birth_date: datetime = Field(..., description="Дата рождения")
    original_pdf_path: str = Field(..., max_length=500, description="Путь к оригинальному PDF")
    signed_pdf_path: Optional[str] = Field(None, max_length=500, description="Путь к подписанному PDF")
    status: DocumentStatus = Field(default=DocumentStatus.PENDING, description="Статус документа")
    signed_date: Optional[datetime] = Field(None, description="Дата подписи")
    completed_at: Optional[datetime] = Field(None, description="Дата завершения")

    @field_validator('original_pdf_path')
    @classmethod
    def validate_original_pdf_path(cls, v):
        if not v.endswith('.pdf'):
            raise ValueError('Оригинальный файл должен быть в формате PDF')
        return v

    @field_validator('signed_pdf_path')
    @classmethod
    def validate_signed_pdf_path(cls, v):
        if v is None:
            return v
        if not v.endswith('.pdf'):
            raise ValueError('Подписанный файл должен быть в формате PDF')
        return v

    @field_validator('birth_date')
    @classmethod
    def validate_birth_date(cls, v):
        if v > datetime.now():
            raise ValueError('Дата рождения не может быть в будущем')
        return v


class DriverInstructionDocUpdate(BaseModel):
    """Обновление документа инструкции"""
    model_config = ConfigDict(from_attributes=True)
    
    id_instruction: Optional[int] = Field(None, gt=0)
    first_name: Optional[str] = Field(None, max_length=100)
    lastname: Optional[str] = Field(None, max_length=100)
    birth_date: Optional[datetime] = Field(None)
    original_pdf_path: Optional[str] = Field(None, max_length=500)
    signed_pdf_path: Optional[str] = Field(None, max_length=500)
    status: Optional[DocumentStatus] = Field(None)
    signed_date: Optional[datetime] = Field(None)
    completed_at: Optional[datetime] = Field(None)

    @field_validator('original_pdf_path')
    @classmethod
    def validate_original_pdf_path(cls, v):
        if v is None:
            return v
        if not v.endswith('.pdf'):
            raise ValueError('Оригинальный файл должен быть в формате PDF')
        return v

    @field_validator('signed_pdf_path')
    @classmethod
    def validate_signed_pdf_path(cls, v):
        if v is None:
            return v
        if not v.endswith('.pdf'):
            raise ValueError('Подписанный файл должен быть в формате PDF')
        return v

    @field_validator('birth_date')
    @classmethod
    def validate_birth_date(cls, v):
        if v is None:
            return v
        if v > datetime.now():
            raise ValueError('Дата рождения не может быть в будущем')
        return v


class DriverInstructionDocResponse(DriverInstructionDocCreate):
    """Ответная модель"""
    id: int
    created_at: datetime
