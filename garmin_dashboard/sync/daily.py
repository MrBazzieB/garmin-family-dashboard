import json
import logging
from datetime import UTC, datetime
from typing import Any

from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync.common import as_dict, guarded, upsert
from garmin_dashboard.sync.source import GarminSource, Payload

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
    keys = ["user_id", "date"]

    stats = guarded(client.get_stats_and_body, day)
    summary = parse_daily_summary(day, stats)
    if summary is not None:
        upsert(conn, "daily_summary", keys, {"user_id": user_id} | summary)

    sleep = parse_sleep(day, guarded(client.get_sleep_data, day))
    if sleep is not None:
        upsert(conn, "sleep", keys, {"user_id": user_id} | sleep)

    # get_body_composition is a range endpoint — it lives in sync_ranges now.

    performance = parse_performance_day(
        day,
        readiness=guarded(client.get_training_readiness, day),
        hrv=guarded(client.get_hrv_data, day),
        max_metrics=guarded(client.get_max_metrics, day),
        stats=stats,
    )
    if performance is not None:
        upsert(conn, "performance_daily", keys, {"user_id": user_id} | performance)

    # A day counts only when the primary stats payload was fetched. Sleep and
    # performance data write when available regardless, but a day without steps
    # is not a complete sync (most likely the device hadn't uploaded yet).
    return summary is not None


def parse_daily_summary(day: str, stats: Payload) -> dict[str, Any] | None:
    if not isinstance(stats, dict):
        return None
    active_seconds = stats.get("highlyActiveSeconds")
    return {
        "date": day,
        "steps": stats.get("totalSteps"),
        "step_goal": stats.get("dailyStepGoal"),
        "distance_m": stats.get("totalDistanceMeters"),
        "calories": stats.get("totalKilocalories"),
        "active_minutes": (
            active_seconds // 60 or None
            if isinstance(active_seconds, (int, float))
            else None
        ),
        "floors_climbed": stats.get("floorsAscended"),
        "resting_hr": stats.get("restingHeartRate"),
        "min_hr": stats.get("minHeartRate"),
        "max_hr": stats.get("maxHeartRate"),
        "avg_stress": stats.get("averageStressLevel"),
        "body_battery_high": stats.get("bodyBatteryHighestValue"),
        "body_battery_low": stats.get("bodyBatteryLowestValue"),
        "body_battery_current": stats.get("bodyBatteryMostRecentValue"),
        "raw_json": json.dumps(stats),
    }


def _wall_clock(local_ms: Any) -> str | None:
    """Garmin's *TimestampLocal: epoch milliseconds that read as the wearer's
    clock when rendered as UTC."""
    if not isinstance(local_ms, (int, float)):
        return None
    return f"{datetime.fromtimestamp(local_ms / 1000, UTC):%Y-%m-%d %H:%M:%S}"


def parse_sleep(day: str, payload: Payload) -> dict[str, Any] | None:
    """None for a night with no recorded sleep — Garmin returns the envelope
    with sleepTimeSeconds null rather than an error."""
    if not isinstance(payload, dict):
        return None
    dto = as_dict(payload.get("dailySleepDTO"))
    if dto.get("sleepTimeSeconds") is None:
        return None
    scores = as_dict(dto.get("sleepScores"))
    return {
        "date": day,
        "total_seconds": dto.get("sleepTimeSeconds"),
        "deep_seconds": dto.get("deepSleepSeconds"),
        "light_seconds": dto.get("lightSleepSeconds"),
        "rem_seconds": dto.get("remSleepSeconds"),
        "awake_seconds": dto.get("awakeSleepSeconds"),
        "sleep_score": as_dict(scores.get("overall")).get("value"),
        "resting_hr": payload.get("restingHeartRate"),
        "avg_respiration": dto.get("averageRespirationValue"),
        "start_local": _wall_clock(dto.get("sleepStartTimestampLocal")),
        "end_local": _wall_clock(dto.get("sleepEndTimestampLocal")),
        "raw_json": json.dumps(payload),
    }


def parse_performance_day(
    day: str,
    readiness: Payload,
    hrv: Payload,
    max_metrics: Payload,
    stats: Payload,
) -> dict[str, Any] | None:
    """One performance_daily row from the per-day performance endpoints.

    None if no endpoint returned anything, so a day Garmin knows nothing about
    does not get a row of all-NULLs.
    """
    values: dict[str, Any] = {"date": day}
    raw: dict[str, Any] = {}

    # get_training_readiness returns a list; the first element is the day's row.
    first = readiness[0] if isinstance(readiness, list) and readiness else None
    if isinstance(first, dict) and first:
        values |= {
            "readiness_score": first.get("score"),
            "readiness_level": first.get("level"),
            "readiness_feedback": first.get("feedbackShort"),
            "readiness_sleep_score": first.get("sleepScore"),
            "readiness_recovery_time": first.get("recoveryTime"),
            "readiness_acute_load": first.get("acuteLoad"),
        }
        raw["training_readiness"] = first

    summary = as_dict(as_dict(hrv).get("hrvSummary"))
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
    # trust neither: a dict would raise KeyError: 0 and a [None]
    # AttributeError, costing the day its whole performance row.
    metric = max_metrics[0] if isinstance(max_metrics, list) and max_metrics else None
    generic = as_dict(as_dict(metric).get("generic"))
    if generic.get("vo2MaxPreciseValue") is not None:
        values["vo2_max"] = generic["vo2MaxPreciseValue"]
        raw["max_metrics"] = generic

    # Already in the stats_and_body payload — no extra request.
    if isinstance(stats, dict) and stats:
        values |= {
            "moderate_intensity_minutes": stats.get("moderateIntensityMinutes"),
            "vigorous_intensity_minutes": stats.get("vigorousIntensityMinutes"),
            "intensity_minutes_goal": stats.get("intensityMinutesGoal"),
        }

    if len(values) == 1:  # date only: nothing to store
        return None
    values["raw_json"] = json.dumps(raw)
    return values
