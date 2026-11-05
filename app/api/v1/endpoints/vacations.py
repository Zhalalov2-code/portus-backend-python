import logging
import os
import uuid
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy import extract, func, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.holidays import count_working_days, holidays_for_year
from app.core.security import get_current_user
from app.models.reference import Department
from app.models.user import User
from app.models.vacation import Vacation, VacationEntitlement, utcnow
from app.schemas.vacation import (
    Holiday,
    VacationCreate,
    VacationOut,
    VacationStatusUpdate,
    VacationSummary,
    VacationSummaryUpdate,
    VacationUpdate,
)
from app.services import storage
from app.services.notifier import notify
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()
logger = logging.getLogger("app.api.vacations")

DEFAULT_MAX_CONCURRENT_ABSENCES = 3
LIMIT_EXEMPT_TYPES = frozenset({"krank", "kind_krank"})
ACTIVE_ABSENCE_STATUSES = ("pending", "hr_approved", "approved")
ATTACHMENT_KIND = "vacation_attachments"
ATTACHMENT_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
ATTACHMENT_MAX_BYTES = 10 * 1024 * 1024


def is_hr_user(user: dict[str, Any], db: Session) -> bool:
    role = user.get("role", "").lower()
    if role in ("admin", "owner"):
        return True
    dept_id = user.get("department_id")
    if dept_id:
        dept_name = db.scalar(select(Department.name).where(Department.id == dept_id))
        if dept_name and "personal" in dept_name.lower():
            return True
    return False


def is_manager_user(user: dict[str, Any], db: Session) -> bool:
    role = user.get("role", "").lower()
    if role in ("admin", "owner"):
        return True
    dept_id = user.get("department_id")
    if dept_id:
        dept_name = db.scalar(select(Department.name).where(Department.id == dept_id))
        if dept_name and "leit" in dept_name.lower():
            return True
    return False


def get_department_teamleiter(db: Session, department_id: int | None, exclude_user_id: int | None = None) -> User | None:
    if not department_id:
        return None
    stmt = select(User).where(
        User.department_id == department_id,
        func.lower(User.role).in_(["teamleiter", "department_head"]),
    )
    if exclude_user_id:
        stmt = stmt.where(User.id != exclude_user_id)
    return db.scalars(stmt).first()


def is_teamleiter_of_department(user: dict[str, Any], department_id: int | None) -> bool:
    if not department_id:
        return False
    role = user.get("role", "").lower()
    return role in ("teamleiter", "department_head") and user.get("department_id") == department_id


def publish_vacation_event(action: str, vacation: Vacation):
    try:
        broadcaster.publish_sync(
            "vacations",
            entity_event("vacation", action, id=vacation.id, user_id=vacation.user_id),
        )
    except Exception as e:
        logger.warning("Redis broadcast for vacation %s failed: %s", action, e)


def _display_name(user: User | None) -> str:
    if not user:
        return "?"
    full = f"{user.name or ''} {user.lastname or ''}".strip()
    return full or user.username or str(user.id)


def _department_limit(db: Session, department_id: int | None) -> int:
    if not department_id:
        return DEFAULT_MAX_CONCURRENT_ABSENCES
    dept = db.get(Department, department_id)
    if dept and dept.max_concurrent_absences is not None:
        return int(dept.max_concurrent_absences)
    return DEFAULT_MAX_CONCURRENT_ABSENCES


def department_limit_violation(
    db: Session,
    *,
    department_id: int | None,
    start_date: date,
    end_date: date,
    absence_type: str | None,
    exclude_vacation_id: int | None = None,
) -> dict | None:
    """Return flat error body when the department day-cap is already reached."""
    if not department_id:
        return None
    if (absence_type or "urlaub") in LIMIT_EXEMPT_TYPES:
        return None

    limit = _department_limit(db, department_id)
    stmt = select(Vacation).where(
        Vacation.department_id == department_id,
        Vacation.deleted_at.is_(None),
        Vacation.status.in_(ACTIVE_ABSENCE_STATUSES),
        Vacation.start_date <= end_date,
        Vacation.end_date >= start_date,
        ~Vacation.absence_type.in_(list(LIMIT_EXEMPT_TYPES)),
    )
    if exclude_vacation_id is not None:
        stmt = stmt.where(Vacation.id != exclude_vacation_id)

    overlapping = db.scalars(stmt).all()
    users_by_id: dict[int, User] = {}
    for vac in overlapping:
        if vac.user_id not in users_by_id:
            users_by_id[vac.user_id] = vac.user or db.get(User, vac.user_id)

    day = start_date
    while day <= end_date:
        present: dict[int, User | None] = {}
        for vac in overlapping:
            if vac.start_date <= day <= vac.end_date:
                present[vac.user_id] = users_by_id.get(vac.user_id)
        if len(present) >= limit:
            names = sorted(_display_name(u) for u in present.values())
            return {
                "error": "department_limit",
                "date": day.isoformat(),
                "count": len(present),
                "limit": limit,
                "names": names,
            }
        day += timedelta(days=1)
    return None


