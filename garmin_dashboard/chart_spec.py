from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from garmin_dashboard.db import ConnectionLike

Aggregation = Literal["avg", "sum", "max"]


@dataclass(frozen=True)
class Metric:
    table: str
    column: str
    aggregation: Aggregation
    label: str
    unit: str
    scale: float = 1.0


METRICS: dict[str, Metric] = {
    "steps": Metric("daily_summary", "steps", "sum", "Steps", "steps"),
    "distance_km": Metric(
        "daily_summary", "distance_m", "sum", "Distance", "km", 0.001
    ),
    "calories": Metric("daily_summary", "calories", "sum", "Calories", "kcal"),
    "active_minutes": Metric(
        "daily_summary", "active_minutes", "sum", "Active minutes", "min"
    ),
    "floors_climbed": Metric(
        "daily_summary", "floors_climbed", "sum", "Floors climbed", "floors"
    ),
    "resting_hr": Metric(
        "daily_summary", "resting_hr", "avg", "Resting heart rate", "bpm"
    ),
    "max_hr": Metric("daily_summary", "max_hr", "max", "Max heart rate", "bpm"),
    "avg_stress": Metric("daily_summary", "avg_stress", "avg", "Stress", "score"),
    "body_battery_high": Metric(
        "daily_summary", "body_battery_high", "max", "Body Battery high", "%"
    ),
    "body_battery_low": Metric(
        "daily_summary", "body_battery_low", "avg", "Body Battery low", "%"
    ),
    "body_battery_current": Metric(
        "daily_summary", "body_battery_current", "avg", "Body Battery", "%"
    ),
    "sleep_hours": Metric("sleep", "total_seconds", "avg", "Sleep", "h", 1 / 3600),
    "deep_sleep_hours": Metric(
        "sleep", "deep_seconds", "avg", "Deep sleep", "h", 1 / 3600
    ),
    "light_sleep_hours": Metric(
        "sleep", "light_seconds", "avg", "Light sleep", "h", 1 / 3600
    ),
    "rem_sleep_hours": Metric(
        "sleep", "rem_seconds", "avg", "REM sleep", "h", 1 / 3600
    ),
    "awake_hours": Metric("sleep", "awake_seconds", "avg", "Awake", "h", 1 / 3600),
    "sleep_score": Metric("sleep", "sleep_score", "avg", "Sleep score", "score"),
    "respiration": Metric("sleep", "avg_respiration", "avg", "Respiration", "brpm"),
    "weight_kg": Metric("body_comp", "weight_g", "avg", "Weight", "kg", 0.001),
    "bmi": Metric("body_comp", "bmi", "avg", "BMI", ""),
    "body_fat_pct": Metric("body_comp", "body_fat_pct", "avg", "Body fat", "%"),
    "activity_duration_hours": Metric(
        "activities", "duration_seconds", "sum", "Training time", "h", 1 / 3600
    ),
    "activity_distance_km": Metric(
        "activities", "distance_m", "sum", "Activity distance", "km", 0.001
    ),
    "training_load": Metric(
        "activities", "training_load", "sum", "Training load", "load"
    ),
    # --- Performance & readiness (milestone 8). Garmin computes these; we
    # store and chart them. All live on performance_daily, keyed (user_id, date).
    "training_readiness": Metric(
        "performance_daily", "readiness_score", "avg", "Training readiness", "score"
    ),
    # Garmin returns recoveryTime in minutes (probed values 1 and 338), so the
    # unit is min and there is no scale.
    "readiness_recovery_time": Metric(
        "performance_daily", "readiness_recovery_time", "avg", "Recovery time", "min"
    ),
    "readiness_acute_load": Metric(
        "performance_daily", "readiness_acute_load", "avg", "Acute load", "load"
    ),
    # Sparse by design: only present on dates Garmin recomputed it.
    "vo2_max": Metric("performance_daily", "vo2_max", "max", "VO2 max", "ml/kg/min"),
    "hrv_last_night": Metric(
        "performance_daily", "hrv_last_night_avg", "avg", "HRV overnight", "ms"
    ),
    "hrv_weekly": Metric(
        "performance_daily", "hrv_weekly_avg", "avg", "HRV weekly average", "ms"
    ),
    "endurance_score": Metric(
        "performance_daily", "endurance_score", "avg", "Endurance score", "score"
    ),
    "hrv_5min_high": Metric(
        "performance_daily", "hrv_last_night_5min_high", "max", "HRV 5-min high", "ms"
    ),
    "hill_score": Metric(
        "performance_daily", "hill_score", "avg", "Hill score", "score"
    ),
    "hill_strength_score": Metric(
        "performance_daily", "hill_strength_score", "avg", "Hill strength", "score"
    ),
    "hill_endurance_score": Metric(
        "performance_daily", "hill_endurance_score", "avg", "Hill endurance", "score"
    ),
    # Garmin's readiness engine scores sleep on its own scale, so this is a
    # different number from the sleep table's sleep_score. Distinct labels keep
    # the two apart in the catalogue and on any card that renders one of them.
    "readiness_sleep_score": Metric(
        "performance_daily",
        "readiness_sleep_score",
        "avg",
        "Sleep score (readiness)",
        "score",
    ),
    "moderate_intensity_minutes": Metric(
        "performance_daily",
        "moderate_intensity_minutes",
        "sum",
        "Moderate intensity",
        "min",
    ),
    "vigorous_intensity_minutes": Metric(
        "performance_daily",
        "vigorous_intensity_minutes",
        "sum",
        "Vigorous intensity",
        "min",
    ),
    "fitness_age": Metric(
        "performance_daily", "fitness_age", "avg", "Fitness age", "years"
    ),
    "running_tolerance": Metric(
        "performance_daily", "running_tolerance", "avg", "Running tolerance", "load"
    ),
}

