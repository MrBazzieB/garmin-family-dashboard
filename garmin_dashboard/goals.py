"""App-native goals: spec, window resolution, and progress.

A goal is a metric plus a target plus a window — exactly what chart_spec
already resolves. Progress flows through chart_spec.execute(), never a bespoke
query, so it inherits the user_id scoping instead of adding a second SQL path.
Goals are never written to Garmin.
"""

import calendar
from datetime import date as date_type
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from garmin_dashboard import chart_spec
from garmin_dashboard.db import ConnectionLike

Comparison = Literal["at_least", "at_most"]
Period = Literal["day", "week", "month", "custom"]


class GoalSpec(BaseModel):
    """A validated description of one goal.

    Deliberately has no user_id, source, or state: scoping and provenance are
    applied by the API layer from the session, never by the caller or a model.
    The M12 coach emits exactly this shape.
    """

    model_config = ConfigDict(extra="ignore")

    metric: str
    target: float
    comparison: Comparison
    period: Period = "week"
    start_date: str | None = None
    end_date: str | None = None

    @field_validator("metric")
    @classmethod
    def known_metric(cls, value: str) -> str:
        if value not in chart_spec.METRICS:
            raise ValueError(
                f"Unknown metric {value!r}."
                f" Valid metrics: {', '.join(sorted(chart_spec.METRICS))}"
            )
        return value

    @field_validator("target")
    @classmethod
    def positive_target(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("target must be greater than 0")
        return value

    @field_validator("start_date", "end_date")
    @classmethod
    def iso_date(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            parsed = date_type.fromisoformat(value)
        except ValueError:
            raise ValueError(f"{value!r} is not a YYYY-MM-DD date") from None
        # Normalise: fromisoformat also accepts "20260722" and week dates, which
        # would compare wrongly against the DB's YYYY-MM-DD text dates.
        return parsed.isoformat()

    @model_validator(mode="after")
    def custom_period_needs_bounds(self) -> GoalSpec:
        if self.period == "custom" and not (self.start_date and self.end_date):
            raise ValueError(
                "period='custom' requires both start_date and end_date (YYYY-MM-DD)"
            )
        return self


class GoalProgress(BaseModel):
    window_start: str
    window_end: str
    current_value: float | None
    progress_pct: float | None
    achieved: bool


def resolve_window(
    period: str,
    start_date: str | None,
    end_date: str | None,
    today: date_type | None = None,
) -> tuple[str, str]:
    """Rolling calendar windows, resolved at read time: 'this week' is always
    the current week. Weeks start Monday, matching chart_spec's %W bucketing."""
    if period == "custom":
        return start_date, end_date  # type: ignore[return-value]
    effective_today = today or datetime.now().astimezone().date()
    if period == "day":
        iso = effective_today.isoformat()
        return iso, iso
    if period == "week":
        monday = effective_today - timedelta(days=effective_today.weekday())
        return monday.isoformat(), (monday + timedelta(days=6)).isoformat()
    # month
    last_day = calendar.monthrange(effective_today.year, effective_today.month)[1]
    return (
        effective_today.replace(day=1).isoformat(),
        effective_today.replace(day=last_day).isoformat(),
    )


def compute_progress(
    conn: ConnectionLike,
    user_id: int,
    spec: GoalSpec,
    today: date_type | None = None,
) -> GoalProgress:
    """Progress = the metric's own aggregation over the goal window, compared
    against the target. The data query is chart_spec.execute(), so user_id
    scoping is inherited, not reimplemented."""
    window_start, window_end = resolve_window(
        spec.period, spec.start_date, spec.end_date, today
    )
    series = chart_spec.execute(
        conn,
        user_id,
        chart_spec.ChartSpec(
            metric=spec.metric,
            range="custom",
            start=window_start,
            end=window_end,
            granularity="day",  # goals always aggregate over day buckets
        ),
        today,
    )
    values = [p.value for p in series[0].points if p.value is not None]
    if not values:
        # No data is "no data yet", not 0% — a zero would read as a fact, and
        # for at_most it would read as vacuously achieved.
        return GoalProgress(
            window_start=window_start,
            window_end=window_end,
            current_value=None,
            progress_pct=None,
            achieved=False,
        )
    aggregation = chart_spec.METRICS[spec.metric].aggregation
    if aggregation == "sum":
        current = sum(values)
    elif aggregation == "max":
        current = max(values)
    else:
        current = sum(values) / len(values)
    achieved = (
        current >= spec.target
        if spec.comparison == "at_least"
        else current <= spec.target
    )
    return GoalProgress(
        window_start=window_start,
        window_end=window_end,
        current_value=round(current, 2),
        progress_pct=round(current / spec.target * 100, 1),
        achieved=achieved,
    )
