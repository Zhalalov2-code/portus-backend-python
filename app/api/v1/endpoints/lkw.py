from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.core.database import get_db
from app.core.security import get_current_subject, get_current_user
from app.models.vehicle import Lkw
from app.schemas.vehicle import LkwCreate, LkwUpdate, LkwOut
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

@router.get("/lkw", response_model=List[LkwOut], tags=["LKW"])
def get_all_lkw(
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    """
    Get list of all trucks (LKW). Drivers need this list too (to attach/switch
    their truck in the mobile app), so any authenticated subject may read it.
    """
    return db.query(Lkw).all()

@router.get("/lkw/{lkw_id}", response_model=LkwOut, tags=["LKW"])
def get_lkw_by_id(
    lkw_id: int,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    """
    Get truck details by ID.
    """
    lkw = db.query(Lkw).filter(Lkw.id_lkw == lkw_id).first()
    if not lkw:
        raise HTTPException(status_code=404, detail="Грузовик не найден")
    return lkw

@router.post("/lkw", response_model=LkwOut, status_code=201, tags=["LKW"])
def create_lkw(
    payload: LkwCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Create a new truck (LKW).
    """
    existing = db.query(Lkw).filter(Lkw.lkw_nummer == payload.lkw_nummer).first()
    if existing:
        raise HTTPException(status_code=400, detail="Грузовик с таким номером уже существует")

    lkw = Lkw(**payload.model_dump())
    db.add(lkw)
    try:
        db.commit()
        db.refresh(lkw)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Конфликт данных (возможно, дубликат)")
    broadcaster.publish_sync("lkw", entity_event("lkw", "created", id_lkw=lkw.id_lkw))
    return lkw

@router.put("/lkw/{lkw_id}", response_model=LkwOut, tags=["LKW"])
def update_lkw(
    lkw_id: int,
    payload: LkwUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Update truck details.
    """
    lkw = db.query(Lkw).filter(Lkw.id_lkw == lkw_id).first()
    if not lkw:
        raise HTTPException(status_code=404, detail="Грузовик не найден")

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(lkw, field, value)

    try:
        db.commit()
        db.refresh(lkw)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Конфликт данных (возможно, дубликат)")
    broadcaster.publish_sync("lkw", entity_event("lkw", "updated", id_lkw=lkw.id_lkw))
    return lkw

@router.delete("/lkw/{lkw_id}", tags=["LKW"])
def delete_lkw(
    lkw_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Delete a truck.
    """
    lkw = db.query(Lkw).filter(Lkw.id_lkw == lkw_id).first()
    if not lkw:
        raise HTTPException(status_code=404, detail="Грузовик не найден")
    db.delete(lkw)
    db.commit()
    broadcaster.publish_sync("lkw", entity_event("lkw", "deleted", id_lkw=lkw_id))
    return {"status": 200, "message": "Грузовик удален"}
