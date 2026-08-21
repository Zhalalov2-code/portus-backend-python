from datetime import datetime

from sqlalchemy import DateTime, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Fahrer(Base):
    __tablename__ = "fahrer"

    id_fahrer: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    driver_code: Mapped[str | None] = mapped_column(String(20), unique=True, index=True, nullable=True)
    password: Mapped[str] = mapped_column(String(300), nullable=False)
    name: Mapped[str] = mapped_column(String(30), nullable=False)
    lastname: Mapped[str] = mapped_column(String(30), nullable=False)
    lkw: Mapped[str] = mapped_column(String(300), nullable=False)
    chassi: Mapped[str] = mapped_column(String(300), nullable=False)
    phone: Mapped[str] = mapped_column(String(255), nullable=False)
    terms: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    push_token: Mapped[str | None] = mapped_column(String(255), nullable=True)

class FahrerRegAttempt(Base):
    __tablename__ = "fahrer_reg_attempts"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    ip: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
