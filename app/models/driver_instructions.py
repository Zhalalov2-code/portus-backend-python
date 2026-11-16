from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.driver_instruction_file import DriverInstructionFile


class DriverInstructions(Base):
    __tablename__ = "driver_instructions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name_instruction: Mapped[str] = mapped_column(String(256))
    # Legacy: первый PDF / первое видео — для старых клиентов (DriverPortal).
    pdf_path: Mapped[str] = mapped_column(String(500))
    pdf_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    video_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    video_filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    version: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    update_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    files: Mapped[List["DriverInstructionFile"]] = relationship(
        "DriverInstructionFile",
        back_populates="instruction",
        cascade="all, delete-orphan",
        order_by="DriverInstructionFile.sort_order, DriverInstructionFile.id",
        lazy="selectin",
    )
