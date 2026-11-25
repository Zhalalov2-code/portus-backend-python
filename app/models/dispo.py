from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DispoOrder(Base):
    __tablename__ = "dispo_orders"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    status: Mapped[str] = mapped_column(Enum('in_bearbeitung', 'ausgedruckt', 'erledigt', 'teil_erledigt', 'abgerechnet', 'teil_abgerechnet', 'storno'), nullable=False, default="in_bearbeitung", index=True)
    von: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    bis: Mapped[date | None] = mapped_column(Date, nullable=True)
    kunde: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    dienstleistung: Mapped[str | None] = mapped_column(String(500), nullable=True)
    auftrag: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pos_nr: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cont_nummer: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    ware: Mapped[str | None] = mapped_column(String(255), nullable=True)
    anzahl: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False, default=0)
    pack_anzahl: Mapped[str | None] = mapped_column(String(50), nullable=True)
    gewicht: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    preis: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    bemerkungen: Mapped[str | None] = mapped_column(Text, nullable=True)
    highlighted: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)

