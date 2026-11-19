import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from garmin_dashboard import garmin_client, windows
from garmin_dashboard.config import Settings
from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync import activity, daily, gear, intraday, races, snapshot
from garmin_dashboard.sync.common import guarded
from garmin_dashboard.sync.common import upsert as _upsert
from garmin_dashboard.sync.source import GarminSource

logger = logging.getLogger(__name__)


@dataclass
class SyncResult:
    user_id: int
    days: int = 0
    activities: int = 0
    details: int = 0
    intraday: int = 0
    error: str | None = None


def dates_to_sync(days: int, today: date | None = None) -> list[str]:
    today = today or windows.today()
    return [
        (today - timedelta(days=offset)).isoformat()
        for offset in range(days - 1, -1, -1)
    ]


__all__ = [
    "GarminSource",
    "SyncResult",
    "_upsert",
    "activity",
    "daily",
    "dates_to_sync",
    "gear",
    "guarded",
    "intraday",
    "races",
    "snapshot",
    "sync_all",
    "sync_user",
]


def sync_user(
    conn: ConnectionLike,
    settings: Settings,
    user_id: int,
    days: int | None = None,
    client: GarminSource | None = None,
    today: date | None = None,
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
    if client is None:
        try:
            client = garmin_client.load_client(settings.tokens_dir, user_id)
        except garmin_client.TokenExpiredError as exc:
            _mark_token_expired(conn, user_id, str(exc))
            result.error = str(exc)
            return result

    failures: list[str] = []
    try:
        _sync_tiers(conn, settings, user_id, client, days, today, result, failures)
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
) -> None:
    def tier[**P, R](
        label: str, default: R, step: Callable[P, R], *args: P.args, **kwargs: P.kwargs
    ) -> R:
        """Run one step, recording a bug in `failures` so the rest still run.
        Auth failures are not caught here: they end the whole sync."""
        try:
            return step(*args, **kwargs)
        except garmin_client.AUTH_ERRORS:
            raise
        except Exception as exc:
            logger.exception("%s failed for user %s", label, user_id)
            failures.append(f"{label} failed: {type(exc).__name__}: {exc}")
            return default

    retention = settings.intraday_retention_days
    day_list = dates_to_sync(days, today)
    for day in day_list:
        if tier(
            f"daily sync for {day}", False, daily.sync_day, conn, user_id, client, day
        ):
            result.days += 1
    result.activities = tier(
        "activity sync", 0, activity.sync_activities, conn, user_id, client, day_list
    )
    result.details = tier(
        "activity detail sync", 0, activity.sync_activity_details, conn, user_id, client
    )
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
    tier("race sync", 0, races.sync_races, conn, user_id, client)


def sync_all(
    conn: ConnectionLike, settings: Settings, days: int = 7
) -> list[SyncResult]:
    """Sync every linked user. Defaults to 7 days — the scheduled daily run only
    needs to catch up recent days, and a 365-day window every morning would cost
    thousands of Garmin calls to rewrite rows that never change. Backfills pass
    an explicit larger window from the CLI.
    """
    rows = conn.execute("SELECT id FROM users WHERE garmin_linked = 1").fetchall()
    results = []
    for row in rows:
        user_id = int(row["id"])
        try:
            results.append(sync_user(conn, settings, user_id, days=days))
        except Exception as exc:
            logger.exception("sync_all failed for user %s", user_id)
            conn.execute(
                "UPDATE users SET last_sync_error = ?, garmin_status = 'sync_error'"
                " WHERE id = ?",
                (str(exc), user_id),
            )
            results.append(SyncResult(user_id=user_id, error=str(exc)))
    try:
        conn.execute("VACUUM")
    except Exception as exc:
        logger.warning("post-sync VACUUM failed: %s", exc, exc_info=True)
    return results
