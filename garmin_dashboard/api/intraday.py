import sqlite3
from datetime import date as date_type
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from garmin_dashboard import auth, intraday

router = APIRouter(prefix="/api/intraday", tags=["intraday"])


class DayAggregates(BaseModel):
    steps: int | None = None
    resting_hr: int | None = None
    avg_stress: int | None = None
    body_battery_high: int | None = None
    body_battery_low: int | None = None
    sleep_hours: float | None = None
    sleep_score: int | None = None
    readiness_score: int | None = None


class DayActivity(BaseModel):
    activity_id: str
    name: str | None
    activity_type: str | None
    start_time_local: str | None
    duration_seconds: float | None


class DayResponse(BaseModel):
    date: str
    retention_days: int
    aged_out: bool
    has_intraday: bool
    series: list[intraday.IntradaySeries]
    aggregates: DayAggregates
    activities: list[DayActivity]


class AvailableResponse(BaseModel):
    dates: list[str]


@router.post("/day", response_model=DayResponse)
def day(
    spec: intraday.IntradaySpec,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> DayResponse:
    conn = request.app.state.conn
    user_id = int(user["id"])
    retention_days = request.app.state.settings.intraday_retention_days

    series = intraday.execute(conn, user_id, spec)
    has_intraday = any(s.points for s in series)

    today = datetime.now().astimezone().date()
    cutoff = (today - timedelta(days=retention_days - 1)).isoformat()
    # Aged-out is a statement about the retention window, not about the data:
    # a recent day with nothing synced is "no data", which the page renders
    # differently from "minute-level detail is only kept for N days".
    aged_out = spec.date < cutoff and not has_intraday

    aggregates = DayAggregates()
    summary = conn.execute(
        "SELECT steps, resting_hr, avg_stress, body_battery_high, body_battery_low"
        " FROM daily_summary WHERE user_id = ? AND date = ?",
        (user_id, spec.date),
    ).fetchone()
    if summary is not None:
        aggregates.steps = summary["steps"]
        aggregates.resting_hr = summary["resting_hr"]
        aggregates.avg_stress = summary["avg_stress"]
        aggregates.body_battery_high = summary["body_battery_high"]
        aggregates.body_battery_low = summary["body_battery_low"]
    sleep_row = conn.execute(
        "SELECT total_seconds, sleep_score FROM sleep WHERE user_id = ? AND date = ?",
        (user_id, spec.date),
    ).fetchone()
    if sleep_row is not None:
        if sleep_row["total_seconds"] is not None:
            aggregates.sleep_hours = sleep_row["total_seconds"] / 3600
        aggregates.sleep_score = sleep_row["sleep_score"]
    perf = conn.execute(
        "SELECT readiness_score FROM performance_daily WHERE user_id = ? AND date = ?",
        (user_id, spec.date),
    ).fetchone()
    if perf is not None:
        aggregates.readiness_score = perf["readiness_score"]

    activity_rows = conn.execute(
        "SELECT activity_id, name, activity_type, start_time_local,"
        " duration_seconds FROM activities WHERE user_id = ? AND date = ?"
        " ORDER BY start_time_local",
        (user_id, spec.date),
    ).fetchall()

    return DayResponse(
        date=spec.date,
        retention_days=retention_days,
        aged_out=aged_out,
        has_intraday=has_intraday,
        series=series,
        aggregates=aggregates,
        activities=[DayActivity(**dict(row)) for row in activity_rows],
    )


def _validated_date(value: str, name: str) -> str:
    try:
        return date_type.fromisoformat(value).isoformat()
    except ValueError:
        raise HTTPException(
            status_code=422, detail=f"{name} must be a YYYY-MM-DD date"
        ) from None


@router.get("/available", response_model=AvailableResponse)
def available(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
    start: Annotated[str, Query()],
    end: Annotated[str, Query()],
) -> AvailableResponse:
    start = _validated_date(start, "start")
    end = _validated_date(end, "end")
    rows = request.app.state.conn.execute(
        "SELECT DISTINCT date FROM intraday_day"
        " WHERE user_id = ? AND date BETWEEN ? AND ? AND point_count > 0"
        " ORDER BY date",
        (int(user["id"]), start, end),
    ).fetchall()
    return AvailableResponse(dates=[row["date"] for row in rows])
