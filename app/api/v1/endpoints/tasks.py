from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import is_admin, require_module
from app.models.task import Task, TaskChecklistItem, TaskComment, TaskHistory
from app.models.user import User
from app.schemas.task import (
    TaskChecklistCreate,
    TaskChecklistOut,
    TaskChecklistUpdate,
    TaskCommentCreate,
    TaskCommentOut,
    TaskCreate,
    TaskHistoryOut,
    TaskOut,
    TaskUpdate,
)
from app.services.notifier import notify
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

def _task_event(action: str, task_id: int, **extra) -> dict:
    return entity_event("task", action, task_id=task_id, **extra)

def _assert_task_access(task: Task, current_user: dict) -> None:
    """Same visibility rule for reads and writes: admin/owner, or creator/assignee."""
    if is_admin(current_user):
        return
    user_id = current_user.get("id")
    if task.assignee_id != user_id and task.creator_id != user_id:
        raise HTTPException(status_code=403, detail="Доступ запрещен")

def _attach_relations(db: Session, tasks: list[Task]) -> None:
    """
    Load comments, checklists, and history for all given tasks in bulk.
    """
    if not tasks:
        return

    task_ids = [t.id for t in tasks]

    # Comments
    rows = (
        db.query(TaskComment, User.name, User.lastname)
        .outerjoin(User, User.id == TaskComment.user_id)
        .filter(TaskComment.task_id.in_(task_ids))
        .order_by(TaskComment.created_at)
        .all()
    )
    comments_by_task = {}
    for comment, user_name, user_lastname in rows:
        out = TaskCommentOut.model_validate(comment)
        out.user_name = user_name
        out.user_lastname = user_lastname
        comments_by_task.setdefault(comment.task_id, []).append(out)

    # Checklists
    checklists_by_task = {}
    try:
        cl_rows = (
            db.query(TaskChecklistItem)
            .filter(TaskChecklistItem.task_id.in_(task_ids))
            .order_by(TaskChecklistItem.id)
            .all()
        )
        for cl in cl_rows:
            checklists_by_task.setdefault(cl.task_id, []).append(TaskChecklistOut.model_validate(cl))
    except Exception as e:
        pass # Migration not run yet

    # History
    history_by_task = {}
    try:
        hist_rows = (
            db.query(TaskHistory, User.name, User.lastname)
            .outerjoin(User, User.id == TaskHistory.user_id)
            .filter(TaskHistory.task_id.in_(task_ids))
            .order_by(TaskHistory.created_at.desc())
            .all()
        )
        for hist, user_name, user_lastname in hist_rows:
            out = TaskHistoryOut.model_validate(hist)
            out.user_name = user_name
            out.user_lastname = user_lastname
            history_by_task.setdefault(hist.task_id, []).append(out)
    except Exception as e:
        pass # Migration not run yet

    for task in tasks:
        task.comments = comments_by_task.get(task.id, [])
        task.checklists = checklists_by_task.get(task.id, [])
        task.history = history_by_task.get(task.id, [])

@router.get("/tasks", response_model=list[TaskOut], tags=["Tasks"])
def get_all_tasks(
    requester_id: int | None = None,
    creator_id: int | None = None,
    department_id: int | None = None,
    assignee_id: int | None = None,
    status: str | None = None,
    urgency: str | None = None,
    importance: str | None = None,
    overdue: bool | None = None,
    search: str | None = None,
    limit: int | None = Query(None, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("aufgaben"))
):
    """
    Get tasks, newest first.

    `requester_id` identifies the calling user (the dashboard sends it on every
    request and it is also used by the detail/delete routes) — it is NOT a
    filter. Use `creator_id` to filter by author.
    """
    query = db.query(Task)
    
    # ---------------------------------------------------------
    # RESTRICT VISIBILITY AT THE DATABASE LEVEL
    # ---------------------------------------------------------
    user_role = current_user.get("role", "").lower()
    if user_role not in ("admin", "owner"):
        user_id = current_user.get("id")
        # Сотрудники видят только свои задачи (назначенные им или созданные ими)
        query = query.filter(or_(Task.assignee_id == user_id, Task.creator_id == user_id))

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
    _attach_relations(db, tasks)
    return tasks

@router.get("/tasks/{task_id}", response_model=TaskOut, tags=["Tasks"])
def get_task_by_id(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("aufgaben"))
):
    """
    Get task by ID with comments.
    """
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")

    _assert_task_access(task, current_user)
    _attach_relations(db, [task])
    return task

