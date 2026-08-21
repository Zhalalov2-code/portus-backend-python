import logging
from typing import List, Optional
from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, aliased
from sqlalchemy import text

from app.core.database import get_db
from app.core.holidays import (
    DEFAULT_STATE,
    count_working_days,
    holidays_for_year,
)
from app.core.security import get_current_user
from app.models.vacation import utcnow, Vacation, VacationEntitlement
from app.models.user import User
from app.schemas.vacation import (
    Holiday,
    VacationCreate,
    VacationOut,
    VacationStatusUpdate,
    VacationSummary,
    VacationUpdate,
)
from app.services.notifier import notify
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()
logger = logging.getLogger("app.api.vacations")

MODULE_START_YEAR = 2025
DEFAULT_DAYS_PER_YEAR = 28

# Freigabekette: der Antrag wandert vom Mitarbeiter zur Personalabteilung und
# von dort zur Leitung. Beide Stufen werden über den Abteilungsnamen erkannt —
# genauso wie bisher schon die Personalabteilung.
HR_DEPARTMENT_NAME = 'personal'

# Resturlaub aus dem Vorjahr verfällt, wenn er bis zu diesem Tag nicht
# genommen wurde (betriebliche Regelung).
CARRYOVER_DEADLINE = (3, 31)

STATUSES = ('pending', 'hr_approved', 'approved', 'rejected', 'cancelled')

# Diese Status belegen den Zeitraum — abgelehnte und stornierte nicht.
BLOCKING_STATUSES = ('pending', 'hr_approved', 'approved')
# Noch nicht endgültig entschieden: zählt als "beantragt", nicht als "genommen".
OPEN_STATUSES = ('pending', 'hr_approved')

# Krankheit und sonstige Abwesenheiten werden nicht genehmigt, sondern nur
# erfasst — die Personalabteilung trägt sie direkt als gültig ein. Urlaub und
# unbezahlter Urlaub durchlaufen dagegen immer die volle Freigabekette.
DIRECT_TYPES = ('sick', 'other')


def _in_department(user: dict, db: Session, needle: str) -> bool:
    """Gehört der Nutzer zu einer Abteilung, deren Name `needle` enthält?"""
    if not user.get("department_id"):
        return False
    dept = db.execute(
        text("SELECT name FROM departments WHERE id = :id LIMIT 1"),
        {"id": user["department_id"]}
    ).mappings().first()
    return bool(dept and needle in str(dept["name"]).lower())


def is_hr(user: dict, db: Session) -> bool:
    """Personalabteilung — darf Krankheit/Schulung direkt erfassen."""
    return _in_department(user, db, HR_DEPARTMENT_NAME)


def is_teamleiter(user: dict) -> bool:
    """Leiter einer Abteilung — prüft Urlaubsanträge seiner Mitarbeiter vor."""
    return str(user.get("role", "")).lower().strip() == "teamleiter"


def is_boss(user: dict) -> bool:
    """Geschäftsführung / Admin — gibt Urlaub endgültig frei."""
    role = str(user.get("role", "")).lower().strip()
    return role in ("admin", "owner")


def can_see_all(user: dict, db: Session) -> bool:
    """Personal und Geschäftsführung dürfen alle Anträge sehen."""
    return is_hr(user, db) or is_boss(user)


def _teamleiter_of_department(db: Session, dept_id: int) -> List[int]:
    """Sucht den Teamleiter einer bestimmten Abteilung für die Benachrichtigung."""
    if not dept_id:
        return []
    rows = db.execute(
        text("SELECT id FROM users WHERE department_id = :dept_id AND LOWER(role) = 'teamleiter'"),
        {"dept_id": dept_id}
    ).mappings().all()
    return [row["id"] for row in rows]


def _bosses(db: Session) -> List[int]:
    """Sucht alle Geschäftsführer/Admins für die Benachrichtigung."""
    rows = db.execute(
        text("SELECT id FROM users WHERE LOWER(role) IN ('admin', 'owner')")
    ).mappings().all()
    return [row["id"] for row in rows]


