import hashlib
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any

import bcrypt
from fastapi import Depends, Header, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db, safe_commit

logger = logging.getLogger("app.core.security")

# bcrypt is used directly rather than through passlib: passlib 1.7.x is
# incompatible with bcrypt >= 4.1 and raises on hashing. bcrypt only considers
# the first 72 bytes and rejects longer input since 5.0, so passwords are
# truncated explicitly and identically on the hash and verify paths.
BCRYPT_MAX_BYTES = 72

def _password_bytes(password: str) -> bytes:
    return str(password).encode("utf-8")[:BCRYPT_MAX_BYTES]

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verifies a plain text password against a bcrypt hashed password (from PHP password_hash).
    """
    if not hashed_password:
        return False

    # PHP password_hash() использует префикс $2y$, а Python bcrypt — $2b$.
    # Они алгоритмически идентичны, нужно только поменять префикс.
    normalized_hash = hashed_password
    if normalized_hash.startswith("$2y$"):
        normalized_hash = "$2b$" + normalized_hash[4:]

    try:
        if bcrypt.checkpw(_password_bytes(plain_password), normalized_hash.encode("utf-8")):
            return True
    except (ValueError, TypeError) as e:
        logger.debug("bcrypt.checkpw rejected hash format: %s", e)

    return False

def get_password_hash(password: str) -> str:
    """
    Hashes a password using bcrypt.
    """
    return bcrypt.hashpw(_password_bytes(password), bcrypt.gensalt()).decode("utf-8")

def generate_token() -> str:
    """
    Generates a 64-character hexadecimal token (matching PHP bin2hex(random_bytes(32))).
    """
    return secrets.token_hex(32)

def issue_token(db: Session, subject_type: str, subject_id: int, ttl_seconds: int | None = None) -> str:
    """
    Issues a token for a 'user' or 'fahrer' and records it in `auth_tokens` table.
    Cleans up expired tokens for the same subject.
    """
    if ttl_seconds is None:
        ttl_seconds = settings.USER_INACTIVITY_TTL if subject_type == 'user' else settings.DRIVER_TOKEN_TTL

    token = generate_token()
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    expires_at = datetime.now() + timedelta(seconds=ttl_seconds)

    now = datetime.now()

    # Insert token into auth_tokens
    db.execute(
        text(
            "INSERT INTO auth_tokens (subject_type, subject_id, token, created_at, expires_at, last_used_at) "
            "VALUES (:subject_type, :subject_id, :token, :now, :expires_at, :now)"
        ),
        {
            "subject_type": subject_type,
            "subject_id": subject_id,
            "token": token_hash,
            "expires_at": expires_at,
            "now": now
        }
    )

    # Opportunistic cleanup of expired tokens for this subject
    db.execute(
        text(
            "DELETE FROM auth_tokens "
            "WHERE subject_type = :subject_type AND subject_id = :subject_id AND expires_at < :now"
        ),
        {"subject_type": subject_type, "subject_id": subject_id, "now": now}
    )
    safe_commit(db)

    return token

def delete_token(db: Session, token: str) -> None:
    """
    Deletes token upon logout.
    """
    if not token:
        return
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    db.execute(text("DELETE FROM auth_tokens WHERE token = :token"), {"token": token_hash})
    safe_commit(db)

def resolve_token(db: Session, token: str) -> dict[str, Any] | None:
    """
    Resolves Bearer token against `auth_tokens` table.
    Updates sliding expiration window for users.
    Returns dict: {'type': 'user'|'fahrer', 'data': {...}} or None.
    """
    if not token:
        return None

    token_hash = hashlib.sha256(token.encode()).hexdigest()

    # Fetch valid unexpired token
    row = db.execute(
        text("SELECT * FROM auth_tokens WHERE token = :token AND expires_at > :now LIMIT 1"),
        {"token": token_hash, "now": datetime.now()}
    ).mappings().first()

    if not row:
        return None

    subject_type = row["subject_type"]
    subject_id = row["subject_id"]

    if subject_type == "user":
        user = db.execute(
            text(
                "SELECT u.id, u.username, u.name, u.lastname, u.role, u.department_id, "
                "       u.vacation_days_per_year, d.name AS department_name, "
                "       (SELECT GROUP_CONCAT(module) FROM user_module_access WHERE user_id = u.id) AS modules "
                "FROM users u LEFT JOIN departments d ON d.id = u.department_id "
                "WHERE u.id = :id LIMIT 1"
            ),
            {"id": subject_id}
        ).mappings().first()

        if not user:
            return None

        # Convert mappings to dict and update sliding inactivity window
        user_dict = dict(user)
        user_dict["role"] = str(user_dict.get("role", "")).lower().strip()
        # The dashboard decides which sections to show from these two.
        user_dict["modules"] = split_modules(user_dict.get("modules"))

        # Touch expiry for user inactivity TTL (4 hours sliding window)
        last_used = row.get("last_used_at")
        needs_update = True
        if last_used and isinstance(last_used, datetime):
            if (datetime.now() - last_used).total_seconds() <= 300:
                needs_update = False
                
        if needs_update:
            new_expires_at = datetime.now() + timedelta(seconds=settings.USER_INACTIVITY_TTL)
            db.execute(
                text("UPDATE auth_tokens SET expires_at = :expires_at, last_used_at = :now WHERE token = :token"),
                {"expires_at": new_expires_at, "now": datetime.now(), "token": token_hash}
            )
            safe_commit(db)

        return {"type": "user", "data": user_dict}

    elif subject_type == "fahrer":
        fahrer = db.execute(
            text(
                "SELECT id_fahrer, driver_code, name, lastname, lkw, chassi "
                "FROM fahrer WHERE id_fahrer = :id LIMIT 1"
            ),
            {"id": subject_id}
        ).mappings().first()

        if not fahrer:
            return None

        return {"type": "fahrer", "data": dict(fahrer)}

    return None

def extract_bearer_token(authorization: str | None = Header(None)) -> str | None:
    """
    Extracts token string from Authorization header (Bearer <token>).
    """
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return None

def extract_token_header_or_query(
    authorization: str | None = Header(None),
    token: str | None = Query(None),
) -> str | None:
    """
    Extracts the token from the Authorization header, falling back to a `token`
    query parameter.

    The query fallback exists for file downloads only: browsers cannot attach an
    Authorization header to `<img src>`, `<embed>` or a plain link, so without it
    the dashboard could not display attachments at all. Keep it off the regular
    JSON endpoints — a token in the query string ends up in proxy logs and in the
    Referer header.
    """
    return extract_bearer_token(authorization) or token


def get_upload_subject(
    token: str | None = Depends(extract_token_header_or_query),
    db: Session = Depends(get_db),
) -> dict[str, Any] | None:
    """
    Authenticates a file download. Accepts the token from the header or the query.

    The bucket is private, so this endpoint is the only way to obtain a working
    link — without a check here the server would happily sign one for anybody who
    knows the file name. Can be switched off via UPLOADS_REQUIRE_AUTH while the
    clients are being updated.
    """
    if not settings.UPLOADS_REQUIRE_AUTH:
        return None

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Не авторизован"
        )

    resolved = resolve_token(db, token)
    if not resolved:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Невалидный или просроченный токен"
        )
    return resolved


def get_current_subject(
    token: str | None = Depends(extract_bearer_token),
    db: Session = Depends(get_db)
) -> dict[str, Any]:
    """
    Dependency that ensures a valid token is supplied and returns subject info.
    Raises HTTP 401 if unauthorized.
    """
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Не авторизован"
        )

    resolved = resolve_token(db, token)
    if not resolved:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Невалидный или просроченный токен"
        )
    return resolved

def get_current_user(subject: dict[str, Any] = Depends(get_current_subject)) -> dict[str, Any]:
    """
    Dependency that enforces user (admin/staff) authentication.
    """
    if subject.get("type") != "user":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ запрещен (требуется аккаунт сотрудника)"
        )
    return subject["data"]

def split_modules(value) -> list:
    """
    GROUP_CONCAT gives "lager,dispo" (or None) — turn it into a list.
    """
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [m for m in str(value).split(",") if m]

def load_user_context(db: Session, user_id: int) -> dict[str, Any]:
    """
    Module grants and department name for a user — the dashboard needs both to
    decide which sections are visible.
    """
    row = db.execute(
        text(
            "SELECT d.name AS department_name, "
            "       (SELECT GROUP_CONCAT(module) FROM user_module_access WHERE user_id = :id) AS modules "
            "FROM users u LEFT JOIN departments d ON d.id = u.department_id "
            "WHERE u.id = :id LIMIT 1"
        ),
        {"id": user_id}
    ).mappings().first()

    if not row:
        return {"department_name": None, "modules": []}
    return {"department_name": row["department_name"], "modules": split_modules(row["modules"])}

def is_admin(user: dict[str, Any] | None) -> bool:
    """
    True if the given user dict carries the admin role.
    """
    if not user:
        return False
    return str(user.get("role", "")).lower().strip() in ("admin", "owner")

def get_current_admin(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """
    Dependency that enforces admin-level user authentication.
    """
    if not is_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ запрещен (требуются права администратора)"
        )
    return current_user


def user_has_module(user: dict[str, Any] | None, module: str) -> bool:
    """True if the staff user is admin/owner or was granted `module`."""
    if not user:
        return False
    if is_admin(user):
        return True
    return module in (user.get("modules") or [])


def require_module(*modules: str):
    """
    FastAPI dependency factory: staff must hold at least one of the given
    dashboard modules. Admin/owner always pass. Use on staff-only routes —
    never on endpoints that drivers also call.
    """
    if not modules:
        raise ValueError("require_module needs at least one module name")

    def _dependency(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if is_admin(current_user):
            return current_user
        granted = set(current_user.get("modules") or [])
        if not granted.intersection(modules):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Доступ запрещен (нет прав на модуль)",
            )
        return current_user

    return _dependency


def assert_vehicle_access(
    subject: dict[str, Any],
    db: Session,
    *,
    id_lkw: int | None = None,
    id_chassi: int | None = None,
) -> None:
    """
    Staff may access any vehicle. Drivers may only access the LKW/chassi
    currently assigned to them (matched by plate/number, not by PK).
    """
    if subject.get("type") == "user":
        return
    if subject.get("type") != "fahrer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ запрещен",
        )

    data = subject.get("data") or {}
    if id_lkw is not None:
        from app.models.vehicle import Lkw

        lkw = db.query(Lkw).filter(Lkw.id_lkw == id_lkw).first()
        if not lkw or str(data.get("lkw") or "") != str(lkw.lkw_nummer):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Нет доступа к этому транспорту",
            )
    if id_chassi is not None:
        from app.models.vehicle import Chassi

        chassi = db.query(Chassi).filter(Chassi.id_chassi == id_chassi).first()
        if not chassi or str(data.get("chassi") or "") != str(chassi.chassi_nummer):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Нет доступа к этому транспорту",
            )


def sender_type_for_subject(subject: dict[str, Any]) -> str:
    """Server-side message sender role — never trust the client body."""
    return "fahrer" if subject.get("type") == "fahrer" else "user"
