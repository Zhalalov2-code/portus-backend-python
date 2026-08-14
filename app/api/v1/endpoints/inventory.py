from typing import List, Optional
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_subject, get_current_user, get_current_admin, is_admin
from app.models.inventory import InventoryItem, InventoryTransaction, InventoryCategory, InventoryUnit
from app.models.vehicle import Lkw, Chassi
from app.models.user import User
from app.schemas.inventory import (
    InventoryItemCreate, InventoryItemUpdate, InventoryItemOut, ItemsPage,
    InventoryItemDetail,
    ConsumeRequest, ReceiveRequest, AdjustRequest, InventoryTransactionOut,
    InventoryCategoryOut, InventoryUnitOut, StockStatus
)
from app.services.redis_broadcaster import broadcaster, entity_event

DEFAULT_LIMIT = 50
# The consume screen loads the whole active catalogue into a picker in one
# request, so the ceiling has to clear a realistic catalogue size.
MAX_LIMIT = 1000

router = APIRouter()

def _resolve_vehicle(db: Session, vehicle_type: str, vehicle_id, vehicle_nummer):
    """
    Fills in whichever of (id, nummer) the caller didn't send.
    Returns (vehicle_id, vehicle_nummer).
    """
    if vehicle_type == "lkw":
        model, id_col, nummer_col = Lkw, Lkw.id_lkw, Lkw.lkw_nummer
    else:
        model, id_col, nummer_col = Chassi, Chassi.id_chassi, Chassi.chassi_nummer

    if vehicle_id is not None:
        row = db.query(model).filter(id_col == vehicle_id).first()
    else:
        row = db.query(model).filter(nummer_col == vehicle_nummer).first()

    if not row:
        raise HTTPException(status_code=404, detail="Транспорт не найден")

    if vehicle_type == "lkw":
        return row.id_lkw, row.lkw_nummer
    return row.id_chassi, row.chassi_nummer

@router.get("/categories", response_model=List[InventoryCategoryOut], tags=["Inventory"])
def get_inventory_categories(db: Session = Depends(get_db), subject: dict = Depends(get_current_subject)):
    """
    Get all inventory categories.
    """
    return db.query(InventoryCategory).filter(InventoryCategory.is_active == 1).order_by(InventoryCategory.sort_order).all()

@router.get("/units", response_model=List[InventoryUnitOut], tags=["Inventory"])
def get_inventory_units(db: Session = Depends(get_db), subject: dict = Depends(get_current_subject)):
    """
    Get all inventory units.
    """
    return db.query(InventoryUnit).filter(InventoryUnit.is_active == 1).all()

