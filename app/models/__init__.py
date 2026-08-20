from app.models.user import User, UserModuleAccess
from app.models.fahrer import Fahrer, FahrerRegAttempt
from app.models.vehicle import Lkw, Chassi, VehicleHistory
from app.models.task import Task, TaskComment
from app.models.dispo import DispoOrder
from app.models.vacation import Vacation, VacationEntitlement
from app.models.notification import Notification
from app.models.token import AuthToken
from app.models.inventory import InventoryUnit, InventoryCategory, InventoryItem, InventoryTransaction
from app.models.reference import Kunde, Dienstleistung, Department
from app.models.inspection import VehicleDocument
from app.models.vehicle_message import MessageLkw, MessageChassi, FilesLkw, FilesChassi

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
    "Notification",
    "AuthToken",
    "InventoryUnit",
    "InventoryCategory",
    "InventoryItem",
    "InventoryTransaction",
    "Kunde",
    "Dienstleistung",
    "Department",
    "VehicleDocument",
    "MessageLkw",
    "MessageChassi",
    "FilesLkw",
    "FilesChassi",
]
