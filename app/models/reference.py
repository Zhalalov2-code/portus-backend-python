from sqlalchemy import Column, Integer, String, Date, DateTime
from datetime import datetime
from app.core.database import Base

# created_at columns are NOT NULL with a DB-side DEFAULT current_timestamp().
# server_default keeps SQLAlchemy from inserting an explicit NULL on create.

class Kunde(Base):
    __tablename__ = "kunden"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(256), nullable=False)
    created_at = Column(Date, nullable=False, default=datetime.utcnow)

class Dienstleistung(Base):
    __tablename__ = "dienstleistung"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(256), nullable=False)
    created_at = Column(Date, nullable=False, default=datetime.utcnow)

class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(150), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
