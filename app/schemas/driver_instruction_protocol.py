from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProtocolItemInput(BaseModel):
    id_instruction: int = Field(..., gt=0)
    viewed: bool


class ProtocolItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_instruction: int
    instruction_name: str
    version: str
    viewed: bool

    @field_validator("viewed", mode="before")
    @classmethod
    def _int_to_bool(cls, v):
        if isinstance(v, bool):
            return v
        return bool(int(v)) if v is not None else False


class DriverInstructionProtocolResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_fahrer: int
    fahrer_name: str
    fahrer_lastname: str
    birth_date: Optional[date] = None
    status: str
    protocol_pdf_path: str
    protocol_pdf_filename: str
    signature_image_path: Optional[str] = None
    created_by: Optional[int] = None
    signed_at: datetime
    created_at: Optional[datetime] = None
    items: List[ProtocolItemResponse] = Field(default_factory=list)

    @field_validator("items", mode="before")
    @classmethod
    def _none_items(cls, v):
        return v or []
