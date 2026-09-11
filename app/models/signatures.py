from datetime import datetime
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import DateTime,String, func, Text
from typing import Optional

from app.core.database import Base

class Signatures(Base):
    __tablename__ = 'signatures'

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    document_type: Mapped[str] = mapped_column(String(50), nullable=False)
    document_id: Mapped[int] = mapped_column(nullable=False)
    signature_method: Mapped[str] = mapped_column(String(30), default='drawn')
    signature_path: Mapped[str] = mapped_column(String(500), nullable=False)
    signed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    signer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    signer_lastname: Mapped[str] = mapped_column(String(100), nullable=False)
    ip_adresse: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    document_hash: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)