def _hr_members(db: Session) -> List[int]:
    """Sucht alle Personaler für die Benachrichtigung bei Krankheit/etc."""
    rows = db.execute(
        text(
            """SELECT u.id FROM users u
                 JOIN departments d ON d.id = u.department_id
                WHERE LOWER(d.name) LIKE :needle"""
        ),
        {"needle": f"%{HR_DEPARTMENT_NAME}%"},
    ).mappings().all()
    return [row["id"] for row in rows]


def requires_manager_approval(vacation_type: str) -> bool:
    """Braucht diese Art der Abwesenheit die Freigabe durch die Leitung?"""
    return vacation_type not in DIRECT_TYPES


def _next_status_after_hr(vacation_type: str) -> str:
    """Wohin ein Antrag wandert, wenn Personal ihn genehmigt."""
    return "hr_approved" if requires_manager_approval(vacation_type) else "approved"


def _deadline_for(year: int) -> date:
    return date(year, CARRYOVER_DEADLINE[0], CARRYOVER_DEADLINE[1])


def _entitlement(db: Session, user, year: int) -> int:
    """
    Urlaubsanspruch dieses Mitarbeiters in diesem Jahr.

    Vorrang hat der für das Jahr festgehaltene Wert; erst wenn keiner
    existiert, gilt der aktuelle aus dem Benutzerprofil. Sonst würde eine
    spätere Anpassung rückwirkend auch den Übertrag alter Jahre verändern.
    """
    if user is None:
        return DEFAULT_DAYS_PER_YEAR

    row = (
        db.query(VacationEntitlement)
        .filter(VacationEntitlement.user_id == user.id, VacationEntitlement.year == year)
        .first()
    )
    if row:
        return int(row.days_per_year)
    return int(user.vacation_days_per_year or DEFAULT_DAYS_PER_YEAR)


def _days_within(vacation: Vacation, window_start: date, window_end: date) -> float:
    """
    Arbeitstage, die ein Eintrag innerhalb eines Zeitfensters verbraucht.

    Ein Urlaub über den Jahreswechsel gehört anteilig in beide Jahre, deshalb
    wird der Eintrag auf das Fenster zugeschnitten. Ein halber Tag zählt nur
    mit, wenn der betreffende Rand auch wirklich im Fenster liegt.
    """
    start = max(vacation.start_date, window_start)
    end = min(vacation.end_date, window_end)
    if end < start:
        return 0.0

    half_start = bool(vacation.half_day_start) and vacation.start_date >= window_start
    half_end = bool(vacation.half_day_end) and vacation.end_date <= window_end
    return count_working_days(start, end, half_start, half_end)


def _rows_touching_year(db: Session, user_ids: list, year: int) -> List[Vacation]:
    """Urlaubseinträge, die das Jahr berühren — auch jahresübergreifende."""
    return (
        db.query(Vacation)
        .filter(
            Vacation.deleted_at.is_(None),
            Vacation.user_id.in_(user_ids),
            Vacation.type == 'vacation',
            Vacation.status.in_(BLOCKING_STATUSES),
            Vacation.start_date <= date(year, 12, 31),
            Vacation.end_date >= date(year, 1, 1),
        )
        .all()
    )