def _reject_department_limit(payload: dict) -> JSONResponse:
    return JSONResponse(status_code=422, content=payload)


def _status_notification_message(new_status: str, comment: str | None) -> str:
    labels = {
        "hr_approved": "vorgeprüft",
        "approved": "genehmigt",
        "rejected": "abgelehnt",
        "cancelled": "storniert",
        "pending": "ausstehend",
    }
    label = labels.get(new_status, new_status)
    msg = f"Ihr Urlaubsantrag wurde {label}."
    if new_status == "rejected" and comment:
        msg = f"{msg} Grund: {comment}"
    elif comment and new_status in ("hr_approved", "approved"):
        msg = f"{msg} Kommentar: {comment}"
    return msg


def notify_vacation_status(db: Session, vacation: Vacation, actor_id: int, comment: str | None = None):
    notify(
        db,
        [vacation.user_id],
        exclude=actor_id,
        type="vacation_status",
        message=_status_notification_message(vacation.status, comment),
        vacation_id=vacation.id,
    )


def to_vacation_out(
    v: Vacation,
    teamleiters_by_dept: dict[int, User] | None = None,
    db: Session | None = None,
) -> VacationOut:
    has_tl = False
    tl_id = None
    tl_name = None

    if v.department_id:
        tl: User | None = None
        if teamleiters_by_dept is not None:
            candidate = teamleiters_by_dept.get(v.department_id)
            if candidate and candidate.id != v.user_id:
                tl = candidate
        elif db is not None:
            tl = get_department_teamleiter(db, v.department_id, exclude_user_id=v.user_id)

        if tl:
            has_tl = True
            tl_id = tl.id
            tl_name = f"{tl.name or ''} {tl.lastname or ''}".strip() or tl.username

    appr_user = v.approver
    if not appr_user and v.approver_id and db is not None:
        appr_user = db.get(User, v.approver_id)

    appr_name = None
    appr_lastname = None
    if appr_user:
        appr_name = appr_user.name or appr_user.username
        appr_lastname = appr_user.lastname

    hr_user = v.hr_approver
    if not hr_user and v.hr_approver_id and db is not None:
        hr_user = db.get(User, v.hr_approver_id)

    hr_name = None
    hr_lastname = None
    if hr_user:
        hr_name = hr_user.name or hr_user.username
        hr_lastname = hr_user.lastname

    attachment_path = None
    if v.attachment_path:
        attachment_path = f"{ATTACHMENT_KIND}/{v.attachment_path}"

    return VacationOut(
        id=v.id,
        user_id=v.user_id,
        department_id=v.department_id,
        absence_type=v.absence_type,
        start_date=v.start_date,
        end_date=v.end_date,
        days_count=float(v.days_count),
        half_day_start=v.half_day_start,
        half_day_end=v.half_day_end,
        reason=v.reason,
        status=v.status,
        hr_approver_id=v.hr_approver_id,
        hr_approved_at=v.hr_approved_at,
        hr_comment=v.hr_comment,
        approver_id=v.approver_id,
        approver_comment=v.approver_comment,
        approved_at=v.approved_at,
        substitute_id=v.substitute_id,
        attachment_path=attachment_path,
        attachment_filename=v.attachment_filename,
        created_at=v.created_at,
        updated_at=v.updated_at,
        user_name=v.user.name if v.user else None,
        user_lastname=v.user.lastname if v.user else None,
        hr_approver_name=hr_name,
        hr_approver_lastname=hr_lastname,
        approver_name=appr_name,
        approver_lastname=appr_lastname,
        substitute_name=v.substitute.name if v.substitute else None,
        substitute_lastname=v.substitute.lastname if v.substitute else None,
        has_teamleiter=has_tl,
        teamleiter_id=tl_id,
        teamleiter_name=tl_name,
    )


