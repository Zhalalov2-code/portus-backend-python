from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_subject
from app.models.vehicle import VehicleHistory

router = APIRouter()

class VehicleHistoryOut(BaseModel):
    id: int
    vehicle_type: str
    vehicle_nummer: str
    id_fahrer: int
    fahrer_name: str
    started_at: datetime
    ended_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)

@router.get("", response_model=list[VehicleHistoryOut], tags=["Vehicle History"])
def get_vehicle_history(
    vehicle_type: str | None = None,
    vehicle_nummer: str | None = None,
    id_fahrer: int | None = None,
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
        
    # Optimization: Order by PK index instead of unindexed started_at, and limit to recent 100
    return query.order_by(VehicleHistory.id.desc()).limit(100).all()
