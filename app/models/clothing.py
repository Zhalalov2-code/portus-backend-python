from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class ClothingItem(Base):
    __tablename__ = "clothing_items"
    __table_args__ = (
        UniqueConstraint(
            "clothing_type",
            "size",
            "name_key",
            name="uq_clothing_items_type_size_name",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    clothing_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    size: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Normalised name for uniqueness (NULL/blank → '').
    name_key: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    sku: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    min_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_quantity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[int] = mapped_column(SmallInteger, default=1, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class ClothingTransaction(Base):
    __tablename__ = "clothing_transactions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    transaction_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("clothing_items.id"), nullable=False, index=True
    )
    fahrer_id: Mapped[int | None] = mapped_column(
        ForeignKey("fahrer.id_fahrer"), nullable=True, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_before: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_after: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    source: Mapped[str] = mapped_column(String(50), default="API")

    item: Mapped["ClothingItem"] = relationship()
