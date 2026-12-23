"""The whole activity history: filtering, totals, and one activity against
the others like it. Read-only, scoped by UserData."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from garmin_dashboard import sports
from garmin_dashboard.sports import Sport
from garmin_dashboard.user_data import UserData

Sort = Literal["newest", "longest", "farthest", "hardest"]

_ORDER: dict[Sort, str] = {
    "newest": "date DESC, start_time_local DESC",
    "longest": "duration_seconds DESC",
    "farthest": "distance_m DESC",
    "hardest": "training_load DESC",
}

_COLUMNS = (
    "activity_id, date, start_time_local, activity_type, name, duration_seconds,"
    " distance_m, calories, avg_hr, avg_speed_mps, elevation_gain_m, training_load"
)

# How close in distance another activity must be to be worth comparing pace with.
SIMILAR_DISTANCE = 0.1


@dataclass(frozen=True)
class Filters:
    sport: Sport | None = None
    text: str | None = None
    start: str | None = None
    end: str | None = None


@dataclass(frozen=True)
class Totals:
    count: int
    distance_m: float
    duration_seconds: float
    elevation_gain_m: float


def _where(data: UserData, filters: Filters) -> tuple[str, list]:
    clauses, params = ["user_id = ?"], [data.user_id]
    if filters.sport:
        clauses.append(f"{sports.sql_case()} = ?")
        params.append(filters.sport)
    if filters.text:
        # instr, not LIKE: a "%" in a search box means a percent sign.
        clauses.append("instr(lower(coalesce(name, '')), lower(?)) > 0")
        params.append(filters.text)
    if filters.start:
        clauses.append("date >= ?")
        params.append(filters.start)
    if filters.end:
        clauses.append("date <= ?")
        params.append(filters.end)
    return " AND ".join(clauses), params


def search(
    data: UserData, filters: Filters, sort: Sort, limit: int, offset: int
) -> list[dict]:
    where, params = _where(data, filters)
    rows = data.conn.execute(
        f"SELECT {_COLUMNS} FROM activities WHERE {where}"
        f" ORDER BY {_ORDER[sort]}, activity_id DESC LIMIT ? OFFSET ?",
        (*params, limit, offset),
    ).fetchall()
    return [_with_sport(row) for row in rows]


def totals(data: UserData, filters: Filters) -> Totals:
    where, params = _where(data, filters)
    row = data.conn.execute(
        "SELECT COUNT(*) AS count, TOTAL(distance_m) AS distance_m,"
        " TOTAL(duration_seconds) AS duration_seconds,"
        f" TOTAL(elevation_gain_m) AS elevation_gain_m FROM activities WHERE {where}",
        params,
    ).fetchone()
    return Totals(**dict(row))


def sports_done(data: UserData) -> list[Sport]:
    """The sports this user has ever recorded, most frequent first."""
    rows = data.conn.execute(
        f"SELECT {sports.sql_case()} AS sport FROM activities WHERE user_id = ?"
        " GROUP BY sport ORDER BY COUNT(*) DESC",
        (data.user_id,),
    ).fetchall()
    return [row["sport"] for row in rows]


def similar(data: UserData, activity_id: str, limit: int = 20) -> list[dict]:
    """Earlier and later efforts at the same sport and about the same distance,
    oldest first and including this one. Empty when there is nothing to compare
    with, or nothing to compare by (no distance, no speed)."""
    this = data.conn.execute(
        "SELECT activity_type, distance_m, avg_speed_mps FROM activities"
        " WHERE user_id = ? AND activity_id = ?",
        (data.user_id, activity_id),
    ).fetchone()
    if this is None or not this["distance_m"] or not this["avg_speed_mps"]:
        return []
    rows = data.conn.execute(
        f"SELECT {_COLUMNS} FROM activities WHERE user_id = ?"
        f" AND {sports.sql_case()} = ? AND distance_m BETWEEN ? AND ?"
        " AND avg_speed_mps > 0"
        # This activity first, so the limit can never cut it out.
        " ORDER BY activity_id = ? DESC, date DESC, start_time_local DESC LIMIT ?",
        (
            data.user_id,
            sports.sport_of(this["activity_type"]),
            this["distance_m"] * (1 - SIMILAR_DISTANCE),
            this["distance_m"] * (1 + SIMILAR_DISTANCE),
            activity_id,
            limit,
        ),
    ).fetchall()
    if len(rows) < 2:
        return []
    return sorted(
        (_with_sport(row) for row in rows),
        key=lambda a: (a["date"], a["start_time_local"] or ""),
    )


def _with_sport(row) -> dict:
    return dict(row) | {"sport": sports.sport_of(row["activity_type"])}


def per_sport(data: UserData, start: str, end: str) -> Sequence[tuple[Sport, Totals]]:
    """Totals by sport over a window, most time first."""
    rows = data.conn.execute(
        f"SELECT {sports.sql_case()} AS sport, COUNT(*) AS count,"
        " TOTAL(distance_m) AS distance_m,"
        " TOTAL(duration_seconds) AS duration_seconds,"
        " TOTAL(elevation_gain_m) AS elevation_gain_m FROM activities"
        " WHERE user_id = ? AND date BETWEEN ? AND ?"
        " GROUP BY sport ORDER BY duration_seconds DESC",
        (data.user_id, start, end),
    ).fetchall()
    return [
        (row["sport"], Totals(**{k: row[k] for k in Totals.__annotations__}))
        for row in rows
    ]
