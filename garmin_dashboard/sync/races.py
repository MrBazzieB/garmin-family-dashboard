"""Upcoming races, mirrored read-only from Garmin's calendar service.

garminconnect 0.3.6 has no named getter for races; the data lives at
/calendar-service/events, reached through the library's public connectapi()
passthrough (same error translation as the named getters — verified live
2026-08-01). The bare call returns upcoming events only; past races are
deliberately out of scope per the 2026-08-01 spec.
"""

import logging
from datetime import date as date_type
from typing import Any

from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync.common import guarded
from garmin_dashboard.sync.source import GarminSource

logger = logging.getLogger(__name__)

EVENTS_PATH = "/calendar-service/events"


def sync_races(conn: ConnectionLike, user_id: int, client: GarminSource) -> int:
    """Mirror the user's upcoming races. Replace-all: Garmin's current list is
    the truth (races get added, cancelled, and pass into history upstream).
    A failed or non-list fetch leaves the previous list intact; [] is a real
    answer and clears it. Returns the number of rows written."""
    events = guarded(client, "connectapi", EVENTS_PATH)
    if events is None:
        return 0
    if not isinstance(events, list):
        logger.warning(
            "races payload for user %s is %s, not a list; keeping previous list",
            user_id,
            type(events).__name__,
        )
        return 0
    rows = []
    for event in events:
        parsed = _parse_event(event)
        if parsed is None:
            logger.warning(
                "skipping malformed race event for user %s: %r", user_id, event
            )
            continue
        rows.append((user_id, *parsed))
    if events and not rows:
        logger.warning(
            "all %d race events malformed for user %s; keeping previous list",
            len(events),
            user_id,
        )
        return 0
    # Connections are autocommit; delete + insert must be one transaction so a
    # mid-write failure can't leave a half-replaced list.
    conn.execute("BEGIN")
    try:
        conn.execute("DELETE FROM race_events WHERE user_id = ?", (user_id,))
        conn.executemany(
            "INSERT INTO race_events (user_id, event_id, name, date, location,"
            " event_type, target_value, target_unit)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return len(rows)


def _parse_event(event: Any) -> tuple | None:
    """id, name, and a parseable date are required; everything else degrades
    to NULL. Returns None for events that can't render or feed the coach."""
    if not isinstance(event, dict):
        return None
    event_id = event.get("id")
    name = event.get("eventName")
    date = event.get("date")
    if not isinstance(event_id, int) or not name or not isinstance(name, str):
        return None
    if not isinstance(date, str):
        return None
    date = date[:10]
    try:
        date_type.fromisoformat(date)
    except ValueError:
        return None
    target = event.get("completionTarget")
    if not isinstance(target, dict):
        target = {}
    target_value = target.get("value")
    if not isinstance(target_value, (int, float)):
        target_value = None
    target_unit = target.get("unit")
    if not isinstance(target_unit, str):
        target_unit = None
    location = event.get("location")
    if not isinstance(location, str):
        location = None
    event_type = event.get("eventType")
    if not isinstance(event_type, str):
        event_type = None
    return (event_id, name, date, location, event_type, target_value, target_unit)
