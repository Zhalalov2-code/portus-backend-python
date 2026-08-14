from typing import List, Optional
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_subject
from app.models.vehicle import VehicleHistory
from pydantic import BaseModel, ConfigDict
from datetime import datetime

router = APIRouter()

class VehicleHistoryOut(BaseModel):
    id: int
    vehicle_type: str
    vehicle_nummer: str
    id_fahrer: int
    fahrer_name: str
    started_at: datetime
    ended_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

@router.get("", response_model=List[VehicleHistoryOut], tags=["Vehicle History"])
def get_vehicle_history(
    vehicle_type: Optional[str] = None,
    vehicle_nummer: Optional[str] = None,
    id_fahrer: Optional[int] = None,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    query = db.query(VehicleHistory)

    # Drivers can only see their own history; staff can see everyone and filter by id_fahrer
    if subject.get("type") == "fahrer":
        driver_id = subject["data"]["id_fahrer"]
        query = query.filter(VehicleHistory.id_fahrer == driver_id)
    elif id_fahrer:
        query = query.filter(VehicleHistory.id_fahrer == id_fahrer)

    if vehicle_type:
        query = query.filter(VehicleHistory.vehicle_type == vehicle_type)
    if vehicle_nummer:
        query = query.filter(VehicleHistory.vehicle_nummer == vehicle_nummer)
        
    return query.order_by(VehicleHistory.started_at.desc(), VehicleHistory.id.desc()).all()
