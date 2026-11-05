from datetime import date, datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class VacationBase(BaseModel):
    user_id: int
    department_id: int | None = None
    absence_type: str | None = "urlaub"
    start_date: date
    end_date: date
    # Arbeitstage — mit halben Tagen sind Nachkommastellen möglich.
    days_count: float
    half_day_start: bool = False
    half_day_end: bool = False
    reason: str | None = None

class VacationCreate(BaseModel):
    user_id: int
    absence_type: str | None = "urlaub"
    start_date: date
    end_date: date
    half_day_start: bool = False
    half_day_end: bool = False
    reason: str | None = None
    substitute_id: int | None = None
    # Nur HR darf einen abweichenden Status setzen; für alle anderen wird der
    # Antrag unabhängig davon als "pending" angelegt.
    status: str | None = None

class VacationUpdate(BaseModel):
    absence_type: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    half_day_start: bool | None = None
    half_day_end: bool | None = None
    reason: str | None = None
    substitute_id: int | None = None

class VacationStatusUpdate(BaseModel):
    """
    Ein Schritt in der Freigabekette.

    `pending` -> `hr_approved` macht die Personalabteilung, `hr_approved` ->
    `approved` die Leitung. Der Kommentar wird bei der Stufe abgelegt, die
    gerade handelt.
    """
    status: str
    approver_comment: str | None = None

class VacationOut(VacationBase):
    id: int
    status: str

    # Stufe 1: Personalabteilung.
    hr_approver_id: int | None = None
    hr_approved_at: datetime | None = None
    hr_comment: str | None = None

    # Stufe 2: Leitung.
    approver_id: int | None = None
    approver_comment: str | None = None
    approved_at: datetime | None = None

    substitute_id: int | None = None
    attachment_path: str | None = None
    attachment_filename: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    # Names are joined in so the table can render them without extra lookups.
    user_name: str | None = None
    user_lastname: str | None = None
    hr_approver_name: str | None = None
    hr_approver_lastname: str | None = None
    approver_name: str | None = None
    approver_lastname: str | None = None
    substitute_name: str | None = None
    substitute_lastname: str | None = None

    # Teamleiter info for the applicant's department
    has_teamleiter: bool = False
    teamleiter_id: int | None = None
    teamleiter_name: str | None = None

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("created_at", "updated_at", "hr_approved_at", "approved_at")
    def _utc_marker(self, value: datetime | None) -> str | None:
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
    user_name: str | None = None
    user_lastname: str | None = None
    department_id: int | None = None
    year: int
    base_days: int

    # Übertrag aus dem Vorjahr, der noch nutzbar ist …
    carryover_days: float
    # … und der Teil, der zum Stichtag verfallen ist.
    carryover_expired_days: float = 0.0
    # Stichtag, an dem der Übertrag verfällt (YYYY-MM-DD).
    carryover_deadline: date | None = None
    carryover_from_year: int | None = None

    total_days: float
    used_days: float
    pending_days: float
    # Resturlaub nach genehmigten Tagen.
    remaining_days: float
    # Was sich noch verplanen lässt — offene Anträge bereits abgezogen.
    available_days: float


class VacationSummaryUpdate(BaseModel):
    """HR/admin correction of yearly entitlement and carryover."""
    requester_id: int | None = None
    user_id: int
    year: int
    base_days: int = Field(..., ge=0, le=365)
    carryover_days: float = Field(..., ge=0, le=365)
    carryover_deadline: date | None = None


class Holiday(BaseModel):
    """Ein gesetzlicher Feiertag für die Kalenderdarstellung."""
    date: date
    name: str
