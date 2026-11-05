import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import (
    get_current_subject,
    get_current_user,
    get_password_hash,
    verify_password,
)
from app.models.fahrer import Fahrer, FahrerRegAttempt
from app.models.vehicle import VehicleHistory
from app.schemas.fahrer import (
    ChangePasswordRequest,
    FahrerCreate,
    FahrerOut,
    FahrerUpdate,
)
from app.services.redis_broadcaster import broadcaster, entity_event

from typing import Any

router = APIRouter()


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)



# Driver codes look like "DR-9DF099": the prefix plus 6 uppercase hex chars,
# matching the format the codes were originally backfilled with.
DRIVER_CODE_PREFIX = "DR-"
DRIVER_CODE_LENGTH = 6

def write_vehicle_history(db: Session, vehicle_type: str, vehicle_nummer: str, id_fahrer: int, fahrer_name: str):
    active = (
        db.query(VehicleHistory)
        .filter(VehicleHistory.vehicle_type == vehicle_type)
        .filter(VehicleHistory.vehicle_nummer == vehicle_nummer)
        .filter(VehicleHistory.ended_at.is_(None))
        .order_by(VehicleHistory.started_at.desc())
        .first()
    )

    if active:
        active.ended_at = utcnow()

    history_row = VehicleHistory(
        vehicle_type=vehicle_type,
        vehicle_nummer=vehicle_nummer,
        id_fahrer=id_fahrer,
        fahrer_name=fahrer_name,
        started_at=utcnow(),
        ended_at=None,
    )

    db.add(history_row)
    safe_commit(db, history_row)

    return history_row


def detach_vehicle(db: Session, fahrer_id: int, vehicle_type: str):
    fahrer = db.query(Fahrer).filter(Fahrer.id_fahrer == fahrer_id).first()

    if not fahrer:
        return

    vehicle_nummer = getattr(fahrer, 'lkw' if vehicle_type == 'lkw' else 'chassi')
    vehicle_nummer = str(vehicle_nummer) if vehicle_nummer is not None else ""

    if not vehicle_nummer:
        return

    if vehicle_type == 'lkw':
        fahrer.lkw = ''
    else:
        fahrer.chassi = ''

    safe_commit(db)

    active = (
        db.query(VehicleHistory)
        .filter(VehicleHistory.vehicle_type == vehicle_type)
        .filter(VehicleHistory.vehicle_nummer == vehicle_nummer)
        .filter(VehicleHistory.ended_at.is_(None))
        .order_by(VehicleHistory.started_at.desc())
        .first()
    )

    if active:
        active.ended_at = utcnow()
        safe_commit(db)

def generate_driver_code(db: Session) -> str:
    """
    Issue a fresh, unused driver code. The driver logs in with it, so it must
    be unique — retry on the (unlikely) collision instead of hitting the
    UNIQUE constraint.
    """
    for _ in range(20):
        code = DRIVER_CODE_PREFIX + secrets.token_hex(DRIVER_CODE_LENGTH)[:DRIVER_CODE_LENGTH].upper()
        if not db.query(Fahrer).filter(Fahrer.driver_code == code).first():
            return code
    raise HTTPException(status_code=500, detail="Не удалось сгенерировать код водителя")

class PushTokenPayload(BaseModel):
    push_token: str

