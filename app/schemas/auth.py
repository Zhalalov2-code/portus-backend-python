from typing import Any

from pydantic import BaseModel


class UserLoginRequest(BaseModel):
    username: str
    password: str

class DriverLoginRequest(BaseModel):
    driver_code: str
    password: str

class TokenResponse(BaseModel):
    token: str
    type: str  # 'user' or 'fahrer'
    user: dict[str, Any] | None = None
    fahrer: dict[str, Any] | None = None

class StandardResponse(BaseModel):
    status: int = 200
    message: str | None = "OK"
    data: Any | None = None
