from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

class VacationCreate(BaseModel):    
    start_date: date = Field(..., description='Дата начала отпуска') 
    end_date: date = Field(..., description='Дата окончания отпуска')
    driver_comment: str = Field(None, max_length= 500, description='Комментарий водителя')    

    @model_validator(mode="after")
    def validate_dates(self) -> "VacationCreate":
        if self.end_date < self.start_date:
            raise ValueError("Дата окончания отпуска должна быть позже даты начала отпуска")
        if self.start_date < date.today():
            raise ValueError("Дата начала отпуска не может быть в прошлом")
        return self


class VacationDecision(BaseModel):
    action: str = Field(..., pattern="^(approve|reject)$", description="Действие с заявкой на отпуск")
    comment: Optional[str] = Field(None, max_length=500, description='Причина откланения заявки на отпуск')


class FahrerShortInfo(BaseModel):
    id_fahrer: int
    name: str
    lastname: str
    model_config = ConfigDict(from_attributes=True)

class VacationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_fahrer: int
    start_date: date
    end_date: date
    status: str
    driver_comment: Optional[str] = None
    
    teamlead_id: Optional[int] = None
    teamlead_decision: Optional[str] = None
    teamlead_comment: Optional[str] = None

    boss_id: Optional[int] = None
    boss_comment: Optional[str] = None

    created_at: datetime
    updated_at: datetime
    
    fahrer: Optional[FahrerShortInfo] = None


class BlockedDatesResponse(BaseModel):
    max_limit_per_day: int = Field(default=3, ge=0, le=10, description="Максимальное количество водителей в отпуске в один день")
    blocked_dates: List[date] = Field(..., description='Список заблокированных дат')

    
    