@router.get("/items", response_model=ItemsPage, tags=["Inventory"])
def get_inventory_items(
    search: Optional[str] = None,
    category_id: Optional[int] = None,
    unit_id: Optional[int] = None,
    stock_status: Optional[StockStatus] = None,
    active: Optional[int] = Query(None, ge=0, le=1),
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Paged list of inventory items with category/unit details and stock status.
    `total` reflects the filters, not the current page.
    """
    conditions = []

    if search and search.strip():
        # Escape LIKE wildcards so a literal % or _ in the query (common in SKUs)
        # doesn't match everything.
        term = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{term}%"
        conditions.append(or_(
            InventoryItem.name.like(pattern, escape="\\"),
            InventoryItem.sku.like(pattern, escape="\\"),
            InventoryItem.manufacturer.like(pattern, escape="\\"),
        ))
    if category_id is not None:
        conditions.append(InventoryItem.category_id == category_id)
    if unit_id is not None:
        conditions.append(InventoryItem.unit_id == unit_id)
    if active is not None:
        conditions.append(InventoryItem.is_active == active)

    if stock_status == 'out':
        conditions.append(InventoryItem.current_quantity <= 0)
    elif stock_status == 'low':
        conditions.append(InventoryItem.current_quantity > 0)
        conditions.append(InventoryItem.min_quantity.isnot(None))
        conditions.append(InventoryItem.current_quantity <= InventoryItem.min_quantity)
    elif stock_status == 'ok':
        conditions.append(InventoryItem.current_quantity > 0)
        conditions.append(or_(
            InventoryItem.min_quantity.is_(None),
            InventoryItem.current_quantity > InventoryItem.min_quantity,
        ))

    total = db.query(func.count(InventoryItem.id)).filter(*conditions).scalar() or 0

    rows = (
        db.query(InventoryItem)
        .options(joinedload(InventoryItem.category), joinedload(InventoryItem.unit))
        .filter(*conditions)
        .order_by(InventoryItem.name)
        .offset(offset)
        .limit(limit)
        .all()
    )

    items = [InventoryItemOut.model_validate(r) for r in rows]

    # Last movement per item — one grouped query instead of one per row.
    if rows:
        last_moves = dict(
            db.query(InventoryTransaction.item_id, func.max(InventoryTransaction.created_at))
            .filter(InventoryTransaction.item_id.in_([r.id for r in rows]))
            .group_by(InventoryTransaction.item_id)
            .all()
        )
        for item in items:
            item.last_movement = last_moves.get(item.id)

    return ItemsPage(items=items, total=total, limit=limit, offset=offset)

@router.get("/items/{item_id}", response_model=InventoryItemDetail, tags=["Inventory"])
def get_inventory_item(item_id: int, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    """
    Get a single inventory item together with its movement history.
    """
    item = (
        db.query(InventoryItem)
        .options(joinedload(InventoryItem.category), joinedload(InventoryItem.unit))
        .filter(InventoryItem.id == item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Позиция не найдена")

    transactions = _query_transactions(db, item_id=item_id, limit=MAX_LIMIT)

    item_out = InventoryItemOut.model_validate(item)
    if transactions:
        item_out.last_movement = transactions[0].created_at

    return {"item": item_out, "transactions": transactions}

@router.post("/items", response_model=InventoryItemOut, status_code=201, tags=["Inventory"])
def create_inventory_item(payload: InventoryItemCreate, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    """
    Create a new inventory item.
    """
    if payload.sku:
        existing = db.query(InventoryItem).filter(InventoryItem.sku == payload.sku, InventoryItem.is_active == 1).first()
        if existing:
            raise HTTPException(status_code=400, detail="Артикул (SKU) уже используется активной позицией")

    item = InventoryItem(**payload.model_dump())
    item.created_by = current_user["id"]
    item.updated_by = current_user["id"]
    db.add(item)
    db.commit()
    db.refresh(item)
    broadcaster.publish_sync("inventory", entity_event("inventory", "item_created"))
    return item

@router.put("/items/{item_id}", response_model=InventoryItemOut, tags=["Inventory"])
def update_inventory_item(item_id: int, payload: InventoryItemUpdate, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    """
    Update an inventory item.
    """
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Позиция не найдена")

    update_data = payload.model_dump(exclude_unset=True)

    # Toggling is_active is the same action as the admin-only deactivate route,
    # so it must not be reachable through a plain update.
    if "is_active" in update_data and update_data["is_active"] != item.is_active and not is_admin(current_user):
        raise HTTPException(
            status_code=403,
            detail="Только администратор может активировать или деактивировать позицию"
        )

    if "sku" in update_data and update_data["sku"] and update_data["sku"] != item.sku:
        existing = db.query(InventoryItem).filter(InventoryItem.sku == update_data["sku"], InventoryItem.is_active == 1).first()
        if existing:
            raise HTTPException(status_code=400, detail="Артикул (SKU) уже используется")

    for field, value in update_data.items():
        setattr(item, field, value)
    
    item.updated_by = current_user["id"]
    db.commit()
    db.refresh(item)
    broadcaster.publish_sync("inventory", entity_event("inventory", "item_updated"))
    return item

@router.delete("/items/{item_id}", tags=["Inventory"])
def delete_inventory_item(item_id: int, db: Session = Depends(get_db), current_user: dict = Depends(get_current_admin)):
    """
    Deactivate an inventory item (soft delete, admin only). The row is kept so
    the movement history keeps referencing a real item; it just stops showing
    up in the active list and frees its SKU for reuse.
    """
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Позиция не найдена")

    if item.is_active == 0:
        return {"status": 200, "message": "Позиция уже деактивирована"}

    item.is_active = 0
    item.updated_by = current_user["id"]
    db.commit()
    broadcaster.publish_sync("inventory", entity_event("inventory", "item_deactivated"))
    return {"status": 200, "message": "Позиция деактивирована"}

@router.post("/consume", response_model=InventoryTransactionOut, tags=["Inventory Transactions"])
def consume_item(payload: ConsumeRequest, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    """
    Consume stock for a specific vehicle (lkw / chassi). Atomic transaction.
    """
    if payload.quantity <= 0:
        raise HTTPException(status_code=400, detail="Количество должно быть больше нуля")

    vehicle_id, vehicle_nummer = _resolve_vehicle(
        db, payload.vehicle_type, payload.vehicle_id, payload.vehicle_nummer
    )

    # Lock row for update
    item = db.query(InventoryItem).with_for_update().filter(InventoryItem.id == payload.item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Позиция не найдена")

    qty_before = item.current_quantity
    qty_after = qty_before - payload.quantity

    if qty_after < 0:
        raise HTTPException(status_code=400, detail="Недостаточно остатков на складе (отрицательный остаток запрещен)")

    # Update stock
    item.current_quantity = qty_after
    item.updated_by = current_user["id"]

    # Record transaction
    transaction = InventoryTransaction(
        transaction_type="CONSUMPTION",
        item_id=item.id,
        vehicle_type=payload.vehicle_type,
        vehicle_id=vehicle_id,
        vehicle_nummer=vehicle_nummer,
        quantity=payload.quantity,
        unit_id=item.unit_id,
        quantity_before=qty_before,
        quantity_after=qty_after,
        user_id=current_user["id"],
        comment=payload.comment,
        source="API"
    )
    db.add(transaction)
    db.commit()
    db.refresh(transaction)
    broadcaster.publish_sync("inventory", entity_event("inventory", "movement"))
    return transaction

@router.post("/receive", response_model=InventoryTransactionOut, tags=["Inventory Transactions"])
def receive_item(payload: ReceiveRequest, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    """
    Receive stock (Goods Receipt).
    """
    if payload.quantity <= 0:
        raise HTTPException(status_code=400, detail="Количество должно быть больше нуля")

    item = db.query(InventoryItem).with_for_update().filter(InventoryItem.id == payload.item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Позиция не найдена")

    qty_before = item.current_quantity
    qty_after = qty_before + payload.quantity

    item.current_quantity = qty_after
    item.updated_by = current_user["id"]

    transaction = InventoryTransaction(
        transaction_type="RECEIPT",
        item_id=item.id,
        quantity=payload.quantity,
        unit_id=item.unit_id,
        quantity_before=qty_before,
        quantity_after=qty_after,
        user_id=current_user["id"],
        comment=payload.comment,
        document_number=payload.document_number,
        document_date=payload.document_date,
        source="API"
    )
    db.add(transaction)
    db.commit()
    db.refresh(transaction)
    broadcaster.publish_sync("inventory", entity_event("inventory", "movement"))
    return transaction

@router.post("/adjust", response_model=InventoryTransactionOut, tags=["Inventory Transactions"])
def adjust_item(payload: AdjustRequest, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    """
    Manual adjustment of stock (Plus or Minus). Requires a comment.
    """
    if payload.quantity_difference == 0:
        raise HTTPException(status_code=400, detail="Количество не может быть нулем")
    if not payload.comment or not str(payload.comment).strip():
        raise HTTPException(status_code=400, detail="Комментарий обязателен для корректировки")

    item = db.query(InventoryItem).with_for_update().filter(InventoryItem.id == payload.item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Позиция не найдена")

    qty_before = item.current_quantity
    qty_after = qty_before + payload.quantity_difference

    if qty_after < 0:
        raise HTTPException(status_code=400, detail="Корректировка не может сделать остаток отрицательным")

    item.current_quantity = qty_after
    item.updated_by = current_user["id"]

    tx_type = "ADJUSTMENT_PLUS" if payload.quantity_difference > 0 else "ADJUSTMENT_MINUS"
    abs_quantity = abs(payload.quantity_difference)

    transaction = InventoryTransaction(
        transaction_type=tx_type,
        item_id=item.id,
        quantity=abs_quantity,
        unit_id=item.unit_id,
        quantity_before=qty_before,
        quantity_after=qty_after,
        user_id=current_user["id"],
        comment=payload.comment,
        source="API"
    )
    db.add(transaction)
    db.commit()
    db.refresh(transaction)
    broadcaster.publish_sync("inventory", entity_event("inventory", "movement"))
    return transaction

def _query_transactions(
    db: Session,
    type: Optional[str] = None,
    item_id: Optional[int] = None,
    user_id: Optional[int] = None,
    vehicle_type: Optional[str] = None,
    vehicle_id: Optional[int] = None,
    category_id: Optional[int] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> List[InventoryTransactionOut]:
    """
    Shared ledger query used by the journal endpoint and the item detail view.
    Joined with item/unit/user so the journal can render names directly.
    """
    query = (
        db.query(
            InventoryTransaction,
            InventoryItem.name,
            InventoryItem.sku,
            InventoryItem.category_id,
            InventoryUnit.code,
            User.name,
            User.lastname,
        )
        .outerjoin(InventoryItem, InventoryItem.id == InventoryTransaction.item_id)
        .outerjoin(InventoryUnit, InventoryUnit.id == InventoryTransaction.unit_id)
        .outerjoin(User, User.id == InventoryTransaction.user_id)
    )

    if type:
        query = query.filter(InventoryTransaction.transaction_type == type)
    if item_id is not None:
        query = query.filter(InventoryTransaction.item_id == item_id)
    if user_id is not None:
        query = query.filter(InventoryTransaction.user_id == user_id)
    if vehicle_type:
        query = query.filter(InventoryTransaction.vehicle_type == vehicle_type)
    if vehicle_id is not None:
        query = query.filter(InventoryTransaction.vehicle_id == vehicle_id)
    if category_id is not None:
        query = query.filter(InventoryItem.category_id == category_id)
    if date_from:
        query = query.filter(InventoryTransaction.created_at >= date_from)
    if date_to:
        # date_to is inclusive: compare against the end of that day
        query = query.filter(func.date(InventoryTransaction.created_at) <= date_to)

    rows = (
        query.order_by(InventoryTransaction.created_at.desc(), InventoryTransaction.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    result = []
    for tx, item_name, item_sku, item_category_id, unit_code, user_name, user_lastname in rows:
        out = InventoryTransactionOut.model_validate(tx)
        out.item_name = item_name
        out.item_sku = item_sku
        out.category_id = item_category_id
        out.unit_code = unit_code
        out.user_name = user_name
        out.user_lastname = user_lastname
        result.append(out)

    return result

@router.delete("/transactions/{transaction_id}", tags=["Inventory Transactions"])
def delete_transaction(transaction_id: int, db: Session = Depends(get_db), current_user: dict = Depends(get_current_admin)):
    """
    Delete a transaction — admin only. The row is removed and the item's stock
    is corrected by the opposite amount, so deleting a consumption returns the
    material to stock.
    """
    transaction = db.query(InventoryTransaction).filter(InventoryTransaction.id == transaction_id).first()
    if not transaction:
        raise HTTPException(status_code=404, detail="Операция не найдена")

    # How much this transaction moved the stock; undoing it means applying the opposite.
    reversal = transaction.quantity_before - transaction.quantity_after

    # Lock the item row so concurrent movements can't race the correction
    item = db.query(InventoryItem).with_for_update().filter(InventoryItem.id == transaction.item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Позиция не найдена")

    new_quantity = item.current_quantity + reversal
    if new_quantity < 0:
        raise HTTPException(status_code=400, detail="Удаление сделало бы остаток отрицательным")

    item.current_quantity = new_quantity
    item.updated_by = current_user["id"]

    db.delete(transaction)
    db.commit()
    broadcaster.publish_sync("inventory", entity_event("inventory", "movement_deleted"))

    return {"status": 200, "message": "Операция удалена", "current_quantity": str(new_quantity)}

@router.get("/transactions", response_model=List[InventoryTransactionOut], tags=["Inventory Transactions"])
def get_transactions(
    type: Optional[str] = None,
    item_id: Optional[int] = None,
    user_id: Optional[int] = None,
    vehicle_type: Optional[str] = None,
    vehicle_id: Optional[int] = None,
    category_id: Optional[int] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Inventory transactions history (append-only ledger), newest first.
    """
    return _query_transactions(
        db,
        type=type,
        item_id=item_id,
        user_id=user_id,
        vehicle_type=vehicle_type,
        vehicle_id=vehicle_id,
        category_id=category_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
