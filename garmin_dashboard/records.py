"""Personal bests and streaks, computed from what is already synced.

Fastest efforts come from the activity list Garmin already sent: every run
carries fastestSplit_<metres>, the quickest stretch of that length anywhere in
it, so a 5K best inside a half marathon counts.
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Literal

from garmin_dashboard import chart_spec, sports
from garmin_dashboard.sports import Sport
from garmin_dashboard.user_data import UserData

Group = Literal["Fastest runs", "Biggest efforts", "Daily bests"]
Format = Literal["duration", "distance", "elevation", "number"]

# Garmin rounds the half to 21.098 km and names the key after it.
_SPLITS = (
    (1000, "1 km"),
    (1609, "1 mile"),
    (5000, "5 km"),
    (10000, "10 km"),
    (21098, "Half marathon"),
    (42195, "Marathon"),
)


@dataclass(frozen=True)
class Record:
    key: str
    group: Group
    label: str
    value: float
    format: Format
    unit: str
    date: str
    activity_id: str | None = None
    activity_name: str | None = None
    # What it beat; None when this was the first.
    previous: float | None = None


@dataclass(frozen=True)
class Streak:
    current: int
    best: int
    best_ended: str | None


def _best(rows, lowest: bool) -> tuple | None:
    """(record row, value it beat) scanning oldest to newest. A tie keeps the
    earlier date: equalling a best doesn't set one."""
    record, previous = None, None
    for row in rows:
        value = row["value"]
        if record is None:
            record = row
        elif value < record["value"] if lowest else value > record["value"]:
            record, previous = row, record["value"]
    return None if record is None else (record, previous)


def _activity_record(
    data: UserData,
    sport: Sport,
    expression: str,
    lowest: bool,
    **record,
) -> Record | None:
    rows = data.conn.execute(
        "SELECT activity_id, name, date, value FROM"
        f" (SELECT activity_id, name, date, start_time_local, {expression} AS value"
        f" FROM activities WHERE user_id = ? AND {sports.sql_case()} = ?)"
        " WHERE value > 0 ORDER BY date, start_time_local",
        (data.user_id, sport),
    ).fetchall()
    best = _best(rows, lowest)
    if best is None:
        return None
    row, previous = best
    return Record(
        value=row["value"],
        previous=previous,
        date=row["date"],
        activity_id=row["activity_id"],
        activity_name=row["name"],
        **record,
    )


def _daily_record(data: UserData, metric: str, lowest: bool, label: str):
    m = chart_spec.METRICS[metric]
    rows = data.conn.execute(
        f"SELECT date, {m.column} AS value FROM {m.table}"
        f" WHERE user_id = ? AND {m.column} > 0 ORDER BY date",
        (data.user_id,),
    ).fetchall()
    best = _best(rows, lowest)
    if best is None:
        return None
    row, previous = best
    return Record(
        key=metric,
        group="Daily bests",
        label=label,
        value=row["value"] * m.scale,
        previous=None if previous is None else previous * m.scale,
        format="number",
        unit=m.unit,
        date=row["date"],
    )


def personal_records(data: UserData) -> list[Record]:
    """Every record this user holds, in display order."""
    found: list[Record | None] = [
        _activity_record(
            data,
            "run",
            f"CASE WHEN json_valid(raw_json) THEN"
            f" json_extract(raw_json, '$.fastestSplit_{metres}') END",
            lowest=True,
            key=f"run_{metres}",
            group="Fastest runs",
            label=label,
            format="duration",
            unit="s",
        )
        for metres, label in _SPLITS
    ]
    efforts: tuple[tuple[Sport, str, str, Format, str], ...] = (
        ("run", "distance_m", "Longest run", "distance", "m"),
        ("ride", "distance_m", "Longest ride", "distance", "m"),
        ("ride", "elevation_gain_m", "Most climbing in a ride", "elevation", "m"),
        ("run", "elevation_gain_m", "Most climbing in a run", "elevation", "m"),
        ("swim", "distance_m", "Longest swim", "distance", "m"),
        ("hike", "distance_m", "Longest hike", "distance", "m"),
        ("walk", "distance_m", "Longest walk", "distance", "m"),
    )
    found += [
        _activity_record(
            data,
            sport,
            column,
            lowest=False,
            key=f"{sport}_{column}",
            group="Biggest efforts",
            label=label,
            format=fmt,
            unit=unit,
        )
        for sport, column, label, fmt, unit in efforts
    ]
    found += [
        _daily_record(data, "steps", False, "Most steps in a day"),
        _daily_record(data, "floors_climbed", False, "Most floors in a day"),
        _daily_record(data, "resting_hr", True, "Lowest resting heart rate"),
        _daily_record(data, "hrv_last_night", False, "Highest overnight HRV"),
        _daily_record(data, "sleep_score", False, "Best sleep score"),
        _daily_record(data, "vo2_max", False, "Highest VO2 max"),
    ]
    return [r for r in found if r is not None]


def _streak(days: set[str], today: date) -> Streak:
    """Runs of consecutive days. Today not done yet doesn't break a streak:
    the day isn't over."""
    best, best_ended, run = 0, None, 0
    previous: date | None = None
    for day in sorted(date.fromisoformat(d) for d in days):
        run = run + 1 if previous and day - previous == timedelta(days=1) else 1
        if run > best:
            best, best_ended = run, day.isoformat()
        previous = day
    current = 0
    day = today if today.isoformat() in days else today - timedelta(days=1)
    while day.isoformat() in days:
        current += 1
        day -= timedelta(days=1)
    return Streak(current, best, best_ended)


def step_goal_streak(data: UserData) -> Streak:
    rows = data.conn.execute(
        "SELECT date FROM daily_summary WHERE user_id = ? AND step_goal > 0"
        " AND steps >= step_goal",
        (data.user_id,),
    ).fetchall()
    return _streak({row["date"] for row in rows}, data.today)


def active_weeks_streak(data: UserData) -> Streak:
    """Consecutive Monday-Sunday weeks with at least one recorded activity."""
    rows = data.conn.execute(
        "SELECT DISTINCT date(date, 'weekday 0', '-6 days') AS monday"
        " FROM activities WHERE user_id = ?",
        (data.user_id,),
    ).fetchall()
    # One day per week, so _streak's consecutive days are consecutive weeks.
    origin = date(1970, 1, 5)

    def week_as_day(monday: date) -> date:
        return origin + timedelta(days=(monday - origin).days // 7)

    streak = _streak(
        {week_as_day(date.fromisoformat(r["monday"])).isoformat() for r in rows},
        week_as_day(data.today - timedelta(days=data.today.weekday())),
    )
    if streak.best_ended is None:
        return streak
    weeks = (date.fromisoformat(streak.best_ended) - origin).days
    return replace(
        streak, best_ended=(origin + timedelta(days=weeks * 7 + 6)).isoformat()
    )
