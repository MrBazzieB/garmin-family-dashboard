import json
import logging
from typing import Any

from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync.common import as_dict, as_list, guarded, iso_day, upsert
from garmin_dashboard.sync.gear import gear_name
from garmin_dashboard.sync.progress import Progress
from garmin_dashboard.sync.source import GarminSource, Payload

logger = logging.getLogger(__name__)


def sync_activities(
    conn: ConnectionLike, user_id: int, client: GarminSource, days: list[str]
) -> int:
    """Store the activity list for the window. A failed fetch is one failed
    endpoint like any other: logged, zero activities, and the rest of the
    sync (including detail for activities already stored) carries on."""
    payload = guarded(client.get_activities_by_date, days[0], days[-1])
    rows = parse_activities(payload, fallback_date=days[-1])
    for row in rows:
        upsert(
            conn, "activities", ["user_id", "activity_id"], {"user_id": user_id} | row
        )
    return len(rows)


def parse_activities(payload: Payload, fallback_date: str) -> list[dict[str, Any]]:
    """activities rows. Items with no activityId are skipped: they can't be
    keyed, and storing the literal "None" would fetch detail for it forever.
    So are items whose startTimeLocal is present but not a dated string —
    filing them under fallback_date would misdate them. A missing start time
    is not malformed: those land on fallback_date."""
    rows = []
    for item in as_list(payload):
        if not isinstance(item, dict) or item.get("activityId") is None:
            continue
        start = item.get("startTimeLocal") or None
        day = iso_day(start) if start is not None else fallback_date
        if day is None:
            continue
        rows.append(
            {
                "activity_id": str(item["activityId"]),
                "date": day,
                "start_time_local": start,
                "activity_type": as_dict(item.get("activityType")).get("typeKey"),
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
            }
        )
    return rows


def sync_activity_details(
    conn: ConnectionLike,
    user_id: int,
    client: GarminSource,
    tracker: Progress | None = None,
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
    tracker = tracker or Progress()
    tracker.begin("details", len(rows))
    detailed = 0
    for row in rows:
        if _sync_one_detail(conn, user_id, client, row["activity_id"]):
            detailed += 1
        tracker.step()
    return detailed


def _sync_one_detail(
    conn: ConnectionLike, user_id: int, client: GarminSource, activity_id: str
) -> bool:
    splits = guarded(client.get_activity_splits, activity_id)
    hr_zones = guarded(client.get_activity_hr_in_timezones, activity_id)
    power_zones = guarded(client.get_activity_power_in_timezones, activity_id)
    weather = guarded(client.get_activity_weather, activity_id)
    sets = guarded(client.get_activity_exercise_sets, activity_id)
    gear = guarded(client.get_activity_gear, activity_id)

    # Every endpoint failed: leave detail_synced_at NULL so the next sync
    # retries. Stamping here would skip this activity forever.
    if all(v is None for v in (splits, hr_zones, power_zones, weather, sets, gear)):
        return False

    ids = {"user_id": user_id, "activity_id": activity_id}
    keys = list(ids)
    for split in parse_splits(splits):
        upsert(conn, "activity_split", [*keys, "split_index"], ids | split)
    for zone in parse_zones(hr_zones, power_zones):
        upsert(conn, "activity_zone", [*keys, "kind", "zone_number"], ids | zone)
    detail = parse_activity_detail(splits, hr_zones, power_zones, weather, sets, gear)
    upsert(conn, "activity_detail", keys, ids | detail)

    conn.execute(
        "UPDATE activities SET detail_synced_at = datetime('now')"
        " WHERE user_id = ? AND activity_id = ?",
        (user_id, activity_id),
    )
    return True


def parse_splits(splits: Payload) -> list[dict[str, Any]]:
    laps = as_list(as_dict(splits).get("lapDTOs"))
    rows = []
    for index, lap in enumerate(laps, start=1):
        if not isinstance(lap, dict):
            continue
        rows.append(
            {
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
            }
        )
    return rows


def parse_zones(hr_zones: Payload, power_zones: Payload) -> list[dict[str, Any]]:
    rows = []
    for kind, zones in (("hr", hr_zones), ("power", power_zones)):
        for zone in as_list(zones):
            if not isinstance(zone, dict) or zone.get("zoneNumber") is None:
                continue
            rows.append(
                {
                    "kind": kind,
                    "zone_number": zone["zoneNumber"],
                    "secs_in_zone": zone.get("secsInZone"),
                    "zone_low_boundary": zone.get("zoneLowBoundary"),
                }
            )
    return rows


def parse_activity_detail(
    splits: Payload,
    hr_zones: Payload,
    power_zones: Payload,
    weather: Payload,
    sets: Payload,
    gear: Payload,
) -> dict[str, Any]:
    splits = as_dict(splits)
    # Indoor activities return the weather dict with every field null —
    # a normal state. temp is the tell: no temp, no weather columns.
    weather = as_dict(weather)
    has_weather = weather.get("temp") is not None
    desc = as_dict(weather.get("weatherTypeDTO")).get("desc")
    desc = desc.strip() if isinstance(desc, str) else ""

    exercise_sets = as_dict(sets).get("exerciseSets")
    gear_refs = [
        {"uuid": item.get("uuid"), "name": gear_name(item)}
        for item in as_list(gear)
        if isinstance(item, dict) and item.get("uuid")
    ]

    return {
        "weather_temp_f": weather.get("temp") if has_weather else None,
        "weather_apparent_temp_f": (
            weather.get("apparentTemp") if has_weather else None
        ),
        "weather_humidity_pct": (
            weather.get("relativeHumidity") if has_weather else None
        ),
        "weather_wind_mph": weather.get("windSpeed") if has_weather else None,
        "weather_desc": (
            desc if has_weather and desc and desc.lower() != "unknown" else None
        ),
        "gear_json": json.dumps(gear_refs) if gear_refs else None,
        "exercise_sets_json": (json.dumps(exercise_sets) if exercise_sets else None),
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
    }
