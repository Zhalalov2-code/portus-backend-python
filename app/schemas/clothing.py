from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ClothingType = Literal[
    "jacke",
    "handschuhe",
    "stiefel",
    "weste",
    "other",
]
StockStatus = Literal["ok", "low", "out"]
ClothingTxType = Literal[
    "INITIAL_BALANCE",
    "RECEIPT",
    "ISSUE",
    "RETURN",
    "ADJUSTMENT_PLUS",
    "ADJUSTMENT_MINUS",
]


class ClothingItemCreate(BaseModel):
    clothing_type: ClothingType
    size: str = Field(min_length=1, max_length=16)
    name: str | None = None
    sku: str | None = None
    description: str | None = None
    min_quantity: int | None = None
    is_active: int = 1

    @field_validator("size")
    @classmethod
    def strip_size(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("Größe ist erforderlich")
        return v

    @field_validator("name")
    @classmethod
    def empty_name_to_none(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v or None

    @field_validator("min_quantity")
    @classmethod
    def min_non_negative(cls, v: int | None) -> int | None:
        if v is not None and v < 0:
            raise ValueError("Mindestbestand darf nicht negativ sein")
        return v


class ClothingItemUpdate(BaseModel):
    clothing_type: ClothingType | None = None
    size: str | None = None
    name: str | None = None
    sku: str | None = None
    description: str | None = None
    min_quantity: int | None = None
    is_active: int | None = None

    @field_validator("size")
    @classmethod
    def strip_size(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            raise ValueError("Größe ist erforderlich")
        return v

    @field_validator("name")
    @classmethod
    def empty_name_to_none(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v or None

    @field_validator("min_quantity")
    @classmethod
    def min_non_negative(cls, v: int | None) -> int | None:
        if v is not None and v < 0:
            raise ValueError("Mindestbestand darf nicht negativ sein")
        return v


class ClothingItemOut(BaseModel):
    id: int
    clothing_type: str
    size: str
    name: str | None = None
    sku: str | None = None
    description: str | None = None
    min_quantity: int | None = None
    current_quantity: int
    is_active: int
    created_at: datetime | None = None
    updated_at: datetime | None = None
    stock_status: StockStatus | None = None
    last_movement: datetime | None = None

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def derive_stock_status(self):
        if self.stock_status is None:
            if self.current_quantity <= 0:
                self.stock_status = "out"
            elif self.min_quantity is not None and self.current_quantity <= self.min_quantity:
                self.stock_status = "low"
            else:
                self.stock_status = "ok"
        return self


class ClothingItemsPage(BaseModel):
    items: list[ClothingItemOut]
    total: int
    limit: int
    offset: int


class ClothingReceiveRequest(BaseModel):
    item_id: int
    quantity: int = Field(gt=0)
    comment: str | None = None


class ClothingIssueRequest(BaseModel):
    item_id: int
    fahrer_id: int
    quantity: int = Field(gt=0)
    comment: str | None = None


class ClothingReturnRequest(BaseModel):
    item_id: int
    fahrer_id: int
    quantity: int = Field(gt=0)
    comment: str | None = None


class ClothingAdjustRequest(BaseModel):
    item_id: int
    type: Literal["ADJUSTMENT_PLUS", "ADJUSTMENT_MINUS"]
    quantity: int = Field(gt=0)
    comment: str

    @field_validator("comment")
    @classmethod
    def comment_required(cls, v: str) -> str:
        if not v or not str(v).strip():
            raise ValueError("Kommentar ist für Korrekturen erforderlich")
        return v.strip()


class ClothingMovementResult(BaseModel):
    """Shape expected by the dashboard RTK mutations."""
    transaction_id: int
    item_id: int
    quantity_before: int
    quantity_after: int


class ClothingTransactionOut(BaseModel):
    id: int
    transaction_type: str
    item_id: int
    fahrer_id: int | None = None
    quantity: int
    quantity_before: int
    quantity_after: int
    user_id: int | None = None
    comment: str | None = None
    created_at: datetime | None = None
    source: str | None = None

    clothing_type: str | None = None
    size: str | None = None
    item_name: str | None = None
    fahrer_name: str | None = None
    fahrer_lastname: str | None = None
    driver_code: str | None = None
    user_name: str | None = None
    user_lastname: str | None = None

    model_config = ConfigDict(from_attributes=True)