def build_vacation_summary(db: Session, target_user: User, target_year: int) -> VacationSummary:
    target_user_id = target_user.id
    entitlement = db.scalar(
        select(VacationEntitlement).where(
            VacationEntitlement.user_id == target_user_id,
            VacationEntitlement.year == target_year,
        )
    )
    base_days = entitlement.days_per_year if entitlement else (target_user.vacation_days_per_year or 28)

    prev_year = target_year - 1
    carryover_from_year = prev_year
    carryover_deadline = date(target_year, 3, 31)

    if entitlement and entitlement.carryover_days is not None:
        carryover_days = float(entitlement.carryover_days)
        if entitlement.carryover_deadline is not None:
            carryover_deadline = entitlement.carryover_deadline
    else:
        prev_entitlement = db.scalar(
            select(VacationEntitlement).where(
                VacationEntitlement.user_id == target_user_id,
                VacationEntitlement.year == prev_year,
            )
        )
        prev_base = prev_entitlement.days_per_year if prev_entitlement else (target_user.vacation_days_per_year or 28)
        prev_used_stmt = select(func.coalesce(func.sum(Vacation.days_count), 0.0)).where(
            Vacation.user_id == target_user_id,
            Vacation.deleted_at.is_(None),
            Vacation.status == "approved",
            extract("year", Vacation.start_date) == prev_year,
            Vacation.absence_type.in_(["urlaub", "resturlaub"]),
        )
        prev_used = float(db.scalar(prev_used_stmt) or 0.0)
        carryover_days = max(0.0, float(prev_base - prev_used))

    if carryover_days <= 0:
        carryover_from_year = None

    today = date.today()
    carryover_expired_days = 0.0
    if today > carryover_deadline and target_year == today.year:
        carryover_expired_days = carryover_days
        carryover_days = 0.0

    total_days = float(base_days) + carryover_days

    used_stmt = select(func.coalesce(func.sum(Vacation.days_count), 0.0)).where(
        Vacation.user_id == target_user_id,
        Vacation.deleted_at.is_(None),
        Vacation.status == "approved",
        extract("year", Vacation.start_date) == target_year,
        Vacation.absence_type.in_(["urlaub", "resturlaub"]),
    )
    used_days = float(db.scalar(used_stmt) or 0.0)

    pending_stmt = select(func.coalesce(func.sum(Vacation.days_count), 0.0)).where(
        Vacation.user_id == target_user_id,
        Vacation.deleted_at.is_(None),
        Vacation.status.in_(["pending", "hr_approved"]),
        extract("year", Vacation.start_date) == target_year,
        Vacation.absence_type.in_(["urlaub", "resturlaub"]),
    )
    pending_days = float(db.scalar(pending_stmt) or 0.0)

    remaining_days = max(0.0, total_days - used_days)
    available_days = max(0.0, remaining_days - pending_days)

    return VacationSummary(
        user_id=target_user.id,
        user_name=target_user.name,
        user_lastname=target_user.lastname,
        department_id=target_user.department_id,
        year=target_year,
        base_days=int(base_days),
        carryover_days=carryover_days,
        carryover_expired_days=carryover_expired_days,
        carryover_deadline=carryover_deadline,
        carryover_from_year=carryover_from_year,
        total_days=total_days,
        used_days=used_days,
        pending_days=pending_days,
        remaining_days=remaining_days,
        available_days=available_days,
    )


@router.get("/holidays", response_model=list[Holiday], tags=["Vacations"])
def get_holidays(
    year: int | None = Query(None),
    state: str = Query("HH", description="Bundesland als Kfz-Kürzel, z. B. HH"),
    current_user: dict = Depends(get_current_user),
):
    target_year = year or date.today().year
    holidays_map = holidays_for_year(target_year, state=state)
    return [Holiday(date=d, name=n) for d, n in sorted(holidays_map.items())]


def _can_view_others_vacations(user: dict[str, Any], db: Session) -> bool:
    role = user.get("role", "").lower()
    if role in ("admin", "owner", "teamleiter", "department_head"):
        return True
    return is_hr_user(user, db) or is_manager_user(user, db)


