from typing import List, Optional
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, aliased
from sqlalchemy import text, func

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.vacation import Vacation
from app.models.user import User
from app.schemas.vacation import VacationCreate, VacationUpdate, VacationStatusUpdate, VacationOut, VacationSummary
from app.services.notifier import notify
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

MODULE_START_YEAR = 2025
DEFAULT_DAYS_PER_YEAR = 28
HR_DEPARTMENT_NAME = 'personal'

def is_hr(user: dict, db: Session) -> bool:
    if user.get("role") == "admin":
        return True
    if not user.get("department_id"):
        return False
    dept = db.execute(
        text("SELECT name FROM departments WHERE id = :id LIMIT 1"),
        {"id": user["department_id"]}
    ).mappings().first()
    return bool(dept and HR_DEPARTMENT_NAME in str(dept["name"]).lower())

def _aggregates(db: Session, user_ids: list, year: int) -> dict:
    """
    Per-user (used, pending, prev_used) day totals in three grouped queries —
    one query across all users instead of four per user.
    """
    if not user_ids:
        return {}

    def _sums(status: str, y: int) -> dict:
        rows = (
            db.query(Vacation.user_id, func.sum(Vacation.days_count))
            .filter(
                Vacation.user_id.in_(user_ids),
                Vacation.type == 'vacation',
                Vacation.status == status,
                func.year(Vacation.start_date) == y,
            )
            .group_by(Vacation.user_id)
            .all()
        )
        return {uid: int(total or 0) for uid, total in rows}

    prev_year = year - 1
    used = _sums('approved', year)
    pending = _sums('pending', year)
    prev_used = _sums('approved', prev_year) if prev_year >= MODULE_START_YEAR else {}

    return {
        uid: (used.get(uid, 0), pending.get(uid, 0), prev_used.get(uid, 0))
        for uid in user_ids
    }

def _build_summary(user, used: int, pending: int, prev_used: int, year: int) -> VacationSummary:
    base_days = user.vacation_days_per_year if user and user.vacation_days_per_year else DEFAULT_DAYS_PER_YEAR

    carryover_days = 0
    prev_year = year - 1
    if prev_year >= MODULE_START_YEAR:
        carryover_days = max(0, base_days - int(prev_used))

    total_days = base_days + carryover_days

    return VacationSummary(
        user_id=user.id,
        user_name=user.name if user else None,
        user_lastname=user.lastname if user else None,
        department_id=user.department_id if user else None,
        year=year,
        base_days=base_days,
        carryover_days=carryover_days,
        carryover_from_year=prev_year if carryover_days > 0 else None,
        total_days=total_days,
        used_days=int(used),
        pending_days=int(pending),
        remaining_days=total_days - int(used)
    )

def compute_summary(user_id: int, year: int, db: Session) -> VacationSummary:
    user = db.query(User).filter(User.id == user_id).first()
    used, pending, prev_used = _aggregates(db, [user_id], year).get(user_id, (0, 0, 0))
    return _build_summary(user, used, pending, prev_used, year)

@router.get("", response_model=List[VacationOut], tags=["Vacations"])
def get_vacations(
    user_id: Optional[int] = Query(None),
    department_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None),
    year: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get list of vacations. Non-HR users only see their own records; HR/admin
    can see everyone and filter by user_id/department_id.
    """
    # Join the employee and the approver so the table can show names directly.
    approver = aliased(User)
    query = (
        db.query(Vacation, User.name, User.lastname, approver.name, approver.lastname)
        .outerjoin(User, User.id == Vacation.user_id)
        .outerjoin(approver, approver.id == Vacation.approver_id)
    )
    is_hr_user = is_hr(current_user, db)

    if not is_hr_user:
        query = query.filter(Vacation.user_id == current_user["id"])
    elif user_id:
        query = query.filter(Vacation.user_id == user_id)

    if department_id and is_hr_user:
        query = query.filter(Vacation.department_id == department_id)
    if status:
        query = query.filter(Vacation.status == status)
    if year:
        query = query.filter(func.year(Vacation.start_date) == year)

    rows = query.order_by(Vacation.start_date.desc()).all()

    result = []
    for vac, name, lastname, appr_name, appr_lastname in rows:
        out = VacationOut.model_validate(vac)
        out.user_name = name
        out.user_lastname = lastname
        out.approver_name = appr_name
        out.approver_lastname = appr_lastname
        result.append(out)
    return result

@router.get("/summary", response_model=VacationSummary, tags=["Vacations"])
def get_my_summary(
    user_id: Optional[int] = Query(None),
    year: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get vacation summary for a specific user or self.
    """
    target_user_id = user_id or current_user["id"]
    if target_user_id != current_user["id"] and not is_hr(current_user, db):
        raise HTTPException(status_code=403, detail="Нет доступа")

    target_year = year or date.today().year
    return compute_summary(target_user_id, target_year, db)

