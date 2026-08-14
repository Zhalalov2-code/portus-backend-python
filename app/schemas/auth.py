from typing import Optional, Any, Dict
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
    user: Optional[Dict[str, Any]] = None
    fahrer: Optional[Dict[str, Any]] = None

class StandardResponse(BaseModel):
    status: int = 200
    message: Optional[str] = "OK"
    data: Optional[Any] = None
