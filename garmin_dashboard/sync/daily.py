import json
import logging
from typing import Any

from garmin_dashboard.db import ConnectionLike

logger = logging.getLogger(__name__)


def sync_day(conn: ConnectionLike, user_id: int, client: Any, day: str) -> bool:
    """Fetch and store one calendar day. Returns True if anything was written."""
    from garmin_dashboard.sync import _upsert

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
    return True
