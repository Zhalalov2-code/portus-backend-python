from datetime import datetime
from enum import Enum as PyEnum
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import DateTime,String, func, ForeignKey, Enum
from typing import Optional

from app.core.database import Base

class DocumentStatus(str, PyEnum):
    PENDING = 'pending'
    SIGNED = 'signed'

class DriverInstructionsDoc(Base):
    __tablename__ = 'driver_instructions_doc'

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    id_instruction: Mapped[int] = mapped_column(ForeignKey('driver_instructions.id'), nullable=False)
    first_name: Mapped[str] = mapped_column(String(100))
    lastname: Mapped[str] = mapped_column(String(100))
    birth_date: Mapped[datetime] = mapped_column(DateTime)
    original_pdf_path: Mapped[str] = mapped_column(String(500))
    signed_pdf_path: Mapped[str] = mapped_column(String(500), nullable=True)
    status: Mapped[DocumentStatus] = mapped_column(Enum(DocumentStatus), default=DocumentStatus.PENDING, nullable=False)
    signed_date: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    completed_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)