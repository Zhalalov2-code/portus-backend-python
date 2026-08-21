import logging
from datetime import datetime, timedelta

from sqlalchemy import extract

from app.core.database import SessionLocal
from app.models.fahrer import FahrerRegAttempt
from app.models.token import AuthToken
from app.models.vacation import Vacation

logger = logging.getLogger(__name__)

async def cleanup_tokens():
    db = SessionLocal()
    try:
        now = datetime.now()
        # Delete expired tokens
        deleted_tokens = db.query(AuthToken).filter(AuthToken.expires_at < now).delete(synchronize_session=False)
        
        # Delete old reg attempts (> 2 hours)
        cutoff_attempts = now - timedelta(hours=2)
        deleted_attempts = db.query(FahrerRegAttempt).filter(FahrerRegAttempt.created_at < cutoff_attempts).delete(synchronize_session=False)
        
        db.commit()
        logger.info(f"Cleanup: {deleted_tokens} expired tokens deleted, {deleted_attempts} old registration attempts deleted.")
    except Exception as e:
        logger.error(f"Error cleaning up tokens: {e}")
        db.rollback()
    finally:
        db.close()

async def cleanup_old_vacations():
    db = SessionLocal()
    try:
        RETENTION_YEARS = 2
        current_year = datetime.now().year
        cutoff_year = current_year - RETENTION_YEARS

        # Delete vacations where the start year is <= cutoff_year
        deleted_vacations = db.query(Vacation).filter(
            extract('year', Vacation.start_date) <= cutoff_year
        ).delete(synchronize_session=False)

        db.commit()
        if deleted_vacations > 0:
            logger.info(f"Vacation cleanup: {deleted_vacations} entries from year(s) <= {cutoff_year} deleted.")
    except Exception as e:
        logger.error(f"Error cleaning up vacations: {e}")
        db.rollback()
    finally:
        db.close()
