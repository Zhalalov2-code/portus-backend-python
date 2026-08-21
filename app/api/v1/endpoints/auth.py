import logging
import threading
import time
from collections import deque
from typing import Any

import redis as redis_sync
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    delete_token,
    extract_bearer_token,
    get_current_subject,
    issue_token,
    load_user_context,
    verify_password,
)
from app.schemas.auth import (
    DriverLoginRequest,
    StandardResponse,
    TokenResponse,
    UserLoginRequest,
)

logger = logging.getLogger("app.api.auth")
router = APIRouter()

# Login rate limiter (per IP+identifier). The authoritative counter lives in
# Redis so it is shared across workers/instances; when Redis is unavailable we
# fall back to an in-process sliding window so brute-force is still slowed.
# In-process entries are evicted once their window expires, otherwise an
# attacker rotating usernames would grow this dict without bound.
_LOGIN_ATTEMPTS: dict[str, deque[float]] = {}
_LOGIN_LOCK = threading.Lock()
_LOGIN_MAX_ATTEMPTS = 10
_LOGIN_WINDOW_SECONDS = 60
_LOGIN_SWEEP_THRESHOLD = 5000
_REDIS_CONNECT_TIMEOUT_SECONDS = 0.25
_REDIS_SOCKET_TIMEOUT_SECONDS = 0.25

_redis_client = None
_redis_disabled = False

def _get_rate_limit_redis():
    global _redis_client, _redis_disabled
    if _redis_disabled:
        return None
    if _redis_client is None:
        try:
            _redis_client = redis_sync.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                socket_connect_timeout=_REDIS_CONNECT_TIMEOUT_SECONDS,
                socket_timeout=_REDIS_SOCKET_TIMEOUT_SECONDS,
                retry=Retry(NoBackoff(), retries=0),
            )
        except Exception:
            _redis_disabled = True
            return None
    return _redis_client

def _check_login_rate_limit(key: str) -> None:
    client = _get_rate_limit_redis()
    if client is not None:
        redis_key = f"login_limit:{key}"
        try:
            pipe = client.pipeline()
            pipe.incr(redis_key)
            # Fixed window: the TTL is only set on the first increment so all
            # attempts within a window share one expiry boundary.
            pipe.expire(redis_key, _LOGIN_WINDOW_SECONDS, nx=True)
            count = pipe.execute()[0]
            if count > _LOGIN_MAX_ATTEMPTS:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Слишком много попыток входа. Попробуйте позже."
                )
            return
        except HTTPException:
            raise
        except Exception:
            # Redis is an optional optimization for sharing limits between
            # workers. Do not retry a dead endpoint on every login request.
            _redis_disabled = True
            logger.debug("Redis rate limiter unavailable; using in-process fallback", exc_info=True)

    now = time.monotonic()

    # Endpoints are sync, so they run in a threadpool — guard the shared dict.
    with _LOGIN_LOCK:
        if len(_LOGIN_ATTEMPTS) > _LOGIN_SWEEP_THRESHOLD:
            for stale in [
                k for k, v in _LOGIN_ATTEMPTS.items()
                if not v or now - v[-1] > _LOGIN_WINDOW_SECONDS
            ]:
                del _LOGIN_ATTEMPTS[stale]

        attempts = _LOGIN_ATTEMPTS.get(key)
        if attempts is None:
            attempts = deque()

        while attempts and now - attempts[0] > _LOGIN_WINDOW_SECONDS:
            attempts.popleft()

        over_limit = len(attempts) >= _LOGIN_MAX_ATTEMPTS
        if not over_limit:
            attempts.append(now)

        # Keep the key only while it still holds live attempts.
        if attempts:
            _LOGIN_ATTEMPTS[key] = attempts
        else:
            _LOGIN_ATTEMPTS.pop(key, None)

    if over_limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много попыток входа. Попробуйте позже."
        )

