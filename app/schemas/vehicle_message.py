from typing import Optional
from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field

class VehicleMessageBase(BaseModel):
    type_sender: str # e.g. 'fahrer', 'user'
    text: str

class VehicleMessageCreate(VehicleMessageBase):
    pass

class VehicleMessageOut(VehicleMessageBase):
    id_message: int
    # Compatibility aliases: the dashboard reads `id`/`created_at`, the mobile
    # app reads `created_ad` (the raw DB column name).
    id: int = Field(validation_alias="id_message")
    created_at: Optional[datetime] = None
    created_ad: Optional[datetime] = Field(validation_alias="created_at", default=None)
    model_config = ConfigDict(from_attributes=True)

class ChassiMessageCreate(BaseModel):
    type_sender: str
    text: Optional[str] = None
    action_type: Optional[str] = None
    latitude: Optional[Decimal] = None
    longitude: Optional[Decimal] = None
    address: Optional[str] = None
    adress: Optional[str] = None

class ChassiMessageOut(BaseModel):
    id_message: int
    id: int = Field(validation_alias="id_message")
    type_sender: str
    text: Optional[str] = None
    created_at: Optional[datetime] = None
    created_ad: Optional[datetime] = Field(validation_alias="created_at", default=None)
    action_type: str
    latitude: Decimal
    longitude: Decimal
    address: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class FilesLkwOut(BaseModel):
    id_files: int
    id_message: int
    file_name: str
    created_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class FilesChassiOut(BaseModel):
    id_files: int
    id_message: int
    file_name: str
    created_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)