@router.post("/tasks", response_model=TaskOut, status_code=201, tags=["Tasks"])
def create_task(
    payload: TaskCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("aufgaben"))
):
    """
    Create a new task and notify clients via WebSockets/Redis.
    The author is taken from the token, not from the request body.
    """
    data = payload.model_dump()
    data["creator_id"] = current_user["id"]

    task = Task(**data)
    db.add(task)
    safe_commit(db, task)
    task.comments = []
    task.checklists = []
    task.history = []

    try:
        history = TaskHistory(
            task_id=task.id,
            user_id=current_user["id"],
            action="created"
        )
        db.add(history)
        safe_commit(db)
    except Exception:
        pass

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
    current_user: dict = Depends(require_module("aufgaben"))
):
    """
    Update task status or content.
    """
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    _assert_task_access(task, current_user)

    previous_status = task.status
    previous_assignee = task.assignee_id

    changes_made = False
    for field, value in payload.model_dump(exclude_unset=True).items():
        old_value = getattr(task, field)
        if str(old_value) != str(value):
            setattr(task, field, value)
            try:
                hist = TaskHistory(
                    task_id=task.id,
                    user_id=current_user["id"],
                    action="updated",
                    field=field,
                    old_value=str(old_value) if old_value is not None else None,
                    new_value=str(value) if value is not None else None
                )
                db.add(hist)
            except Exception:
                pass
            changes_made = True
    
    if changes_made:
        safe_commit(db, task)

    if task.assignee_id != previous_assignee:
        notify(
            db, [task.assignee_id], exclude=current_user["id"], task_id=task.id,
            type="task_assigned",
            message=f'Neue Aufgabe für Sie: "{task.title}"',
        )
    if task.status != previous_status:
        # If moved to clarification, specifically notify creator
        if task.status == 'clarification':
            notify(
                db, [task.creator_id], exclude=current_user["id"], task_id=task.id,
                type="task_status",
                message=f'Aufgabe "{task.title}" ist zur Überprüfung bereit',
            )
        else:
            # The people following the task want to know it moved — except whoever moved it.
            notify(
                db, [task.creator_id, task.assignee_id], exclude=current_user["id"], task_id=task.id,
                type="task_status",
                message=f'Status der Aufgabe "{task.title}" ist jetzt "{task.status}"',
            )

    _attach_relations(db, [task])

    # Broadcast update event
    background_tasks.add_task(broadcaster.publish_event, "tasks", _task_event("updated", task.id, status=task.status))

    return task

@router.delete("/tasks/{task_id}", tags=["Tasks"])
def delete_task(
    task_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("aufgaben"))
):
    """
    Delete task and its comments.
    """
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    _assert_task_access(task, current_user)

    db.query(TaskComment).filter(TaskComment.task_id == task_id).delete()
    db.delete(task)
    safe_commit(db)

    background_tasks.add_task(broadcaster.publish_event, "tasks", _task_event("deleted", task_id))

    return {"status": 200, "message": "Задача удалена"}

@router.post("/tasks/{task_id}/comments", response_model=TaskCommentOut, status_code=201, tags=["Tasks"])
def add_task_comment(
    task_id: int,
    payload: TaskCommentCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("aufgaben"))
):
    """
    Add a comment to a task.
    """
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    _assert_task_access(task, current_user)

    comment = TaskComment(
        task_id=task_id,
        user_id=current_user["id"],
        text=payload.text
    )
    db.add(comment)
    safe_commit(db, comment)

    notify(
        db, [task.creator_id, task.assignee_id], exclude=current_user["id"], task_id=task.id,
        type="task_comment",
        message=f'Neuer Kommentar zur Aufgabe "{task.title}"',
    )
    return comment

@router.post("/tasks/{task_id}/checklists", response_model=TaskChecklistOut, status_code=201, tags=["Tasks"])
def add_task_checklist(
    task_id: int,
    payload: TaskChecklistCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("aufgaben"))
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    _assert_task_access(task, current_user)

    item = TaskChecklistItem(task_id=task_id, title=payload.title)
    db.add(item)
    safe_commit(db, item)

    background_tasks.add_task(broadcaster.publish_event, "tasks", _task_event("updated", task_id))
    return item

@router.put("/tasks/checklists/{item_id}", response_model=TaskChecklistOut, tags=["Tasks"])
def update_task_checklist(
    item_id: int,
    payload: TaskChecklistUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("aufgaben"))
):
    item = db.query(TaskChecklistItem).filter(TaskChecklistItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Чек-лист не найден")
    task = db.query(Task).filter(Task.id == item.task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    _assert_task_access(task, current_user)

    if payload.title is not None:
        item.title = payload.title
    if payload.is_completed is not None:
        item.is_completed = payload.is_completed

    safe_commit(db, item)

    background_tasks.add_task(broadcaster.publish_event, "tasks", _task_event("updated", item.task_id))
    return item

@router.delete("/tasks/checklists/{item_id}", tags=["Tasks"])
def delete_task_checklist(
    item_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_module("aufgaben"))
):
    item = db.query(TaskChecklistItem).filter(TaskChecklistItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Чек-лист не найден")
    task = db.query(Task).filter(Task.id == item.task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    _assert_task_access(task, current_user)

    task_id = item.task_id
    db.delete(item)
    safe_commit(db)

    background_tasks.add_task(broadcaster.publish_event, "tasks", _task_event("updated", task_id))
    return {"status": 200, "message": "Чек-лист удален"}
