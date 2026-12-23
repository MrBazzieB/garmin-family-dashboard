import sqlite3
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from garmin_dashboard import auth, chart_spec
from garmin_dashboard.api.deps import CurrentUserData

router = APIRouter(prefix="/api/metrics", tags=["metrics"])

CATEGORIES: dict[str, str] = {
    "daily_summary": "Daily activity",
    "sleep": "Sleep",
    "performance_daily": "Performance & readiness",
    "body_comp": "Body composition",
    "activities": "Activities",
}


class MetricInfo(BaseModel):
    name: str
    label: str
    unit: str
    table: str
    description: str
    category: str


class CatalogResponse(BaseModel):
    metrics: list[MetricInfo]


class SeriesResponse(BaseModel):
    series: list[chart_spec.Series]


class SummaryResponse(BaseModel):
    date: str | None
    steps: int | None
    step_goal: int | None
    sleep_hours: float | None
    # The morning that sleep ended; not always today.
    sleep_date: str | None = None
    resting_hr: int | None
    body_battery: int | None
    body_battery_sparkline: list[chart_spec.SeriesPoint]
    steps_delta_pct: float | None
    readiness_score: int | None = None
    readiness_level: str | None = None
    readiness_feedback: str | None = None
    vo2_max: float | None = None
    vo2_max_measured_on: str | None = None
    hrv_status: str | None = None
    race_predictions: dict[str, int] | None = None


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
            MetricInfo(
                name=name,
                label=m.label,
                unit=m.unit,
                table=m.table,
                description=m.description,
                category=CATEGORIES[m.table],
            )
            for name, m in sorted(chart_spec.METRICS.items())
        ]
    )


@router.post("/series", response_model=SeriesResponse)
def series(spec: chart_spec.ChartSpec, data: CurrentUserData) -> SeriesResponse:
    return SeriesResponse(
        series=chart_spec.execute(data.conn, data.user_id, spec, data.today)
    )


@router.get("/summary", response_model=SummaryResponse)
def summary(data: CurrentUserData) -> SummaryResponse:
    latest = data.latest_daily()
    sleep = data.latest("sleep_hours")
    sparkline = chart_spec.execute(
        data.conn,
        data.user_id,
        chart_spec.ChartSpec(metric="body_battery_current", range="7d"),
        data.today,
    )[0].points
    # Whole days only: counted in, this morning's few steps would read as a
    # drop every day until evening.
    this_week = data.rolling_avg("steps", 7, offset=1)
    last_week = data.rolling_avg("steps", 7, offset=8)
    delta = None
    if this_week is not None and last_week:
        delta = round((this_week - last_week) / last_week * 100, 1)
    readiness = data.latest_readiness()
    hrv = data.latest_hrv()
    vo2 = data.latest_vo2_max()
    return SummaryResponse(
        date=latest.date if latest else None,
        steps=latest.steps if latest else None,
        step_goal=latest.step_goal if latest else None,
        sleep_hours=sleep.value if sleep else None,
        sleep_date=sleep.date if sleep else None,
        resting_hr=latest.resting_hr if latest else None,
        body_battery=latest.body_battery if latest else None,
        body_battery_sparkline=sparkline,
        steps_delta_pct=delta,
        readiness_score=readiness.score if readiness else None,
        readiness_level=readiness.level if readiness else None,
        readiness_feedback=readiness.feedback if readiness else None,
        vo2_max=vo2.value if vo2 else None,
        vo2_max_measured_on=vo2.measured_on if vo2 else None,
        hrv_status=hrv.status if hrv else None,
        race_predictions=data.race_predictions(),
    )


@router.get("/activities", response_model=ActivitiesResponse)
def activities(
    data: CurrentUserData,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
) -> ActivitiesResponse:
    return ActivitiesResponse(
        activities=[
            ActivityItem(**asdict(a)) for a in data.recent_activities(limit=limit)
        ]
    )
