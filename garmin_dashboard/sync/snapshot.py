import json
from typing import Any

from garmin_dashboard.db import ConnectionLike


def _merge_performance(
    conn: ConnectionLike, user_id: int, day: str, values: dict[str, Any]
) -> None:
    """Merge columns into a performance_daily row without clobbering others.

    Range endpoints write different columns of the same row that the per-day
    tier already touched, so this is an upsert of a partial column set.
    """
    from garmin_dashboard.sync import _upsert

    payload = {k: v for k, v in values.items() if v is not None}
    if not payload:
        return
    _upsert(
        conn,
        "performance_daily",
        ["user_id", "date"],
        {"user_id": user_id, "date": day} | payload,
    )


def sync_ranges(
    conn: ConnectionLike, user_id: int, client: Any, days: list[str]
) -> None:
    """Endpoints where one call covers the whole window.

    Probed 2026-07-26: hill_score returns one row per day (324 rows for a
    365-day window), endurance_score groups by week, running_tolerance by week,
    and body_composition returns every weigh-in in the range. Calling any of
    these per day would multiply the request count for identical data.
    """
    from garmin_dashboard.sync import _upsert, guarded

    start, end = days[0], days[-1]

    body = guarded(client, "get_body_composition", start, end)
    if not isinstance(body, dict):
        body = {}
    for entry in body.get("dateWeightList") or []:
        if not entry.get("calendarDate"):
            continue
        _upsert(
            conn,
            "body_comp",
            ["user_id", "date"],
            {
                "user_id": user_id,
                "date": entry["calendarDate"],
                "weight_g": entry.get("weight"),
                "bmi": entry.get("bmi"),
                "body_fat_pct": entry.get("bodyFat"),
                "body_water_pct": entry.get("bodyWater"),
                "muscle_mass_g": entry.get("muscleMass"),
                "bone_mass_g": entry.get("boneMass"),
                "raw_json": json.dumps(entry),
            },
        )

    hill = guarded(client, "get_hill_score", start, end)
    if not isinstance(hill, dict):
        hill = {}
    for row in hill.get("hillScoreDTOList") or []:
        day = row.get("calendarDate")
        if not day:
            continue
        _merge_performance(
            conn,
            user_id,
            day,
            {
                "hill_score": row.get("overallScore"),
                "hill_strength_score": row.get("strengthScore"),
                "hill_endurance_score": row.get("enduranceScore"),
            },
        )

    # groupMap is keyed by week-start date, not by day.
    endurance = guarded(client, "get_endurance_score", start, end)
    if not isinstance(endurance, dict):
        endurance = {}
    for day, group in (endurance.get("groupMap") or {}).items():
        _merge_performance(
            conn, user_id, day, {"endurance_score": (group or {}).get("groupAverage")}
        )

    tolerance = guarded(client, "get_running_tolerance", start, end) or []
    for row in tolerance:
        day = row.get("calendarDate")
        if day:
            _merge_performance(
                conn, user_id, day, {"running_tolerance": row.get("tolerance")}
            )


def _snapshot(
    conn: ConnectionLike,
    user_id: int,
    today: str,
    kind: str,
    payload: Any,
    value: float | None = None,
    measured_on: str | None = None,
) -> None:
    from garmin_dashboard.sync import _upsert

    # performance_snapshot.value_text exists in 002 but has no writer: every
    # snapshot kind so far is numeric, and the text ones (hrv status, training
    # status label) live on performance_daily. Left in place deliberately —
    # dropping a column needs SQLite's 12-step table rebuild in a new migration,
    # and 002 is applied so it can never be edited.
    if payload in (None, {}, []):
        return
    _upsert(
        conn,
        "performance_snapshot",
        ["user_id", "date", "kind"],
        {
            "user_id": user_id,
            "date": today,
            "kind": kind,
            "measured_on": measured_on,
            "value": value,
            "raw_json": json.dumps(payload),
        },
    )


