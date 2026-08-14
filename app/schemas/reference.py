from typing import Optional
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
    chassi_nummer: Optional[str] = None
    latitude: float
    longitude: float
    address: Optional[str] = None
    text: Optional[str] = None
    type_sender: Optional[str] = None
    created_at: datetime
