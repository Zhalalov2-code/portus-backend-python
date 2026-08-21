from datetime import date, datetime
from decimal import Decimal
from typing import Literal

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
    sort_order: int | None = None

class InventoryCategoryOut(InventoryCategoryBase):
    id: int
    model_config = ConfigDict(from_attributes=True)

class InventoryItemBase(BaseModel):
    sku: str | None = None
    name: str
    category_id: int
    unit_id: int
    description: str | None = None
    manufacturer: str | None = None
    min_quantity: Decimal | None = None
    is_active: int = 1

class InventoryItemCreate(InventoryItemBase):
    current_quantity: Decimal = Decimal("0.000")

class InventoryItemUpdate(BaseModel):
    sku: str | None = None
    name: str | None = None
    category_id: int | None = None
    unit_id: int | None = None
    description: str | None = None
    manufacturer: str | None = None
    min_quantity: Decimal | None = None
    is_active: int | None = None

class InventoryItemOut(InventoryItemBase):
    id: int
    current_quantity: Decimal
    created_at: datetime | None = None
    created_by: int | None = None
    updated_at: datetime | None = None
    updated_by: int | None = None

    category: InventoryCategoryOut | None = None
    unit: InventoryUnitOut | None = None

    # Flattened fields the dashboard reads directly.
    category_name: str | None = None
    unit_code: str | None = None
    unit_name: str | None = None
    unit_precision: int | None = None
    unit_integer_only: int | None = None
    stock_status: StockStatus | None = None
    last_movement: datetime | None = None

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
    items: list[InventoryItemOut]
    total: int
    limit: int
    offset: int

class InventoryItemDetail(BaseModel):
    """Single item with its movement history."""
    item: InventoryItemOut
    transactions: list["InventoryTransactionOut"]

class InventoryTransactionBase(BaseModel):
    transaction_type: str
    item_id: int
    vehicle_type: str | None = None
    vehicle_id: int | None = None
    vehicle_nummer: str | None = None
    quantity: Decimal
    unit_id: int
    comment: str | None = None
    document_number: str | None = None
    document_date: date | None = None

class ConsumeRequest(BaseModel):
    """
    The vehicle may be identified either by its id or by its number — the
    endpoint resolves whichever one is missing.
    """
    item_id: int
    vehicle_type: Literal['lkw', 'chassi']
    vehicle_id: int | None = None
    vehicle_nummer: str | None = None
    quantity: Decimal
    comment: str | None = None

    @model_validator(mode='after')
    def require_vehicle_reference(self):
        if self.vehicle_id is None and not self.vehicle_nummer:
            raise ValueError("Требуется vehicle_id или vehicle_nummer")
        return self

class ReceiveRequest(BaseModel):
    item_id: int
    quantity: Decimal
    comment: str | None = None
    document_number: str | None = None
    document_date: date | None = None

class AdjustRequest(BaseModel):
    """
    Accepts either a signed `quantity_difference`, or a `type` +
    (unsigned) `quantity` pair, which is what the dashboard sends.
    """
    item_id: int
    quantity_difference: Decimal | None = None
    type: Literal['ADJUSTMENT_PLUS', 'ADJUSTMENT_MINUS'] | None = None
    quantity: Decimal | None = None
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
    user_id: int | None = None
    created_at: datetime | None = None
    source: str
    correlation_id: str | None = None

    # Flattened fields the journal view reads directly.
    item_name: str | None = None
    item_sku: str | None = None
    category_id: int | None = None
    unit_code: str | None = None
    user_name: str | None = None
    user_lastname: str | None = None

    model_config = ConfigDict(from_attributes=True)
