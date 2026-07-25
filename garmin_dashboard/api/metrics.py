import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from garmin_dashboard import auth, chart_spec

router = APIRouter(prefix="/api/metrics", tags=["metrics"])


class MetricInfo(BaseModel):
    name: str
    label: str
    unit: str
    table: str


class CatalogResponse(BaseModel):
    metrics: list[MetricInfo]


class SeriesResponse(BaseModel):
    series: list[chart_spec.Series]


class SummaryResponse(BaseModel):
    date: str | None
    steps: int | None
    step_goal: int | None
    sleep_hours: float | None
    resting_hr: int | None
    body_battery: int | None
    body_battery_sparkline: list[chart_spec.SeriesPoint]
    steps_delta_pct: float | None


class ActivityItem(BaseModel):
    activity_id: str
    date: str
    start_time_local: str | None
    activity_type: str | None
    name: str | None
    duration_seconds: float | None
    distance_m: float | None
    calories: int | None
    avg_hr: int | None


class ActivitiesResponse(BaseModel):
    activities: list[ActivityItem]


@router.get("/catalog", response_model=CatalogResponse)
def catalog(
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> CatalogResponse:
    return CatalogResponse(
        metrics=[
            MetricInfo(name=name, label=m.label, unit=m.unit, table=m.table)
            for name, m in sorted(chart_spec.METRICS.items())
        ]
    )


@router.post("/series", response_model=SeriesResponse)
def series(
    spec: chart_spec.ChartSpec,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> SeriesResponse:
    return SeriesResponse(
        series=chart_spec.execute(request.app.state.conn, int(user["id"]), spec)
    )


@router.get("/summary", response_model=SummaryResponse)
def summary(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> SummaryResponse:
    conn = request.app.state.conn
    user_id = int(user["id"])
    latest = conn.execute(
        "SELECT * FROM daily_summary WHERE user_id = ? ORDER BY date DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    sleep_row = conn.execute(
        "SELECT total_seconds FROM sleep WHERE user_id = ? ORDER BY date DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    sparkline_series = chart_spec.execute(
        conn, user_id, chart_spec.ChartSpec(metric="body_battery_current", range="7d")
    )
    sparkline = sparkline_series[0].points

    this_week = conn.execute(
        "SELECT AVG(steps) AS v FROM daily_summary WHERE user_id = ?"
        " AND date >= date('now', '-7 day')",
        (user_id,),
    ).fetchone()["v"]
    last_week = conn.execute(
        "SELECT AVG(steps) AS v FROM daily_summary WHERE user_id = ?"
        " AND date >= date('now', '-14 day') AND date < date('now', '-7 day')",
        (user_id,),
    ).fetchone()["v"]
    delta = None
    if this_week and last_week:
        delta = round((this_week - last_week) / last_week * 100, 1)

    return SummaryResponse(
        date=latest["date"] if latest else None,
        steps=latest["steps"] if latest else None,
        step_goal=latest["step_goal"] if latest else None,
        sleep_hours=(sleep_row["total_seconds"] / 3600)
        if sleep_row and sleep_row["total_seconds"]
        else None,
        resting_hr=latest["resting_hr"] if latest else None,
        body_battery=latest["body_battery_current"] if latest else None,
        body_battery_sparkline=sparkline,
        steps_delta_pct=delta,
    )


@router.get("/activities", response_model=ActivitiesResponse)
def activities(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
) -> ActivitiesResponse:
    rows = request.app.state.conn.execute(
        "SELECT activity_id, date, start_time_local, activity_type, name,"
        " duration_seconds, distance_m, calories, avg_hr FROM activities"
        " WHERE user_id = ? ORDER BY date DESC, start_time_local DESC LIMIT ?",
        (int(user["id"]), limit),
    ).fetchall()
    return ActivitiesResponse(activities=[ActivityItem(**dict(row)) for row in rows])
