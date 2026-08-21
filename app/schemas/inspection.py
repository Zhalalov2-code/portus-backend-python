from datetime import datetime

from pydantic import BaseModel, ConfigDict


class VehicleDocumentBase(BaseModel):
    vehicle_type: str
    vehicle_nummer: str
    title: str
    file_name: str
    mime: str | None = None

class VehicleDocumentCreate(VehicleDocumentBase):
    pass

class VehicleDocumentOut(VehicleDocumentBase):
    id: int
    uploaded_by: int | None = None
    created_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)