@router.get("", response_model=list[VacationOut], tags=["Vacations"])
def get_vacations(
    user_id: int | None = Query(None),
    department_id: int | None = Query(None),
    status: str | None = Query(None),
    absence_type: str | None = Query(None),
    year: int | None = Query(None),
    requester_id: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    stmt = select(Vacation).where(Vacation.deleted_at.is_(None))
    role = current_user.get("role", "").lower()
    self_id = current_user["id"]
    can_view_others = _can_view_others_vacations(current_user, db)

    if not can_view_others:
        stmt = stmt.where(Vacation.user_id == self_id)
        if user_id is not None and user_id != self_id:
            raise HTTPException(status_code=403, detail="Нет доступа к отпускам других сотрудников")
    elif role in ("teamleiter", "department_head") and not is_hr_user(current_user, db) and not is_manager_user(current_user, db) and role not in ("admin", "owner"):
        dept_id = current_user.get("department_id")
        stmt = stmt.where(
            or_(Vacation.user_id == self_id, Vacation.department_id == dept_id)
        )
        if user_id is not None and user_id != self_id:
            target = db.scalar(select(User).where(User.id == user_id))
            if not target or target.department_id != dept_id:
                raise HTTPException(status_code=403, detail="Нет доступа к отпускам других сотрудников")

    if user_id:
        stmt = stmt.where(Vacation.user_id == user_id)
    if department_id:
        if not can_view_others:
            raise HTTPException(status_code=403, detail="Нет доступа к фильтру по отделу")
        if role in ("teamleiter", "department_head") and not is_hr_user(current_user, db) and not is_manager_user(current_user, db) and role not in ("admin", "owner"):
            if department_id != current_user.get("department_id"):
                raise HTTPException(status_code=403, detail="Нет доступа к этому отделу")
        stmt = stmt.where(Vacation.department_id == department_id)
    if status:
        stmt = stmt.where(Vacation.status == status)
    if absence_type:
        stmt = stmt.where(Vacation.absence_type == absence_type)
    if year:
        stmt = stmt.where(
            or_(
                extract("year", Vacation.start_date) == year,
                extract("year", Vacation.end_date) == year,
            )
        )

    stmt = stmt.order_by(Vacation.start_date.desc(), Vacation.id.desc())
    vacations = db.scalars(stmt).all()

    tl_stmt = select(User).where(
        func.lower(User.role).in_(["teamleiter", "department_head"]),
        User.department_id.is_not(None),
    )
    all_teamleiters = db.scalars(tl_stmt).all()
    teamleiters_by_dept = {tl.department_id: tl for tl in all_teamleiters if tl.department_id}

    return [to_vacation_out(v, teamleiters_by_dept=teamleiters_by_dept, db=db) for v in vacations]


@router.get("/summary", response_model=VacationSummary, tags=["Vacations"])
def get_my_summary(
    user_id: int | None = Query(None),
    year: int | None = Query(None),
    requester_id: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    target_user_id = user_id or current_user["id"]
    target_year = year or date.today().year

    if target_user_id != current_user["id"]:
        role = current_user.get("role", "").lower()
        if role in ("admin", "owner") or is_hr_user(current_user, db) or is_manager_user(current_user, db):
            pass
        elif role in ("teamleiter", "department_head"):
            target_preview = db.scalar(select(User).where(User.id == target_user_id))
            if not target_preview or target_preview.department_id != current_user.get("department_id"):
                raise HTTPException(status_code=403, detail="Нет доступа к сводке другого сотрудника")
        else:
            raise HTTPException(status_code=403, detail="Нет доступа к сводке другого сотрудника")

    target_user = db.scalar(select(User).where(User.id == target_user_id))
    if not target_user:
        raise HTTPException(status_code=404, detail="Mitarbeiter nicht gefunden")

    return build_vacation_summary(db, target_user, target_year)


@router.put("/summary", response_model=VacationSummary, tags=["Vacations"])
def update_vacation_summary(
    payload: VacationSummaryUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """HR/admin correction of base entitlement and carryover for a year."""
    if not is_hr_user(current_user, db):
        raise HTTPException(
            status_code=403,
            detail="Nur Personal / Admin darf den Urlaubsanspruch korrigieren",
        )

    target_user = db.scalar(select(User).where(User.id == payload.user_id))
    if not target_user:
        raise HTTPException(status_code=404, detail="Mitarbeiter nicht gefunden")

    entitlement = db.scalar(
        select(VacationEntitlement).where(
            VacationEntitlement.user_id == payload.user_id,
            VacationEntitlement.year == payload.year,
        )
    )
    deadline = payload.carryover_deadline or date(payload.year, 3, 31)
    if entitlement:
        entitlement.days_per_year = payload.base_days
        entitlement.carryover_days = float(payload.carryover_days)
        entitlement.carryover_deadline = deadline
    else:
        entitlement = VacationEntitlement(
            user_id=payload.user_id,
            year=payload.year,
            days_per_year=payload.base_days,
            carryover_days=float(payload.carryover_days),
            carryover_deadline=deadline,
        )
        db.add(entitlement)

    # Keep the live profile in sync when editing the current year.
    if payload.year == date.today().year:
        target_user.vacation_days_per_year = payload.base_days

    safe_commit(db)
    broadcaster.publish_sync(
        "vacations",
        entity_event("vacation_summary", "updated", user_id=payload.user_id, year=payload.year),
    )
    return build_vacation_summary(db, target_user, payload.year)


@router.post("", response_model=VacationOut, status_code=status.HTTP_201_CREATED, tags=["Vacations"])
def create_vacation(
    payload: VacationCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    target_user_id = payload.user_id
    if target_user_id != current_user["id"]:
        if not (is_hr_user(current_user, db) or is_manager_user(current_user, db)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Nur HR oder Leitung darf Anträge für andere Mitarbeiter erstellen",
            )

    target_user = db.scalar(select(User).where(User.id == target_user_id))
    if not target_user:
        raise HTTPException(status_code=404, detail="Mitarbeiter nicht gefunden")

    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="Ungültiger Zeitraum: Enddatum liegt vor Startdatum")

    days_count = count_working_days(
        payload.start_date,
        payload.end_date,
        payload.half_day_start,
        payload.half_day_end,
    )
    if days_count <= 0:
        raise HTTPException(status_code=400, detail="Keine Arbeitstage im gewählten Zeitraum")

    overlap = db.scalar(
        select(Vacation).where(
            Vacation.user_id == target_user_id,
            Vacation.deleted_at.is_(None),
            Vacation.status.in_(list(ACTIVE_ABSENCE_STATUSES)),
            Vacation.start_date <= payload.end_date,
            Vacation.end_date >= payload.start_date,
        )
    )
    if overlap:
        raise HTTPException(
            status_code=400,
            detail="Der Mitarbeiter hat in diesem Zeitraum bereits einen aktiven Urlaubsantrag",
        )

    abs_type = payload.absence_type or "urlaub"
    limit_err = department_limit_violation(
        db,
        department_id=target_user.department_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        absence_type=abs_type,
    )
    if limit_err:
        return _reject_department_limit(limit_err)

    new_vacation = Vacation(
        user_id=target_user_id,
        department_id=target_user.department_id,
        absence_type=abs_type,
        start_date=payload.start_date,
        end_date=payload.end_date,
        half_day_start=payload.half_day_start,
        half_day_end=payload.half_day_end,
        days_count=days_count,
        status="pending",
        reason=payload.reason,
        substitute_id=payload.substitute_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )

    db.add(new_vacation)
    safe_commit(db, new_vacation)

    publish_vacation_event("created", new_vacation)
    return to_vacation_out(new_vacation, db=db)


@router.put("/{vacation_id}", response_model=VacationOut, tags=["Vacations"])
def update_vacation(
    vacation_id: int,
    payload: VacationUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    vacation = db.scalar(
        select(Vacation).where(
            Vacation.id == vacation_id,
            Vacation.deleted_at.is_(None),
        )
    )
    if not vacation:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")

    is_hr = is_hr_user(current_user, db)
    is_owner = vacation.user_id == current_user["id"]

    if not (is_hr or (is_owner and vacation.status == "pending")):
        raise HTTPException(status_code=403, detail="Keine Berechtigung zur Bearbeitung dieses Eintrags")

    new_start = payload.start_date or vacation.start_date
    new_end = payload.end_date or vacation.end_date
    if new_end < new_start:
        raise HTTPException(status_code=400, detail="Ungültiger Zeitraum")

    half_start = payload.half_day_start if payload.half_day_start is not None else vacation.half_day_start
    half_end = payload.half_day_end if payload.half_day_end is not None else vacation.half_day_end

    new_days = count_working_days(new_start, new_end, half_start, half_end)
    if new_days <= 0:
        raise HTTPException(status_code=400, detail="Keine Arbeitstage im gewählten Zeitraum")

    overlap = db.scalar(
        select(Vacation).where(
            Vacation.id != vacation_id,
            Vacation.user_id == vacation.user_id,
            Vacation.deleted_at.is_(None),
            Vacation.status.in_(list(ACTIVE_ABSENCE_STATUSES)),
            Vacation.start_date <= new_end,
            Vacation.end_date >= new_start,
        )
    )
    if overlap:
        raise HTTPException(
            status_code=400,
            detail="Der Mitarbeiter hat in diesem Zeitraum bereits einen anderen aktiven Urlaubsantrag",
        )

    new_type = payload.absence_type if payload.absence_type is not None else vacation.absence_type
    limit_err = department_limit_violation(
        db,
        department_id=vacation.department_id,
        start_date=new_start,
        end_date=new_end,
        absence_type=new_type,
        exclude_vacation_id=vacation.id,
    )
    if limit_err:
        return _reject_department_limit(limit_err)

    vacation.start_date = new_start
    vacation.end_date = new_end
    vacation.half_day_start = half_start
    vacation.half_day_end = half_end
    vacation.days_count = new_days

    if payload.reason is not None:
        vacation.reason = payload.reason
    if payload.substitute_id is not None:
        vacation.substitute_id = payload.substitute_id
    if payload.absence_type is not None:
        vacation.absence_type = payload.absence_type

    vacation.updated_at = utcnow()
    safe_commit(db, vacation)

    publish_vacation_event("updated", vacation)
    return to_vacation_out(vacation, db=db)


@router.put("/{vacation_id}/status", response_model=VacationOut, tags=["Vacations"])
def update_vacation_status(
    vacation_id: int,
    payload: VacationStatusUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    vacation = db.scalar(
        select(Vacation).where(
            Vacation.id == vacation_id,
            Vacation.deleted_at.is_(None),
        )
    )
    if not vacation:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")

    is_admin = current_user.get("role", "").lower() in ("admin", "owner")
    is_tl = is_teamleiter_of_department(current_user, vacation.department_id)
    is_owner = vacation.user_id == current_user["id"]
    new_status = payload.status
    comment = (payload.approver_comment or "").strip() or None

    dept_tl = get_department_teamleiter(db, vacation.department_id, exclude_user_id=vacation.user_id)
    has_tl = dept_tl is not None

    if new_status == "hr_approved":
        if not (is_tl or is_admin):
            raise HTTPException(
                status_code=403,
                detail="Nur der Teamleiter der Abteilung darf Anträge vorprüfen",
            )
        if is_owner and not is_admin:
            raise HTTPException(status_code=403, detail="Eigene Anträge können nicht selbst vorgeprüft werden")

        vacation.hr_approver_id = current_user["id"]
        vacation.hr_approved_at = utcnow()
        vacation.hr_comment = comment
        vacation.status = "hr_approved"

    elif new_status == "approved":
        if not is_admin:
            raise HTTPException(
                status_code=403,
                detail="Nur die Geschäftsführung (Owner) darf Anträge endgültig freigeben",
            )

        if has_tl and vacation.status == "pending" and vacation.absence_type not in ("krank", "kind_krank", "sonstiges"):
            raise HTTPException(
                status_code=400,
                detail="Der Antrag muss zuerst vom Teamleiter der Abteilung geprüft werden",
            )

        limit_err = department_limit_violation(
            db,
            department_id=vacation.department_id,
            start_date=vacation.start_date,
            end_date=vacation.end_date,
            absence_type=vacation.absence_type,
            exclude_vacation_id=vacation.id,
        )
        if limit_err:
            return _reject_department_limit(limit_err)

        vacation.approver_id = current_user["id"]
        vacation.approved_at = utcnow()
        vacation.approver_comment = comment
        vacation.status = "approved"

    elif new_status == "rejected":
        if not (is_tl or is_admin):
            raise HTTPException(status_code=403, detail="Keine Berechtigung zum Ablehnen dieses Antrags")
        if not comment:
            raise HTTPException(
                status_code=400,
                detail="Bei Ablehnung ist ein Kommentar (approver_comment) erforderlich",
            )
        vacation.approver_id = current_user["id"]
        vacation.approver_comment = comment
        vacation.status = "rejected"

    elif new_status == "cancelled":
        if not (is_owner or is_tl or is_admin):
            raise HTTPException(status_code=403, detail="Keine Berechtigung zum Stornieren dieses Antrags")
        vacation.status = "cancelled"

    else:
        raise HTTPException(status_code=400, detail=f"Ungültiger Status: {new_status}")

    vacation.updated_at = utcnow()
    safe_commit(db, vacation)

    notify_vacation_status(db, vacation, actor_id=current_user["id"], comment=comment)
    publish_vacation_event("status_changed", vacation)
    return to_vacation_out(vacation, db=db)


def _can_manage_attachment(current_user: dict, vacation: Vacation, db: Session) -> bool:
    if is_hr_user(current_user, db):
        return True
    return vacation.user_id == current_user["id"]


@router.post("/{vacation_id}/attachment", response_model=VacationOut, tags=["Vacations"])
def upload_vacation_attachment(
    vacation_id: int,
    file: UploadFile = File(...),
    requester_id: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    vacation = db.scalar(
        select(Vacation).where(Vacation.id == vacation_id, Vacation.deleted_at.is_(None))
    )
    if not vacation:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")
    if not _can_manage_attachment(current_user, vacation, db):
        raise HTTPException(status_code=403, detail="Keine Berechtigung für Anhänge")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ATTACHMENT_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Nur PDF, JPG oder PNG erlaubt")

    stored_name = f"{uuid.uuid4().hex}{ext}"
    try:
        storage.save_upload(
            file.file,
            ATTACHMENT_KIND,
            stored_name,
            ATTACHMENT_MAX_BYTES,
            content_type=file.content_type,
        )
    except storage.FileTooLarge:
        raise HTTPException(status_code=413, detail="Datei zu groß (max. 10 MB)")
    except storage.StorageError as e:
        raise HTTPException(status_code=500, detail=f"Upload fehlgeschlagen: {e}")

    # Replace previous attachment if any.
    if vacation.attachment_path:
        storage.delete(ATTACHMENT_KIND, vacation.attachment_path)

    vacation.attachment_path = stored_name
    vacation.attachment_filename = file.filename or stored_name
    vacation.updated_at = utcnow()
    safe_commit(db, vacation)

    publish_vacation_event("updated", vacation)
    return to_vacation_out(vacation, db=db)


@router.delete("/{vacation_id}/attachment", response_model=VacationOut, tags=["Vacations"])
def delete_vacation_attachment(
    vacation_id: int,
    requester_id: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    vacation = db.scalar(
        select(Vacation).where(Vacation.id == vacation_id, Vacation.deleted_at.is_(None))
    )
    if not vacation:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")
    if not _can_manage_attachment(current_user, vacation, db):
        raise HTTPException(status_code=403, detail="Keine Berechtigung für Anhänge")

    if vacation.attachment_path:
        storage.delete(ATTACHMENT_KIND, vacation.attachment_path)

    vacation.attachment_path = None
    vacation.attachment_filename = None
    vacation.updated_at = utcnow()
    safe_commit(db, vacation)

    publish_vacation_event("updated", vacation)
    return to_vacation_out(vacation, db=db)


@router.delete("/{vacation_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Vacations"])
def delete_vacation(
    vacation_id: int,
    requester_id: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    vacation = db.scalar(
        select(Vacation).where(
            Vacation.id == vacation_id,
            Vacation.deleted_at.is_(None),
        )
    )
    if not vacation:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")

    if not is_hr_user(current_user, db):
        raise HTTPException(status_code=403, detail="Nur die Personalabteilung darf Einträge löschen")

    vacation.deleted_at = utcnow()
    vacation.deleted_by = current_user["id"]
    vacation.updated_at = utcnow()
    safe_commit(db)

    publish_vacation_event("deleted", vacation)
