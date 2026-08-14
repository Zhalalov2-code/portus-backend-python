from typing import Optional
from datetime import date, datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict

class DispoOrderBase(BaseModel):
    status: str = "in_bearbeitung"
    von: Optional[date] = None
    bis: Optional[date] = None
    kunde: str
    dienstleistung: Optional[str] = None
    auftrag: Optional[str] = None
    pos_nr: Optional[str] = None
    cont_nummer: Optional[str] = None
    ware: Optional[str] = None
    anzahl: Decimal = Decimal("0")
    pack_anzahl: Optional[str] = None
    gewicht: Optional[Decimal] = None
    preis: Decimal = Decimal("0")
    eingang_rechnung: Optional[date] = None
    bemerkungen: Optional[str] = None
    highlighted: int = 0

class DispoOrderCreate(DispoOrderBase):
    pass

class DispoOrderUpdate(BaseModel):
    status: Optional[str] = None
    von: Optional[date] = None
    bis: Optional[date] = None
    kunde: Optional[str] = None
    dienstleistung: Optional[str] = None
    auftrag: Optional[str] = None
    pos_nr: Optional[str] = None
    cont_nummer: Optional[str] = None
    ware: Optional[str] = None
    anzahl: Optional[Decimal] = None
    pack_anzahl: Optional[str] = None
    gewicht: Optional[Decimal] = None
    preis: Optional[Decimal] = None
    eingang_rechnung: Optional[date] = None
    bemerkungen: Optional[str] = None
    highlighted: Optional[int] = None

class DispoOrderOut(DispoOrderBase):
    id: int
    gesamt: Optional[Decimal] = None
    created_at: Optional[datetime] = None
    created_by: Optional[int] = None
    updated_at: Optional[datetime] = None
    updated_by: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)
