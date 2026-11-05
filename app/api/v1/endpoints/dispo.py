from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import require_module
from app.models.dispo import DispoOrder
from app.schemas.dispo import DispoOrderCreate, DispoOrderOut, DispoOrderUpdate
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

@router.get("/dispo/orders", response_model=list[DispoOrderOut], tags=["Dispo"])
def get_all_dispo_orders(
    status: str | None = None,
    tab: str | None = None,
    kunde: str | None = None,
    dienstleistung: str | None = None,
    search: str | None = None,
    von_from: date | None = None,
    von_to: date | None = None,
    highlighted: int | None = Query(None, ge=0, le=1),
    limit: int | None = Query(None, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("dispo"))
):
    """
    Get dispatching / customer orders, newest first, with optional filters.
    """
    query = db.query(DispoOrder)

    if status:
        query = query.filter(DispoOrder.status == status)
        
    if tab == 'active':
        query = query.filter(DispoOrder.status.in_(['in_bearbeitung', 'ausgedruckt', 'teil_erledigt']))
    elif tab == 'completed':
        query = query.filter(DispoOrder.status.in_(['erledigt', 'teil_abgerechnet']))
    elif tab == 'archived':
        query = query.filter(DispoOrder.status.in_(['abgerechnet', 'storno']))

    if kunde:
        query = query.filter(DispoOrder.kunde == kunde)
    if highlighted is not None:
        query = query.filter(DispoOrder.highlighted == highlighted)

    if dienstleistung:
        # `dienstleistung` holds a comma-separated list of services, so match
        # a whole entry rather than a substring ("Laden" must not hit "Beladen").
        query = query.filter(
            func.find_in_set(dienstleistung, DispoOrder.dienstleistung) > 0
        )

    if von_from:
        query = query.filter(DispoOrder.von.isnot(None), DispoOrder.von >= von_from)
    if von_to:
        query = query.filter(DispoOrder.von.isnot(None), DispoOrder.von <= von_to)

    if search and search.strip():
        # Escape LIKE wildcards so a literal % or _ doesn't match everything.
        term = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{term}%"
        query = query.filter(or_(
            DispoOrder.kunde.like(pattern, escape="\\"),
            DispoOrder.auftrag.like(pattern, escape="\\"),
            DispoOrder.pos_nr.like(pattern, escape="\\"),
            DispoOrder.cont_nummer.like(pattern, escape="\\"),
            DispoOrder.ware.like(pattern, escape="\\"),
            DispoOrder.bemerkungen.like(pattern, escape="\\"),
        ))

    query = query.order_by(DispoOrder.created_at.desc())
    if limit is not None:
        query = query.limit(limit)
    return query.offset(offset).all()

@router.get("/dispo/orders/{order_id}", response_model=DispoOrderOut, tags=["Dispo"])
def get_dispo_order_by_id(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("dispo"))
):
    """
    Get specific dispo order details.
    """
    order = db.query(DispoOrder).filter(DispoOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Заказ Dispo не найден")
    return order

@router.post("/dispo/orders", response_model=DispoOrderOut, status_code=201, tags=["Dispo"])
def create_dispo_order(
    payload: DispoOrderCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("dispo"))
):
    """
    Create a new dispo order.
    """
    order_data = payload.model_dump()
    order_data["created_by"] = current_user["id"]
    order_data["updated_by"] = current_user["id"]

    order = DispoOrder(**order_data)
    db.add(order)
    safe_commit(db, order)
    broadcaster.publish_sync("dispo", entity_event("dispo_order", "created", id=order.id))
    return order

@router.put("/dispo/orders/{order_id}", response_model=DispoOrderOut, tags=["Dispo"])
def update_dispo_order(
    order_id: int,
    payload: DispoOrderUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("dispo"))
):
    """
    Update a dispo order.
    """
    order = db.query(DispoOrder).filter(DispoOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Заказ Dispo не найден")

    update_data = payload.model_dump(exclude_unset=True)
    update_data["updated_by"] = current_user["id"]

    for field, value in update_data.items():
        setattr(order, field, value)

    safe_commit(db, order)
    broadcaster.publish_sync("dispo", entity_event("dispo_order", "updated", id=order.id))
    return order

@router.delete("/dispo/orders/{order_id}", tags=["Dispo"])
def delete_dispo_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("dispo"))
):
    """
    Delete a dispo order.
    """
    order = db.query(DispoOrder).filter(DispoOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Заказ Dispo не найден")
    db.delete(order)
    safe_commit(db)
    broadcaster.publish_sync("dispo", entity_event("dispo_order", "deleted", id=order_id))
    return {"status": 200, "message": "Заказ Dispo удален"}
