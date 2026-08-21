from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ReferenceBase(BaseModel):
    name: str

class ReferenceCreate(ReferenceBase):
    pass

class ReferenceUpdate(ReferenceBase):
    pass

class ReferenceOut(ReferenceBase):
    id: int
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
