import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler()

def start_scheduler():
    from app.worker.jobs.cleanup import cleanup_old_vacations, cleanup_tokens
    from app.worker.jobs.task_deadlines import check_task_deadlines
    from app.worker.jobs.vehicle_tuv import check_tuv_reminders
    
    # 1. Check deadlines every 15 minutes
    scheduler.add_job(
        check_task_deadlines,
        trigger=IntervalTrigger(minutes=15),
        id="check_task_deadlines",
        replace_existing=True
    )
    
    # 2. Check TÜV/SP reminders daily at 07:00
    scheduler.add_job(
        check_tuv_reminders,
        trigger=CronTrigger(hour=7, minute=0),
        id="check_tuv_reminders",
        replace_existing=True
    )
    
    # 3. Cleanup expired tokens hourly
    scheduler.add_job(
        cleanup_tokens,
        trigger=IntervalTrigger(hours=1),
        id="cleanup_tokens",
        replace_existing=True
    )
    
    # 4. Cleanup old vacations daily at 03:00
    scheduler.add_job(
        cleanup_old_vacations,
        trigger=CronTrigger(hour=3, minute=0),
        id="cleanup_old_vacations",
        replace_existing=True
    )

    scheduler.start()
    logger.info("Background job scheduler started successfully.")

def shutdown_scheduler():
    scheduler.shutdown()
    logger.info("Background job scheduler shut down successfully.")
