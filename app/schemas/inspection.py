from typing import Optional
from datetime import datetime
from pydantic import BaseModel, ConfigDict

class VehicleDocumentBase(BaseModel):
    vehicle_type: str
    vehicle_nummer: str
    title: str
    file_name: str
    mime: Optional[str] = None

class VehicleDocumentCreate(VehicleDocumentBase):
    pass

class VehicleDocumentOut(VehicleDocumentBase):
    id: int
    uploaded_by: Optional[int] = None
    created_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)
