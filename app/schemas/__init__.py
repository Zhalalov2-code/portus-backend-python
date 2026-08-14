from app.schemas.auth import UserLoginRequest, DriverLoginRequest, TokenResponse, StandardResponse
from app.schemas.user import UserBase, UserCreate, UserUpdate, UserOut
from app.schemas.fahrer import FahrerBase, FahrerCreate, FahrerUpdate, FahrerOut
from app.schemas.vehicle import LkwBase, LkwCreate, LkwUpdate, LkwOut, ChassiBase, ChassiCreate, ChassiUpdate, ChassiOut
from app.schemas.task import TaskBase, TaskCreate, TaskUpdate, TaskOut, TaskCommentBase, TaskCommentCreate, TaskCommentOut
from app.schemas.dispo import DispoOrderBase, DispoOrderCreate, DispoOrderUpdate, DispoOrderOut
from app.schemas.notification import NotificationBase, NotificationCreate, NotificationOut
from app.schemas.inventory import (
    InventoryUnitBase, InventoryUnitOut,
    InventoryCategoryBase, InventoryCategoryOut,
    InventoryItemBase, InventoryItemCreate, InventoryItemUpdate, InventoryItemOut,
    InventoryTransactionBase, InventoryTransactionOut,
    ConsumeRequest, ReceiveRequest, AdjustRequest
)
from app.schemas.vacation import (
    VacationBase, VacationCreate, VacationUpdate, VacationStatusUpdate, VacationOut, VacationSummary
)

__all__ = [
    "UserLoginRequest",

    "DriverLoginRequest",
    "TokenResponse",
    "StandardResponse",
    "UserBase",
    "UserCreate",
    "UserUpdate",
    "UserOut",
    "FahrerBase",
    "FahrerCreate",
    "FahrerUpdate",
    "FahrerOut",
    "LkwBase",
    "LkwCreate",
    "LkwUpdate",
    "LkwOut",
    "ChassiBase",
    "ChassiCreate",
    "ChassiUpdate",
    "ChassiOut",
    "TaskBase",
    "TaskCreate",
    "TaskUpdate",
    "TaskOut",
    "TaskCommentBase",
    "TaskCommentCreate",
    "TaskCommentOut",
    "DispoOrderBase",
    "DispoOrderCreate",
    "DispoOrderUpdate",
    "DispoOrderOut",
    "NotificationBase",
    "NotificationCreate",
    "NotificationOut",
    "InventoryUnitBase",
    "InventoryUnitOut",
    "InventoryCategoryBase",
    "InventoryCategoryOut",
    "InventoryItemBase",
    "InventoryItemCreate",
    "InventoryItemUpdate",
    "InventoryItemOut",
    "InventoryTransactionBase",
    "InventoryTransactionOut",
    "ConsumeRequest",
    "ReceiveRequest",
    "AdjustRequest",
    "VacationBase",
    "VacationCreate",
    "VacationUpdate",
    "VacationStatusUpdate",
    "VacationOut",
    "VacationSummary",
]
