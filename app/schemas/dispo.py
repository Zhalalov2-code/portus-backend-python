from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class DispoOrderBase(BaseModel):
    status: str = "in_bearbeitung"
    von: date | None = None
    bis: date | None = None
    kunde: str
    dienstleistung: str | None = None
    auftrag: str | None = None
    pos_nr: str | None = None
    cont_nummer: str | None = None
    ware: str | None = None
    anzahl: Decimal = Decimal("0")
    pack_anzahl: str | None = None
    gewicht: Decimal | None = None
    preis: Decimal = Decimal("0")
    bemerkungen: str | None = None
    highlighted: int = 0

class DispoOrderCreate(DispoOrderBase):
    pass

class DispoOrderUpdate(BaseModel):
    status: str | None = None
    von: date | None = None
    bis: date | None = None
    kunde: str | None = None
    dienstleistung: str | None = None
    auftrag: str | None = None
    pos_nr: str | None = None
    cont_nummer: str | None = None
    ware: str | None = None
    anzahl: Decimal | None = None
    pack_anzahl: str | None = None
    gewicht: Decimal | None = None
    preis: Decimal | None = None
    bemerkungen: str | None = None
    highlighted: int | None = None

class DispoOrderOut(DispoOrderBase):
    id: int
    created_at: datetime | None = None
    created_by: int | None = None
    updated_at: datetime | None = None
    updated_by: int | None = None

    model_config = ConfigDict(from_attributes=True)
