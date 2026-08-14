from typing import Optional
from pydantic import BaseModel, ConfigDict

class FahrerBase(BaseModel):
    name: str
    lastname: str
    phone: str
    lkw: str = ""
    chassi: str = ""
    push_token: Optional[str] = None
    terms: int = 0

# driver_code is issued by the server on creation and never changes afterwards,
# so it is absent from both the create and the update payloads.
class FahrerCreate(FahrerBase):
    password: str

class FahrerUpdate(BaseModel):
    name: Optional[str] = None
    lastname: Optional[str] = None
    phone: Optional[str] = None
    password: Optional[str] = None
    lkw: Optional[str] = None
    chassi: Optional[str] = None
    push_token: Optional[str] = None
    terms: Optional[int] = None

class FahrerOut(FahrerBase):
    id_fahrer: int
    driver_code: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str
