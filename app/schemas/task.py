from typing import Optional, List, Literal
from datetime import datetime
from pydantic import BaseModel, ConfigDict

class TaskCommentBase(BaseModel):
    text: str

class TaskCommentCreate(TaskCommentBase):
    pass

class TaskCommentOut(TaskCommentBase):
    id: int
    task_id: int
    user_id: int
    created_at: Optional[datetime] = None
    user_name: Optional[str] = None
    user_lastname: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class TaskBase(BaseModel):
    title: str
    description: Optional[str] = None
    department_id: int
    # On create the server fills this from the authenticated user, so clients
    # don't have to send it (and can't attribute a task to someone else).
    creator_id: Optional[int] = None
    assignee_id: Optional[int] = None
    urgency: Literal['low','medium','high','urgent'] = 'medium'
    importance: Literal['low','medium','high','critical'] = 'medium'
    status: Literal['new','in_progress','clarification','done'] = 'new'
    due_date: Optional[datetime] = None
    deadline_notified: int = 0
    overdue_notified: int = 0

class TaskCreate(TaskBase):
    pass

class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    department_id: Optional[int] = None
    creator_id: Optional[int] = None
    assignee_id: Optional[int] = None
    urgency: Optional[Literal['low','medium','high','urgent']] = None
    importance: Optional[Literal['low','medium','high','critical']] = None
    status: Optional[Literal['new','in_progress','clarification','done']] = None
    due_date: Optional[datetime] = None
    deadline_notified: Optional[int] = None
    overdue_notified: Optional[int] = None

class TaskChecklistCreate(BaseModel):
    title: str

class TaskChecklistUpdate(BaseModel):
    title: Optional[str] = None
    is_completed: Optional[bool] = None

class TaskChecklistOut(BaseModel):
    id: int
    task_id: int
    title: str
    is_completed: bool
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class TaskHistoryOut(BaseModel):
    id: int
    task_id: int
    user_id: int
    action: str
    field: Optional[str] = None
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    created_at: Optional[datetime] = None
    user_name: Optional[str] = None
    user_lastname: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class TaskOut(TaskBase):
    id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    comments: Optional[List[TaskCommentOut]] = []
    checklists: Optional[List[TaskChecklistOut]] = []
    history: Optional[List[TaskHistoryOut]] = []

    model_config = ConfigDict(from_attributes=True)