@router.post("/users/login", response_model=TokenResponse, tags=["Auth"])
@router.post("/auth/login/user", response_model=TokenResponse, tags=["Auth"])
def user_login(payload: UserLoginRequest, request: Request, db: Session = Depends(get_db)):
    """
    Authenticate User (Admin/Staff) by username and password.
    Returns Bearer token.
    """
    client_ip = request.client.host if request.client else "unknown"
    _check_login_rate_limit(f"user:{client_ip}:{payload.username.lower()}")

    user = db.execute(
        text("SELECT * FROM users WHERE LOWER(username) = LOWER(:username) LIMIT 1"),
        {"username": payload.username}
    ).mappings().first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль"
        )

    valid_password = False
    if verify_password(payload.password, user["password"]):
        valid_password = True
    elif (
        settings.ALLOW_PLAINTEXT_LOGIN
        and not str(user["password"]).startswith("$2")
        and user["password"] == payload.password
    ):
        valid_password = True
        # Прозрачное обновление хэша пароля, если он хранится в открытом виде
        try:
            from app.core.security import get_password_hash
            new_hash = get_password_hash(payload.password)
            db.execute(
                text("UPDATE users SET password = :hash WHERE id = :id"),
                {"hash": new_hash, "id": user["id"]}
            )
            db.commit()
        except Exception:
            logger.exception("Failed to upgrade plaintext password hash for user id=%s", user["id"])
            db.rollback()

    if not valid_password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль"
        )

    user_dict = dict(user)
    user_dict.pop("password", None)
    user_dict["role"] = str(user_dict.get("role", "")).lower().strip()
    # Without these the dashboard shows nothing but the profile section.
    user_dict.update(load_user_context(db, user["id"]))

    token = issue_token(db, subject_type="user", subject_id=user["id"])

    return TokenResponse(
        token=token,
        type="user",
        user=user_dict
    )

@router.post("/fahrer/login", response_model=TokenResponse, tags=["Auth"])
@router.post("/auth/login/fahrer", response_model=TokenResponse, tags=["Auth"])
def fahrer_login(payload: DriverLoginRequest, request: Request, db: Session = Depends(get_db)):
    """
    Authenticate Driver (Fahrer) by driver_code and password.
    Returns Bearer token.
    """
    client_ip = request.client.host if request.client else "unknown"
    _check_login_rate_limit(f"fahrer:{client_ip}:{payload.driver_code.lower()}")

    fahrer = db.execute(
        text("SELECT * FROM fahrer WHERE driver_code = :driver_code LIMIT 1"),
        {"driver_code": payload.driver_code}
    ).mappings().first()

    if not fahrer:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный код водителя или пароль"
        )

    valid_password = False
    if verify_password(payload.password, fahrer["password"]):
        valid_password = True
    elif (
        settings.ALLOW_PLAINTEXT_LOGIN
        and not str(fahrer["password"]).startswith("$2")
        and fahrer["password"] == payload.password
    ):
        valid_password = True
        # Прозрачное обновление хэша пароля, если он хранится в открытом виде
        try:
            from app.core.security import get_password_hash
            new_hash = get_password_hash(payload.password)
            db.execute(
                text("UPDATE fahrer SET password = :hash WHERE id_fahrer = :id"),
                {"hash": new_hash, "id": fahrer["id_fahrer"]}
            )
            db.commit()
        except Exception:
            logger.exception("Failed to upgrade plaintext password hash for fahrer id=%s", fahrer["id_fahrer"])
            db.rollback()

    if not valid_password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный код водителя или пароль"
        )

    fahrer_dict = dict(fahrer)
    fahrer_dict.pop("password", None)

    token = issue_token(db, subject_type="fahrer", subject_id=fahrer["id_fahrer"])

    return TokenResponse(
        token=token,
        type="fahrer",
        fahrer=fahrer_dict
    )

@router.post("/fahrer/logout", response_model=StandardResponse, tags=["Auth"])
@router.post("/auth/logout", response_model=StandardResponse, tags=["Auth"])
def logout(
    authorization: str = Header(None),
    db: Session = Depends(get_db)
):
    """
    Revoke/Delete Bearer token.
    """
    token = extract_bearer_token(authorization)
    if token:
        delete_token(db, token)
    return StandardResponse(status=200, message="Успешный выход")

@router.get("/auth/me", tags=["Auth"])
def get_me(subject: dict[str, Any] = Depends(get_current_subject)):
    """
    Returns profile information of currently authenticated user or driver.
    """
    return subject
