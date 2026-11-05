from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

# created_at columns are NOT NULL with a DB-side DEFAULT current_timestamp().
# server_default keeps SQLAlchemy from inserting an explicit NULL on create.

class Kunde(Base):
    __tablename__ = "kunden"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[date] = mapped_column(Date, nullable=False, default=datetime.utcnow)

class Dienstleistung(Base):
    __tablename__ = "dienstleistung"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[date] = mapped_column(Date, nullable=False, default=datetime.utcnow)

class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    # NULL = default (3). Concurrent office absences per calendar day.
    max_concurrent_absences: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
