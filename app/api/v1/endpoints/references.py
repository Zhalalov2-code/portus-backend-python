
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import get_current_subject, get_current_user
from app.models.fahrer import Fahrer
from app.models.reference import Department, Dienstleistung, Kunde
from app.models.vehicle import Chassi
from app.models.vehicle_message import MessageChassi
from app.schemas.reference import (
    DetachLocationOut,
    ReferenceCreate,
    ReferenceOut,
    ReferenceUpdate,
)
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

# Mapping of endpoint path to Model
MODELS_MAP = {
    "kunden": Kunde,
    "dienstleistungen": Dienstleistung,
    "departments": Department,
}

# Realtime entity names the dashboard listens for. Kunden/Dienstleistungen have
# no own entity there, so their changes refresh the dispo lists that use them.
REALTIME_ENTITY = {
    "departments": "department",
    "kunden": "dispo_order",
    "dienstleistungen": "dispo_order",
}

def _entity_for(entity_type: str) -> str:
    return REALTIME_ENTITY.get(entity_type, entity_type)

@router.get("/detach_locations", response_model=list[DetachLocationOut], tags=["References"])
def get_detach_locations(db: Session = Depends(get_db), subject: dict = Depends(get_current_subject)):
    # Подзапрос: находим последний id_message для каждого прицепа при отцепке
    subquery = db.query(
        func.max(MessageChassi.id_message).label('max_id')
    ).filter(
        MessageChassi.action_type == 'detach',
        MessageChassi.latitude.isnot(None),
        MessageChassi.longitude.isnot(None)
    ).group_by(MessageChassi.id_chassi).subquery()

    # Активные прицепы (уже прицепленные кем-то)
    active_chassis_tuples = db.query(Fahrer.chassi).filter(
        Fahrer.chassi.isnot(None), 
        Fahrer.chassi != ""
    ).all()
    active_chassis_list = [c[0] for c in active_chassis_tuples]

    # Основной запрос: достаём полные данные только для найденных id_message
    query = db.query(
        MessageChassi.id_message,
        MessageChassi.id_chassi,
        Chassi.chassi_nummer,
        MessageChassi.latitude,
        MessageChassi.longitude,
        MessageChassi.address,
        MessageChassi.text,
        MessageChassi.type_sender,
        MessageChassi.created_at
    ).join(
        subquery, MessageChassi.id_message == subquery.c.max_id
    ).outerjoin(
        Chassi, Chassi.id_chassi == MessageChassi.id_chassi
    )
    
    if active_chassis_list:
        query = query.filter(~Chassi.chassi_nummer.in_(active_chassis_list))
        
    query = query.order_by(
        MessageChassi.created_at.desc()
    )
    
    return query.all()

@router.get("/{entity_type}", response_model=list[ReferenceOut], tags=["References"])
def get_references(entity_type: str, db: Session = Depends(get_db), subject: dict = Depends(get_current_subject)):
    if entity_type not in MODELS_MAP:
        raise HTTPException(status_code=404, detail="Entity type not found")
    model = MODELS_MAP[entity_type]
    return db.query(model).all()

def _reference_payload(entity_type: str, data: dict) -> dict:
    """Drop department-only fields for kunden/dienstleistungen."""
    if entity_type != "departments":
        data.pop("max_concurrent_absences", None)
    return data


@router.post("/{entity_type}", response_model=ReferenceOut, status_code=201, tags=["References"])
def create_reference(entity_type: str, payload: ReferenceCreate, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    if entity_type not in MODELS_MAP:
        raise HTTPException(status_code=404, detail="Entity type not found")
    model = MODELS_MAP[entity_type]

    item = model(**_reference_payload(entity_type, payload.model_dump(exclude_unset=True)))
    db.add(item)
    safe_commit(db, item)
    broadcaster.publish_sync("references", entity_event(_entity_for(entity_type), "created", id=item.id))
    return item

@router.put("/{entity_type}/{item_id}", response_model=ReferenceOut, tags=["References"])
def update_reference(entity_type: str, item_id: int, payload: ReferenceUpdate, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    if entity_type not in MODELS_MAP:
        raise HTTPException(status_code=404, detail="Entity type not found")
    model = MODELS_MAP[entity_type]
    
    item = db.query(model).filter(model.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Not found")

    updates = _reference_payload(entity_type, payload.model_dump(exclude_unset=True))
    if not updates:
        raise HTTPException(status_code=400, detail="Keine Änderungen angegeben")
    for field, value in updates.items():
        setattr(item, field, value)
        
    safe_commit(db, item)
    broadcaster.publish_sync("references", entity_event(_entity_for(entity_type), "updated", id=item.id))
    return item

@router.delete("/{entity_type}/{item_id}", tags=["References"])
def delete_reference(entity_type: str, item_id: int, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    if entity_type not in MODELS_MAP:
        raise HTTPException(status_code=404, detail="Entity type not found")
    model = MODELS_MAP[entity_type]
    
    item = db.query(model).filter(model.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Not found")
        
    db.delete(item)
    safe_commit(db)
    broadcaster.publish_sync("references", entity_event(_entity_for(entity_type), "deleted", id=item_id))
    return {"status": 200, "message": "Deleted successfully"}
