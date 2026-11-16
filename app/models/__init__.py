from app.models.dispo import DispoOrder
from app.models.fahrer import Fahrer, FahrerRegAttempt
from app.models.inspection import VehicleDocument
from app.models.clothing import ClothingItem, ClothingTransaction
from app.models.inventory import (
    InventoryCategory,
    InventoryItem,
    InventoryTransaction,
    InventoryUnit,
)
from app.models.notification import Notification
from app.models.reference import Department, Dienstleistung, Kunde
from app.models.task import Task, TaskComment
from app.models.token import AuthToken
from app.models.user import User, UserModuleAccess
from app.models.vacation import Vacation, VacationEntitlement
from app.models.vehicle import Chassi, Lkw, VehicleHistory
from app.models.vehicle_message import FilesChassi, FilesLkw, MessageChassi, MessageLkw
from app.models.driver_vacation import DriverVacation
from app.models.driver_instructions import DriverInstructions
from app.models.driver_instruction_file import DriverInstructionFile
from app.models.driver_instruction_protocol import (
    DriverInstructionProtocol,
    DriverInstructionProtocolItem,
)

__all__ = [
    "User",
    "UserModuleAccess",
    "Fahrer",
    "FahrerRegAttempt",
    "Lkw",
    "Chassi",
    "VehicleHistory",
    "Task",
    "TaskComment",
    "DispoOrder",
    "Vacation",
    "VacationEntitlement",
    "Notification",
    "AuthToken",
    "InventoryUnit",
    "InventoryCategory",
    "InventoryItem",
    "InventoryTransaction",
    "ClothingItem",
    "ClothingTransaction",
    "Kunde",
    "Dienstleistung",
    "Department",
    "VehicleDocument",
    "MessageLkw",
    "MessageChassi",
    "FilesLkw",
    "FilesChassi",
    "DriverVacation",
    "DriverInstructions",
    "DriverInstructionFile",
    "DriverInstructionProtocol",
    "DriverInstructionProtocolItem",
]
