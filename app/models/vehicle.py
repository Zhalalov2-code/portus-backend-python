from sqlalchemy import Column, Integer, String, Date, SmallInteger, Text, DateTime, ForeignKey
from datetime import datetime
from app.core.database import Base

class Lkw(Base):
    __tablename__ = "lkw"

    id_lkw = Column(Integer, primary_key=True, index=True, autoincrement=True)
    tuf = Column(Date, nullable=True)
    esp = Column(Date, nullable=True)
    lkw_nummer = Column(String(255), nullable=False)
    adr = Column(SmallInteger, nullable=False, default=0)
    a_schild = Column(SmallInteger, nullable=False, default=0)
    feuerloescher = Column(SmallInteger, nullable=False, default=0)
    achse1_links = Column(String(255), nullable=False, default="OK")
    achse1_rechts = Column(String(255), nullable=False, default="OK")
    achse2_links = Column(String(255), nullable=False, default="OK")
    achse2_rechts = Column(String(255), nullable=False, default="OK")
    achse3_links = Column(String(255), nullable=False, default="OK")
    achse3_rechts = Column(String(255), nullable=False, default="OK")
    notizen = Column(Text, nullable=True)
    service = Column(SmallInteger, nullable=False, default=0)

class Chassi(Base):
    __tablename__ = "chassi"

    id_chassi = Column(Integer, primary_key=True, index=True, autoincrement=True)
    chassi_nummer = Column(String(300), nullable=False)
    tuf = Column(Date, nullable=True)
    esp = Column(Date, nullable=True)
    adr = Column(SmallInteger, nullable=False, default=0)
    a_schild = Column(SmallInteger, nullable=False, default=0)
    achse1_links = Column(String(255), nullable=False, default="OK")
    achse1_rechts = Column(String(255), nullable=False, default="OK")
    achse2_links = Column(String(255), nullable=False, default="OK")
    achse2_rechts = Column(String(255), nullable=False, default="OK")
    achse3_links = Column(String(255), nullable=False, default="OK")
    achse3_rechts = Column(String(255), nullable=False, default="OK")
    notizen = Column(Text, nullable=True)
    service = Column(SmallInteger, nullable=False, default=0)

class VehicleHistory(Base):
    __tablename__ = "vehicle_history"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    vehicle_type = Column(String(10), nullable=False, index=True)
    vehicle_nummer = Column(String(100), nullable=False)
    id_fahrer = Column(Integer, ForeignKey("fahrer.id_fahrer"), nullable=True, index=True)
    fahrer_name = Column(String(200), nullable=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    ended_at = Column(DateTime, nullable=True)
