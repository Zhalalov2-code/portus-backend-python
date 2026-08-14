from typing import List, Literal, Optional
from datetime import datetime, date
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, model_validator

StockStatus = Literal['ok', 'low', 'out']

class InventoryUnitBase(BaseModel):
    code: str
    name: str
    precision: int = 3
    integer_only: int = 0
    is_active: int = 1

class InventoryUnitOut(InventoryUnitBase):
    id: int
    model_config = ConfigDict(from_attributes=True)

class InventoryCategoryBase(BaseModel):
    name: str
    is_active: int = 1
    sort_order: Optional[int] = None

class InventoryCategoryOut(InventoryCategoryBase):
    id: int
    model_config = ConfigDict(from_attributes=True)

class InventoryItemBase(BaseModel):
    sku: Optional[str] = None
    name: str
    category_id: int
    unit_id: int
    description: Optional[str] = None
    manufacturer: Optional[str] = None
    min_quantity: Optional[Decimal] = None
    is_active: int = 1

class InventoryItemCreate(InventoryItemBase):
    current_quantity: Decimal = Decimal("0.000")

class InventoryItemUpdate(BaseModel):
    sku: Optional[str] = None
    name: Optional[str] = None
    category_id: Optional[int] = None
    unit_id: Optional[int] = None
    description: Optional[str] = None
    manufacturer: Optional[str] = None
    min_quantity: Optional[Decimal] = None
    is_active: Optional[int] = None

class InventoryItemOut(InventoryItemBase):
    id: int
    current_quantity: Decimal
    created_at: Optional[datetime] = None
    created_by: Optional[int] = None
    updated_at: Optional[datetime] = None
    updated_by: Optional[int] = None

    category: Optional[InventoryCategoryOut] = None
    unit: Optional[InventoryUnitOut] = None

    # Flattened fields the dashboard reads directly.
    category_name: Optional[str] = None
    unit_code: Optional[str] = None
    unit_name: Optional[str] = None
    unit_precision: Optional[int] = None
    unit_integer_only: Optional[int] = None
    stock_status: Optional[StockStatus] = None
    last_movement: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode='after')
    def derive_flat_fields(self):
        if self.category is not None and self.category_name is None:
            self.category_name = self.category.name

        if self.unit is not None:
            if self.unit_code is None:
                self.unit_code = self.unit.code
            if self.unit_name is None:
                self.unit_name = self.unit.name
            if self.unit_precision is None:
                self.unit_precision = self.unit.precision
            if self.unit_integer_only is None:
                self.unit_integer_only = self.unit.integer_only

        if self.stock_status is None:
            if self.current_quantity <= 0:
                self.stock_status = 'out'
            elif self.min_quantity is not None and self.current_quantity <= self.min_quantity:
                self.stock_status = 'low'
            else:
                self.stock_status = 'ok'

        return self

class ItemsPage(BaseModel):
    """Paged item list — matches the dashboard's ItemsPage contract."""
    items: List[InventoryItemOut]
    total: int
    limit: int
    offset: int

class InventoryItemDetail(BaseModel):
    """Single item with its movement history."""
    item: InventoryItemOut
    transactions: List["InventoryTransactionOut"]

class InventoryTransactionBase(BaseModel):
    transaction_type: str
    item_id: int
    vehicle_type: Optional[str] = None
    vehicle_id: Optional[int] = None
    vehicle_nummer: Optional[str] = None
    quantity: Decimal
    unit_id: int
    comment: Optional[str] = None
    document_number: Optional[str] = None
    document_date: Optional[date] = None

class ConsumeRequest(BaseModel):
    """
    The vehicle may be identified either by its id or by its number — the
    endpoint resolves whichever one is missing.
    """
    item_id: int
    vehicle_type: Literal['lkw', 'chassi']
    vehicle_id: Optional[int] = None
    vehicle_nummer: Optional[str] = None
    quantity: Decimal
    comment: Optional[str] = None

    @model_validator(mode='after')
    def require_vehicle_reference(self):
        if self.vehicle_id is None and not self.vehicle_nummer:
            raise ValueError("Требуется vehicle_id или vehicle_nummer")
        return self

class ReceiveRequest(BaseModel):
    item_id: int
    quantity: Decimal
    comment: Optional[str] = None
    document_number: Optional[str] = None
    document_date: Optional[date] = None

class AdjustRequest(BaseModel):
    """
    Accepts either a signed `quantity_difference`, or a `type` +
    (unsigned) `quantity` pair, which is what the dashboard sends.
    """
    item_id: int
    quantity_difference: Optional[Decimal] = None
    type: Optional[Literal['ADJUSTMENT_PLUS', 'ADJUSTMENT_MINUS']] = None
    quantity: Optional[Decimal] = None
    comment: str  # Comment is mandatory for adjustments

    @model_validator(mode='after')
    def normalize_difference(self):
        if self.quantity_difference is None:
            if self.type is None or self.quantity is None:
                raise ValueError("Требуется quantity_difference либо пара type + quantity")
            magnitude = abs(self.quantity)
            self.quantity_difference = magnitude if self.type == 'ADJUSTMENT_PLUS' else -magnitude
        return self

class InventoryTransactionOut(InventoryTransactionBase):
    id: int
    quantity_before: Decimal
    quantity_after: Decimal
    user_id: Optional[int] = None
    created_at: Optional[datetime] = None
    source: str
    correlation_id: Optional[str] = None

    # Flattened fields the journal view reads directly.
    item_name: Optional[str] = None
    item_sku: Optional[str] = None
    category_id: Optional[int] = None
    unit_code: Optional[str] = None
    user_name: Optional[str] = None
    user_lastname: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)