def _aggregates(db: Session, user_ids: list, year: int) -> dict:
    """
    Je Mitarbeiter (used, pending, prev_used, used_until_deadline) in
    Arbeitstagen — zwei Abfragen statt je Person eine.

    `used_until_deadline` ist der genehmigte Anteil bis zum Verfallstichtag;
    nur dieser Teil kann den Übertrag aus dem Vorjahr aufbrauchen.
    """
    if not user_ids:
        return {}

    year_start, year_end = date(year, 1, 1), date(year, 12, 31)
    deadline = _deadline_for(year)

    used = {uid: 0.0 for uid in user_ids}
    pending = {uid: 0.0 for uid in user_ids}
    until_deadline = {uid: 0.0 for uid in user_ids}

    for vacation in _rows_touching_year(db, user_ids, year):
        days = _days_within(vacation, year_start, year_end)
        if days <= 0:
            continue
        if vacation.status == 'approved':
            used[vacation.user_id] += days
            until_deadline[vacation.user_id] += _days_within(vacation, year_start, deadline)
        else:
            # pending und hr_approved sind beide noch nicht endgültig.
            pending[vacation.user_id] += days

    prev_used = {uid: 0.0 for uid in user_ids}
    prev_year = year - 1
    if prev_year >= MODULE_START_YEAR:
        prev_start, prev_end = date(prev_year, 1, 1), date(prev_year, 12, 31)
        for vacation in _rows_touching_year(db, user_ids, prev_year):
            if vacation.status == 'approved':
                prev_used[vacation.user_id] += _days_within(vacation, prev_start, prev_end)

    return {
        uid: (used[uid], pending[uid], prev_used[uid], until_deadline[uid])
        for uid in user_ids
    }


def _build_summary(
    user,
    used: float,
    pending: float,
    prev_used: float,
    used_until_deadline: float,
    year: int,
    today: Optional[date] = None,
    base_days: Optional[int] = None,
    prev_base_days: Optional[int] = None,
) -> VacationSummary:
    # Ohne ausdrücklichen Wert gilt der aktuelle Anspruch aus dem Profil.
    if base_days is None:
        base_days = user.vacation_days_per_year if user and user.vacation_days_per_year else DEFAULT_DAYS_PER_YEAR
    # Der Übertrag rechnet mit dem Anspruch des Vorjahres, nicht mit dem heutigen.
    if prev_base_days is None:
        prev_base_days = base_days
    today = today or date.today()
    deadline = _deadline_for(year)

    # Übertrag: nur ein Jahr zurück, kein Verketten über mehrere Jahre, und
    # erst ab MODULE_START_YEAR — davor gibt es keine echten Daten.
    carryover_earned = 0.0
    prev_year = year - 1
    if prev_year >= MODULE_START_YEAR:
        carryover_earned = max(0.0, prev_base_days - prev_used)

    # Verfall: nach dem Stichtag bleibt vom Übertrag nur das, was bis dahin
    # auch tatsächlich genommen wurde.
    carryover_days = carryover_earned
    carryover_expired = 0.0
    if carryover_earned > 0 and today > deadline:
        carryover_days = min(carryover_earned, used_until_deadline)
        carryover_expired = carryover_earned - carryover_days

    total_days = base_days + carryover_days

    return VacationSummary(
        user_id=user.id,
        user_name=user.name if user else None,
        user_lastname=user.lastname if user else None,
        department_id=user.department_id if user else None,
        year=year,
        base_days=base_days,
        carryover_days=round(carryover_days, 1),
        carryover_expired_days=round(carryover_expired, 1),
        carryover_deadline=deadline,
        carryover_from_year=prev_year if carryover_earned > 0 else None,
        total_days=round(total_days, 1),
        used_days=round(used, 1),
        pending_days=round(pending, 1),
        remaining_days=round(total_days - used, 1),
        available_days=round(total_days - used - pending, 1),
    )


def compute_summary(user_id: int, year: int, db: Session) -> VacationSummary:
    user = db.query(User).filter(User.id == user_id).first()
    used, pending, prev_used, until_deadline = _aggregates(db, [user_id], year).get(
        user_id, (0.0, 0.0, 0.0, 0.0)
    )
    return _build_summary(
        user, used, pending, prev_used, until_deadline, year,
        base_days=_entitlement(db, user, year),
        prev_base_days=_entitlement(db, user, year - 1),
    )