@router.get("/summary-all", response_model=List[VacationSummary], tags=["Vacations"])
def get_all_summaries(
    year: Optional[int] = Query(None),
    department_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get vacation summaries for all users (HR only).
    """
    if not is_hr(current_user, db):
        raise HTTPException(status_code=403, detail="Нет доступа")

    target_year = year or date.today().year
    query = db.query(User)
    if department_id:
        query = query.filter(User.department_id == department_id)

    users = query.all()
    aggregates = _aggregates(db, [u.id for u in users], target_year)
    result = []
    for u in users:
        used, pending, prev_used = aggregates.get(u.id, (0, 0, 0))
        result.append(_build_summary(u, used, pending, prev_used, target_year))
    return result

@router.post("", response_model=VacationOut, status_code=201, tags=["Vacations"])
def create_vacation(
    payload: VacationCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Create a new vacation entry (HR only).
    """
    if not is_hr(current_user, db):
        raise HTTPException(status_code=403, detail="Только HR может создавать отпуска")

    user = db.query(User).filter(User.id == payload.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Сотрудник не найден")

    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="Неверный период")

    days_count = (payload.end_date - payload.start_date).days + 1

    vacation = Vacation(
        user_id=payload.user_id,
        department_id=user.department_id,
        type=payload.type,
        start_date=payload.start_date,
        end_date=payload.end_date,
        days_count=days_count,
        status="approved",
        reason=payload.reason,
        approver_id=current_user["id"]
    )
    db.add(vacation)
    db.commit()
    db.refresh(vacation)

    notify(
        db, [vacation.user_id], exclude=current_user["id"], vacation_id=vacation.id,
        type="vacation_created",
        message=f'Abwesenheit eingetragen: {vacation.start_date} – {vacation.end_date}',
    )
    broadcaster.publish_sync("vacations", entity_event("vacation", "created", id=vacation.id))
    return vacation

@router.put("/{vacation_id}", response_model=VacationOut, tags=["Vacations"])
def update_vacation(
    vacation_id: int,
    payload: VacationUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Update vacation details (HR only).
    """
    if not is_hr(current_user, db):
        raise HTTPException(status_code=403, detail="Только HR может редактировать отпуска")

    vacation = db.query(Vacation).filter(Vacation.id == vacation_id).first()
    if not vacation:
        raise HTTPException(status_code=404, detail="Запись не найдена")

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(vacation, field, value)

    if payload.start_date or payload.end_date:
        if vacation.end_date < vacation.start_date:
            raise HTTPException(status_code=400, detail="Неверный период")
        vacation.days_count = (vacation.end_date - vacation.start_date).days + 1

    db.commit()
    db.refresh(vacation)
    broadcaster.publish_sync("vacations", entity_event("vacation", "updated", id=vacation.id))
    return vacation

@router.put("/{vacation_id}/status", response_model=VacationOut, tags=["Vacations"])
def update_vacation_status(
    vacation_id: int,
    payload: VacationStatusUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Update vacation status (HR only).
    """
    if not is_hr(current_user, db):
        raise HTTPException(status_code=403, detail="Только HR может изменять статус отпусков")

    vacation = db.query(Vacation).filter(Vacation.id == vacation_id).first()
    if not vacation:
        raise HTTPException(status_code=404, detail="Запись не найдена")

    vacation.status = payload.status
    vacation.approver_id = current_user["id"]
    if payload.approver_comment is not None:
        vacation.approver_comment = payload.approver_comment

    db.commit()
    db.refresh(vacation)
    notify(
        db, [vacation.user_id], exclude=current_user["id"], vacation_id=vacation.id,
        type="vacation_status",
        message=f'Ihr Antrag ({vacation.start_date} – {vacation.end_date}) wurde auf "{vacation.status}" gesetzt',
    )
    broadcaster.publish_sync("vacations", entity_event("vacation", "status_changed", id=vacation.id, status=vacation.status))
    return vacation

@router.delete("/{vacation_id}", tags=["Vacations"])
def delete_vacation(
    vacation_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Delete vacation entry (HR only).
    """
    if not is_hr(current_user, db):
        raise HTTPException(status_code=403, detail="Только HR может удалять отпуска")

    vacation = db.query(Vacation).filter(Vacation.id == vacation_id).first()
    if not vacation:
        raise HTTPException(status_code=404, detail="Запись не найдена")
    
    db.delete(vacation)
    db.commit()
    broadcaster.publish_sync("vacations", entity_event("vacation", "deleted", id=vacation_id))
    return {"status": 200, "message": "Запись удалена"}
