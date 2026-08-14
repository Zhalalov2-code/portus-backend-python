from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.core.database import get_db
from app.core.security import get_current_subject, get_current_user
from app.models.vehicle import Chassi
from app.schemas.vehicle import ChassiCreate, ChassiUpdate, ChassiOut
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

@router.get("/chassi", response_model=List[ChassiOut], tags=["Chassi"])
def get_all_chassi(
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    """
    Get list of all trailer chassis. Drivers need this list too (to attach/
    switch their trailer in the mobile app).
    """
    return db.query(Chassi).all()

@router.get("/chassi/{chassi_id}", response_model=ChassiOut, tags=["Chassi"])
def get_chassi_by_id(
    chassi_id: int,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    """
    Get chassi details by ID.
    """
    chassi = db.query(Chassi).filter(Chassi.id_chassi == chassi_id).first()
    if not chassi:
        raise HTTPException(status_code=404, detail="Прицеп/Шасси не найдено")
    return chassi

@router.post("/chassi", response_model=ChassiOut, status_code=201, tags=["Chassi"])
def create_chassi(
    payload: ChassiCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Create a new trailer chassi.
    """
    existing = db.query(Chassi).filter(Chassi.chassi_nummer == payload.chassi_nummer).first()
    if existing:
        raise HTTPException(status_code=400, detail="Шасси с таким номером уже существует")

    chassi = Chassi(**payload.model_dump())
    db.add(chassi)
    try:
        db.commit()
        db.refresh(chassi)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Конфликт данных (возможно, дубликат)")
    broadcaster.publish_sync("chassi", entity_event("chassi", "created", id_chassi=chassi.id_chassi))
    return chassi

@router.put("/chassi/{chassi_id}", response_model=ChassiOut, tags=["Chassi"])
def update_chassi(
    chassi_id: int,
    payload: ChassiUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Update trailer chassi details.
    """
    chassi = db.query(Chassi).filter(Chassi.id_chassi == chassi_id).first()
    if not chassi:
        raise HTTPException(status_code=404, detail="Шасси не найдено")

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(chassi, field, value)

    try:
        db.commit()
        db.refresh(chassi)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Конфликт данных (возможно, дубликат)")
    broadcaster.publish_sync("chassi", entity_event("chassi", "updated", id_chassi=chassi.id_chassi))
    return chassi

@router.delete("/chassi/{chassi_id}", tags=["Chassi"])
def delete_chassi(
    chassi_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Delete a trailer chassi.
    """
    chassi = db.query(Chassi).filter(Chassi.id_chassi == chassi_id).first()
    if not chassi:
        raise HTTPException(status_code=404, detail="Шасси не найдено")
    db.delete(chassi)
    db.commit()
    broadcaster.publish_sync("chassi", entity_event("chassi", "deleted", id_chassi=chassi_id))
    return {"status": 200, "message": "Шасси удалено"}
