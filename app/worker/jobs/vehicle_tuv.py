import logging
from calendar import monthrange
from datetime import date, datetime

from app.core.database import SessionLocal
from app.models.fahrer import Fahrer
from app.models.vehicle import Chassi, Lkw
from app.services.expo_push import send_expo_push

logger = logging.getLogger(__name__)

THRESHOLDS = [30, 14, 7, 3, 1, 0]

def _months_diff_days(value) -> int:
    """
    Days remaining until the end of the month the given date falls in.
    TÜV/SP validity is tracked per-month, so a vehicle stays valid through the
    last day of its recorded month. Accepts date/datetime or a 'YYYY-MM' string.
    """
    if not value:
        return None
    try:
        if isinstance(value, (datetime, date)):
            year, month = value.year, value.month
        else:
            year, month = map(int, str(value).split('-')[:2])
        _, last_day = monthrange(year, month)
        end_date = datetime(year, month, last_day, 23, 59, 59)
        diff = (end_date - datetime.now()).total_seconds() / 86400.0
        return int(diff)
    except (ValueError, TypeError) as e:
        logger.warning("Could not parse TÜV/SP date %r: %s", value, e)
        return None

def _should_notify(days: int) -> bool:
    if days is None:
        return False
    if days < 0:
        # Overdue - notify once a week (on Monday)
        return datetime.now().weekday() == 0
    return days in THRESHOLDS

async def check_tuv_reminders():
    db = SessionLocal()
    sent = 0
    try:
        # LKW
        lkws = db.query(Lkw).all()
        for v in lkws:
            for label, date_val in [("TÜV", v.tuf), ("SP", v.esp)]:
                days = _months_diff_days(date_val)
                if not _should_notify(days):
                    continue
                
                if days < 0:
                    body = f"{label} грузовика {v.lkw_nummer} просрочен"
                elif days == 0:
                    body = f"{label} грузовика {v.lkw_nummer} истекает сегодня"
                else:
                    body = f"{label} грузовика {v.lkw_nummer} истекает через {days} дн."
                
                driver = db.query(Fahrer).filter(Fahrer.lkw == v.lkw_nummer).first()
                if driver and driver.push_token:
                    await send_expo_push(driver.push_token, "Напоминание о сроке", body)
                    sent += 1

        # Chassi
        chassis = db.query(Chassi).all()
        for v in chassis:
            for label, date_val in [("TÜV", v.tuf), ("SP", v.esp)]:
                days = _months_diff_days(date_val)
                if not _should_notify(days):
                    continue
                
                if days < 0:
                    body = f"{label} прицепа {v.chassi_nummer} просрочен"
                elif days == 0:
                    body = f"{label} прицепа {v.chassi_nummer} истекает сегодня"
                else:
                    body = f"{label} прицепа {v.chassi_nummer} истекает через {days} дн."
                
                driver = db.query(Fahrer).filter(Fahrer.chassi == v.chassi_nummer).first()
                if driver and driver.push_token:
                    await send_expo_push(driver.push_token, "Напоминание о сроке", body)
                    sent += 1

        logger.info(f"TÜV/SP reminders sent: {sent}")
    except Exception as e:
        logger.error(f"Error checking TÜV/SP reminders: {e}")
    finally:
        db.close()