@router.get("/fahrer", response_model=list[FahrerOut], tags=["Fahrer"])
def get_all_fahrer(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get all drivers list. Staff only — drivers have their own profile via
    /auth/me and must not see other drivers' push tokens or codes.
    """
    return db.query(Fahrer).all()

@router.get("/fahrer/me", tags=["Fahrer"])
def fahrer_me(subject: dict = Depends(get_current_subject)):
    """
    Current driver profile. The mobile app polls this for live profile refreshes
    (e.g. after an attach/detach made from the dashboard) and expects a
    `{fahrer: {...}}` envelope. Declared before /fahrer/{fahrer_id} so "me"
    is not swallowed by the id parameter.
    """
    if subject.get("type") != "fahrer":
        raise HTTPException(status_code=403, detail="Доступно только для водителей")
    return {"fahrer": subject["data"]}

@router.get("/fahrer/{fahrer_id}", response_model=FahrerOut, tags=["Fahrer"])
def get_fahrer_by_id(
    fahrer_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get driver details by ID.
    """
    fahrer = db.query(Fahrer).filter(Fahrer.id_fahrer == fahrer_id).first()
    if not fahrer:
        raise HTTPException(status_code=404, detail="Водитель не найден")
    return fahrer

@router.post("/fahrer", response_model=FahrerOut, status_code=201, tags=["Fahrer"])
def create_fahrer(
    payload: FahrerCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """
    Create a new driver (staff only). The login code is issued by the server
    and returned in the response. IP rate-limited to max 5 creates per hour.
    """
    client_ip = request.client.host if request.client else "unknown"

    # Rate limiting check: max 5 attempts per hour per IP
    recent_attempts = db.execute(
        text("SELECT COUNT(*) FROM fahrer_reg_attempts WHERE ip = :ip AND created_at > :cutoff"),
        {"ip": client_ip, "cutoff": utcnow() - timedelta(hours=1)}
    ).scalar()

    if recent_attempts and recent_attempts >= 5:
        raise HTTPException(
            status_code=429,
            detail="Zu viele Registrierungsversuche. Bitte warten Sie eine Stunde."
        )

    # Log registration attempt
    db.add(FahrerRegAttempt(ip=client_ip))

    hashed_pwd = get_password_hash(payload.password)
    fahrer = Fahrer(
        driver_code=generate_driver_code(db),
        name=payload.name,
        lastname=payload.lastname,
        password=hashed_pwd,
        lkw=payload.lkw,
        chassi=payload.chassi,
        push_token=payload.push_token
    )
    db.add(fahrer)
    safe_commit(db, fahrer)
    broadcaster.publish_sync("fahrer", entity_event("fahrer", "created", id_fahrer=fahrer.id_fahrer))
    return fahrer

@router.put("/fahrer/{fahrer_id}", response_model=FahrerOut, tags=["Fahrer"])
def update_fahrer(
    fahrer_id: int,
    payload: FahrerUpdate,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    is_staff = subject.get("type") == "user"
    is_self = subject.get("type") == "fahrer" and subject.get("data", {}).get("id_fahrer") == fahrer_id
    if not is_staff and not is_self:
        raise HTTPException(status_code=403, detail="Доступ запрещен")

    fahrer = db.query(Fahrer).filter(Fahrer.id_fahrer == fahrer_id).first()
    if not fahrer:
        raise HTTPException(status_code=404, detail="Водитель не найден")

    old_lkw = str(fahrer.lkw) if fahrer.lkw is not None else ""
    old_chassi = str(fahrer.chassi) if fahrer.chassi is not None else ""
    history_events: list[dict] = []

    if payload.name is not None:
        fahrer.name = payload.name
    if payload.lastname is not None:
        fahrer.lastname = payload.lastname
    # Drivers must use /fahrer/.../change_password (checks current password).
    # Staff may reset a driver password via this update.
    if payload.password:
        if not is_staff:
            raise HTTPException(
                status_code=403,
                detail="Для смены пароля используйте отдельный эндпоинт смены пароля",
            )
        fahrer.password = get_password_hash(payload.password)
    if payload.push_token is not None:
        fahrer.push_token = payload.push_token

    if payload.lkw is not None:
        new_lkw = str(payload.lkw)

        if new_lkw == "":
            if old_lkw:
                active = (
                    db.query(VehicleHistory)
                    .filter(VehicleHistory.vehicle_type == "lkw")
                    .filter(VehicleHistory.vehicle_nummer == old_lkw)
                    .filter(VehicleHistory.id_fahrer == fahrer_id)
                    .filter(VehicleHistory.ended_at.is_(None))
                    .order_by(VehicleHistory.started_at.desc())
                    .first()
                )
                if active:
                    active.ended_at = utcnow()
                history_events.append(
                    entity_event(
                        "vehicle_history",
                        "detached",
                        vehicle_type="lkw",
                        vehicle_nummer=old_lkw,
                        id_fahrer=fahrer_id,
                    )
                )
            fahrer.lkw = ""
        elif old_lkw != new_lkw:
            active = (
                db.query(VehicleHistory)
                .filter(VehicleHistory.vehicle_type == "lkw")
                .filter(VehicleHistory.vehicle_nummer == old_lkw)
                .filter(VehicleHistory.id_fahrer == fahrer_id)
                .filter(VehicleHistory.ended_at.is_(None))
                .order_by(VehicleHistory.started_at.desc())
                .first()
            )
            if active:
                active.ended_at = utcnow()

            new_history = VehicleHistory(
                vehicle_type="lkw",
                vehicle_nummer=new_lkw,
                id_fahrer=fahrer_id,
                fahrer_name=f"{fahrer.name} {fahrer.lastname}".strip(),
                started_at=utcnow(),
                ended_at=None,
            )
            db.add(new_history)
            history_events.append(
                entity_event(
                    "vehicle_history",
                    "attached" if not old_lkw else "changed",
                    vehicle_type="lkw",
                    old_vehicle_nummer=old_lkw or None,
                    vehicle_nummer=new_lkw,
                    id_fahrer=fahrer_id,
                )
            )

        fahrer.lkw = new_lkw

    if payload.chassi is not None:
        new_chassi = str(payload.chassi)

        if new_chassi == "":
            if old_chassi:
                active = (
                    db.query(VehicleHistory)
                    .filter(VehicleHistory.vehicle_type == "chassi")
                    .filter(VehicleHistory.vehicle_nummer == old_chassi)
                    .filter(VehicleHistory.id_fahrer == fahrer_id)
                    .filter(VehicleHistory.ended_at.is_(None))
                    .order_by(VehicleHistory.started_at.desc())
                    .first()
                )
                if active:
                    active.ended_at = utcnow()
                history_events.append(
                    entity_event(
                        "vehicle_history",
                        "detached",
                        vehicle_type="chassi",
                        vehicle_nummer=old_chassi,
                        id_fahrer=fahrer_id,
                    )
                )
            fahrer.chassi = ""
        elif old_chassi != new_chassi:
            active = (
                db.query(VehicleHistory)
                .filter(VehicleHistory.vehicle_type == "chassi")
                .filter(VehicleHistory.vehicle_nummer == old_chassi)
                .filter(VehicleHistory.id_fahrer == fahrer_id)
                .filter(VehicleHistory.ended_at.is_(None))
                .order_by(VehicleHistory.started_at.desc())
                .first()
            )
            if active:
                active.ended_at = utcnow()

            new_history = VehicleHistory(
                vehicle_type="chassi",
                vehicle_nummer=new_chassi,
                id_fahrer=fahrer_id,
                fahrer_name=f"{fahrer.name} {fahrer.lastname}".strip(),
                started_at=utcnow(),
                ended_at=None,
            )
            db.add(new_history)
            history_events.append(
                entity_event(
                    "vehicle_history",
                    "attached" if not old_chassi else "changed",
                    vehicle_type="chassi",
                    old_vehicle_nummer=old_chassi or None,
                    vehicle_nummer=new_chassi,
                    id_fahrer=fahrer_id,
                )
            )

        fahrer.chassi = new_chassi

    safe_commit(db, fahrer)
    for history_event in history_events:
        broadcaster.publish_sync("vehicle_history", history_event)
    broadcaster.publish_sync("fahrer", entity_event("fahrer", "updated", id_fahrer=fahrer.id_fahrer))
    return fahrer

@router.post("/fahrer/push_token", tags=["Fahrer"])
def update_push_token(
    payload: PushTokenPayload,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    """
    Update driver's Expo Push Token.
    """
    if subject.get("type") != "fahrer":
        raise HTTPException(status_code=403, detail="Доступно только для водителей")

    fahrer_id = subject["data"]["id_fahrer"]
    db.execute(
        text("UPDATE fahrer SET push_token = :token WHERE id_fahrer = :id"),
        {"token": payload.push_token, "id": fahrer_id}
    )
    safe_commit(db)
    return {"status": 200, "message": "Push token сохранен"}

@router.post("/fahrer/change_password", tags=["Fahrer"])
def change_fahrer_password(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    """
    Change the current driver's password (requires the old password).
    """
    if subject.get("type") != "fahrer":
        raise HTTPException(status_code=403, detail="Доступно только для водителей")

    fahrer = db.query(Fahrer).filter(Fahrer.id_fahrer == subject["data"]["id_fahrer"]).first()
    if not fahrer:
        raise HTTPException(status_code=404, detail="Водитель не найден")

    if not verify_password(payload.old_password, fahrer.password):
        raise HTTPException(status_code=400, detail="Неверный текущий пароль")

    fahrer.password = get_password_hash(payload.new_password)
    safe_commit(db)
    return {"status": 200, "message": "Пароль обновлен"}

@router.delete("/fahrer/{fahrer_id}", tags=["Fahrer"])
def delete_fahrer(
    fahrer_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Delete driver.
    """
    fahrer = db.query(Fahrer).filter(Fahrer.id_fahrer == fahrer_id).first()
    if not fahrer:
        raise HTTPException(status_code=404, detail="Водитель не найден")
    db.delete(fahrer)
    safe_commit(db)
    broadcaster.publish_sync("fahrer", entity_event("fahrer", "deleted", id_fahrer=fahrer_id))
    return {"status": 200, "message": "Водитель удален"}
