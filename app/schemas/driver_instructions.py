from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DriverInstructionFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    file_path: str
    filename: str
    sort_order: int
    created_at: Optional[datetime] = None


class DriverInstructionCreate(BaseModel):
    """Создание новой инструкции (метаданные; файлы идут через multipart)."""

    model_config = ConfigDict(from_attributes=True)

    name_instruction: str = Field(..., min_length=1, max_length=256)
    version: str = Field(..., max_length=20)
    is_active: bool = Field(default=True)


class DriverInstructionUpdate(BaseModel):
    """Обновление метаданных инструкции."""

    model_config = ConfigDict(from_attributes=True)

    name_instruction: Optional[str] = Field(None, min_length=1, max_length=256)
    version: Optional[str] = Field(None, max_length=20)
    is_active: Optional[bool] = Field(None)


class DriverInstructionResponse(BaseModel):
    """Ответ: legacy-поля + список файлов."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name_instruction: str
    pdf_path: str
    pdf_filename: str
    video_path: Optional[str] = None
    video_filename: Optional[str] = None
    version: str
    is_active: bool
    created_at: datetime
    update_at: Optional[datetime] = None
    files: List[DriverInstructionFileResponse] = Field(default_factory=list)

    @field_validator("files", mode="before")
    @classmethod
    def _none_files_to_list(cls, v):
        return v or []
