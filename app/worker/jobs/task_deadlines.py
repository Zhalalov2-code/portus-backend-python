import logging
from datetime import datetime, timedelta

from app.core.database import SessionLocal, safe_commit
from app.models.task import Task
from app.services.notifier import notify

logger = logging.getLogger(__name__)

async def check_task_deadlines():
    db = SessionLocal()
    try:
        now = datetime.now()
        approaching_threshold = now + timedelta(hours=24)
        active_statuses = ['new', 'in_progress', 'clarification']
        
        # Approaching deadlines (within 24 hours)
        approaching_tasks = db.query(Task).filter(
            Task.due_date.isnot(None),
            Task.due_date >= now,
            Task.due_date <= approaching_threshold,
            Task.status.in_(active_statuses),
            Task.deadline_notified == False
        ).all()
        
        for task in approaching_tasks:
            message = f'Die Frist für die Aufgabe "{task.title}" läuft am {task.due_date} ab.'
            _notify_users(db, task, 'deadline_approaching', message)
            task.deadline_notified = True

        # Overdue deadlines
        overdue_tasks = db.query(Task).filter(
            Task.due_date.isnot(None),
            Task.due_date < now,
            Task.status.in_(active_statuses),
            Task.overdue_notified == False
        ).all()
        
        for task in overdue_tasks:
            message = f'Die Aufgabe "{task.title}" ist überfällig (Frist war {task.due_date}).'
            _notify_users(db, task, 'overdue', message)
            task.overdue_notified = True

        if approaching_tasks or overdue_tasks:
            safe_commit(db)

        logger.info(f"Task deadlines checked. Approaching: {len(approaching_tasks)}, Overdue: {len(overdue_tasks)}")

    except Exception as e:
        logger.error(f"Error checking task deadlines: {e}")
    finally:
        db.close()

def _notify_users(db, task, n_type: str, message: str):
    # Shared with the API so the bell refreshes here too, not just on the poll.
    notify(db, [task.assignee_id, task.creator_id], type=n_type, message=message, task_id=task.id)
