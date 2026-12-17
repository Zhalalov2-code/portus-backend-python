from datetime import datetime, date

from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import DateTime, String, Date, ForeignKey, func
from typing import Optional

from app.core.database import Base


class DriverVacation(Base):
    __tablename__ = "driver_vacation"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    id_fahrer: Mapped[int] = mapped_column(ForeignKey("fahrer.id_fahrer"), nullable=False)
    driver_uid: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    count_day_vacation: Mapped[int] = mapped_column(nullable=False)
    driver_comment: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    absence_type: Mapped[Optional[str]] = mapped_column(String(30), default='urlaub', nullable=False)
    status: Mapped[str] = mapped_column(default="pending_teamlead", nullable=False)
    teamlead_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    teamlead_comment: Mapped[Optional[str]] = mapped_column(nullable=True)
    boss_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    boss_comment: Mapped[Optional[str]] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    fahrer = relationship("Fahrer", primaryjoin="DriverVacation.id_fahrer == Fahrer.id_fahrer", lazy="joined")