from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.dispo import DispoOrder
from app.schemas.dispo import DispoOrderCreate, DispoOrderUpdate, DispoOrderOut
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

@router.get("/dispo/orders", response_model=List[DispoOrderOut], tags=["Dispo"])
def get_all_dispo_orders(
    status: Optional[str] = None,
    kunde: Optional[str] = None,
    dienstleistung: Optional[str] = None,
    search: Optional[str] = None,
    von_from: Optional[date] = None,
    von_to: Optional[date] = None,
    highlighted: Optional[int] = Query(None, ge=0, le=1),
    limit: Optional[int] = Query(None, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get dispatching / customer orders, newest first, with optional filters.
    """
    query = db.query(DispoOrder)

    if status:
        query = query.filter(DispoOrder.status == status)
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
    current_user: dict = Depends(get_current_user)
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
    current_user: dict = Depends(get_current_user)
):
    """
    Create a new dispo order.
    """
    try:
        order_data = payload.model_dump()
        order_data["created_by"] = current_user["id"]
        order_data["updated_by"] = current_user["id"]

        order = DispoOrder(**order_data)
        db.add(order)
        db.commit()
        db.refresh(order)
        broadcaster.publish_sync("dispo", entity_event("dispo_order", "created", id=order.id))
        return order
    except Exception as e:
        import traceback
        error_msg = traceback.format_exc()
        # Return 400 instead of 500 so Nginx proxy doesn't swallow the CORS headers on intercept
        return JSONResponse(status_code=400, content={"detail": "Database error", "error": str(e), "trace": error_msg})

@router.put("/dispo/orders/{order_id}", response_model=DispoOrderOut, tags=["Dispo"])
def update_dispo_order(
    order_id: int,
    payload: DispoOrderUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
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

    db.commit()
    db.refresh(order)
    broadcaster.publish_sync("dispo", entity_event("dispo_order", "updated", id=order.id))
    return order

@router.delete("/dispo/orders/{order_id}", tags=["Dispo"])
def delete_dispo_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Delete a dispo order.
    """
    order = db.query(DispoOrder).filter(DispoOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Заказ Dispo не найден")
    db.delete(order)
    db.commit()
    broadcaster.publish_sync("dispo", entity_event("dispo_order", "deleted", id=order_id))
    return {"status": 200, "message": "Заказ Dispo удален"}