def _find_overlap(
    db: Session, user_id: int, start: date, end: date, exclude_id: Optional[int] = None
) -> Optional[Vacation]:
    """Kollidierende Abwesenheit desselben Mitarbeiters, falls vorhanden."""
    query = db.query(Vacation).filter(
        Vacation.deleted_at.is_(None),
        Vacation.user_id == user_id,
        Vacation.status.in_(BLOCKING_STATUSES),
        Vacation.start_date <= end,
        Vacation.end_date >= start,
    )
    if exclude_id:
        query = query.filter(Vacation.id != exclude_id)
    return query.order_by(Vacation.start_date).first()


def _overlap_error(overlap: Vacation) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail=(
            f"Für diesen Zeitraum existiert bereits eine Abwesenheit "
            f"({overlap.start_date.strftime('%d.%m.%Y')} – {overlap.end_date.strftime('%d.%m.%Y')})."
        ),
    )


def _validate_period(
    start: date, end: date, half_start: bool, half_end: bool
) -> float:
    """Prüft den Zeitraum und liefert die Arbeitstage zurück."""
    if end < start:
        raise HTTPException(status_code=400, detail="Das Enddatum darf nicht vor dem Startdatum liegen")

    days = count_working_days(start, end, half_start, half_end)
    if days <= 0:
        raise HTTPException(
            status_code=400,
            detail="Der Zeitraum enthält keinen Arbeitstag (nur Wochenende oder Feiertage)",
        )
    return days


def _with_names(db: Session, vacation: Vacation) -> VacationOut:
    """Ergänzt die verknüpften Namen für eine einzelne Antwort."""
    out = VacationOut.model_validate(vacation)
    ids = {
        vacation.user_id,
        vacation.hr_approver_id,
        vacation.approver_id,
        vacation.substitute_id,
    } - {None}
    people = {u.id: u for u in db.query(User).filter(User.id.in_(ids)).all()} if ids else {}

    employee = people.get(vacation.user_id)
    hr_approver = people.get(vacation.hr_approver_id)
    approver = people.get(vacation.approver_id)
    substitute = people.get(vacation.substitute_id)

    if employee:
        out.user_name, out.user_lastname = employee.name, employee.lastname
    if hr_approver:
        out.hr_approver_name, out.hr_approver_lastname = hr_approver.name, hr_approver.lastname
    if approver:
        out.approver_name, out.approver_lastname = approver.name, approver.lastname
    if substitute:
        out.substitute_name, out.substitute_lastname = substitute.name, substitute.lastname
    return out


# ------------------------------------------------------------------ #
# Freigabekette
# ------------------------------------------------------------------ #

def _check_transition(
    vacation: Vacation,
    target: str,
    *,
    is_owner: bool,
    tl: bool,
    boss: bool,
    hr: bool,
) -> None:
    """
    Prüft, ob der Aufrufer den Antrag in diesen Status setzen darf.
    """
    current = vacation.status
    if current == target:
        return

    is_approver = tl or boss or hr

    if target == "cancelled":
        if is_owner and current in OPEN_STATUSES:
            return
        if is_approver:
            return
        raise HTTPException(
            status_code=403, detail="Sie können Ihren Antrag nur zurückziehen"
        )

    if is_owner and not is_approver:
        raise HTTPException(
            status_code=403, detail="Über den eigenen Antrag entscheidet der Teamleiter"
        )

    if target == "hr_approved":
        if not tl and not boss:
            raise HTTPException(
                status_code=403, detail="Nur der Teamleiter kann Anträge vorprüfen"
            )
        if current != "pending":
            raise HTTPException(
                status_code=409, detail="Nur offene Anträge können vorgeprüft werden"
            )
        return

    if target == "approved":
        needs_manager = requires_manager_approval(vacation.type)
        if needs_manager and not boss:
            raise HTTPException(
                status_code=403, detail="Nur die Geschäftsführung kann Urlaub endgültig freigeben"
            )
        if not needs_manager and not hr and not boss:
            raise HTTPException(
                status_code=403, detail="Nur die Personalabteilung kann Abwesenheiten erfassen"
            )
        if needs_manager and current == "pending" and not boss:
            raise HTTPException(
                status_code=409, detail="Der Antrag muss zuerst vom Teamleiter geprüft werden"
            )
        return

    if target == "rejected":
        if not is_approver:
            raise HTTPException(
                status_code=403, detail="Nur Teamleiter, Personal oder Leitung können ablehnen"
            )
        return

    if target == "pending":
        if not is_approver:
            raise HTTPException(status_code=403, detail="Nicht erlaubt")
        return

    raise HTTPException(status_code=400, detail="Unbekannter Status")


