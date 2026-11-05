
from pydantic import BaseModel, ConfigDict

# Dashboard sections a user can be granted (user_module_access.module ENUM).
ACCESS_MODULES = ('fahrzeuge', 'betrieb', 'aufgaben', 'lager', 'dispo')

class UserBase(BaseModel):
    username: str
    name: str | None = None
    lastname: str | None = None
    role: str = "mitarbeiter"
    department_id: int | None = None
    vacation_days_per_year: int = 28

class UserCreate(UserBase):
    password: str
    modules: list[str] | None = None

class UserUpdate(BaseModel):
    username: str | None = None
    password: str | None = None
    name: str | None = None
    lastname: str | None = None
    role: str | None = None
    department_id: int | None = None
    vacation_days_per_year: int | None = None
    modules: list[str] | None = None

class UserOut(UserBase):
    id: int
    modules: list[str] = []

    model_config = ConfigDict(from_attributes=True)


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str
