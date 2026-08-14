from typing import Optional
from datetime import date, datetime
from pydantic import BaseModel, ConfigDict

class VacationBase(BaseModel):
    user_id: int
    department_id: Optional[int] = None
    type: str = "vacation"
    start_date: date
    end_date: date
    days_count: int
    reason: Optional[str] = None

class VacationCreate(BaseModel):
    user_id: int
    type: str = "vacation"
    start_date: date
    end_date: date
    reason: Optional[str] = None

class VacationUpdate(BaseModel):
    type: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    reason: Optional[str] = None

class VacationStatusUpdate(BaseModel):
    status: str
    approver_comment: Optional[str] = None

class VacationOut(VacationBase):
    id: int
    status: str
    approver_id: Optional[int] = None
    approver_comment: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    # Names are joined in so the table can render them without extra lookups.
    user_name: Optional[str] = None
    user_lastname: Optional[str] = None
    approver_name: Optional[str] = None
    approver_lastname: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class VacationSummary(BaseModel):
    user_id: int
    user_name: Optional[str] = None
    user_lastname: Optional[str] = None
    department_id: Optional[int] = None
    year: int
    base_days: int
    carryover_days: int
    carryover_from_year: Optional[int] = None
    total_days: int
    used_days: int
    pending_days: int
    remaining_days: int
