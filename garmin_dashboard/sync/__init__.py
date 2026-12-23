import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from garmin_dashboard import auth, garmin_client, windows
from garmin_dashboard.config import Settings
from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync import (
    activity,
    daily,
    gear,
    intraday,
    progress,
    races,
    snapshot,
    track,
)
from garmin_dashboard.sync.common import guarded
from garmin_dashboard.sync.common import upsert as _upsert
from garmin_dashboard.sync.progress import Cancelled, Progress
from garmin_dashboard.sync.source import GarminSource

logger = logging.getLogger(__name__)


@dataclass
class SyncResult:
    user_id: int
    days: int = 0
    activities: int = 0
    details: int = 0
    intraday: int = 0
    tracks: int = 0
    # Another sync for this user was already running, so this one did nothing.
    skipped: bool = False
    error: str | None = None


# Days before the last sync that a catch-up reads again: that day was still
# going, and a watch can upload the evening before late.
REREAD_DAYS = 2


def days_needed(
    settings: Settings, last_sync_at: str | None, at_least: int, today: date
) -> int:
    """How far back a sync must go to leave no hole: to the last sync, however
    long ago (a server switched off for a month), and through the whole
    backfill when no sync has ever finished. A sync of only the last few days
    would move last_sync_at forward and hide the gap for good."""
    most = max(at_least, settings.backfill_days)
    if last_sync_at is None:
        return most
    last = datetime.fromisoformat(last_sync_at).replace(tzinfo=UTC).astimezone()
    return min(max(at_least, (today - last.date()).days + REREAD_DAYS), most)


def dates_to_sync(days: int, today: date | None = None) -> list[str]:
    today = today or windows.today()
    return [
        (today - timedelta(days=offset)).isoformat()
        for offset in range(days - 1, -1, -1)
    ]


__all__ = [
    "GarminSource",
    "Progress",
    "SyncResult",
    "_upsert",
    "activity",
    "daily",
    "dates_to_sync",
    "days_needed",
    "gear",
    "guarded",
    "intraday",
    "progress",
    "races",
    "record_failure",
    "snapshot",
    "sync_all",
    "sync_user",
    "track",
]


def sync_user(
    conn: ConnectionLike,
    settings: Settings,
    user_id: int,
    days: int | None = None,
    client: GarminSource | None = None,
    today: date | None = None,
    claimed: Progress | None = None,
) -> SyncResult:
    """Sync one user, unless a sync for them is already running.

    `claimed` is the progress.claim() of a caller that had to answer "started"
    before this ran; it is released here either way.
    """
    tracker = claimed or progress.claim(settings.db_path, user_id)
    if tracker is None:
        return SyncResult(user_id=user_id, skipped=True)
    try:
        return _sync_claimed(conn, settings, user_id, days, client, today, tracker)
    except Cancelled:
        return SyncResult(user_id=user_id, skipped=True)
    finally:
        progress.release(settings.db_path, user_id, tracker)
        # garminconnect saves refreshed tokens as it goes, so a sync that
        # outlived its account may have written them back.
        if auth.get_user(conn, user_id) is None:
            garmin_client.forget_tokens(settings.tokens_dir, user_id)


def _sync_claimed(
    conn: ConnectionLike,
    settings: Settings,
    user_id: int,
    days: int | None,
    client: GarminSource | None,
    today: date | None,
    tracker: Progress,
) -> SyncResult:
    """Sync one user, tier by tier.

    guarded() absorbs a failed endpoint inside each tier. What escapes a tier
    is either an auth failure — the tokens are dead, so the sync stops and the
    user is asked to relink — or a bug. A bug costs only its own tier (or day)
    but is reported: last_sync_error and result.error carry it, and
    garmin_status is 'sync_error' rather than a false 'ok'.

    The clock is read once, here: every tier sees the same `today`, so a sync
    running across midnight cannot fetch one window and prune another.
    """
    days = days or settings.backfill_days
    today = today or windows.today()
    result = SyncResult(user_id=user_id)
    if client is None and settings.garmin_source is not None:
        client = settings.garmin_source(user_id)
    if client is None:
        try:
            client = garmin_client.load_client(settings.tokens_dir, user_id)
        except garmin_client.TokenExpiredError as exc:
            _mark_token_expired(conn, user_id, str(exc))
            result.error = str(exc)
            return result

    failures: list[str] = []
    try:
        _sync_tiers(
            conn, settings, user_id, client, days, today, result, failures, tracker
        )
    except garmin_client.AUTH_ERRORS as exc:
        message = f"Garmin rejected the stored tokens: {exc}"
        _mark_token_expired(conn, user_id, message)
        result.error = message
        return result

    if failures:
        more = f" (and {len(failures) - 1} more)" if len(failures) > 1 else ""
        result.error = failures[0] + more
        conn.execute(
            "UPDATE users SET last_sync_at = datetime('now'), last_sync_error = ?,"
            " garmin_status = 'sync_error' WHERE id = ?",
            (result.error, user_id),
        )
    else:
        conn.execute(
            "UPDATE users SET last_sync_at = datetime('now'), last_sync_error = NULL,"
            " garmin_status = 'ok' WHERE id = ?",
            (user_id,),
        )
    return result


