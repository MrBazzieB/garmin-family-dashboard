"""A year in review: totals, the shape of the year, and its best days."""

from dataclasses import dataclass
from datetime import date

from garmin_dashboard import activity_log, chart_spec, records, windows
from garmin_dashboard.activity_log import Totals
from garmin_dashboard.records import Record
from garmin_dashboard.sports import Sport
from garmin_dashboard.user_data import UserData


@dataclass(frozen=True)
class SportTotals:
    sport: Sport
    totals: Totals


@dataclass(frozen=True)
class DayMinutes:
    date: str
    minutes: int


@dataclass(frozen=True)
class Month:
    month: int
    hours: float
    distance_km: float
    count: int


@dataclass(frozen=True)
class Average:
    metric: str
    label: str
    unit: str
    value: float
    previous_year: float | None


@dataclass(frozen=True)
class Highlight:
    label: str
    activity_id: str
    name: str | None
    date: str
    sport: Sport
    distance_m: float | None
    duration_seconds: float | None


@dataclass(frozen=True)
class Year:
    year: int
    years: list[int]
    # The previous year is compared over the same dates, so a year in progress
    # isn't measured against a finished one, and only when there is data from
    # the start of it: half a year of history would read as a huge improvement.
    totals: Totals
    previous: Totals | None
    active_days: int
    steps: int
    sports: list[SportTotals]
    months: list[Month]
    days: list[DayMinutes]
    averages: list[Average]
    highlights: list[Highlight]
    records: list[Record]


_AVERAGES = ("steps", "sleep_hours", "sleep_score", "resting_hr", "hrv_last_night")


def years_with_data(data: UserData) -> list[int]:
    rows = data.conn.execute(
        "SELECT DISTINCT substr(date, 1, 4) AS year FROM"
        " (SELECT date FROM activities WHERE user_id = :user"
        " UNION ALL SELECT date FROM daily_summary WHERE user_id = :user)"
        " ORDER BY year DESC",
        {"user": data.user_id},
    ).fetchall()
    return [int(row["year"]) for row in rows]


def _covers(data: UserData, start: str) -> bool:
    """Whether the synced history goes back to about `start`."""
    row = data.conn.execute(
        "SELECT MIN(date) AS first FROM daily_summary WHERE user_id = ?",
        (data.user_id,),
    ).fetchone()
    return row["first"] is not None and row["first"] <= windows.shift(start, 14)


def _average(data: UserData, metric: str, start: str, end: str) -> float | None:
    m = chart_spec.METRICS[metric]
    row = data.conn.execute(
        f"SELECT AVG({m.column}) AS value FROM {m.table}"
        " WHERE user_id = ? AND date BETWEEN ? AND ?",
        (data.user_id, start, end),
    ).fetchone()
    return None if row["value"] is None else round(row["value"] * m.scale, 1)


def _same_day_last_year(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year - 1, day=28)


def review(data: UserData, year: int) -> Year:
    first, last = date(year, 1, 1), min(date(year, 12, 31), data.today)
    start, end = first.isoformat(), last.isoformat()
    before = (
        _same_day_last_year(first).isoformat(),
        _same_day_last_year(last).isoformat(),
    )
    comparable = _covers(data, before[0])
    window = (data.user_id, start, end)
    totals = activity_log.totals(data, activity_log.Filters(start=start, end=end))
    previous = activity_log.totals(
        data, activity_log.Filters(start=before[0], end=before[1])
    )
    days = data.conn.execute(
        "SELECT date, ROUND(SUM(duration_seconds) / 60) AS minutes FROM activities"
        " WHERE user_id = ? AND date BETWEEN ? AND ? GROUP BY date ORDER BY date",
        window,
    ).fetchall()
    months = data.conn.execute(
        "SELECT CAST(substr(date, 6, 2) AS INTEGER) AS month, COUNT(*) AS count,"
        " TOTAL(duration_seconds) / 3600 AS hours, TOTAL(distance_m) / 1000 AS km"
        " FROM activities WHERE user_id = ? AND date BETWEEN ? AND ? GROUP BY month",
        window,
    ).fetchall()
    by_month = {row["month"]: row for row in months}
    steps = data.conn.execute(
        "SELECT TOTAL(steps) AS steps FROM daily_summary"
        " WHERE user_id = ? AND date BETWEEN ? AND ?",
        window,
    ).fetchone()["steps"]
    return Year(
        year=year,
        years=years_with_data(data),
        totals=totals,
        previous=previous if comparable and previous.count else None,
        active_days=len(days),
        steps=int(steps),
        sports=[
            SportTotals(sport, t)
            for sport, t in activity_log.per_sport(data, start, end)
        ],
        months=[
            Month(
                month,
                round(row["hours"], 1) if row else 0,
                round(row["km"], 1) if row else 0,
                row["count"] if row else 0,
            )
            for month in range(1, 13)
            for row in (by_month.get(month),)
        ],
        days=[DayMinutes(row["date"], int(row["minutes"] or 0)) for row in days],
        averages=[
            Average(
                metric,
                chart_spec.METRICS[metric].label,
                chart_spec.METRICS[metric].unit,
                value,
                _average(data, metric, *before) if comparable else None,
            )
            for metric in _AVERAGES
            if (value := _average(data, metric, start, end)) is not None
        ],
        highlights=_highlights(data, start, end),
        records=[
            r
            for r in records.personal_records(data)
            if start <= r.date <= end and r.previous is not None
        ],
    )


def _highlights(data: UserData, start: str, end: str) -> list[Highlight]:
    filters = activity_log.Filters(start=start, end=end)
    found = []
    seen: set[str] = set()
    for label, sort, column in (
        ("Farthest", "farthest", "distance_m"),
        ("Longest", "longest", "duration_seconds"),
        ("Hardest", "hardest", "training_load"),
    ):
        top = activity_log.search(data, filters, sort, limit=1, offset=0)
        # One big day out often wins all three; naming it once is enough.
        if top and top[0][column] and top[0]["activity_id"] not in seen:
            seen.add(top[0]["activity_id"])
            found.append(
                Highlight(
                    label=label,
                    **{k: top[0][k] for k in Highlight.__annotations__ if k != "label"},
                )
            )
    return found
