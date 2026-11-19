"""Intraday tier: minute-level series for the last few days.

Four Garmin calls per day yield five series — the stress payload carries the
body battery intraday array (measured 2026-07-30: get_body_battery itself
returns only ~6 summary points per day, and get_body_battery_events is an
event list, so neither is called; same dedup precedent as intensity minutes).

Offsets are seconds from LOCAL midnight, computed against each payload's own
startTimestampGMT (which is local midnight expressed in GMT). Negative sensor
values (-1/-2, off-wrist) are stored as NULL so charts render gaps.
"""

import json
import logging
from datetime import UTC, datetime, timedelta
from datetime import date as date_type

from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync.common import guarded, upsert
from garmin_dashboard.sync.source import GarminSource, Payload

logger = logging.getLogger(__name__)


def retention_cutoff(retention_days: int, today: date_type | None = None) -> str:
    """ISO-date string of the oldest day still inside the retention window.

    With retention_days=7 and today=2026-07-30, the cutoff is 2026-07-24
    (today - 6 days): days [24, 25, 26, 27, 28, 29, 30] are retained.
    Any date *before* the cutoff is aged out.
    """
    _today = today or datetime.now().astimezone().date()
    return (_today - timedelta(days=retention_days - 1)).isoformat()


def _epoch_ms(iso_gmt: str) -> int:
    return int(datetime.fromisoformat(iso_gmt).replace(tzinfo=UTC).timestamp() * 1000)


Points = list[tuple[int, float | None]]


def parse_series(payload: Payload, key: str, value_index: int = 1) -> Points | None:
    """One intraday series out of a day's payload, or None when the payload
    is not a day of data (a failed call, or no startTimestampGMT anchor).

    A day with the anchor but no values is [] — "fetched, nothing there" must
    stay distinguishable from "never fetched".
    """
    if not isinstance(payload, dict) or not payload.get("startTimestampGMT"):
        return None
    return _normalise(payload["startTimestampGMT"], payload.get(key), value_index)


def _normalise(start_gmt: str, rows: Payload, value_index: int = 1) -> Points:
    """[epoch_ms, ..., value, ...] pairs -> (offset_seconds, value) tuples.

    Values below zero are Garmin's off-wrist markers, stored as NULL. A None
    rows argument (Garmin's "no data" for the day) yields an empty list.
    """
    start_ms = _epoch_ms(start_gmt)
    points: Points = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, list) or len(row) <= value_index:
            continue
        if not isinstance(row[0], (int, float)):
            continue
        offset = (int(row[0]) - start_ms) // 1000
        if offset < 0:
            continue
        value = row[value_index]
        if isinstance(value, (int, float)) and value < 0:
            value = None
        points.append((int(offset), value))
    return points


def _store(
    conn: ConnectionLike,
    user_id: int,
    day: str,
    series: str,
    points: Points,
    payload: Payload,
) -> None:
    conn.execute(
        "DELETE FROM intraday_point WHERE user_id = ? AND date = ? AND series = ?",
        (user_id, day, series),
    )
    conn.executemany(
        "INSERT INTO intraday_point (user_id, date, series, offset_seconds, value)"
        " VALUES (?, ?, ?, ?, ?)",
        [(user_id, day, series, offset, value) for offset, value in points],
    )
    upsert(
        conn,
        "intraday_day",
        ["user_id", "date", "series"],
        {
            "user_id": user_id,
            "date": day,
            "series": series,
            "point_count": len(points),
            "raw_json": json.dumps(payload) if payload is not None else None,
        },
    )


def sync_day(
    conn: ConnectionLike, user_id: int, client: GarminSource, day: str
) -> bool:
    """Fetch and store one day's intraday series. Returns True if any series
    landed. Each endpoint is guarded: SpO2 failing must not cost heart rate."""
    wrote = False

    hr = guarded(client.get_heart_rates, day)
    points = parse_series(hr, "heartRateValues")
    if points is not None:
        _store(conn, user_id, day, "heart_rate", points, hr)
        wrote = True

    stress = guarded(client.get_stress_data, day)
    points = parse_series(stress, "stressValuesArray")
    if points is not None:
        _store(conn, user_id, day, "stress", points, stress)
        # Body battery rides in the stress payload: [ts, status, level, version].
        # raw_json stays NULL here — the source payload is on the stress row.
        battery = parse_series(stress, "bodyBatteryValuesArray", value_index=2)
        _store(conn, user_id, day, "body_battery", battery or [], None)
        wrote = True

    spo2 = guarded(client.get_spo2_data, day)
    points = parse_series(spo2, "spO2HourlyAverages")
    if points is not None:
        _store(conn, user_id, day, "spo2", points, spo2)
        wrote = True

    resp = guarded(client.get_respiration_data, day)
    points = parse_series(resp, "respirationValuesArray")
    if points is not None:
        _store(conn, user_id, day, "respiration", points, resp)
        wrote = True

    return wrote


def sync_intraday(
    conn: ConnectionLike,
    user_id: int,
    client: GarminSource,
    day_list: list[str],
    retention_days: int,
    today: date_type | None = None,
) -> int:
    """Sync intraday for the retention window only. A 365-day backfill must not
    make 4 calls for each of 358 days the next prune would delete."""
    cutoff = retention_cutoff(retention_days, today)
    synced = 0
    for day in day_list:
        if day < cutoff:
            continue
        try:
            if sync_day(conn, user_id, client, day):
                synced += 1
        except Exception as exc:
            logger.warning(
                "intraday sync failed for user %s on %s: %s",
                user_id,
                day,
                exc,
                exc_info=True,
            )
    return synced


def prune(
    conn: ConnectionLike,
    user_id: int,
    retention_days: int,
    today: date_type | None = None,
) -> int:
    """Delete points AND ledger rows older than the cutoff. The absent ledger
    row is what tells the day page "aged out" within the API's cutoff check."""
    cutoff = retention_cutoff(retention_days, today)
    cursor = conn.execute(
        "DELETE FROM intraday_point WHERE user_id = ? AND date < ?",
        (user_id, cutoff),
    )
    conn.execute(
        "DELETE FROM intraday_day WHERE user_id = ? AND date < ?",
        (user_id, cutoff),
    )
    return cursor.rowcount
