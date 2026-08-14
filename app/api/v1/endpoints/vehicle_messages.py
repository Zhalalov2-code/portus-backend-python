from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_subject, get_current_user
from app.models.vehicle_message import MessageLkw, MessageChassi
from app.schemas.vehicle_message import VehicleMessageCreate, VehicleMessageOut, ChassiMessageCreate, ChassiMessageOut
from app.services.redis_broadcaster import broadcaster

router = APIRouter()

@router.get("/lkw/{id_lkw}", response_model=List[VehicleMessageOut], tags=["Vehicle Messages"])
def get_lkw_messages(id_lkw: int, db: Session = Depends(get_db), subject: dict = Depends(get_current_subject)):
    return db.query(MessageLkw).filter(MessageLkw.id_lkw == id_lkw).order_by(MessageLkw.created_at.asc()).all()

@router.post("/lkw/{id_lkw}", response_model=VehicleMessageOut, status_code=201, tags=["Vehicle Messages"])
def create_lkw_message(
    id_lkw: int, 
    payload: VehicleMessageCreate, 
    db: Session = Depends(get_db), 
    current_user: dict = Depends(get_current_subject)
):
    msg = MessageLkw(
        id_lkw=id_lkw,
        type_sender=payload.type_sender,
        text=payload.text
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)

    # Realtime notification
    broadcaster.publish_sync(f"lkw-{id_lkw}", {
        "event": "message",
        "room": f"lkw-{id_lkw}",
        "data": {
            "entity": "lkw",
            "id_message": msg.id_message,
            "id_lkw": id_lkw,
            "type_sender": msg.type_sender,
            "text": msg.text
        }
    })

    return msg

@router.delete("/lkw/{id_message}", tags=["Vehicle Messages"])
def delete_lkw_message(id_message: int, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    """
    Delete a truck message. Note the path carries the message id here, while
    GET/POST on the same prefix carry the truck id — that is what the dashboard sends.
    """
    msg = db.query(MessageLkw).filter(MessageLkw.id_message == id_message).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Сообщение не найдено")
    db.delete(msg)
    db.commit()
    return {"status": 200, "message": "Сообщение удалено"}

@router.delete("/chassi/{id_message}", tags=["Vehicle Messages"])
def delete_chassi_message(id_message: int, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    """
    Delete a chassi message (path carries the message id).
    """
    msg = db.query(MessageChassi).filter(MessageChassi.id_message == id_message).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Сообщение не найдено")
    db.delete(msg)
    db.commit()
    return {"status": 200, "message": "Сообщение удалено"}

@router.get("/chassi/{id_chassi}", response_model=List[ChassiMessageOut], tags=["Vehicle Messages"])
def get_chassi_messages(id_chassi: int, db: Session = Depends(get_db), subject: dict = Depends(get_current_subject)):
    return db.query(MessageChassi).filter(MessageChassi.id_chassi == id_chassi).order_by(MessageChassi.created_at.asc()).all()

@router.post("/chassi/{id_chassi}", response_model=ChassiMessageOut, status_code=201, tags=["Vehicle Messages"])
def create_chassi_message(
    id_chassi: int,
    payload: ChassiMessageCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_subject)
):
    msg = MessageChassi(
        id_chassi=id_chassi,
        type_sender=payload.type_sender,
        text=payload.text,
        action_type=payload.action_type if payload.action_type is not None else "",
        latitude=payload.latitude if payload.latitude is not None else 0.0,
        longitude=payload.longitude if payload.longitude is not None else 0.0,
        address=payload.address or payload.adress
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)

    # Realtime notification
    broadcaster.publish_sync(f"chassi-{id_chassi}", {
        "event": "message",
        "room": f"chassi-{id_chassi}",
        "data": {
            "entity": "chassi",
            "id_message": msg.id_message,
            "id_chassi": id_chassi,
            "type_sender": msg.type_sender,
            "text": msg.text
        }
    })

    if payload.action_type in ('detach', 'change'):
        broadcaster.publish_sync("references", {
            "event": "data",
            "room": "references",
            "data": {
                "entity": "detach_location"
            }
        })

    return msg
