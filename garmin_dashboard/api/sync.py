"""Manual sync. It runs in the background and is polled: a week's sync can
outlast a proxy's timeout (CloudFront gives up at 60 s), and a year's takes the
better part of an hour."""

import logging
import sqlite3
from datetime import UTC, date, datetime, timedelta
from threading import Thread
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from garmin_dashboard import auth
from garmin_dashboard.api.deps import Now
from garmin_dashboard.sync import (
    Progress,
    days_needed,
    progress,
    record_failure,
    sync_user,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["sync"])

MANUAL_DAYS = 7
REFRESH_DAYS = 2


class SyncStatus(BaseModel):
    running: bool
    # What is being fetched now, and how much of it is done (total 0: not
    # countable). Null when nothing is running.
    stage: str | None
    done: int
    total: int
    last_sync_at: str | None
    last_sync_error: str | None


def sync_status(app: Any, user: sqlite3.Row) -> SyncStatus:
    current = progress.running(app.state.settings.db_path, int(user["id"]))
    return SyncStatus(
        running=current is not None,
        stage=current.stage if current else None,
        done=current.done if current else 0,
        total=current.total if current else 0,
        last_sync_at=user["last_sync_at"],
        last_sync_error=user["last_sync_error"],
    )


def start_sync(app: Any, user: sqlite3.Row, at_least: int, today: date) -> None:
    """Sync in a thread of its own, going back at least `at_least` days. Not a
    BackgroundTask: those run one after another, so one person's long first
    sync, or an error in it, would hold up everyone started after them.

    The user is claimed before this returns, so the status is `running` from
    this response on. A sync already running is left to finish."""
    settings = app.state.settings
    user_id = int(user["id"])
    days = days_needed(settings, user["last_sync_at"], at_least, today)
    claimed = progress.claim(settings.db_path, user_id)
    if claimed is None:
        return
    try:
        Thread(target=_run, args=(app, user_id, days, claimed), daemon=True).start()
    except RuntimeError:  # out of threads
        progress.release(settings.db_path, user_id, claimed)
        raise


def _run(app: Any, user_id: int, days: int, claimed: Progress) -> None:
    conn, settings = app.state.conn, app.state.settings
    try:
        sync_user(conn, settings, user_id, days=days, claimed=claimed)
    except Exception as exc:
        logger.exception("sync failed for user %s", user_id)
        record_failure(conn, user_id, exc)
    finally:
        progress.release(settings.db_path, user_id, claimed)
        conn.close()


def refresh_if_stale(app: Any, user: sqlite3.Row, now: datetime) -> None:
    """Someone is about to look at this user's data: fetch it if it's old."""
    if _is_stale(user, app.state.settings.refresh_after_minutes, now):
        start_sync(app, user, REFRESH_DAYS, now.date())


def _is_stale(user: sqlite3.Row, after_minutes: int, now: datetime) -> bool:
    """Whether opening the dashboard should fetch. Never for an account whose
    tokens are missing or dead: that needs the user, not another attempt."""
    if after_minutes <= 0 or not user["garmin_linked"]:
        return False
    if user["garmin_status"] == "token_expired":
        return False
    if user["last_sync_at"] is None:
        return True
    last = datetime.fromisoformat(user["last_sync_at"]).replace(tzinfo=UTC)
    return now - last > timedelta(minutes=after_minutes)


@router.get("/sync", response_model=SyncStatus)
def read_sync(
    request: Request, user: Annotated[sqlite3.Row, Depends(auth.current_user)]
) -> SyncStatus:
    return sync_status(request.app, user)


@router.post("/sync", response_model=SyncStatus, status_code=202)
def manual_sync(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
    now: Now,
    only_if_stale: Annotated[bool, Query()] = False,
) -> SyncStatus:
    if only_if_stale:
        refresh_if_stale(request.app, user, now)
    else:
        start_sync(request.app, user, MANUAL_DAYS, now.date())
    return sync_status(request.app, user)
