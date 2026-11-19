import json
import logging

from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync.common import guarded, upsert
from garmin_dashboard.sync.source import GarminSource

logger = logging.getLogger(__name__)

DETAIL_ENDPOINTS = (
    "get_activity_splits",
    "get_activity_hr_in_timezones",
    "get_activity_power_in_timezones",
    "get_activity_weather",
    "get_activity_exercise_sets",
    "get_activity_gear",
)


def sync_activities(
    conn: ConnectionLike, user_id: int, client: GarminSource, days: list[str]
) -> int:
    activities = client.get_activities_by_date(days[0], days[-1]) or []
    for item in activities:
        start = item.get("startTimeLocal") or ""
        upsert(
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


def sync_activity_details(
    conn: ConnectionLike, user_id: int, client: GarminSource
) -> int:
    """Fetch per-activity detail for every activity that has none yet.

    Activities are immutable after upload, so detail_synced_at gates each one
    to a single fetch — ever. Newest first: the initial backfill covers ~394
    activities (~2,400 calls) and the most-viewed ones should land first if
    that run is interrupted.
    """
    rows = conn.execute(
        "SELECT activity_id FROM activities"
        " WHERE user_id = ? AND detail_synced_at IS NULL"
        " ORDER BY date DESC, activity_id DESC",
        (user_id,),
    ).fetchall()
    detailed = 0
    for row in rows:
        if _sync_one_detail(conn, user_id, client, row["activity_id"]):
            detailed += 1
    return detailed


def _gear_name(item: dict) -> str | None:
    # Same preference order as snapshot._sync_gear: displayName is "" on real
    # payloads; customMakeModel carries the name the user actually typed.
    name = (
        (item.get("customMakeModel") or "").strip()
        or (item.get("displayName") or "").strip()
        or " ".join(
            p for p in (item.get("gearMakeName"), item.get("gearModelName")) if p
        )
    )
    return name or None


def _sync_one_detail(
    conn: ConnectionLike, user_id: int, client: GarminSource, activity_id: str
) -> bool:
    splits = guarded(client, "get_activity_splits", activity_id)
    hr_zones = guarded(client, "get_activity_hr_in_timezones", activity_id)
    power_zones = guarded(client, "get_activity_power_in_timezones", activity_id)
    weather = guarded(client, "get_activity_weather", activity_id)
    sets = guarded(client, "get_activity_exercise_sets", activity_id)
    gear = guarded(client, "get_activity_gear", activity_id)

    # Every endpoint failed: leave detail_synced_at NULL so the next sync
    # retries. Stamping here would skip this activity forever.
    if all(v is None for v in (splits, hr_zones, power_zones, weather, sets, gear)):
        return False

    if not isinstance(splits, dict):
        splits = {}
    for index, lap in enumerate(splits.get("lapDTOs") or [], start=1):
        if not isinstance(lap, dict):
            continue
        upsert(
            conn,
            "activity_split",
            ["user_id", "activity_id", "split_index"],
            {
                "user_id": user_id,
                "activity_id": activity_id,
                "split_index": lap.get("lapIndex") or index,
                "distance_m": lap.get("distance"),
                "duration_seconds": lap.get("duration"),
                "moving_duration_seconds": lap.get("movingDuration"),
                "elevation_gain_m": lap.get("elevationGain"),
                "elevation_loss_m": lap.get("elevationLoss"),
                "avg_speed_mps": lap.get("averageSpeed"),
                "max_speed_mps": lap.get("maxSpeed"),
                "avg_hr": lap.get("averageHR"),
                "max_hr": lap.get("maxHR"),
                "avg_power": lap.get("averagePower"),
                "calories": lap.get("calories"),
            },
        )

    for kind, zones in (("hr", hr_zones), ("power", power_zones)):
        if not isinstance(zones, list):
            continue
        for zone in zones:
            if not isinstance(zone, dict) or zone.get("zoneNumber") is None:
                continue
            upsert(
                conn,
                "activity_zone",
                ["user_id", "activity_id", "kind", "zone_number"],
                {
                    "user_id": user_id,
                    "activity_id": activity_id,
                    "kind": kind,
                    "zone_number": zone["zoneNumber"],
                    "secs_in_zone": zone.get("secsInZone"),
                    "zone_low_boundary": zone.get("zoneLowBoundary"),
                },
            )

    # Indoor activities return the weather dict with every field null —
    # a normal state. temp is the tell: no temp, no weather columns.
    if not isinstance(weather, dict):
        weather = {}
    has_weather = weather.get("temp") is not None
    desc = ((weather.get("weatherTypeDTO") or {}).get("desc") or "").strip()

    exercise_sets = (sets or {}).get("exerciseSets") if isinstance(sets, dict) else None
    gear_refs = [
        {"uuid": item.get("uuid"), "name": _gear_name(item)}
        for item in (gear if isinstance(gear, list) else [])
        if isinstance(item, dict) and item.get("uuid")
    ]

    upsert(
        conn,
        "activity_detail",
        ["user_id", "activity_id"],
        {
            "user_id": user_id,
            "activity_id": activity_id,
            "weather_temp_f": weather.get("temp") if has_weather else None,
            "weather_apparent_temp_f": (
                weather.get("apparentTemp") if has_weather else None
            ),
            "weather_humidity_pct": (
                weather.get("relativeHumidity") if has_weather else None
            ),
            "weather_wind_mph": weather.get("windSpeed") if has_weather else None,
            "weather_desc": (
                desc if has_weather and desc.lower() != "unknown" else None
            ),
            "gear_json": json.dumps(gear_refs) if gear_refs else None,
            "exercise_sets_json": (
                json.dumps(exercise_sets) if exercise_sets else None
            ),
            "raw_json": json.dumps(
                {
                    "splits": splits or None,
                    "hr_zones": hr_zones,
                    "power_zones": power_zones,
                    "weather": weather or None,
                    "exercise_sets": sets,
                    "gear": gear,
                }
            ),
        },
    )

    conn.execute(
        "UPDATE activities SET detail_synced_at = datetime('now')"
        " WHERE user_id = ? AND activity_id = ?",
        (user_id, activity_id),
    )
    return True
