from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.driver_instructions import DriverInstructions


class DriverInstructionFile(Base):
    """Медиа-файл инструкции (PDF или видео). Несколько на одну инструкцию."""

    __tablename__ = "driver_instruction_files"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    id_instruction: Mapped[int] = mapped_column(
        ForeignKey("driver_instructions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # pdf | video
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    instruction: Mapped["DriverInstructions"] = relationship(
        "DriverInstructions",
        back_populates="files",
    )
