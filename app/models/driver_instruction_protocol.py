from datetime import date, datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    pass


class DriverInstructionProtocol(Base):
    """Офисный протокол ознакомления: галочки + подпись → PDF."""

    __tablename__ = "driver_instruction_protocols"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    id_fahrer: Mapped[int] = mapped_column(
        ForeignKey("fahrer.id_fahrer", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    fahrer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    fahrer_lastname: Mapped[str] = mapped_column(String(100), nullable=False)
    birth_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="signed")
    protocol_pdf_path: Mapped[str] = mapped_column(String(500), nullable=False)
    protocol_pdf_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    signature_image_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    signed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    items: Mapped[List["DriverInstructionProtocolItem"]] = relationship(
        "DriverInstructionProtocolItem",
        back_populates="protocol",
        cascade="all, delete-orphan",
        order_by="DriverInstructionProtocolItem.id",
        lazy="selectin",
    )


class DriverInstructionProtocolItem(Base):
    """Строка протокола: инструкция + gesehen / nicht gesehen (снимок на момент подписи)."""

    __tablename__ = "driver_instruction_protocol_items"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    id_protocol: Mapped[int] = mapped_column(
        ForeignKey("driver_instruction_protocols.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    id_instruction: Mapped[int] = mapped_column(
        ForeignKey("driver_instructions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    instruction_name: Mapped[str] = mapped_column(String(256), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    viewed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 1/0

    protocol: Mapped["DriverInstructionProtocol"] = relationship(
        "DriverInstructionProtocol",
        back_populates="items",
    )
