from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict, field_validator


class SignatureCreate(BaseModel):
    """Создание новой подписи"""
    model_config = ConfigDict(from_attributes=True)
    
    document_type: str = Field(..., min_length=1, max_length=50, description="Тип документа")
    document_id: int = Field(..., gt=0, description="ID документа")
    signature_method: str = Field(default='drawn', max_length=30, description="Метод подписи")
    signature_path: str = Field(..., max_length=500, description="Путь к файлу подписи")
    signer_name: str = Field(..., min_length=1, max_length=100, description="Имя подписавшего")
    signer_lastname: str = Field(..., min_length=1, max_length=100, description="Фамилия подписавшего")
    ip_adresse: Optional[str] = Field(None, max_length=45, description="IP адрес")
    user_agent: Optional[str] = Field(None, description="User Agent")
    document_hash: Optional[str] = Field(None, max_length=128, description="Хеш документа")

    @field_validator('signature_path')
    @classmethod
    def validate_signature_path(cls, v):
        if not v.endswith(('.png', '.jpg', '.jpeg', '.svg', '.pdf')):
            raise ValueError('Формат файла подписи должен быть: png, jpg, jpeg, svg, pdf')
        return v

    @field_validator('ip_adresse')
    @classmethod
    def validate_ip_adresse(cls, v):
        if v is None:
            return v
        parts = v.split('.')
        if len(parts) == 4:
            try:
                for part in parts:
                    num = int(part)
                    if num < 0 or num > 255:
                        raise ValueError('IP адрес некорректен')
            except ValueError:
                raise ValueError('IP адрес некорректен')
        return v


class SignatureUpdate(BaseModel):
    """Обновление подписи"""
    model_config = ConfigDict(from_attributes=True)
    
    document_type: Optional[str] = Field(None, max_length=50)
    document_id: Optional[int] = Field(None, gt=0)
    signature_method: Optional[str] = Field(None, max_length=30)
    signature_path: Optional[str] = Field(None, max_length=500)
    signer_name: Optional[str] = Field(None, max_length=100)
    signer_lastname: Optional[str] = Field(None, max_length=100)
    ip_adresse: Optional[str] = Field(None, max_length=45)
    user_agent: Optional[str] = Field(None)
    document_hash: Optional[str] = Field(None, max_length=128)

    @field_validator('signature_path')
    @classmethod
    def validate_signature_path(cls, v):
        if v is None:
            return v
        if not v.endswith(('.png', '.jpg', '.jpeg', '.svg', '.pdf')):
            raise ValueError('Формат файла подписи должен быть: png, jpg, jpeg, svg, pdf')
        return v

    @field_validator('ip_adresse')
    @classmethod
    def validate_ip_adresse(cls, v):
        if v is None:
            return v
        parts = v.split('.')
        if len(parts) == 4:
            try:
                for part in parts:
                    num = int(part)
                    if num < 0 or num > 255:
                        raise ValueError('IP адрес некорректен')
            except ValueError:
                raise ValueError('IP адрес некорректен')
        return v


class SignatureResponse(SignatureCreate):
    """Ответная модель"""
    id: int
    signed_at: datetime
