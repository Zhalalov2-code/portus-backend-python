import re
from datetime import date

from pydantic import BaseModel, ConfigDict, field_validator

_MONTH_ONLY = re.compile(r"^\d{4}-\d{2}$")

def _month_to_date(v):
    """
    The Kontrolle form uses <input type="month">, which submits "YYYY-MM".
    TÜV/SP are tracked per month, so anchor such a value on the 1st.
    """
    if isinstance(v, str):
        v = v.strip()
        if not v:
            return None
        if _MONTH_ONLY.match(v):
            return f"{v}-01"
    return v

class _MonthDateMixin:
    @field_validator("tuf", "esp", mode="before")
    @classmethod
    def _normalise_month(cls, v):
        return _month_to_date(v)

class LkwBase(_MonthDateMixin, BaseModel):
    lkw_nummer: str
    tuf: date | None = None
    esp: date | None = None
    adr: bool | None = False
    a_schild: bool | None = False
    feuerloescher: bool | None = False
    achse1_links: str | None = "OK"
    achse1_rechts: str | None = "OK"
    achse2_links: str | None = "OK"
    achse2_rechts: str | None = "OK"
    achse3_links: str | None = "OK"
    achse3_rechts: str | None = "OK"
    notizen: str | None = None
    service: int = 0

class LkwCreate(LkwBase):
    pass

class LkwUpdate(_MonthDateMixin, BaseModel):
    lkw_nummer: str | None = None
    tuf: date | None = None
    esp: date | None = None
    adr: bool | None = None
    a_schild: bool | None = None
    feuerloescher: bool | None = None
    achse1_links: str | None = None
    achse1_rechts: str | None = None
    achse2_links: str | None = None
    achse2_rechts: str | None = None
    achse3_links: str | None = None
    achse3_rechts: str | None = None
    notizen: str | None = None
    service: int | None = None

class LkwOut(LkwBase):
    id_lkw: int
    assigned_driver_id: int | None = None
    assigned_driver_name: str | None = None

    model_config = ConfigDict(from_attributes=True)

class ChassiBase(_MonthDateMixin, BaseModel):
    chassi_nummer: str
    tuf: date | None = None
    esp: date | None = None
    adr: bool | None = False
    a_schild: bool | None = False
    achse1_links: str | None = "OK"
    achse1_rechts: str | None = "OK"
    achse2_links: str | None = "OK"
    achse2_rechts: str | None = "OK"
    achse3_links: str | None = "OK"
    achse3_rechts: str | None = "OK"
    notizen: str | None = None
    service: int = 0

class ChassiCreate(ChassiBase):
    pass

class ChassiUpdate(_MonthDateMixin, BaseModel):
    chassi_nummer: str | None = None
    tuf: date | None = None
    esp: date | None = None
    adr: bool | None = None
    a_schild: bool | None = None
    achse1_links: str | None = None
    achse1_rechts: str | None = None
    achse2_links: str | None = None
    achse2_rechts: str | None = None
    achse3_links: str | None = None
    achse3_rechts: str | None = None
    notizen: str | None = None
    service: int | None = None

class ChassiOut(ChassiBase):
    id_chassi: int
    assigned_driver_id: int | None = None
    assigned_driver_name: str | None = None

    model_config = ConfigDict(from_attributes=True)
