from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import get_current_admin, is_admin, require_module
from app.models.clothing import ClothingItem, ClothingTransaction
from app.models.fahrer import Fahrer
from app.models.user import User
from app.schemas.clothing import (
    ClothingAdjustRequest,
    ClothingIssueRequest,
    ClothingItemCreate,
    ClothingItemOut,
    ClothingItemsPage,
    ClothingItemUpdate,
    ClothingMovementResult,
    ClothingReceiveRequest,
    ClothingReturnRequest,
    ClothingTransactionOut,
    StockStatus,
)
from app.services.redis_broadcaster import broadcaster, entity_event

DEFAULT_LIMIT = 50
MAX_LIMIT = 1000

ALLOWED_TYPES = {
    "jacke",
    "handschuhe",
    "stiefel",
    "weste",
    "other",
}

router = APIRouter()


def _name_key(name: str | None) -> str:
    return (name or "").strip()


def _item_out(item: ClothingItem, last_movement=None) -> ClothingItemOut:
    out = ClothingItemOut.model_validate(item)
    if last_movement is not None:
        out.last_movement = last_movement
    return out


def _movement_result(tx: ClothingTransaction) -> ClothingMovementResult:
    return ClothingMovementResult(
        transaction_id=tx.id,
        item_id=tx.item_id,
        quantity_before=tx.quantity_before,
        quantity_after=tx.quantity_after,
    )


def _publish_item(action: str) -> None:
    broadcaster.publish_sync("clothing", entity_event("clothing_item", action))


def _publish_tx(action: str) -> None:
    # clothing_transaction also refreshes items on the dashboard.
    broadcaster.publish_sync("clothing", entity_event("clothing_transaction", action))


@router.get("/items", response_model=ClothingItemsPage, tags=["Clothing"])
def get_clothing_items(
    search: str | None = None,
    clothing_type: str | None = None,
    size: str | None = None,
    stock_status: StockStatus | None = None,
    active: int | None = Query(None, ge=0, le=1),
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("lager")),
):
    conditions = []

    if search and search.strip():
        term = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{term}%"
        conditions.append(
            or_(
                ClothingItem.clothing_type.like(pattern, escape="\\"),
                ClothingItem.size.like(pattern, escape="\\"),
                ClothingItem.name.like(pattern, escape="\\"),
                ClothingItem.sku.like(pattern, escape="\\"),
            )
        )
    if clothing_type:
        conditions.append(ClothingItem.clothing_type == clothing_type)
    if size:
        conditions.append(ClothingItem.size == size)
    if active is not None:
        conditions.append(ClothingItem.is_active == active)

    if stock_status == "out":
        conditions.append(ClothingItem.current_quantity <= 0)
    elif stock_status == "low":
        conditions.append(ClothingItem.current_quantity > 0)
        conditions.append(ClothingItem.min_quantity.isnot(None))
        conditions.append(ClothingItem.current_quantity <= ClothingItem.min_quantity)
    elif stock_status == "ok":
        conditions.append(ClothingItem.current_quantity > 0)
        conditions.append(
            or_(
                ClothingItem.min_quantity.is_(None),
                ClothingItem.current_quantity > ClothingItem.min_quantity,
            )
        )

    total = db.query(func.count(ClothingItem.id)).filter(*conditions).scalar() or 0
    rows = (
        db.query(ClothingItem)
        .filter(*conditions)
        .order_by(ClothingItem.clothing_type, ClothingItem.size, ClothingItem.id)
        .offset(offset)
        .limit(limit)
        .all()
    )

    items = [_item_out(r) for r in rows]
    if rows:
        last_moves = {
            item_id: created_at
            for item_id, created_at in db.query(
                ClothingTransaction.item_id,
                func.max(ClothingTransaction.created_at),
            )
            .filter(ClothingTransaction.item_id.in_([r.id for r in rows]))
            .group_by(ClothingTransaction.item_id)
            .all()
        }
        for item in items:
            item.last_movement = last_moves.get(item.id)

    return ClothingItemsPage(items=items, total=total, limit=limit, offset=offset)


