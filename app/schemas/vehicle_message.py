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
    created_at: datetime | None = None
    created_ad: datetime | None = Field(validation_alias="created_at", default=None)
    model_config = ConfigDict(from_attributes=True)

class ChassiMessageCreate(BaseModel):
    type_sender: str
    text: str | None = None
    action_type: str | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    address: str | None = None
    adress: str | None = None

class ChassiMessageOut(BaseModel):
    id_message: int
    id: int = Field(validation_alias="id_message")
    type_sender: str
    text: str | None = None
    created_at: datetime | None = None
    created_ad: datetime | None = Field(validation_alias="created_at", default=None)
    action_type: str
    latitude: Decimal
    longitude: Decimal
    address: str | None = None
    model_config = ConfigDict(from_attributes=True)


class FilesLkwOut(BaseModel):
    id_files: int
    id_message: int
    file_name: str
    created_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)


class FilesChassiOut(BaseModel):
    id_files: int
    id_message: int
    file_name: str
    created_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)