def _mark_token_expired(conn: ConnectionLike, user_id: int, message: str) -> None:
    conn.execute(
        "UPDATE users SET garmin_status = 'token_expired', last_sync_error = ?"
        " WHERE id = ?",
        (message, user_id),
    )


def _sync_tiers(
    conn: ConnectionLike,
    settings: Settings,
    user_id: int,
    client: GarminSource,
    days: int,
    today: date,
    result: SyncResult,
    failures: list[str],
    tracker: Progress,
) -> None:
    """What the dashboard shows first is fetched first: a year of history takes
    the better part of an hour, and the page fills in while it runs. So one
    call for the activity list, then days newest first, and the per-activity
    calls (seven each) last."""

    def tier[**P, R](
        label: str, default: R, step: Callable[P, R], *args: P.args, **kwargs: P.kwargs
    ) -> R:
        """Run one step, recording a bug in `failures` so the rest still run.
        Auth failures and a cancellation are not caught here: they end the
        whole sync."""
        try:
            return step(*args, **kwargs)
        except (*garmin_client.AUTH_ERRORS, Cancelled):
            raise
        except Exception as exc:
            logger.exception("%s failed for user %s", label, user_id)
            failures.append(f"{label} failed: {type(exc).__name__}: {exc}")
            return default

    retention = settings.intraday_retention_days
    day_list = dates_to_sync(days, today)
    tracker.begin("activities")
    result.activities = tier(
        "activity sync", 0, activity.sync_activities, conn, user_id, client, day_list
    )
    tracker.begin("days", len(day_list))
    for day in reversed(day_list):
        if tier(
            f"daily sync for {day}", False, daily.sync_day, conn, user_id, client, day
        ):
            result.days += 1
        tracker.step()
    tracker.begin("fitness")
    tier("range sync", None, snapshot.sync_ranges, conn, user_id, client, day_list)
    tier(
        "snapshot sync",
        None,
        snapshot.sync_snapshot,
        conn,
        user_id,
        client,
        today.isoformat(),
    )
    tier("race sync", 0, races.sync_races, conn, user_id, client)
    tracker.begin("intraday")
    result.intraday = tier(
        "intraday sync",
        0,
        intraday.sync_intraday,
        conn,
        user_id,
        client,
        day_list,
        retention,
        today,
    )
    tier("intraday prune", 0, intraday.prune, conn, user_id, retention, today)
    result.details = tier(
        "activity detail sync",
        0,
        activity.sync_activity_details,
        conn,
        user_id,
        client,
        tracker,
    )
    result.tracks = tier(
        "activity track sync", 0, track.sync_tracks, conn, user_id, client, tracker
    )


def record_failure(conn: ConnectionLike, user_id: int, exc: Exception) -> None:
    """A sync that raised instead of reporting: a bug, or a locked database."""
    conn.execute(
        "UPDATE users SET last_sync_error = ?, garmin_status = 'sync_error'"
        " WHERE id = ?",
        (str(exc), user_id),
    )


def sync_all(
    conn: ConnectionLike, settings: Settings, days: int = 7
) -> list[SyncResult]:
    """Sync every linked user. Defaults to 7 days — the scheduled daily run only
    needs to catch up recent days, and a 365-day window every morning would cost
    thousands of Garmin calls to rewrite rows that never change. Backfills pass
    an explicit larger window from the CLI, and days_needed() widens it for a
    user with a gap to fill.
    """
    rows = conn.execute(
        "SELECT id, last_sync_at FROM users WHERE garmin_linked = 1"
    ).fetchall()
    results = []
    for row in rows:
        user_id = int(row["id"])
        try:
            window = days_needed(settings, row["last_sync_at"], days, windows.today())
            results.append(sync_user(conn, settings, user_id, days=window))
        except Exception as exc:
            logger.exception("sync_all failed for user %s", user_id)
            record_failure(conn, user_id, exc)
            results.append(SyncResult(user_id=user_id, error=str(exc)))
    try:
        conn.execute("VACUUM")
        # VACUUM writes the whole database through the WAL, which SQLite then
        # keeps at that size; hand the disk space back.
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    except Exception as exc:
        logger.warning("post-sync VACUUM failed: %s", exc, exc_info=True)
    return results