def _stamp_status(
    vacation: Vacation,
    status: str,
    current_user: dict,
    tl: bool,
    boss: bool,
    hr: bool,
    comment: Optional[str] = None,
) -> None:
    """
    Setzt den Status und hält fest, wer welche Stufe wann entschieden hat.
    """
    now = utcnow()
    actor = current_user["id"]
    vacation.status = status

    if status == "hr_approved":
        vacation.hr_approver_id = actor
        vacation.hr_approved_at = now
        if comment is not None:
            vacation.hr_comment = comment
        return

    if status == "approved":
        vacation.approver_id = actor
        vacation.approved_at = now
        if comment is not None:
            vacation.approver_comment = comment
        # Trägt die Leitung direkt ein, ist Stufe 1 damit ebenfalls erledigt.
        if vacation.hr_approver_id is None and boss:
            vacation.hr_approver_id = actor
            vacation.hr_approved_at = now
        return

    if status in ("rejected", "cancelled"):
        # Wer ablehnt, wird an der Stufe vermerkt, an der er sitzt.
        if boss:
            vacation.approver_id = actor
            if comment is not None:
                vacation.approver_comment = comment
        elif tl or hr:
            vacation.hr_approver_id = actor
            vacation.hr_approved_at = now
            if comment is not None:
                vacation.hr_comment = comment
        elif comment is not None:
            vacation.approver_comment = comment
        return

    if status == "pending":
        # Zurück auf Anfang: die bisherigen Entscheidungen gelten nicht mehr.
        vacation.hr_approver_id = None
        vacation.hr_approved_at = None
        vacation.approver_id = None
        vacation.approved_at = None


def _period_label(vacation: Vacation) -> str:
    return f"{vacation.start_date.strftime('%d.%m.%Y')} – {vacation.end_date.strftime('%d.%m.%Y')}"


def _employee_label(db: Session, vacation: Vacation) -> str:
    user = db.query(User).filter(User.id == vacation.user_id).first()
    return f"{user.name} {user.lastname}".strip() if user else "Mitarbeiter"


def _notify_stage(
    db: Session, vacation: Vacation, current_user: dict, created: bool = False
) -> None:
    """
    Benachrichtigt genau die Stelle, die als Nächstes am Zug ist — und den
    Mitarbeiter, sobald sich an seinem Antrag etwas ändert.
    """
    period = _period_label(vacation)
    employee = _employee_label(db, vacation)
    status = vacation.status

    recipients: List[Optional[int]] = []
    message = ""

    if status == "pending":
        recipients = _teamleiter_of_department(db, vacation.department_id)
        if not created:
            recipients.append(vacation.user_id)
        message = f"Neuer Urlaubsantrag von {employee}: {period}"

    elif status == "hr_approved":
        recipients = _bosses(db)
        recipients.append(vacation.user_id)
        message = f"Antrag von {employee} ({period}) wartet auf Freigabe durch die Geschäftsführung"

    elif status == "approved":
        recipients = [vacation.user_id, vacation.substitute_id]
        if not created:
            recipients += _hr_members(db)
            recipients += _teamleiter_of_department(db, vacation.department_id)
        message = f"Abwesenheit freigegeben: {employee}, {period}"

    elif status == "rejected":
        recipients = [vacation.user_id]
        message = f"Ihr Antrag ({period}) wurde abgelehnt"

    elif status == "cancelled":
        recipients = [vacation.user_id] + _teamleiter_of_department(db, vacation.department_id)
        message = f"Abwesenheit zurückgezogen: {employee}, {period}"

    if not recipients:
        return

    notify(
        db, recipients, exclude=current_user["id"], vacation_id=vacation.id,
        type="vacation_created" if created else "vacation_status",
        message=message,
    )


