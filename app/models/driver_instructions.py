from datetime import datetime
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import DateTime,String, func
from typing import Optional

from app.core.database import Base

class DriverInstructions(Base):
    __tablename__ = 'driver_instructions'

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name_instruction: Mapped[str] = mapped_column(String(256))
    pdf_path: Mapped[str] = mapped_column(String(500))
    pdf_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    video_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    video_filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    version: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    update_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())