import json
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


def _sync_day(conn: ConnectionLike, user_id: int, client: Any, day: str) -> None:
    stats = client.get_stats_and_body(day) or {}
    _upsert(
        conn,
        "daily_summary",
        ["user_id", "date"],
        {
            "user_id": user_id,
            "date": day,
            "steps": stats.get("totalSteps"),
            "step_goal": stats.get("dailyStepGoal"),
            "distance_m": stats.get("totalDistanceMeters"),
            "calories": stats.get("totalKilocalories"),
            "active_minutes": (stats.get("highlyActiveSeconds") or 0) // 60 or None,
            "floors_climbed": stats.get("floorsAscended"),
            "resting_hr": stats.get("restingHeartRate"),
            "min_hr": stats.get("minHeartRate"),
            "max_hr": stats.get("maxHeartRate"),
            "avg_stress": stats.get("averageStressLevel"),
            "body_battery_high": stats.get("bodyBatteryHighestValue"),
            "body_battery_low": stats.get("bodyBatteryLowestValue"),
            "body_battery_current": stats.get("bodyBatteryMostRecentValue"),
            "raw_json": json.dumps(stats),
        },
    )

    sleep_payload = client.get_sleep_data(day) or {}
    dto = sleep_payload.get("dailySleepDTO") or {}
    if dto.get("sleepTimeSeconds") is not None:
        scores = dto.get("sleepScores") or {}
        overall = (scores.get("overall") or {}).get("value")
        _upsert(
            conn,
            "sleep",
            ["user_id", "date"],
            {
                "user_id": user_id,
                "date": day,
                "total_seconds": dto.get("sleepTimeSeconds"),
                "deep_seconds": dto.get("deepSleepSeconds"),
                "light_seconds": dto.get("lightSleepSeconds"),
                "rem_seconds": dto.get("remSleepSeconds"),
                "awake_seconds": dto.get("awakeSleepSeconds"),
                "sleep_score": overall,
                "resting_hr": sleep_payload.get("restingHeartRate"),
                "avg_respiration": dto.get("averageRespirationValue"),
                "raw_json": json.dumps(sleep_payload),
            },
        )

    body = client.get_body_composition(day) or {}
    for entry in body.get("dateWeightList") or []:
        _upsert(
            conn,
            "body_comp",
            ["user_id", "date"],
            {
                "user_id": user_id,
                "date": entry.get("calendarDate") or day,
                "weight_g": entry.get("weight"),
                "bmi": entry.get("bmi"),
                "body_fat_pct": entry.get("bodyFat"),
                "body_water_pct": entry.get("bodyWater"),
                "muscle_mass_g": entry.get("muscleMass"),
                "bone_mass_g": entry.get("boneMass"),
                "raw_json": json.dumps(entry),
            },
        )


def _sync_activities(
    conn: ConnectionLike, user_id: int, client: Any, days: list[str]
) -> int:
    activities = client.get_activities_by_date(days[0], days[-1]) or []
    for item in activities:
        start = item.get("startTimeLocal") or ""
        _upsert(
            conn,
            "activities",
            ["user_id", "activity_id"],
            {
                "user_id": user_id,
                "activity_id": str(item.get("activityId")),
                "date": start[:10] or days[-1],
                "start_time_local": start or None,
                "activity_type": (item.get("activityType") or {}).get("typeKey"),
                "name": item.get("activityName"),
                "duration_seconds": item.get("duration"),
                "distance_m": item.get("distance"),
                "calories": item.get("calories"),
                "avg_hr": item.get("averageHR"),
                "max_hr": item.get("maxHR"),
                "avg_speed_mps": item.get("averageSpeed"),
                "elevation_gain_m": item.get("elevationGain"),
                "training_load": item.get("activityTrainingLoad"),
                "raw_json": json.dumps(item),
            },
        )
    return len(activities)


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
            _sync_day(conn, user_id, client, day)
            result.days += 1
        except Exception as exc:
            logger.warning(
                "sync failed for user %s on %s: %s", user_id, day, exc, exc_info=True
            )

    try:
        result.activities = _sync_activities(conn, user_id, client, day_list)
    except Exception as exc:
        logger.warning(
            "activity sync failed for user %s: %s", user_id, exc, exc_info=True
        )

    conn.execute(
        "UPDATE users SET last_sync_at = datetime('now'), last_sync_error = NULL,"
        " garmin_status = 'ok' WHERE id = ?",
        (user_id,),
    )
    return result


def sync_all(conn: ConnectionLike, settings: Settings) -> list[SyncResult]:
    rows = conn.execute("SELECT id FROM users WHERE garmin_linked = 1").fetchall()
    results = []
    for row in rows:
        user_id = int(row["id"])
        try:
            results.append(sync_user(conn, settings, user_id, days=7))
        except Exception as exc:
            logger.exception("sync_all failed for user %s", user_id)
            conn.execute(
                "UPDATE users SET last_sync_error = ? WHERE id = ?", (str(exc), user_id)
            )
            results.append(SyncResult(user_id=user_id, error=str(exc)))
    return results