SLEEP_STAGE_METRICS: list[str] = [
    "deep_sleep_hours",
    "light_sleep_hours",
    "rem_sleep_hours",
    "awake_hours",
]

RANGE_DAYS: dict[str, int] = {"7d": 7, "30d": 30, "90d": 90, "1y": 365}


class SeriesPoint(BaseModel):
    date: str
    value: float | None


class Series(BaseModel):
    metric: str
    label: str
    unit: str
    points: list[SeriesPoint]


class ChartSpec(BaseModel):
    """A validated description of one chart.

    Deliberately has no user_id: scoping is applied by execute() from the
    session, never by the caller or a model.
    """

    model_config = ConfigDict(extra="ignore")

    metric: str
    compare_to: str | None = None
    range: Literal["7d", "30d", "90d", "1y", "custom"] = "30d"
    start: str | None = None
    end: str | None = None
    granularity: Literal["day", "week"] = "day"
    chart: Literal["line", "bar", "area", "stacked_bar"] = "line"

    @field_validator("metric", "compare_to")
    @classmethod
    def known_metric(cls, value: str | None) -> str | None:
        if value is not None and value not in METRICS:
            raise ValueError(
                f"Unknown metric {value!r}. Valid metrics: {', '.join(sorted(METRICS))}"
            )
        return value

    @field_validator("start", "end")
    @classmethod
    def iso_date(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            raise ValueError(f"{value!r} is not a YYYY-MM-DD date") from None
        # Normalise: fromisoformat also accepts "20260722" and week dates, which
        # would compare wrongly against the DB's YYYY-MM-DD text dates.
        return parsed.isoformat()

    @model_validator(mode="after")
    def custom_range_needs_bounds(self) -> ChartSpec:
        if self.range == "custom" and not (self.start and self.end):
            raise ValueError("range='custom' requires both start and end (YYYY-MM-DD)")
        return self


def resolve_range(spec: ChartSpec, today: date | None = None) -> tuple[str, str]:
    if spec.range == "custom":
        return spec.start, spec.end  # type: ignore[return-value]
    effective_today = today or datetime.now().astimezone().date()
    span = RANGE_DAYS[spec.range]
    return (
        (effective_today - timedelta(days=span - 1)).isoformat(),
        effective_today.isoformat(),
    )


def _query_series(
    conn: ConnectionLike,
    user_id: int,
    metric_name: str,
    start: str,
    end: str,
    granularity: str,
) -> Series:
    metric = METRICS[metric_name]
    bucket = "date" if granularity == "day" else "strftime('%Y-W%W', date)"
    sql = (
        f"SELECT {bucket} AS bucket,"
        f" {metric.aggregation}({metric.column}) AS value"
        f" FROM {metric.table}"
        " WHERE user_id = ? AND date BETWEEN ? AND ?"
        f" AND {metric.column} IS NOT NULL"
        " GROUP BY bucket ORDER BY bucket"
    )
    rows = conn.execute(sql, (user_id, start, end)).fetchall()
    points = [
        SeriesPoint(
            date=row["bucket"],
            value=None if row["value"] is None else row["value"] * metric.scale,
        )
        for row in rows
    ]
    return Series(
        metric=metric_name, label=metric.label, unit=metric.unit, points=points
    )


def execute(
    conn: ConnectionLike,
    user_id: int,
    spec: ChartSpec,
    today: date | None = None,
) -> list[Series]:
    start, end = resolve_range(spec, today)
    names = [spec.metric] + ([spec.compare_to] if spec.compare_to else [])
    return [
        _query_series(conn, user_id, name, start, end, spec.granularity)
        for name in names
    ]