def _snapshot_latest_stored_vo2(conn: ConnectionLike, user_id: int, today: str) -> None:
    """Fall back to the newest reading the per-day tier already stored.

    get_max_metrics gives a reading on the days Garmin actually measured one,
    so performance_daily holds the real measurement history. This is the same
    value with its own measured_on date, not a carried-forward series — the
    snapshot tier's whole purpose is "current value, as of when it was taken".
    A user with no reading anywhere gets no row, which is the tile's empty
    state.
    """
    row = conn.execute(
        "SELECT date, vo2_max FROM performance_daily"
        " WHERE user_id = ? AND vo2_max IS NOT NULL ORDER BY date DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    if row is None:
        return
    _snapshot(
        conn,
        user_id,
        today,
        "vo2_max",
        {"vo2MaxPreciseValue": row["vo2_max"], "calendarDate": row["date"]},
        value=row["vo2_max"],
        measured_on=row["date"],
    )


def sync_snapshot(conn: ConnectionLike, user_id: int, client: Any, today: str) -> None:
    """Current-value-only endpoints, stamped with today's date.

    These have no per-day history: race predictions and FTP are "as of now",
    and training_status carries the latest VO2 max plus the date it was
    actually measured.
    """
    from garmin_dashboard.sync import guarded

    status = guarded(client, "get_training_status", today)
    if not isinstance(status, dict):
        status = {}
    generic = ((status.get("mostRecentVO2Max") or {}).get("generic")) or {}
    # generic is None for a user Garmin has never computed VO2 max for — a
    # normal state (indoor training only) — but also, every day, until Garmin
    # computes today's training status. Verified live 2026-07-26: an account
    # with a 44.6 reading yesterday had generic=None for today, so trusting
    # this endpoint alone left the tile empty for a user who has VO2 max.
    if generic.get("vo2MaxPreciseValue") is not None:
        _snapshot(
            conn,
            user_id,
            today,
            "vo2_max",
            generic,
            value=generic["vo2MaxPreciseValue"],
            measured_on=(generic.get("calendarDate") or "")[:10] or None,
        )
    else:
        _snapshot_latest_stored_vo2(conn, user_id, today)
    if status:
        _snapshot(conn, user_id, today, "training_status", status)

    predictions = guarded(client, "get_race_predictions")
    _snapshot(conn, user_id, today, "race_predictions", predictions)

    ftp = guarded(client, "get_cycling_ftp")
    if isinstance(ftp, list):
        ftp = ftp[0] if ftp else None
    if ftp:
        _snapshot(
            conn,
            user_id,
            today,
            "cycling_ftp",
            ftp,
            value=ftp.get("functionalThresholdPower"),
            measured_on=(ftp.get("calendarDate") or "")[:10] or None,
        )

    age = guarded(client, "get_fitnessage_data", today) or {}
    if age:
        _snapshot(conn, user_id, today, "fitness_age", age, value=age.get("fitnessAge"))
        _merge_performance(
            conn,
            user_id,
            today,
            {
                "fitness_age": age.get("fitnessAge"),
                "chronological_age": age.get("chronologicalAge"),
            },
        )

    # Probed 2026-07-26: the range form returns empty lists on both accounts,
    # so only the latest value is available. Threshold HR is the useful number.
    lactate = guarded(client, "get_lactate_threshold", latest=True) or {}
    speed_hr = lactate.get("speed_and_heart_rate") or {}
    if speed_hr:
        _snapshot(
            conn,
            user_id,
            today,
            "lactate_threshold",
            lactate,
            value=speed_hr.get("heartRate"),
            measured_on=(speed_hr.get("calendarDate") or "")[:10] or None,
        )

    _sync_gear(conn, user_id, client)


def _sync_gear(conn: ConnectionLike, user_id: int, client: Any) -> None:
    """Mirror Garmin gear read-only. Never creates or edits gear in Garmin."""
    from garmin_dashboard.sync import _upsert, guarded

    profile = guarded(client, "get_user_profile") or {}
    profile_id = profile.get("id")
    if not profile_id:
        return
    items = guarded(client, "get_gear", profile_id) or []
    for item in items:
        uuid = item.get("uuid")
        if not uuid:
            continue
        stats = guarded(client, "get_gear_stats", uuid)
        if not isinstance(stats, dict):
            stats = {}
        # displayName is "" on real payloads; customMakeModel carries the name
        # the user actually typed, so prefer it and fall back to make/model.
        name = (
            (item.get("customMakeModel") or "").strip()
            or (item.get("displayName") or "").strip()
            or " ".join(
                p for p in (item.get("gearMakeName"), item.get("gearModelName")) if p
            )
        )
        gear_values: dict[str, Any] = {
            "user_id": user_id,
            "gear_uuid": uuid,
            "display_name": name or None,
            "make": item.get("gearMakeName"),
            "model": item.get("gearModelName"),
            "gear_type": item.get("gearTypeName"),
            "status": item.get("gearStatusName"),
            "date_begin": (item.get("dateBegin") or "")[:10] or None,
            "date_end": (item.get("dateEnd") or "")[:10] or None,
            "maximum_meters": item.get("maximumMeters"),
            "raw_json": json.dumps({"gear": item, "stats": stats}),
        }
        # Only include stats columns when the endpoint succeeded; a transient
        # 500 from get_gear_stats must not null-out last sync's good values.
        if stats.get("totalDistance") is not None:
            gear_values["total_distance"] = stats["totalDistance"]
        if stats.get("totalActivities") is not None:
            gear_values["total_activities"] = stats["totalActivities"]
        _upsert(conn, "gear", ["user_id", "gear_uuid"], gear_values)
