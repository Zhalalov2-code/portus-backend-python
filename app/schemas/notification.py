from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationBase(BaseModel):
    user_id: int
    type: str
    message: str
    task_id: int | None = None
    vacation_id: int | None = None

class NotificationCreate(NotificationBase):
    pass

class NotificationOut(NotificationBase):
    id: int
    is_read: int = 0
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)

class NotificationsPage(BaseModel):
    """Shape the bell expects: the list plus the badge count."""
    data: list[NotificationOut]
    unread_count: int
