from sqlalchemy import Column, Integer, String, DateTime, SmallInteger
from datetime import datetime
from app.core.database import Base

class Fahrer(Base):
    __tablename__ = "fahrer"

    id_fahrer = Column(Integer, primary_key=True, index=True, autoincrement=True)
    driver_code = Column(String(20), unique=True, index=True, nullable=True)
    password = Column(String(300), nullable=False)
    name = Column(String(30), nullable=False)
    lastname = Column(String(30), nullable=False)
    lkw = Column(String(300), nullable=False)
    chassi = Column(String(300), nullable=False)
    phone = Column(String(255), nullable=False)
    terms = Column(SmallInteger, nullable=False)
    push_token = Column(String(255), nullable=True)

class FahrerRegAttempt(Base):
    __tablename__ = "fahrer_reg_attempts"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    ip = Column(String(50), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
