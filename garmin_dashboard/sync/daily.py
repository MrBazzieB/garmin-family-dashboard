import json
import logging
from typing import Any

from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync.common import guarded, upsert
from garmin_dashboard.sync.source import GarminSource

logger = logging.getLogger(__name__)


def sync_day(
    conn: ConnectionLike, user_id: int, client: GarminSource, day: str
) -> bool:
    """Fetch and store one calendar day.

    Each endpoint is guarded individually: HRV returning a 500 must not cost
    this day its step count. Returns True only if the primary stats payload
    (get_stats_and_body) was fetched — that is the "day completed" signal.
    Sleep and performance data write when available regardless.
    """
    wrote = False

    stats = guarded(client, "get_stats_and_body", day)
    if stats is not None:
        upsert(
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
        wrote = True

    sleep_payload = guarded(client, "get_sleep_data", day)
    if sleep_payload is not None:
        dto = sleep_payload.get("dailySleepDTO") or {}
        if dto.get("sleepTimeSeconds") is not None:
            scores = dto.get("sleepScores") or {}
            overall = (scores.get("overall") or {}).get("value")
            upsert(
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

    # get_body_composition is a range endpoint — it lives in sync_ranges now.

    _sync_performance_day(conn, user_id, client, day, stats or {})
    # A day counts only when the primary stats payload was fetched. Sleep and
    # performance data write when available regardless, but a day without steps
    # is not a complete sync (most likely the device hadn't uploaded yet).
    return wrote


def _sync_performance_day(
    conn: ConnectionLike,
    user_id: int,
    client: GarminSource,
    day: str,
    stats: dict[str, Any],
) -> bool:
    """Write one performance_daily row from the per-day performance endpoints.

    Only writes if at least one endpoint returned something, so a day Garmin
    knows nothing about does not get a row of all-NULLs.
    """
    values: dict[str, Any] = {"user_id": user_id, "date": day}
    raw: dict[str, Any] = {}

    # get_training_readiness returns a list; the first element is the day's row.
    readiness_list = guarded(client, "get_training_readiness", day)
    readiness = (readiness_list or [{}])[0] if readiness_list else {}
    if readiness:
        values |= {
            "readiness_score": readiness.get("score"),
            "readiness_level": readiness.get("level"),
            "readiness_feedback": readiness.get("feedbackShort"),
            "readiness_sleep_score": readiness.get("sleepScore"),
            "readiness_recovery_time": readiness.get("recoveryTime"),
            "readiness_acute_load": readiness.get("acuteLoad"),
        }
        raw["training_readiness"] = readiness

    hrv = guarded(client, "get_hrv_data", day) or {}
    summary = hrv.get("hrvSummary") or {}
    if summary:
        values |= {
            "hrv_last_night_avg": summary.get("lastNightAvg"),
            "hrv_weekly_avg": summary.get("weeklyAvg"),
            "hrv_last_night_5min_high": summary.get("lastNight5MinHigh"),
            "hrv_status": summary.get("status"),
        }
        raw["hrv_summary"] = summary

    # Sparse by design: Garmin recomputes VO2 max only after a qualifying
    # outdoor GPS activity with heart rate. An empty list means "no reading
    # today", never "carry yesterday's forward".
    # garminconnect annotates this -> dict but the live payload is a list, so
    # trust neither: a dict raises KeyError: 0 and a [None] raises
    # AttributeError, both outside guarded() and both costing the day its whole
    # performance row via the per-day handler in sync_user.
    metrics = guarded(client, "get_max_metrics", day) or []
    first = metrics[0] if isinstance(metrics, list) and metrics else None
    generic = (first.get("generic") or {}) if isinstance(first, dict) else {}
    if generic.get("vo2MaxPreciseValue") is not None:
        values["vo2_max"] = generic["vo2MaxPreciseValue"]
        raw["max_metrics"] = generic

    # Already in the stats_and_body payload — no extra request.
    if stats:
        values |= {
            "moderate_intensity_minutes": stats.get("moderateIntensityMinutes"),
            "vigorous_intensity_minutes": stats.get("vigorousIntensityMinutes"),
            "intensity_minutes_goal": stats.get("intensityMinutesGoal"),
        }

    if len(values) == 2:  # user_id + date only: nothing to store
        return False
    values["raw_json"] = json.dumps(raw)
    upsert(conn, "performance_daily", ["user_id", "date"], values)
    return True
