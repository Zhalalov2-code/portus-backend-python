from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class MessageLkw(Base):
    __tablename__ = "message_lkw"

    id_message: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    id_lkw: Mapped[int] = mapped_column(ForeignKey("lkw.id_lkw"), nullable=False, index=True)
    type_sender: Mapped[str] = mapped_column(String(255), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column("created_ad", DateTime, default=datetime.utcnow)

class MessageChassi(Base):
    __tablename__ = "message_chassi"

    id_message: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    id_chassi: Mapped[int] = mapped_column(ForeignKey("chassi.id_chassi"), nullable=False, index=True)
    type_sender: Mapped[str] = mapped_column(String(255), nullable=False)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column("created_ad", DateTime, default=datetime.utcnow)
    action_type: Mapped[str] = mapped_column(String(20), nullable=False)
    latitude: Mapped[Decimal] = mapped_column(Numeric(10, 8), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(11, 8), nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)


class FilesLkw(Base):
    """Photo/attachment attached to a truck message (legacy PHP table)."""
    __tablename__ = "files_lkw"

    id_files: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    id_message: Mapped[int] = mapped_column(ForeignKey("message_lkw.id_message"), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column("created_ad", DateTime, default=datetime.utcnow)


class FilesChassi(Base):
    """Photo/attachment attached to a trailer message (legacy PHP table)."""
    __tablename__ = "files_chassi"

    id_files: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    id_message: Mapped[int] = mapped_column(ForeignKey("message_chassi.id_message"), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column("created_ad", DateTime, default=datetime.utcnow)

