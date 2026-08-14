import re
from typing import Optional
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
    tuf: Optional[date] = None
    esp: Optional[date] = None
    adr: Optional[bool] = False
    a_schild: Optional[bool] = False
    feuerloescher: Optional[bool] = False
    achse1_links: Optional[str] = "OK"
    achse1_rechts: Optional[str] = "OK"
    achse2_links: Optional[str] = "OK"
    achse2_rechts: Optional[str] = "OK"
    achse3_links: Optional[str] = "OK"
    achse3_rechts: Optional[str] = "OK"
    notizen: Optional[str] = None
    service: int = 0

class LkwCreate(LkwBase):
    pass

class LkwUpdate(_MonthDateMixin, BaseModel):
    lkw_nummer: Optional[str] = None
    tuf: Optional[date] = None
    esp: Optional[date] = None
    adr: Optional[bool] = None
    a_schild: Optional[bool] = None
    feuerloescher: Optional[bool] = None
    achse1_links: Optional[str] = None
    achse1_rechts: Optional[str] = None
    achse2_links: Optional[str] = None
    achse2_rechts: Optional[str] = None
    achse3_links: Optional[str] = None
    achse3_rechts: Optional[str] = None
    notizen: Optional[str] = None
    service: Optional[int] = None

class LkwOut(LkwBase):
    id_lkw: int

    model_config = ConfigDict(from_attributes=True)

class ChassiBase(_MonthDateMixin, BaseModel):
    chassi_nummer: str
    tuf: Optional[date] = None
    esp: Optional[date] = None
    adr: Optional[bool] = False
    a_schild: Optional[bool] = False
    achse1_links: Optional[str] = "OK"
    achse1_rechts: Optional[str] = "OK"
    achse2_links: Optional[str] = "OK"
    achse2_rechts: Optional[str] = "OK"
    achse3_links: Optional[str] = "OK"
    achse3_rechts: Optional[str] = "OK"
    notizen: Optional[str] = None
    service: int = 0

class ChassiCreate(ChassiBase):
    pass

class ChassiUpdate(_MonthDateMixin, BaseModel):
    chassi_nummer: Optional[str] = None
    tuf: Optional[date] = None
    esp: Optional[date] = None
    adr: Optional[bool] = None
    a_schild: Optional[bool] = None
    achse1_links: Optional[str] = None
    achse1_rechts: Optional[str] = None
    achse2_links: Optional[str] = None
    achse2_rechts: Optional[str] = None
    achse3_links: Optional[str] = None
    achse3_rechts: Optional[str] = None
    notizen: Optional[str] = None
    service: Optional[int] = None

class ChassiOut(ChassiBase):
    id_chassi: int

    model_config = ConfigDict(from_attributes=True)
