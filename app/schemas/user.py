from typing import List, Optional
from pydantic import BaseModel, ConfigDict

# Dashboard sections a user can be granted (user_module_access.module ENUM).
ACCESS_MODULES = ('fahrzeuge', 'betrieb', 'aufgaben', 'lager', 'dispo')

class UserBase(BaseModel):
    username: str
    name: Optional[str] = None
    lastname: Optional[str] = None
    role: str = "user"
    department_id: Optional[int] = None
    vacation_days_per_year: int = 28

class UserCreate(UserBase):
    password: str
    modules: Optional[List[str]] = None

class UserUpdate(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    name: Optional[str] = None
    lastname: Optional[str] = None
    role: Optional[str] = None
    department_id: Optional[int] = None
    vacation_days_per_year: Optional[int] = None
    modules: Optional[List[str]] = None

class UserOut(UserBase):
    id: int
    modules: List[str] = []

    model_config = ConfigDict(from_attributes=True)
