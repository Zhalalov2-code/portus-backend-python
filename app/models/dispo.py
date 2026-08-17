from sqlalchemy import Column, Integer, String, Date, DateTime, Numeric, Text, SmallInteger, Enum, func, ForeignKey, FetchedValue
from app.core.database import Base

class DispoOrder(Base):
    __tablename__ = "dispo_orders"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    status = Column(Enum('in_bearbeitung', 'ausgedruckt', 'erledigt', 'teil_erledigt', 'abgerechnet', 'teil_abgerechnet', 'storno'), nullable=False, default="in_bearbeitung", index=True)
    von = Column(Date, nullable=True, index=True)
    bis = Column(Date, nullable=True)
    kunde = Column(String(255), nullable=False, index=True)
    dienstleistung = Column(String(100), nullable=True)
    auftrag = Column(String(500), nullable=True)
    pos_nr = Column(String(100), nullable=True)
    cont_nummer = Column(String(100), nullable=True)
    ware = Column(String(255), nullable=True)
    anzahl = Column(Numeric(12, 3), nullable=False, default=0)
    pack_anzahl = Column(String(50), nullable=True)
    gewicht = Column(Numeric(10, 2), nullable=True)
    preis = Column(Numeric(12, 2), nullable=False, default=0)
    gesamt = Column(Numeric(14, 2), server_default=FetchedValue(), server_onupdate=FetchedValue(), nullable=True)  # DB computed
    eingang_rechnung = Column(Date, nullable=True)
    bemerkungen = Column(Text, nullable=True)
    highlighted = Column(SmallInteger, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)

