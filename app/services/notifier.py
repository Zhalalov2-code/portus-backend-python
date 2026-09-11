"""
Creating in-app notifications.

The `notifications` table only has a `user_id`, so these are for staff. Drivers
are reached through Expo push instead (see `expo_push`).
"""
import logging
from collections.abc import Iterable

from sqlalchemy.orm import Session

from app.core.database import safe_commit
from app.models.notification import Notification
from app.services.redis_broadcaster import broadcaster

logger = logging.getLogger("app.services.notifier")

def notify(
    db: Session,
    recipients: Iterable[int | None],
    *,
    type: str,
    message: str,
    task_id: int | None = None,
    vacation_id: int | None = None,
    exclude: int | None = None,
) -> int:
    """
    Store a notification for each recipient and tell the clients to refresh.

    `exclude` drops the person who triggered the event — nobody needs to be
    told about their own action. Returns how many were written.

    Never raises: a failed notification must not fail the request that caused it.
    """
    user_ids = {uid for uid in recipients if uid and uid != exclude}
    if not user_ids:
        return 0

    try:
        for user_id in sorted(user_ids):
            db.add(Notification(
                user_id=user_id,
                type=type,
                message=message,
                task_id=task_id,
                vacation_id=vacation_id,
            ))
        safe_commit(db)
    except Exception:
        logger.exception("Could not store notification (type=%s)", type)
        return 0

    # The dashboard listens for this and refetches the bell.
    broadcaster.publish_sync("notifications", {"event": "notification"})
    return len(user_ids)