@router.get("/holidays", response_model=List[Holiday], tags=["Vacations"])
def get_holidays(
    year: Optional[int] = Query(None),
    state: str = Query(DEFAULT_STATE, description="Bundesland als Kfz-Kürzel, z. B. HH"),
    current_user: dict = Depends(get_current_user),
):
    """
    Gesetzliche Feiertage eines Jahres.

    Das Frontend rechnet dieselben Termine selbst aus; dieser Endpunkt dient
    als gemeinsame Quelle für andere Clients und zur Kontrolle.
    """
    target_year = year or date.today().year
    return [
        Holiday(date=day, name=name)
        for day, name in sorted(holidays_for_year(target_year, state).items())
    ]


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
    # Join the employee, the approver and the substitute so the table can show
    # names directly.
    approver = aliased(User)
    hr_approver = aliased(User)
    substitute = aliased(User)
    query = (
        db.query(
            Vacation,
            User.name, User.lastname,
            approver.name, approver.lastname,
            hr_approver.name, hr_approver.lastname,
            substitute.name, substitute.lastname,
        )
        .outerjoin(User, User.id == Vacation.user_id)
        .outerjoin(approver, approver.id == Vacation.approver_id)
        .outerjoin(hr_approver, hr_approver.id == Vacation.hr_approver_id)
        .outerjoin(substitute, substitute.id == Vacation.substitute_id)
        .filter(Vacation.deleted_at.is_(None))
    )
    sees_all = can_see_all(current_user, db)
    is_tl = is_teamleiter(current_user)

    from sqlalchemy import or_

    if not sees_all:
        if is_tl and current_user.get("department_id"):
            # Teamleiter sieht die Anträge seiner Abteilung
            query = query.filter(Vacation.department_id == current_user["department_id"])
            if user_id:
                query = query.filter(Vacation.user_id == user_id)
        else:
            # Normale Mitarbeiter sehen nur ihre eigenen Anträge
            query = query.filter(Vacation.user_id == current_user["id"])
    elif user_id:
        query = query.filter(Vacation.user_id == user_id)

    if department_id and sees_all:
        query = query.filter(Vacation.department_id == department_id)
    if status:
        query = query.filter(Vacation.status == status)
    if year:
        # Jahresübergreifende Zeiträume gehören in beide Jahre — deshalb wird
        # auf Überlappung geprüft und nicht nur auf YEAR(start_date).
        query = query.filter(
            Vacation.start_date <= date(year, 12, 31),
            Vacation.end_date >= date(year, 1, 1),
        )

    rows = query.order_by(Vacation.start_date.desc()).all()

    result = []
    for (vac, name, lastname, appr_name, appr_lastname,
         hr_name, hr_lastname, sub_name, sub_lastname) in rows:
        out = VacationOut.model_validate(vac)
        out.user_name = name
        out.user_lastname = lastname
        out.approver_name = appr_name
        out.approver_lastname = appr_lastname
        out.hr_approver_name = hr_name
        out.hr_approver_lastname = hr_lastname
        out.substitute_name = sub_name
        out.substitute_lastname = sub_lastname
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
    if target_user_id != current_user["id"] and not can_see_all(current_user, db):
        raise HTTPException(status_code=403, detail="Нет доступа")

    target_year = year or date.today().year
    return compute_summary(target_user_id, target_year, db)

