from typing import Optional
from datetime import date, datetime, timezone
from pydantic import BaseModel, ConfigDict, field_serializer

class VacationBase(BaseModel):
    user_id: int
    department_id: Optional[int] = None
    type: str = "vacation"
    start_date: date
    end_date: date
    # Arbeitstage — mit halben Tagen sind Nachkommastellen möglich.
    days_count: float
    half_day_start: bool = False
    half_day_end: bool = False
    reason: Optional[str] = None

class VacationCreate(BaseModel):
    user_id: int
    type: str = "vacation"
    start_date: date
    end_date: date
    half_day_start: bool = False
    half_day_end: bool = False
    reason: Optional[str] = None
    substitute_id: Optional[int] = None
    # Nur HR darf einen abweichenden Status setzen; für alle anderen wird der
    # Antrag unabhängig davon als "pending" angelegt.
    status: Optional[str] = None

class VacationUpdate(BaseModel):
    type: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    half_day_start: Optional[bool] = None
    half_day_end: Optional[bool] = None
    reason: Optional[str] = None
    substitute_id: Optional[int] = None

class VacationStatusUpdate(BaseModel):
    """
    Ein Schritt in der Freigabekette.

    `pending` -> `hr_approved` macht die Personalabteilung, `hr_approved` ->
    `approved` die Leitung. Der Kommentar wird bei der Stufe abgelegt, die
    gerade handelt.
    """
    status: str
    approver_comment: Optional[str] = None

class VacationOut(VacationBase):
    id: int
    status: str

    # Stufe 1: Personalabteilung.
    hr_approver_id: Optional[int] = None
    hr_approved_at: Optional[datetime] = None
    hr_comment: Optional[str] = None

    # Stufe 2: Leitung.
    approver_id: Optional[int] = None
    approver_comment: Optional[str] = None
    approved_at: Optional[datetime] = None

    substitute_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    # Names are joined in so the table can render them without extra lookups.
    user_name: Optional[str] = None
    user_lastname: Optional[str] = None
    hr_approver_name: Optional[str] = None
    hr_approver_lastname: Optional[str] = None
    approver_name: Optional[str] = None
    approver_lastname: Optional[str] = None
    substitute_name: Optional[str] = None
    substitute_lastname: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("created_at", "updated_at", "hr_approved_at", "approved_at")
    def _utc_marker(self, value: Optional[datetime]) -> Optional[str]:
        """
        Zeitstempel als UTC kennzeichnen.

        In der Datenbank stehen sie ohne Zone. Ohne diesen Marker liest der
        Browser sie als Ortszeit und zeigt sie zwei Stunden zu früh an — im
        Sommer, im Winter eine. Mit Offset rechnet jeder Client korrekt um.
        """
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()

class VacationSummary(BaseModel):
    user_id: int
    user_name: Optional[str] = None
    user_lastname: Optional[str] = None
    department_id: Optional[int] = None
    year: int
    base_days: int

    # Übertrag aus dem Vorjahr, der noch nutzbar ist …
    carryover_days: float
    # … und der Teil, der zum Stichtag verfallen ist.
    carryover_expired_days: float = 0.0
    # Stichtag, an dem der Übertrag verfällt (YYYY-MM-DD).
    carryover_deadline: Optional[date] = None
    carryover_from_year: Optional[int] = None

    total_days: float
    used_days: float
    pending_days: float
    # Resturlaub nach genehmigten Tagen.
    remaining_days: float
    # Was sich noch verplanen lässt — offene Anträge bereits abgezogen.
    available_days: float


class Holiday(BaseModel):
    """Ein gesetzlicher Feiertag für die Kalenderdarstellung."""
    date: date
    name: str
