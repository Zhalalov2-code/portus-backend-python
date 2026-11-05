from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ReferenceBase(BaseModel):
    name: str

class ReferenceCreate(ReferenceBase):
    # Only meaningful for departments; ignored for kunden/dienstleistungen.
    max_concurrent_absences: int | None = Field(None, ge=1, le=50)

class ReferenceUpdate(BaseModel):
    name: str | None = None
    max_concurrent_absences: int | None = Field(None, ge=1, le=50)

class ReferenceOut(BaseModel):
    id: int
    name: str
    max_concurrent_absences: int | None = None

    model_config = ConfigDict(from_attributes=True)

class DetachLocationOut(BaseModel):
    id_message: int
    id_chassi: int
    chassi_nummer: str | None = None
    latitude: float
    longitude: float
    address: str | None = None
    text: str | None = None
    type_sender: str | None = None
    created_at: datetime
