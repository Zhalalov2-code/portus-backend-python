from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Lkw(Base):
    __tablename__ = "lkw"

    id_lkw: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    tuf: Mapped[date | None] = mapped_column(Date, nullable=True)
    esp: Mapped[date | None] = mapped_column(Date, nullable=True)
    lkw_nummer: Mapped[str] = mapped_column(String(255), nullable=False)
    adr: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    a_schild: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    feuerloescher: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    achse1_links: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    achse1_rechts: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    achse2_links: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    achse2_rechts: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    achse3_links: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    achse3_rechts: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    notizen: Mapped[str | None] = mapped_column(Text, nullable=True)
    service: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)

    @property
    def assigned_driver_id(self) -> int | None:
        from sqlalchemy.orm import object_session
        from app.models.fahrer import Fahrer
        session = object_session(self)
        if session:
            driver = session.query(Fahrer).filter(Fahrer.lkw == self.lkw_nummer).first()
            if driver:
                return driver.id_fahrer
        return None

    @property
    def assigned_driver_name(self) -> str | None:
        from sqlalchemy.orm import object_session
        from app.models.fahrer import Fahrer
        session = object_session(self)
        if session:
            driver = session.query(Fahrer).filter(Fahrer.lkw == self.lkw_nummer).first()
            if driver:
                return f"{driver.name} {driver.lastname}".strip()
        return None

class Chassi(Base):
    __tablename__ = "chassi"

    id_chassi: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    chassi_nummer: Mapped[str] = mapped_column(String(300), nullable=False)
    tuf: Mapped[date | None] = mapped_column(Date, nullable=True)
    esp: Mapped[date | None] = mapped_column(Date, nullable=True)
    adr: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    a_schild: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    achse1_links: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    achse1_rechts: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    achse2_links: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    achse2_rechts: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    achse3_links: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    achse3_rechts: Mapped[str] = mapped_column(String(255), nullable=False, default="OK")
    notizen: Mapped[str | None] = mapped_column(Text, nullable=True)
    service: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)

    @property
    def assigned_driver_id(self) -> int | None:
        from sqlalchemy.orm import object_session
        from app.models.fahrer import Fahrer
        session = object_session(self)
        if session:
            driver = session.query(Fahrer).filter(Fahrer.chassi == self.chassi_nummer).first()
            if driver:
                return driver.id_fahrer
        return None

    @property
    def assigned_driver_name(self) -> str | None:
        from sqlalchemy.orm import object_session
        from app.models.fahrer import Fahrer
        session = object_session(self)
        if session:
            driver = session.query(Fahrer).filter(Fahrer.chassi == self.chassi_nummer).first()
            if driver:
                return f"{driver.name} {driver.lastname}".strip()
        return None

class VehicleHistory(Base):
    __tablename__ = "vehicle_history"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    vehicle_type: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    vehicle_nummer: Mapped[str] = mapped_column(String(100), nullable=False)
    id_fahrer: Mapped[int | None] = mapped_column(ForeignKey("fahrer.id_fahrer"), nullable=True, index=True)
    fahrer_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
