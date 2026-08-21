import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.schemas.vacation import (
    Holiday,
    VacationCreate,
    VacationOut,
    VacationStatusUpdate,
    VacationSummary,
    VacationUpdate,
)

router = APIRouter()
logger = logging.getLogger("app.api.vacations")

@router.get("/holidays", response_model=list[Holiday], tags=["Vacations"])
def get_holidays(
    year: int | None = Query(None),
    state: str = Query("HH", description="Bundesland als Kfz-Kürzel, z. B. HH"),
    current_user: dict = Depends(get_current_user),
):
    return []

@router.get("", response_model=list[VacationOut], tags=["Vacations"])
def get_vacations(
    user_id: int | None = Query(None),
    department_id: int | None = Query(None),
    status: str | None = Query(None),
    year: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    return []

@router.get("/summary", response_model=VacationSummary, tags=["Vacations"])
def get_my_summary(
    user_id: int | None = Query(None),
    year: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    return VacationSummary(
        user_id=user_id or current_user["id"],
        year=year or date.today().year,
        base_days=0,
        carryover_days=0,
        total_days=0,
        used_days=0,
        pending_days=0,
        remaining_days=0,
        available_days=0
    )

@router.post("", response_model=VacationOut, status_code=201, tags=["Vacations"])
def create_vacation(
    payload: VacationCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    raise HTTPException(status_code=501, detail="Not implemented")

@router.put("/{vacation_id}", response_model=VacationOut, tags=["Vacations"])
def update_vacation(
    vacation_id: int,
    payload: VacationUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    raise HTTPException(status_code=501, detail="Not implemented")

@router.put("/{vacation_id}/status", response_model=VacationOut, tags=["Vacations"])
def update_vacation_status(
    vacation_id: int,
    payload: VacationStatusUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    raise HTTPException(status_code=501, detail="Not implemented")

@router.delete("/{vacation_id}", status_code=204, tags=["Vacations"])
def delete_vacation(
    vacation_id: int,
    requester_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    raise HTTPException(status_code=501, detail="Not implemented")
