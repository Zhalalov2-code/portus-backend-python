
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import get_current_admin, get_current_subject, get_current_user
from app.models.notification import Notification
from app.schemas.notification import (
    NotificationCreate,
    NotificationOut,
    NotificationsPage,
)

router = APIRouter()

@router.get("/notifications", response_model=NotificationsPage, tags=["Notifications"])
def get_my_notifications(
    unread: bool | None = None,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    """
    Notifications of the current user, newest first, plus the unread badge count.

    The notifications table only supports staff (user_id is NOT NULL) — drivers
    are reached by Expo push instead and have no in-app inbox.
    """
    if subject["type"] != "user":
        return NotificationsPage(data=[], unread_count=0)

    user_id = subject["data"]["id"]
    query = db.query(Notification).filter(Notification.user_id == user_id)
    if unread:
        query = query.filter(Notification.is_read == 0)

    # created_at only has second precision, so id breaks ties — otherwise
    # notifications from the same second come back in arbitrary order.
    rows = query.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(50).all()
    unread_count = (
        db.query(func.count(Notification.id))
        .filter(Notification.user_id == user_id, Notification.is_read == 0)
        .scalar()
    ) or 0

    return NotificationsPage(data=rows, unread_count=unread_count)

@router.post("/notifications", response_model=NotificationOut, status_code=201, tags=["Notifications"])
def create_notification(
    payload: NotificationCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin),
):
    """
    Create a new in-app notification for a staff user.
    Restricted to admin/owner — regular staff must not inject inbox items for others.
    System jobs use the notifier service directly.
    """
    notification = Notification(**payload.model_dump())
    db.add(notification)
    safe_commit(db, notification)
    return notification

@router.post("/notifications/read-all", tags=["Notifications"])
def mark_all_as_read(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Mark every unread notification of the current user as read.
    """
    updated = (
        db.query(Notification)
        .filter(Notification.user_id == current_user["id"], Notification.is_read == 0)
        .update({Notification.is_read: 1}, synchronize_session=False)
    )
    safe_commit(db)
    return {"status": 200, "message": "Уведомления отмечены как прочитанные", "updated": updated}

@router.delete("/notifications/clear", tags=["Notifications"])
def clear_notifications(
    read_only: bool = False,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Delete the current user's notifications. With `read_only=true` the unread
    ones are kept, so nothing is lost by accident.

    Declared before /notifications/{id} so "clear" isn't parsed as an id.
    """
    query = db.query(Notification).filter(Notification.user_id == current_user["id"])
    if read_only:
        query = query.filter(Notification.is_read == 1)

    deleted = query.delete(synchronize_session=False)
    safe_commit(db)
    return {"status": 200, "message": "Уведомления удалены", "deleted": deleted}

@router.delete("/notifications/{notification_id}", tags=["Notifications"])
def delete_notification(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Delete a single notification. Only the recipient may delete it.
    """
    notification = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Уведомление не найдено")

    if notification.user_id != current_user["id"]:
        raise HTTPException(status_code=403, detail="Доступ запрещен")

    db.delete(notification)
    safe_commit(db)
    return {"status": 200, "message": "Уведомление удалено"}

@router.put("/notifications/{notification_id}/read", response_model=NotificationOut, tags=["Notifications"])
def mark_as_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Mark a notification as read. Only the recipient may mark it read.
    """
    notification = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Уведомление не найдено")

    if notification.user_id != current_user["id"]:
        raise HTTPException(status_code=403, detail="Доступ запрещен")

    notification.is_read = 1
    safe_commit(db, notification)
    return notification
