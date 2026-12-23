import json
import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from garmin_dashboard import activity_log, auth, sports, windows
from garmin_dashboard.api.deps import CurrentUserData

router = APIRouter(prefix="/api", tags=["activities"])


class ActivitySummary(BaseModel):
    activity_id: str
    date: str
    start_time_local: str | None
    activity_type: str | None
    name: str | None
    duration_seconds: float | None
    distance_m: float | None
    calories: int | None
    avg_hr: int | None
    max_hr: int | None
    avg_speed_mps: float | None
    elevation_gain_m: float | None
    training_load: float | None


class LoggedActivity(BaseModel):
    activity_id: str
    date: str
    start_time_local: str | None
    activity_type: str | None
    sport: sports.Sport
    name: str | None
    duration_seconds: float | None
    distance_m: float | None
    calories: int | None
    avg_hr: int | None
    avg_speed_mps: float | None
    elevation_gain_m: float | None
    training_load: float | None


class ActivityLogResponse(BaseModel):
    activities: list[LoggedActivity]
    # Over everything that matches, not just this page.
    totals: activity_log.Totals
    # Every sport this user has recorded, for the filter; unfiltered.
    sports: list[sports.Sport]


class Track(BaseModel):
    """Equal-length columns, one entry per sample; a channel the watch didn't
    record is null."""

    seconds: list[int]
    distance_m: list[float | None] | None = None
    heart_rate: list[float | None] | None = None
    speed_mps: list[float | None] | None = None
    elevation_m: list[float | None] | None = None
    cadence: list[float | None] | None = None
    power: list[float | None] | None = None
    lat: list[float | None] | None = None
    lon: list[float | None] | None = None


class SplitRow(BaseModel):
    split_index: int
    distance_m: float | None
    duration_seconds: float | None
    moving_duration_seconds: float | None
    elevation_gain_m: float | None
    elevation_loss_m: float | None
    avg_speed_mps: float | None
    max_speed_mps: float | None
    avg_hr: int | None
    max_hr: int | None
    avg_power: float | None
    calories: float | None


class ZoneRow(BaseModel):
    zone_number: int
    secs_in_zone: float | None
    zone_low_boundary: int | None


class Weather(BaseModel):
    temp_f: int | None
    apparent_temp_f: int | None
    humidity_pct: int | None
    wind_mph: int | None
    description: str | None


class GearRef(BaseModel):
    uuid: str | None
    name: str | None


class ActivityDetailResponse(BaseModel):
    activity: ActivitySummary
    sport: sports.Sport
    # Null until the track has synced, and for activities without samples.
    track: Track | None
    # The same sport over about the same distance, oldest first, this one
    # included; empty when there is nothing to compare with.
    similar: list[LoggedActivity]
    splits: list[SplitRow]
    hr_zones: list[ZoneRow]
    power_zones: list[ZoneRow]
    weather: Weather | None
    exercise_sets: list[dict[str, Any]] | None
    gear: list[GearRef]


def _query_day(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return windows.parse_day(value).isoformat()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/activities", response_model=ActivityLogResponse)
def activity_log_page(
    data: CurrentUserData,
    sport: Annotated[sports.Sport | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
    sort: Annotated[activity_log.Sort, Query()] = "newest",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ActivityLogResponse:
    filters = activity_log.Filters(sport, q, _query_day(start), _query_day(end))
    return ActivityLogResponse(
        activities=[
            LoggedActivity(**a)
            for a in activity_log.search(data, filters, sort, limit, offset)
        ],
        totals=activity_log.totals(data, filters),
        sports=activity_log.sports_done(data),
    )


@router.get("/activities/{activity_id}", response_model=ActivityDetailResponse)
def activity_detail(
    activity_id: str,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
    data: CurrentUserData,
) -> ActivityDetailResponse:
    conn = request.app.state.conn
    user_id = int(user["id"])

    activity = conn.execute(
        "SELECT activity_id, date, start_time_local, activity_type, name,"
        " duration_seconds, distance_m, calories, avg_hr, max_hr, avg_speed_mps,"
        " elevation_gain_m, training_load FROM activities"
        " WHERE user_id = ? AND activity_id = ?",
        (user_id, activity_id),
    ).fetchone()
    if activity is None:
        # 404, never 403: another user's activity must be indistinguishable
        # from one that does not exist.
        raise HTTPException(status_code=404, detail="Activity not found")

    splits = conn.execute(
        "SELECT split_index, distance_m, duration_seconds, moving_duration_seconds,"
        " elevation_gain_m, elevation_loss_m, avg_speed_mps, max_speed_mps,"
        " avg_hr, max_hr, avg_power, calories FROM activity_split"
        " WHERE user_id = ? AND activity_id = ? ORDER BY split_index",
        (user_id, activity_id),
    ).fetchall()

    zones = conn.execute(
        "SELECT kind, zone_number, secs_in_zone, zone_low_boundary"
        " FROM activity_zone WHERE user_id = ? AND activity_id = ?"
        " ORDER BY kind, zone_number",
        (user_id, activity_id),
    ).fetchall()

    detail = conn.execute(
        "SELECT weather_temp_f, weather_apparent_temp_f, weather_humidity_pct,"
        " weather_wind_mph, weather_desc, gear_json, exercise_sets_json"
        " FROM activity_detail WHERE user_id = ? AND activity_id = ?",
        (user_id, activity_id),
    ).fetchone()

    stored_track = conn.execute(
        "SELECT track_json FROM activity_track WHERE user_id = ? AND activity_id = ?",
        (user_id, activity_id),
    ).fetchone()
    track = json.loads(stored_track["track_json"]) if stored_track else {}

    weather = None
    gear: list[GearRef] = []
    exercise_sets = None
    if detail is not None:
        if detail["weather_temp_f"] is not None:
            weather = Weather(
                temp_f=detail["weather_temp_f"],
                apparent_temp_f=detail["weather_apparent_temp_f"],
                humidity_pct=detail["weather_humidity_pct"],
                wind_mph=detail["weather_wind_mph"],
                description=detail["weather_desc"],
            )
        if detail["gear_json"]:
            gear = [GearRef(**item) for item in json.loads(detail["gear_json"])]
        if detail["exercise_sets_json"]:
            exercise_sets = json.loads(detail["exercise_sets_json"])

    return ActivityDetailResponse(
        activity=ActivitySummary(**dict(activity)),
        sport=sports.sport_of(activity["activity_type"]),
        track=Track(**track) if track else None,
        similar=[LoggedActivity(**a) for a in activity_log.similar(data, activity_id)],
        splits=[SplitRow(**dict(row)) for row in splits],
        hr_zones=[
            ZoneRow(
                **{
                    k: row[k]
                    for k in ("zone_number", "secs_in_zone", "zone_low_boundary")
                }
            )
            for row in zones
            if row["kind"] == "hr"
        ],
        power_zones=[
            ZoneRow(
                **{
                    k: row[k]
                    for k in ("zone_number", "secs_in_zone", "zone_low_boundary")
                }
            )
            for row in zones
            if row["kind"] == "power"
        ],
        weather=weather,
        exercise_sets=exercise_sets,
        gear=gear,
    )
