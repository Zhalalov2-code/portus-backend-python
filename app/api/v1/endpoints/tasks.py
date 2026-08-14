from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.task import Task, TaskComment
from app.models.user import User
from app.schemas.task import TaskCreate, TaskUpdate, TaskOut, TaskCommentCreate, TaskCommentOut
from app.services.notifier import notify
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

def _task_event(action: str, task_id: int, **extra) -> dict:
    return entity_event("task", action, task_id=task_id, **extra)

def _attach_comments(db: Session, tasks: List[Task]) -> None:
    """
    Load comments for all given tasks in one query (with author names) instead
    of one query per task.
    """
    if not tasks:
        return

    rows = (
        db.query(TaskComment, User.name, User.lastname)
        .outerjoin(User, User.id == TaskComment.user_id)
        .filter(TaskComment.task_id.in_([t.id for t in tasks]))
        .order_by(TaskComment.created_at)
        .all()
    )

    by_task = {}
    for comment, user_name, user_lastname in rows:
        out = TaskCommentOut.model_validate(comment)
        out.user_name = user_name
        out.user_lastname = user_lastname
        by_task.setdefault(comment.task_id, []).append(out)

    for task in tasks:
        task.comments = by_task.get(task.id, [])

@router.get("/tasks", response_model=List[TaskOut], tags=["Tasks"])
def get_all_tasks(
    requester_id: Optional[int] = None,
    creator_id: Optional[int] = None,
    department_id: Optional[int] = None,
    assignee_id: Optional[int] = None,
    status: Optional[str] = None,
    urgency: Optional[str] = None,
    importance: Optional[str] = None,
    overdue: Optional[bool] = None,
    search: Optional[str] = None,
    limit: Optional[int] = Query(None, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get tasks, newest first.

    `requester_id` identifies the calling user (the dashboard sends it on every
    request and it is also used by the detail/delete routes) — it is NOT a
    filter. Use `creator_id` to filter by author.
    """
    query = db.query(Task)

    if creator_id is not None:
        query = query.filter(Task.creator_id == creator_id)
    if department_id is not None:
        query = query.filter(Task.department_id == department_id)
    if assignee_id is not None:
        query = query.filter(Task.assignee_id == assignee_id)
    if status:
        query = query.filter(Task.status == status)
    if urgency:
        query = query.filter(Task.urgency == urgency)
    if importance:
        query = query.filter(Task.importance == importance)

    if overdue:
        query = query.filter(
            Task.due_date.isnot(None),
            Task.due_date < datetime.now(),
            Task.status != 'done',
        )

    if search and search.strip():
        # Escape LIKE wildcards so a literal % or _ doesn't match everything.
        term = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{term}%"
        query = query.filter(or_(
            Task.title.like(pattern, escape="\\"),
            Task.description.like(pattern, escape="\\"),
        ))

    query = query.order_by(Task.created_at.desc())
    if limit is not None:
        query = query.limit(limit)
    tasks = query.offset(offset).all()
    _attach_comments(db, tasks)
    return tasks

@router.get("/tasks/{task_id}", response_model=TaskOut, tags=["Tasks"])
def get_task_by_id(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Get task by ID with comments.
    """
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    _attach_comments(db, [task])
    return task

@router.post("/tasks", response_model=TaskOut, status_code=201, tags=["Tasks"])
def create_task(
    payload: TaskCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Create a new task and notify clients via WebSockets/Redis.
    The author is taken from the token, not from the request body.
    """
    data = payload.model_dump()
    data["creator_id"] = current_user["id"]

    task = Task(**data)
    db.add(task)
    db.commit()
    db.refresh(task)
    task.comments = []

    notify(
        db, [task.assignee_id], exclude=current_user["id"], task_id=task.id,
        type="task_assigned",
        message=f'Neue Aufgabe für Sie: "{task.title}"',
    )

    # Broadcast event
    background_tasks.add_task(broadcaster.publish_event, "tasks", _task_event("created", task.id))

    return task

@router.put("/tasks/{task_id}", response_model=TaskOut, tags=["Tasks"])
def update_task(
    task_id: int,
    payload: TaskUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Update task status or content.
    """
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")

    previous_status = task.status
    previous_assignee = task.assignee_id

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(task, field, value)

    db.commit()
    db.refresh(task)

    if task.assignee_id != previous_assignee:
        notify(
            db, [task.assignee_id], exclude=current_user["id"], task_id=task.id,
            type="task_assigned",
            message=f'Neue Aufgabe für Sie: "{task.title}"',
        )
    if task.status != previous_status:
        # The people following the task want to know it moved — except whoever moved it.
        notify(
            db, [task.creator_id, task.assignee_id], exclude=current_user["id"], task_id=task.id,
            type="task_status",
            message=f'Status der Aufgabe "{task.title}" ist jetzt "{task.status}"',
        )

    _attach_comments(db, [task])

    # Broadcast update event
    background_tasks.add_task(broadcaster.publish_event, "tasks", _task_event("updated", task.id, status=task.status))

    return task

@router.delete("/tasks/{task_id}", tags=["Tasks"])
def delete_task(
    task_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Delete task and its comments.
    """
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")

    db.query(TaskComment).filter(TaskComment.task_id == task_id).delete()
    db.delete(task)
    db.commit()

    background_tasks.add_task(broadcaster.publish_event, "tasks", _task_event("deleted", task_id))

    return {"status": 200, "message": "Задача удалена"}

@router.post("/tasks/{task_id}/comments", response_model=TaskCommentOut, status_code=201, tags=["Tasks"])
def add_task_comment(
    task_id: int,
    payload: TaskCommentCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Add a comment to a task.
    """
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")

    comment = TaskComment(
        task_id=task_id,
        user_id=current_user["id"],
        text=payload.text
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)

    notify(
        db, [task.creator_id, task.assignee_id], exclude=current_user["id"], task_id=task.id,
        type="task_comment",
        message=f'Neuer Kommentar zur Aufgabe "{task.title}"',
    )
    return comment
