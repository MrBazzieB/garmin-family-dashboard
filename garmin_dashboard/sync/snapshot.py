import json
from typing import Any, NamedTuple

from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync.common import guarded, upsert
from garmin_dashboard.sync.gear import sync_gear
from garmin_dashboard.sync.source import GarminSource, Payload


class Snapshot(NamedTuple):
    """One performance_snapshot row, before it is stamped with user and day."""

    kind: str
    payload: Payload
    value: float | None = None
    measured_on: str | None = None


def sync_ranges(
    conn: ConnectionLike, user_id: int, client: GarminSource, days: list[str]
) -> None:
    """Endpoints where one call covers the whole window.

    Probed 2026-07-26: hill_score returns one row per day (324 rows for a
    365-day window), endurance_score groups by week, running_tolerance by week,
    and body_composition returns every weigh-in in the range. Calling any of
    these per day would multiply the request count for identical data.
    """
    start, end = days[0], days[-1]

    body = guarded(client.get_body_composition, start, end)
    for row in parse_body_composition(body):
        upsert(conn, "body_comp", ["user_id", "date"], {"user_id": user_id} | row)

    for parse, endpoint in (
        (parse_hill_scores, client.get_hill_score),
        (parse_endurance_scores, client.get_endurance_score),
        (parse_running_tolerance, client.get_running_tolerance),
    ):
        for row in parse(guarded(endpoint, start, end)):
            _merge_performance(conn, user_id, row)


def parse_body_composition(body: Payload) -> list[dict[str, Any]]:
    """body_comp rows, one per weigh-in in the range."""
    entries = body.get("dateWeightList") if isinstance(body, dict) else None
    return [
        {
            "date": entry["calendarDate"],
            "weight_g": entry.get("weight"),
            "bmi": entry.get("bmi"),
            "body_fat_pct": entry.get("bodyFat"),
            "body_water_pct": entry.get("bodyWater"),
            "muscle_mass_g": entry.get("muscleMass"),
            "bone_mass_g": entry.get("boneMass"),
            "raw_json": json.dumps(entry),
        }
        for entry in entries or []
        if isinstance(entry, dict) and entry.get("calendarDate")
    ]


def parse_hill_scores(hill: Payload) -> list[dict[str, Any]]:
    rows = hill.get("hillScoreDTOList") if isinstance(hill, dict) else None
    return [
        {
            "date": row["calendarDate"],
            "hill_score": row.get("overallScore"),
            "hill_strength_score": row.get("strengthScore"),
            "hill_endurance_score": row.get("enduranceScore"),
        }
        for row in rows or []
        if isinstance(row, dict) and row.get("calendarDate")
    ]


def parse_endurance_scores(endurance: Payload) -> list[dict[str, Any]]:
    # groupMap is keyed by week-start date, not by day.
    groups = endurance.get("groupMap") if isinstance(endurance, dict) else None
    if not isinstance(groups, dict):
        return []
    return [
        {
            "date": day,
            "endurance_score": (
                group.get("groupAverage") if isinstance(group, dict) else None
            ),
        }
        for day, group in groups.items()
    ]


def parse_running_tolerance(tolerance: Payload) -> list[dict[str, Any]]:
    return [
        {"date": row["calendarDate"], "running_tolerance": row.get("tolerance")}
        for row in (tolerance if isinstance(tolerance, list) else [])
        if isinstance(row, dict) and row.get("calendarDate")
    ]


def _merge_performance(conn: ConnectionLike, user_id: int, row: dict[str, Any]) -> None:
    """Merge columns into a performance_daily row without clobbering others.

    Range endpoints write different columns of the same row that the per-day
    tier already touched, so this is an upsert of a partial column set.
    """
    values = {k: v for k, v in row.items() if k != "date" and v is not None}
    if not values:
        return
    upsert(
        conn,
        "performance_daily",
        ["user_id", "date"],
        {"user_id": user_id, "date": row["date"]} | values,
    )


