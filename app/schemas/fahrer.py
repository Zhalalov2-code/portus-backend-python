
from pydantic import BaseModel, ConfigDict


class FahrerBase(BaseModel):
    name: str
    lastname: str
    phone: str
    lkw: str = ""
    chassi: str = ""
    push_token: str | None = None
    terms: int = 0

# driver_code is issued by the server on creation and never changes afterwards,
# so it is absent from both the create and the update payloads.
class FahrerCreate(FahrerBase):
    password: str

class FahrerUpdate(BaseModel):
    name: str | None = None
    lastname: str | None = None
    phone: str | None = None
    password: str | None = None
    lkw: str | None = None
    chassi: str | None = None
    push_token: str | None = None
    terms: int | None = None

class FahrerOut(FahrerBase):
    id_fahrer: int
    driver_code: str | None = None

    model_config = ConfigDict(from_attributes=True)

class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str