@router.post("/items", response_model=ClothingItemOut, status_code=201, tags=["Clothing"])
def create_clothing_item(
    payload: ClothingItemCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("lager")),
):
    if payload.clothing_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="Ungültiger Bekleidungstyp")

    name_key = _name_key(payload.name)
    exists = (
        db.query(ClothingItem)
        .filter(
            ClothingItem.clothing_type == payload.clothing_type,
            ClothingItem.size == payload.size,
            ClothingItem.name_key == name_key,
        )
        .first()
    )
    if exists:
        raise HTTPException(
            status_code=400,
            detail="Position mit diesem Typ, Größe und Bezeichnung existiert bereits",
        )

    item = ClothingItem(
        clothing_type=payload.clothing_type,
        size=payload.size,
        name=payload.name,
        name_key=name_key,
        sku=payload.sku,
        description=payload.description,
        min_quantity=payload.min_quantity,
        current_quantity=0,
        is_active=payload.is_active,
        created_by=current_user["id"],
        updated_by=current_user["id"],
    )
    db.add(item)
    safe_commit(db, item)
    _publish_item("item_created")
    return _item_out(item)


@router.put("/items/{item_id}", response_model=ClothingItemOut, tags=["Clothing"])
def update_clothing_item(
    item_id: int,
    payload: ClothingItemUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("lager")),
):
    item = db.query(ClothingItem).filter(ClothingItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Position nicht gefunden")

    update_data = payload.model_dump(exclude_unset=True)

    if "is_active" in update_data and update_data["is_active"] != item.is_active and not is_admin(current_user):
        raise HTTPException(
            status_code=403,
            detail="Nur Administratoren können Positionen aktivieren/deaktivieren",
        )

    has_tx = (
        db.query(ClothingTransaction.id)
        .filter(ClothingTransaction.item_id == item.id)
        .limit(1)
        .first()
        is not None
    )
    if has_tx:
        if "clothing_type" in update_data and update_data["clothing_type"] != item.clothing_type:
            raise HTTPException(
                status_code=400,
                detail="Typ kann nach vorhandenen Buchungen nicht geändert werden",
            )
        if "size" in update_data and update_data["size"] != item.size:
            raise HTTPException(
                status_code=400,
                detail="Größe kann nach vorhandenen Buchungen nicht geändert werden",
            )

    if "name" in update_data:
        update_data["name_key"] = _name_key(update_data["name"])

    new_type = update_data.get("clothing_type", item.clothing_type)
    new_size = update_data.get("size", item.size)
    new_key = update_data.get("name_key", item.name_key)
    conflict = (
        db.query(ClothingItem)
        .filter(
            ClothingItem.id != item.id,
            ClothingItem.clothing_type == new_type,
            ClothingItem.size == new_size,
            ClothingItem.name_key == new_key,
        )
        .first()
    )
    if conflict:
        raise HTTPException(
            status_code=400,
            detail="Position mit diesem Typ, Größe und Bezeichnung existiert bereits",
        )

    for field, value in update_data.items():
        setattr(item, field, value)
    item.updated_by = current_user["id"]
    safe_commit(db, item)
    _publish_item("item_updated")
    return _item_out(item)


@router.delete("/items/{item_id}", tags=["Clothing"])
def delete_clothing_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin),
):
    """
    Soft-deactivate (admin only), same pattern as inventory — history stays intact.
    """
    item = db.query(ClothingItem).filter(ClothingItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Position nicht gefunden")

    if item.is_active == 0:
        return {"status": 200, "message": "Position bereits deaktiviert"}

    item.is_active = 0
    item.updated_by = current_user["id"]
    safe_commit(db, item)
    _publish_item("item_deactivated")
    return {"status": 200, "message": "Position deaktiviert"}


def _lock_item(db: Session, item_id: int) -> ClothingItem:
    item = (
        db.query(ClothingItem)
        .with_for_update()
        .filter(ClothingItem.id == item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Position nicht gefunden")
    if item.is_active == 0:
        raise HTTPException(status_code=400, detail="Position ist deaktiviert")
    return item


def _require_fahrer(db: Session, fahrer_id: int) -> Fahrer:
    fahrer = db.query(Fahrer).filter(Fahrer.id_fahrer == fahrer_id).first()
    if not fahrer:
        raise HTTPException(status_code=404, detail="Fahrer nicht gefunden")
    return fahrer


@router.post("/receive", response_model=ClothingMovementResult, tags=["Clothing"])
def receive_clothing(
    payload: ClothingReceiveRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("lager")),
):
    item = _lock_item(db, payload.item_id)
    qty_before = item.current_quantity
    qty_after = qty_before + payload.quantity
    item.current_quantity = qty_after
    item.updated_by = current_user["id"]

    tx = ClothingTransaction(
        transaction_type="RECEIPT",
        item_id=item.id,
        quantity=payload.quantity,
        quantity_before=qty_before,
        quantity_after=qty_after,
        user_id=current_user["id"],
        comment=payload.comment,
        source="API",
    )
    db.add(tx)
    safe_commit(db, tx)
    _publish_tx("movement")
    return _movement_result(tx)


@router.post("/issue", response_model=ClothingMovementResult, tags=["Clothing"])
def issue_clothing(
    payload: ClothingIssueRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("lager")),
):
    _require_fahrer(db, payload.fahrer_id)
    item = _lock_item(db, payload.item_id)
    qty_before = item.current_quantity
    qty_after = qty_before - payload.quantity
    if qty_after < 0:
        raise HTTPException(status_code=400, detail="Nicht genug Bestand für die Ausgabe")

    item.current_quantity = qty_after
    item.updated_by = current_user["id"]

    tx = ClothingTransaction(
        transaction_type="ISSUE",
        item_id=item.id,
        fahrer_id=payload.fahrer_id,
        quantity=payload.quantity,
        quantity_before=qty_before,
        quantity_after=qty_after,
        user_id=current_user["id"],
        comment=payload.comment,
        source="API",
    )
    db.add(tx)
    safe_commit(db, tx)
    _publish_tx("movement")
    return _movement_result(tx)


@router.post("/return", response_model=ClothingMovementResult, tags=["Clothing"])
def return_clothing(
    payload: ClothingReturnRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("lager")),
):
    _require_fahrer(db, payload.fahrer_id)
    item = _lock_item(db, payload.item_id)
    qty_before = item.current_quantity
    qty_after = qty_before + payload.quantity
    item.current_quantity = qty_after
    item.updated_by = current_user["id"]

    tx = ClothingTransaction(
        transaction_type="RETURN",
        item_id=item.id,
        fahrer_id=payload.fahrer_id,
        quantity=payload.quantity,
        quantity_before=qty_before,
        quantity_after=qty_after,
        user_id=current_user["id"],
        comment=payload.comment,
        source="API",
    )
    db.add(tx)
    safe_commit(db, tx)
    _publish_tx("movement")
    return _movement_result(tx)


