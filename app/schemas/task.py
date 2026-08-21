from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class TaskCommentBase(BaseModel):
    text: str

class TaskCommentCreate(TaskCommentBase):
    pass

class TaskCommentOut(TaskCommentBase):
    id: int
    task_id: int
    user_id: int
    created_at: datetime | None = None
    user_name: str | None = None
    user_lastname: str | None = None

    model_config = ConfigDict(from_attributes=True)

class TaskBase(BaseModel):
    title: str
    description: str | None = None
    department_id: int
    # On create the server fills this from the authenticated user, so clients
    # don't have to send it (and can't attribute a task to someone else).
    creator_id: int | None = None
    assignee_id: int | None = None
    urgency: Literal['low','medium','high','urgent'] = 'medium'
    importance: Literal['low','medium','high','critical'] = 'medium'
    status: Literal['new','in_progress','clarification','done'] = 'new'
    due_date: datetime | None = None
    deadline_notified: int = 0
    overdue_notified: int = 0

class TaskCreate(TaskBase):
    pass

class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    department_id: int | None = None
    creator_id: int | None = None
    assignee_id: int | None = None
    urgency: Literal['low', 'medium', 'high', 'urgent'] | None = None
    importance: Literal['low', 'medium', 'high', 'critical'] | None = None
    status: Literal['new', 'in_progress', 'clarification', 'done'] | None = None
    due_date: datetime | None = None
    deadline_notified: int | None = None
    overdue_notified: int | None = None

class TaskChecklistCreate(BaseModel):
    title: str

class TaskChecklistUpdate(BaseModel):
    title: str | None = None
    is_completed: bool | None = None

class TaskChecklistOut(BaseModel):
    id: int
    task_id: int
    title: str
    is_completed: bool
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)

class TaskHistoryOut(BaseModel):
    id: int
    task_id: int
    user_id: int
    action: str
    field: str | None = None
    old_value: str | None = None
    new_value: str | None = None
    created_at: datetime | None = None
    user_name: str | None = None
    user_lastname: str | None = None

    model_config = ConfigDict(from_attributes=True)

class TaskOut(TaskBase):
    id: int
    created_at: datetime | None = None
    updated_at: datetime | None = None
    comments: list[TaskCommentOut] | None = []
    checklists: list[TaskChecklistOut] | None = []
    history: list[TaskHistoryOut] | None = []

    model_config = ConfigDict(from_attributes=True)