def _snapshot(
    conn: ConnectionLike, user_id: int, today: str, snapshot: Snapshot
) -> None:
    # performance_snapshot.value_text exists in 002 but has no writer: every
    # snapshot kind so far is numeric, and the text ones (hrv status, training
    # status label) live on performance_daily. Left in place deliberately —
    # dropping a column needs SQLite's 12-step table rebuild in a new migration,
    # and 002 is applied so it can never be edited.
    if snapshot.payload in (None, {}, []):
        return
    upsert(
        conn,
        "performance_snapshot",
        ["user_id", "date", "kind"],
        {
            "user_id": user_id,
            "date": today,
            "kind": snapshot.kind,
            "measured_on": snapshot.measured_on,
            "value": snapshot.value,
            "raw_json": json.dumps(snapshot.payload),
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
        Snapshot(
            "vo2_max",
            {"vo2MaxPreciseValue": row["vo2_max"], "calendarDate": row["date"]},
            value=row["vo2_max"],
            measured_on=row["date"],
        ),
    )


def sync_snapshot(
    conn: ConnectionLike, user_id: int, client: GarminSource, today: str
) -> None:
    """Current-value-only endpoints, stamped with today's date.

    These have no per-day history: race predictions and FTP are "as of now",
    and training_status carries the latest VO2 max plus the date it was
    actually measured.
    """
    status = guarded(client.get_training_status, today)
    vo2 = parse_vo2_max(status)
    if vo2 is not None:
        _snapshot(conn, user_id, today, vo2)
    else:
        _snapshot_latest_stored_vo2(conn, user_id, today)
    if isinstance(status, dict):
        _snapshot(conn, user_id, today, Snapshot("training_status", status))

    predictions = guarded(client.get_race_predictions)
    _snapshot(conn, user_id, today, Snapshot("race_predictions", predictions))

    ftp = parse_cycling_ftp(guarded(client.get_cycling_ftp))
    if ftp is not None:
        _snapshot(conn, user_id, today, ftp)

    age = parse_fitness_age(guarded(client.get_fitnessage_data, today))
    if age is not None:
        _snapshot(conn, user_id, today, age)
        _merge_performance(
            conn,
            user_id,
            {
                "date": today,
                "fitness_age": age.value,
                "chronological_age": age.payload.get("chronologicalAge"),
            },
        )

    # Probed 2026-07-26: the range form returns empty lists on both accounts,
    # so only the latest value is available. Threshold HR is the useful number.
    lactate = parse_lactate_threshold(
        guarded(client.get_lactate_threshold, latest=True)
    )
    if lactate is not None:
        _snapshot(conn, user_id, today, lactate)

    sync_gear(conn, user_id, client)


def _day(value: Any) -> str | None:
    return value[:10] if isinstance(value, str) and value else None


def parse_vo2_max(status: Payload) -> Snapshot | None:
    """The latest VO2 max reading from training_status, with the date it was
    actually measured."""
    recent = status.get("mostRecentVO2Max") if isinstance(status, dict) else None
    generic = recent.get("generic") if isinstance(recent, dict) else None
    # generic is None for a user Garmin has never computed VO2 max for — a
    # normal state (indoor training only) — but also, every day, until Garmin
    # computes today's training status. Verified live 2026-07-26: an account
    # with a 44.6 reading yesterday had generic=None for today, so trusting
    # this endpoint alone left the tile empty for a user who has VO2 max.
    if not isinstance(generic, dict) or generic.get("vo2MaxPreciseValue") is None:
        return None
    return Snapshot(
        "vo2_max",
        generic,
        value=generic["vo2MaxPreciseValue"],
        measured_on=_day(generic.get("calendarDate")),
    )


def parse_cycling_ftp(ftp: Payload) -> Snapshot | None:
    # garminconnect returns either one reading or a list of them.
    if isinstance(ftp, list):
        ftp = ftp[0] if ftp else None
    if not isinstance(ftp, dict) or not ftp:
        return None
    return Snapshot(
        "cycling_ftp",
        ftp,
        value=ftp.get("functionalThresholdPower"),
        measured_on=_day(ftp.get("calendarDate")),
    )


def parse_fitness_age(age: Payload) -> Snapshot | None:
    if not isinstance(age, dict) or not age:
        return None
    return Snapshot("fitness_age", age, value=age.get("fitnessAge"))


def parse_lactate_threshold(lactate: Payload) -> Snapshot | None:
    if not isinstance(lactate, dict):
        return None
    speed_hr = lactate.get("speed_and_heart_rate")
    if not isinstance(speed_hr, dict) or not speed_hr:
        return None
    return Snapshot(
        "lactate_threshold",
        lactate,
        value=speed_hr.get("heartRate"),
        measured_on=_day(speed_hr.get("calendarDate")),
    )