@router.post("/adjust", response_model=ClothingMovementResult, tags=["Clothing"])
def adjust_clothing(
    payload: ClothingAdjustRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("lager")),
):
    item = _lock_item(db, payload.item_id)
    qty_before = item.current_quantity
    delta = payload.quantity if payload.type == "ADJUSTMENT_PLUS" else -payload.quantity
    qty_after = qty_before + delta
    if qty_after < 0:
        raise HTTPException(
            status_code=400,
            detail="Korrektur darf den Bestand nicht negativ machen",
        )

    item.current_quantity = qty_after
    item.updated_by = current_user["id"]

    tx = ClothingTransaction(
        transaction_type=payload.type,
        item_id=item.id,
        quantity=payload.quantity,
        quantity_before=qty_before,
        quantity_after=qty_after,
        user_id=current_user["id"],
        comment=payload.comment,
        source="API",
    )
    db.add(tx)
    safe_commit(db, tx)
    _publish_tx("movement")
    return _movement_result(tx)


def _query_transactions(
    db: Session,
    type: str | None = None,
    item_id: int | None = None,
    fahrer_id: int | None = None,
    clothing_type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> list[ClothingTransactionOut]:
    query = (
        db.query(
            ClothingTransaction,
            ClothingItem.clothing_type,
            ClothingItem.size,
            ClothingItem.name,
            Fahrer.name,
            Fahrer.lastname,
            Fahrer.driver_code,
            User.name,
            User.lastname,
        )
        .outerjoin(ClothingItem, ClothingItem.id == ClothingTransaction.item_id)
        .outerjoin(Fahrer, Fahrer.id_fahrer == ClothingTransaction.fahrer_id)
        .outerjoin(User, User.id == ClothingTransaction.user_id)
    )

    if type:
        query = query.filter(ClothingTransaction.transaction_type == type)
    if item_id is not None:
        query = query.filter(ClothingTransaction.item_id == item_id)
    if fahrer_id is not None:
        query = query.filter(ClothingTransaction.fahrer_id == fahrer_id)
    if clothing_type:
        query = query.filter(ClothingItem.clothing_type == clothing_type)
    if date_from:
        query = query.filter(ClothingTransaction.created_at >= date_from)
    if date_to:
        query = query.filter(func.date(ClothingTransaction.created_at) <= date_to)

    rows = (
        query.order_by(ClothingTransaction.created_at.desc(), ClothingTransaction.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    result: list[ClothingTransactionOut] = []
    for (
        tx,
        item_type,
        item_size,
        item_name,
        fahrer_name,
        fahrer_lastname,
        driver_code,
        user_name,
        user_lastname,
    ) in rows:
        out = ClothingTransactionOut.model_validate(tx)
        out.clothing_type = item_type
        out.size = item_size
        out.item_name = item_name
        out.fahrer_name = fahrer_name
        out.fahrer_lastname = fahrer_lastname
        out.driver_code = driver_code
        out.user_name = user_name
        out.user_lastname = user_lastname
        result.append(out)
    return result


@router.get(
    "/transactions",
    response_model=list[ClothingTransactionOut],
    tags=["Clothing"],
)
def get_clothing_transactions(
    type: str | None = None,
    item_id: int | None = None,
    fahrer_id: int | None = None,
    clothing_type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("lager")),
):
    return _query_transactions(
        db,
        type=type,
        item_id=item_id,
        fahrer_id=fahrer_id,
        clothing_type=clothing_type,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.delete("/transactions/{transaction_id}", tags=["Clothing"])
def delete_clothing_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin),
):
    tx = (
        db.query(ClothingTransaction)
        .filter(ClothingTransaction.id == transaction_id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Buchung nicht gefunden")

    if tx.transaction_type == "INITIAL_BALANCE":
        raise HTTPException(
            status_code=400,
            detail="Anfangsbestand kann nicht gelöscht werden",
        )

    reversal = tx.quantity_before - tx.quantity_after
    item = (
        db.query(ClothingItem)
        .with_for_update()
        .filter(ClothingItem.id == tx.item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Position nicht gefunden")

    new_quantity = item.current_quantity + reversal
    if new_quantity < 0:
        raise HTTPException(
            status_code=400,
            detail="Löschen würde den Bestand negativ machen",
        )

    item.current_quantity = new_quantity
    item.updated_by = current_user["id"]
    db.delete(tx)
    safe_commit(db)
    _publish_tx("movement_deleted")
    return {"status": 200, "message": "Buchung gelöscht", "current_quantity": new_quantity}
