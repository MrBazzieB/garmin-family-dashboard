import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from garmin_dashboard import garmin_client
from garmin_dashboard.config import Settings
from garmin_dashboard.db import ConnectionLike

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
    # Garmin reports days in the wearer's local time, so "today" must be local.
    today = today or datetime.now().astimezone().date()
    return [
        (today - timedelta(days=offset)).isoformat()
        for offset in range(days - 1, -1, -1)
    ]


def _upsert(
    conn: ConnectionLike, table: str, keys: list[str], values: dict[str, Any]
) -> None:
    columns = list(values)
    placeholders = ", ".join("?" for _ in columns)
    updates = ", ".join(f"{c}=excluded.{c}" for c in columns if c not in keys)
    conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
        f" ON CONFLICT({', '.join(keys)}) DO UPDATE SET {updates},"
        " synced_at=datetime('now')",
        [values[c] for c in columns],
    )


def guarded(client: Any, method: str, *args: Any, **kwargs: Any) -> Any:
    """Run one Garmin endpoint call, absorbing its failure.

    Per-endpoint isolation: HRV returning a 500 must not cost that day its
    steps or sleep. Returns None on failure so callers can skip the write.
    The method is resolved by name inside the try so that a missing attribute
    on a test fake is also absorbed rather than propagating.
    """
    try:
        return getattr(client, method)(*args, **kwargs)
    except Exception as exc:
        logger.warning("endpoint %s failed: %s", method, exc, exc_info=True)
        return None


from garmin_dashboard.sync import activity, daily, intraday, races, snapshot

__all__ = [
    "SyncResult",
    "_upsert",
    "activity",
    "daily",
    "dates_to_sync",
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
    client: Any = None,
) -> SyncResult:
    days = days or settings.backfill_days
    result = SyncResult(user_id=user_id)
    if client is None:
        try:
            client = garmin_client.load_client(settings.tokens_dir, user_id)
        except garmin_client.TokenExpiredError as exc:
            conn.execute(
                "UPDATE users SET garmin_status = 'token_expired', last_sync_error = ?"
                " WHERE id = ?",
                (str(exc), user_id),
            )
            result.error = str(exc)
            return result

    day_list = dates_to_sync(days)
    for day in day_list:
        try:
            if daily.sync_day(conn, user_id, client, day):
                result.days += 1
        except Exception as exc:
            logger.warning(
                "sync failed for user %s on %s: %s", user_id, day, exc, exc_info=True
            )

    try:
        result.activities = activity.sync_activities(conn, user_id, client, day_list)
    except Exception as exc:
        logger.warning(
            "activity sync failed for user %s: %s", user_id, exc, exc_info=True
        )

    try:
        result.details = activity.sync_activity_details(conn, user_id, client)
    except Exception as exc:
        logger.warning(
            "activity detail sync failed for user %s: %s", user_id, exc, exc_info=True
        )

    try:
        snapshot.sync_ranges(conn, user_id, client, day_list)
    except Exception as exc:
        logger.warning("range sync failed for user %s: %s", user_id, exc, exc_info=True)

    try:
        snapshot.sync_snapshot(conn, user_id, client, day_list[-1])
    except Exception as exc:
        logger.warning(
            "snapshot sync failed for user %s: %s", user_id, exc, exc_info=True
        )

    try:
        result.intraday = intraday.sync_intraday(
            conn, user_id, client, day_list, settings.intraday_retention_days
        )
    except Exception as exc:
        logger.warning(
            "intraday sync failed for user %s: %s", user_id, exc, exc_info=True
        )

    try:
        intraday.prune(conn, user_id, settings.intraday_retention_days)
    except Exception as exc:
        logger.warning(
            "intraday prune failed for user %s: %s", user_id, exc, exc_info=True
        )

    try:
        races.sync_races(conn, user_id, client)
    except Exception as exc:
        logger.warning("race sync failed for user %s: %s", user_id, exc, exc_info=True)

    conn.execute(
        "UPDATE users SET last_sync_at = datetime('now'), last_sync_error = NULL,"
        " garmin_status = 'ok' WHERE id = ?",
        (user_id,),
    )
    return result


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
                "UPDATE users SET last_sync_error = ? WHERE id = ?", (str(exc), user_id)
            )
            results.append(SyncResult(user_id=user_id, error=str(exc)))
    try:
        conn.execute("VACUUM")
    except Exception as exc:
        logger.warning("post-sync VACUUM failed: %s", exc, exc_info=True)
    return results
