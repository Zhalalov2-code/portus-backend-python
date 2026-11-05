
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import (
    get_current_admin,
    get_current_user,
    get_password_hash,
    is_admin,
    verify_password,
)
from app.models.user import User, UserModuleAccess
from app.models.vacation import Vacation, VacationEntitlement
from app.schemas.user import (
    ACCESS_MODULES,
    ChangePasswordRequest,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

# Erstes Jahr, für das die Urlaubsverwaltung gepflegt wird (siehe
# endpoints/vacations.py). Davor gibt es keine belastbaren Daten.
VACATION_MODULE_START_YEAR = 2025


def _freeze_entitlement_history(db: Session, user_id: int, old_days: int) -> None:
    """
    Hält den bisherigen Urlaubsanspruch für die abgeschlossenen Jahre fest.

    `users.vacation_days_per_year` kennt nur den heutigen Stand. Ohne diesen
    Schritt würde eine Anpassung rückwirkend auch den Übertrag vergangener
    Jahre neu berechnen. Der neue Wert gilt ab dem laufenden Jahr.
    """
    from datetime import date

    if not old_days:
        return

    for year in range(VACATION_MODULE_START_YEAR, date.today().year):
        exists = (
            db.query(VacationEntitlement)
            .filter(VacationEntitlement.user_id == user_id, VacationEntitlement.year == year)
            .first()
        )
        if not exists:
            db.add(VacationEntitlement(user_id=user_id, year=year, days_per_year=old_days))


def _modules_for(db: Session, user_ids: list[int]) -> dict:
    """
    Granted dashboard modules per user, in one query.
    """
    if not user_ids:
        return {}
    granted = {}
    for row in db.query(UserModuleAccess).filter(UserModuleAccess.user_id.in_(user_ids)).all():
        granted.setdefault(row.user_id, []).append(row.module)
    return granted

def _set_modules(db: Session, user_id: int, modules: list[str]) -> None:
    """
    Replace a user's module grants. Unknown module names are ignored so a stale
    client can't blow up on the table's ENUM.
    """
    wanted = {m for m in modules if m in ACCESS_MODULES}
    db.query(UserModuleAccess).filter(UserModuleAccess.user_id == user_id).delete(synchronize_session=False)
    for module in sorted(wanted):
        db.add(UserModuleAccess(user_id=user_id, module=module))

def _with_modules(db: Session, user: User) -> UserOut:
    out = UserOut.model_validate(user)
    out.modules = _modules_for(db, [user.id]).get(user.id, [])
    return out

@router.get("/users", response_model=list[UserOut], tags=["Users"])
def get_users(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get all employees/users together with their module grants.
    """
    users = db.query(User).all()
    granted = _modules_for(db, [u.id for u in users])

    result = []
    for u in users:
        out = UserOut.model_validate(u)
        out.modules = granted.get(u.id, [])
        result.append(out)
    return result

@router.get("/users/{user_id}", response_model=UserOut, tags=["Users"])
def get_user_by_id(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get specific user by ID.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    return _with_modules(db, user)

@router.post("/users", response_model=UserOut, status_code=201, tags=["Users"])
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin)
):
    """
    Create a new user/employee (Admin only).
    """
    existing = db.query(User).filter(User.username == payload.username).first()
    if existing:
        raise HTTPException(status_code=400, detail="Имя пользователя уже занято")

    hashed_pwd = get_password_hash(payload.password)
    user_role = payload.role.strip() if payload.role and payload.role.strip() else "mitarbeiter"
    if user_role == "user":
        user_role = "mitarbeiter"

    user = User(
        username=payload.username,
        password=hashed_pwd,
        name=payload.name,
        lastname=payload.lastname,
        role=user_role,
        department_id=payload.department_id,
        vacation_days_per_year=payload.vacation_days_per_year
    )
    db.add(user)
    safe_commit(db, user)

    if payload.modules is not None:
        _set_modules(db, user.id, payload.modules)
        safe_commit(db)

    broadcaster.publish_sync("users", entity_event("user", "created", id=user.id))
    return _with_modules(db, user)

@router.put("/users/{user_id}", response_model=UserOut, tags=["Users"])
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Update an existing user. Admins can update anyone; other users may only
    update their own profile, and may not change their own role/department/
    vacation allowance.
    """
    admin = is_admin(current_user)
    is_self = current_user.get("id") == user_id

    if not admin and not is_self:
        raise HTTPException(status_code=403, detail="Доступ запрещен")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    # The profile form resubmits role/department/vacation days unchanged, so only
    # an actual change to one of them is an admin-level action.
    if not admin:
        privileged = (
            (payload.role is not None and payload.role != user.role),
            (payload.department_id is not None and payload.department_id != user.department_id),
            (payload.vacation_days_per_year is not None and payload.vacation_days_per_year != user.vacation_days_per_year),
        )
        if any(privileged):
            raise HTTPException(
                status_code=403,
                detail="Только администратор может изменять роль, отдел или дни отпуска"
            )

    if payload.username and payload.username != user.username:
        existing = db.query(User).filter(User.username == payload.username).first()
        if existing:
            raise HTTPException(status_code=400, detail="Имя пользователя уже занято")
        user.username = payload.username

    # Self-service must not set a new password without proving the old one.
    # Admin resets remain allowed on this update path.
    if payload.password:
        if not admin:
            raise HTTPException(
                status_code=403,
                detail="Для смены пароля используйте отдельный эндпоинт смены пароля",
            )
        user.password = get_password_hash(payload.password)

    if payload.name is not None:
        user.name = payload.name
    if payload.lastname is not None:
        user.lastname = payload.lastname
    if payload.role is not None:
        user_role = payload.role.strip() if payload.role.strip() else "mitarbeiter"
        if user_role == "user":
            user_role = "mitarbeiter"
        user.role = user_role
    if payload.department_id is not None:
        user.department_id = payload.department_id
    if payload.vacation_days_per_year is not None:
        if payload.vacation_days_per_year != user.vacation_days_per_year:
            # Vergangene Jahre behalten den alten Anspruch.
            _freeze_entitlement_history(db, user.id, user.vacation_days_per_year)
        user.vacation_days_per_year = payload.vacation_days_per_year

    # Module grants are an admin-level setting, like role/department.
    if payload.modules is not None:
        if not admin:
            raise HTTPException(
                status_code=403,
                detail="Только администратор может изменять права доступа к модулям"
            )
        _set_modules(db, user.id, payload.modules)

    safe_commit(db, user)
    broadcaster.publish_sync("users", entity_event("user", "updated", id=user.id))
    return _with_modules(db, user)

@router.post("/users/change_password", tags=["Users"])
def change_user_password(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Change the current staff user's password (requires the old password)."""
    user = db.query(User).filter(User.id == current_user["id"]).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if not verify_password(payload.old_password, user.password):
        raise HTTPException(status_code=400, detail="Неверный текущий пароль")
    user.password = get_password_hash(payload.new_password)
    safe_commit(db)
    return {"status": 200, "message": "Пароль обновлен"}


@router.delete("/users/{user_id}", tags=["Users"])
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin)
):
    """
    Delete a user.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    # Die Urlaubshistorie darf nicht mit dem Mitarbeiter verschwinden: für
    # Kadrendaten gelten Aufbewahrungsfristen. Der Fremdschlüssel steht auf
    # RESTRICT — hier fangen wir das ab, damit statt eines Datenbankfehlers
    # eine verständliche Meldung zurückkommt.
    vacation_count = db.query(Vacation).filter(Vacation.user_id == user_id).count()
    if vacation_count:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Für diesen Mitarbeiter sind {vacation_count} Abwesenheiten erfasst. "
                "Die Urlaubshistorie muss aufbewahrt werden — der Zugang kann "
                "stattdessen deaktiviert werden."
            ),
        )

    db.delete(user)
    safe_commit(db)
    broadcaster.publish_sync("users", entity_event("user", "deleted", id=user_id))
    return {"status": 200, "message": "Пользователь удален"}