@router.post("", response_model=VacationOut, status_code=201, tags=["Vacations"])
def create_vacation(
    payload: VacationCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Create a vacation entry.

    Mitarbeiter stellen einen Antrag für sich selbst; er startet als `pending`
    und wandert dann über die Personalabteilung zur Leitung. Personal und
    Leitung dürfen für jeden erfassen und die passende Stufe direkt setzen.
    """
    is_hr_user = is_hr(current_user, db)
    is_tl_user = is_teamleiter(current_user)
    is_boss_user = is_boss(current_user)
    target_user_id = payload.user_id or current_user["id"]

    user = db.query(User).filter(User.id == target_user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Сотрудник не найден")

    # Teamleiter kann nur Anträge seiner eigenen Abteilung erstellen
    if is_tl_user and user.department_id != current_user.get("department_id"):
        is_tl_user = False

    if not (is_hr_user or is_boss_user or is_tl_user) and target_user_id != current_user["id"]:
        raise HTTPException(
            status_code=403, detail="Sie können einen Antrag nur für sich selbst stellen"
        )

    days_count = _validate_period(
        payload.start_date, payload.end_date, payload.half_day_start, payload.half_day_end
    )

    overlap = _find_overlap(db, target_user_id, payload.start_date, payload.end_date)
    if overlap:
        raise _overlap_error(overlap)

    if is_boss_user:
        default_status = "approved"
    elif is_tl_user or is_hr_user:
        default_status = _next_status_after_hr(payload.type)
    else:
        # Wenn die Abteilung keinen Teamleiter hat, geht der Antrag direkt an die Geschäftsführung
        has_tl = bool(_teamleiter_of_department(db, user.department_id))
        default_status = "pending" if has_tl else _next_status_after_hr(payload.type)

    status = default_status
    if payload.status in STATUSES and (is_tl_user or is_hr_user or is_boss_user):
        requested = payload.status
        if requested == "approved" and not is_boss_user and requires_manager_approval(payload.type):
            raise HTTPException(
                status_code=403,
                detail="Urlaub muss von der Geschäftsführung freigegeben werden",
            )
        status = requested

    vacation = Vacation(
        user_id=target_user_id,
        department_id=user.department_id,
        type=payload.type,
        start_date=payload.start_date,
        end_date=payload.end_date,
        half_day_start=payload.half_day_start,
        half_day_end=payload.half_day_end,
        days_count=days_count,
        status=status,
        reason=payload.reason,
        substitute_id=payload.substitute_id,
    )
    _stamp_status(vacation, status, current_user, is_tl_user, is_boss_user, is_hr_user)
    db.add(vacation)
    db.commit()
    db.refresh(vacation)

    _notify_stage(db, vacation, current_user, created=True)
    broadcaster.publish_sync("vacations", entity_event("vacation", "created", id=vacation.id))
    return _with_names(db, vacation)

@router.put("/{vacation_id}", response_model=VacationOut, tags=["Vacations"])
def update_vacation(
    vacation_id: int,
    payload: VacationUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Update vacation details.

    HR/admin may edit any entry. Everyone else may only edit their own request
    while it is still pending — once it is decided, it is out of their hands.
    """
    vacation = (
        db.query(Vacation)
        .filter(Vacation.id == vacation_id, Vacation.deleted_at.is_(None))
        .first()
    )
    if not vacation:
        raise HTTPException(status_code=404, detail="Запись не найдена")

    is_owner = vacation.user_id == current_user["id"]
    if not can_see_all(current_user, db) and not (is_owner and vacation.status == "pending"):
        raise HTTPException(
            status_code=403, detail="Nur offene eigene Anträge können bearbeitet werden"
        )

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(vacation, field, value)

    vacation.days_count = _validate_period(
        vacation.start_date,
        vacation.end_date,
        bool(vacation.half_day_start),
        bool(vacation.half_day_end),
    )

    overlap = _find_overlap(
        db, vacation.user_id, vacation.start_date, vacation.end_date, exclude_id=vacation.id
    )
    if overlap:
        db.rollback()
        raise _overlap_error(overlap)

    db.commit()
    db.refresh(vacation)
    broadcaster.publish_sync("vacations", entity_event("vacation", "updated", id=vacation.id))
    return _with_names(db, vacation)

@router.put("/{vacation_id}/status", response_model=VacationOut, tags=["Vacations"])
def update_vacation_status(
    vacation_id: int,
    payload: VacationStatusUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Move a request along the approval chain.

    Stufe 1 macht die Personalabteilung (`pending` -> `hr_approved`), Stufe 2
    die Leitung (`hr_approved` -> `approved`). Ablehnen darf jede Stelle, die
    gerade am Zug ist; zurückziehen darf der Mitarbeiter selbst.
    """
    if payload.status not in STATUSES:
        raise HTTPException(status_code=400, detail="Unbekannter Status")

    vacation = (
        db.query(Vacation)
        .filter(Vacation.id == vacation_id, Vacation.deleted_at.is_(None))
        .first()
    )
    if not vacation:
        raise HTTPException(status_code=404, detail="Запись не найдена")

    is_hr_user = is_hr(current_user, db)
    is_tl_user = is_teamleiter(current_user)
    is_boss_user = is_boss(current_user)
    is_owner = vacation.user_id == current_user["id"]

    # Teamleiter kann nur Anträge seiner eigenen Abteilung prüfen
    if is_tl_user and vacation.department_id != current_user.get("department_id"):
        is_tl_user = False

    _check_transition(
        vacation, payload.status,
        is_owner=is_owner, tl=is_tl_user, boss=is_boss_user, hr=is_hr_user,
    )

    # Wird ein stornierter oder abgelehnter Eintrag wieder aktiviert, muss der
    # Zeitraum erneut frei sein — in der Zwischenzeit kann anderes gebucht sein.
    if payload.status in BLOCKING_STATUSES and vacation.status not in BLOCKING_STATUSES:
        overlap = _find_overlap(
            db, vacation.user_id, vacation.start_date, vacation.end_date, exclude_id=vacation.id
        )
        if overlap:
            raise _overlap_error(overlap)

    _stamp_status(
        vacation, payload.status, current_user,
        tl=is_tl_user, boss=is_boss_user, hr=is_hr_user, comment=payload.approver_comment,
    )

    db.commit()
    db.refresh(vacation)
    _notify_stage(db, vacation, current_user)
    broadcaster.publish_sync("vacations", entity_event("vacation", "status_changed", id=vacation.id, status=vacation.status))
    return _with_names(db, vacation)

@router.delete("/{vacation_id}", tags=["Vacations"])
def delete_vacation(
    vacation_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Remove a vacation entry from view.

    Der Datensatz bleibt erhalten und wird nur als gelöscht markiert — wer
    wann was gestrichen hat, muss nachvollziehbar bleiben. Für alle Abfragen
    ist der Eintrag danach verschwunden.
    """
    vacation = (
        db.query(Vacation)
        .filter(Vacation.id == vacation_id, Vacation.deleted_at.is_(None))
        .first()
    )
    if not vacation:
        raise HTTPException(status_code=404, detail="Запись не найдена")

    is_owner = vacation.user_id == current_user["id"]
    if not can_see_all(current_user, db) and not (is_owner and vacation.status == "pending"):
        raise HTTPException(
            status_code=403, detail="Nur offene eigene Anträge können gelöscht werden"
        )

    vacation.deleted_at = utcnow()
    vacation.deleted_by = current_user["id"]
    db.commit()
    broadcaster.publish_sync("vacations", entity_event("vacation", "deleted", id=vacation_id))
    return {"status": 200, "message": "Запись удалена"}
