import logging

from apscheduler.schedulers.background import BackgroundScheduler

from garmin_dashboard.config import Settings
from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync import sync_all

logger = logging.getLogger(__name__)


def build_scheduler(conn: ConnectionLike, settings: Settings) -> BackgroundScheduler:
    scheduler = BackgroundScheduler()

    def job() -> None:
        logger.info("starting scheduled sync")
        for result in sync_all(conn, settings):
            if result.error:
                logger.warning(
                    "sync failed for user %s: %s", result.user_id, result.error
                )

    scheduler.add_job(job, "cron", hour=settings.sync_hour, minute=0, id="daily_sync")
    return scheduler
