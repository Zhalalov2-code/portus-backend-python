import secrets
from datetime import datetime, timedelta
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from sqlalchemy import text
from pydantic import BaseModel

from app.core.database import get_db
from app.core.security import get_current_subject, get_current_user, get_password_hash, verify_password
from app.models.fahrer import Fahrer, FahrerRegAttempt
from app.schemas.fahrer import FahrerCreate, FahrerUpdate, FahrerOut, ChangePasswordRequest
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

# Driver codes look like "DR-9DF099": the prefix plus 6 uppercase hex chars,
# matching the format the codes were originally backfilled with.
DRIVER_CODE_PREFIX = "DR-"
DRIVER_CODE_LENGTH = 6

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

@router.get("/fahrer", response_model=List[FahrerOut], tags=["Fahrer"])
def get_all_fahrer(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get all drivers list. Staff only — drivers have their own profile via
    /auth/me and must not see other drivers' phones, push tokens or codes.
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
    db: Session = Depends(get_db)
):
    """
    Create a new driver or self-register. The login code is issued by the
    server and returned in the response.
    IP rate-limited to max 5 registrations per hour.
    """
    client_ip = request.client.host if request.client else "unknown"

    # Rate limiting check: max 5 attempts per hour per IP
    recent_attempts = db.execute(
        text("SELECT COUNT(*) FROM fahrer_reg_attempts WHERE ip = :ip AND created_at > :cutoff"),
        {"ip": client_ip, "cutoff": datetime.now() - timedelta(hours=1)}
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
        phone=payload.phone,
        lkw=payload.lkw,
        chassi=payload.chassi,
        push_token=payload.push_token,
        terms=payload.terms
    )
    db.add(fahrer)
    db.commit()
    db.refresh(fahrer)
    broadcaster.publish_sync("fahrer", entity_event("fahrer", "created", id_fahrer=fahrer.id_fahrer))
    return fahrer

@router.put("/fahrer/{fahrer_id}", response_model=FahrerOut, tags=["Fahrer"])
def update_fahrer(
    fahrer_id: int,
    payload: FahrerUpdate,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    """
    Update driver details. Staff may update any driver; a driver may only
    update their own record.
    """
    is_staff = subject.get("type") == "user"
    is_self = subject.get("type") == "fahrer" and subject.get("data", {}).get("id_fahrer") == fahrer_id
    if not is_staff and not is_self:
        raise HTTPException(status_code=403, detail="Доступ запрещен")

    fahrer = db.query(Fahrer).filter(Fahrer.id_fahrer == fahrer_id).first()
    if not fahrer:
        raise HTTPException(status_code=404, detail="Водитель не найден")

    # driver_code is assigned by the server at creation and is never editable,
    # so it is deliberately ignored here even if a client sends it.
    if payload.name is not None:
        fahrer.name = payload.name
    if payload.lastname is not None:
        fahrer.lastname = payload.lastname
    if payload.phone is not None:
        fahrer.phone = payload.phone
    if payload.password:
        fahrer.password = get_password_hash(payload.password)
    if payload.lkw is not None:
        fahrer.lkw = payload.lkw
    if payload.chassi is not None:
        fahrer.chassi = payload.chassi
    if payload.push_token is not None:
        fahrer.push_token = payload.push_token
    if payload.terms is not None:
        fahrer.terms = payload.terms

    db.commit()
    db.refresh(fahrer)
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
    db.commit()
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
    db.commit()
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
    db.commit()
    broadcaster.publish_sync("fahrer", entity_event("fahrer", "deleted", id_fahrer=fahrer_id))
    return {"status": 200, "message": "Водитель удален"}
