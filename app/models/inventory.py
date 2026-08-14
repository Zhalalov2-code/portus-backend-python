from sqlalchemy import Column, Integer, String, DateTime, Date, Text, Numeric, ForeignKey, SmallInteger
from sqlalchemy.orm import relationship
from datetime import datetime
from app.core.database import Base

class InventoryUnit(Base):
    __tablename__ = "inventory_units"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    code = Column(String(20), unique=True, nullable=False)
    name = Column(String(50), nullable=False)
    precision = Column(Integer, default=3)
    integer_only = Column(SmallInteger, default=0)
    is_active = Column(SmallInteger, default=1)

class InventoryCategory(Base):
    __tablename__ = "inventory_categories"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    is_active = Column(SmallInteger, default=1)
    sort_order = Column(Integer, nullable=True)

class InventoryItem(Base):
    __tablename__ = "inventory_items"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    sku = Column(String(100), nullable=True, index=True)
    name = Column(String(255), nullable=False, index=True)
    category_id = Column(Integer, ForeignKey("inventory_categories.id"), nullable=False)
    unit_id = Column(Integer, ForeignKey("inventory_units.id"), nullable=False)
    description = Column(Text, nullable=True)
    manufacturer = Column(String(255), nullable=True)
    min_quantity = Column(Numeric(18, 3), nullable=True)
    current_quantity = Column(Numeric(18, 3), default=0, nullable=False)
    is_active = Column(SmallInteger, default=1, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    category = relationship("InventoryCategory")
    unit = relationship("InventoryUnit")

class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    transaction_type = Column(String(50), nullable=False, index=True) # INITIAL_BALANCE, RECEIPT, CONSUMPTION, ADJUSTMENT_PLUS, ADJUSTMENT_MINUS
    item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=False, index=True)
    vehicle_type = Column(String(50), nullable=True) # 'lkw', 'chassi'
    vehicle_id = Column(Integer, nullable=True)
    vehicle_nummer = Column(String(100), nullable=True)
    quantity = Column(Numeric(18, 3), nullable=False)
    unit_id = Column(Integer, ForeignKey("inventory_units.id"), nullable=False)
    quantity_before = Column(Numeric(18, 3), nullable=False)
    quantity_after = Column(Numeric(18, 3), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    comment = Column(Text, nullable=True)
    document_number = Column(String(100), nullable=True)
    document_date = Column(Date, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    source = Column(String(50), default="UI")
    correlation_id = Column(String(64), nullable=True)

    item = relationship("InventoryItem")
