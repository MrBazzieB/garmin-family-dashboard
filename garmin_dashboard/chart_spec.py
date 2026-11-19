from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from garmin_dashboard import windows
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
    description: str = ""


METRICS: dict[str, Metric] = {
    "steps": Metric(
        "daily_summary",
        "steps",
        "sum",
        "Steps",
        "steps",
        description="Total steps recorded by the watch for the day.",
    ),
    "distance_km": Metric(
        "daily_summary",
        "distance_m",
        "sum",
        "Distance",
        "km",
        0.001,
        description="Total distance covered during all tracked movement for the day.",
    ),
    "calories": Metric(
        "daily_summary",
        "calories",
        "sum",
        "Calories",
        "kcal",
        description="Total calories burned including resting metabolic rate and activity.",
    ),
    "active_minutes": Metric(
        "daily_summary",
        "active_minutes",
        "sum",
        "Active minutes",
        "min",
        description="Minutes spent at moderate or vigorous intensity as logged by the watch.",
    ),
    "floors_climbed": Metric(
        "daily_summary",
        "floors_climbed",
        "sum",
        "Floors climbed",
        "floors",
        description="Number of floors of elevation gain recorded by the barometric altimeter.",
    ),
    "resting_hr": Metric(
        "daily_summary",
        "resting_hr",
        "avg",
        "Resting heart rate",
        "bpm",
        description="Lowest heart rate recorded during a rest period, Garmin's daily resting HR estimate.",
    ),
    "max_hr": Metric(
        "daily_summary",
        "max_hr",
        "max",
        "Max heart rate",
        "bpm",
        description="Peak heart rate recorded across all activities and passive monitoring for the day.",
    ),
    "avg_stress": Metric(
        "daily_summary",
        "avg_stress",
        "avg",
        "Stress",
        "score",
        description="Average stress level (0–100) derived from heart-rate variability throughout the day.",
    ),
    "body_battery_high": Metric(
        "daily_summary",
        "body_battery_high",
        "max",
        "Body Battery high",
        "%",
        description="Highest Body Battery level reached during the day, reflecting peak energy reserves.",
    ),
    "body_battery_low": Metric(
        "daily_summary",
        "body_battery_low",
        "avg",
        "Body Battery low",
        "%",
        description="Lowest Body Battery level of the day, showing how far reserves were depleted.",
    ),
    "body_battery_current": Metric(
        "daily_summary",
        "body_battery_current",
        "avg",
        "Body Battery",
        "%",
        description="Body Battery level recorded for the day, reflecting overnight recovery minus daytime drain.",
    ),
    "sleep_hours": Metric(
        "sleep",
        "total_seconds",
        "avg",
        "Sleep",
        "h",
        1 / 3600,
        description="Total time asleep (all stages combined), as tracked by the watch overnight.",
    ),
    "deep_sleep_hours": Metric(
        "sleep",
        "deep_seconds",
        "avg",
        "Deep sleep",
        "h",
        1 / 3600,
        description="Time spent in deep (slow-wave) sleep, the most physically restorative stage.",
    ),
    "light_sleep_hours": Metric(
        "sleep",
        "light_seconds",
        "avg",
        "Light sleep",
        "h",
        1 / 3600,
        description="Time spent in light sleep, the transitional stage between wake and deeper sleep.",
    ),
    "rem_sleep_hours": Metric(
        "sleep",
        "rem_seconds",
        "avg",
        "REM sleep",
        "h",
        1 / 3600,
        description="Time in REM sleep, associated with memory consolidation and cognitive recovery.",
    ),
    "awake_hours": Metric(
        "sleep",
        "awake_seconds",
        "avg",
        "Awake",
        "h",
        1 / 3600,
        description="Time spent awake during the sleep window, as detected by movement and heart rate.",
    ),
    "sleep_score": Metric(
        "sleep",
        "sleep_score",
        "avg",
        "Sleep score",
        "score",
        description="Garmin's overall sleep quality score (0–100) based on duration, stages, and HRV.",
    ),
    "respiration": Metric(
        "sleep",
        "avg_respiration",
        "avg",
        "Respiration",
        "brpm",
        description="Average breaths per minute during sleep, an indicator of respiratory health.",
    ),
    "weight_kg": Metric(
        "body_comp",
        "weight_g",
        "avg",
        "Weight",
        "kg",
        0.001,
        description="Body weight measured by a connected Garmin scale or manual entry.",
    ),
    "bmi": Metric(
        "body_comp",
        "bmi",
        "avg",
        "BMI",
        "",
        description="Body Mass Index calculated from weight and height recorded in the Garmin profile.",
    ),
    "body_fat_pct": Metric(
        "body_comp",
        "body_fat_pct",
        "avg",
        "Body fat",
        "%",
        description="Body fat percentage measured by the Garmin scale's bioelectrical impedance.",
    ),
    "activity_duration_hours": Metric(
        "activities",
        "duration_seconds",
        "sum",
        "Training time",
        "h",
        1 / 3600,
        description="Total time spent in tracked activities (runs, rides, etc.) for the period.",
    ),
    "activity_distance_km": Metric(
        "activities",
        "distance_m",
        "sum",
        "Activity distance",
        "km",
        0.001,
        description="Total GPS distance covered across all recorded activities for the period.",
    ),
    "training_load": Metric(
        "activities",
        "training_load",
        "sum",
        "Training load",
        "load",
        description="Garmin's composite training load score summed across activities, reflecting workout stress.",
    ),
    # --- Performance & readiness (milestone 8). Garmin computes these; we
    # store and chart them. All live on performance_daily, keyed (user_id, date).
    "training_readiness": Metric(
        "performance_daily",
        "readiness_score",
        "avg",
        "Training readiness",
        "score",
        description="Garmin's daily readiness score (0–100) combining sleep, HRV, recovery, and recent load.",
    ),
    # Garmin returns recoveryTime in minutes (probed values 1 and 338), so the
    # unit is min and there is no scale.
    "readiness_recovery_time": Metric(
        "performance_daily",
        "readiness_recovery_time",
        "avg",
        "Recovery time",
        "min",
        description="Estimated minutes until you are fully recovered, as reported by Garmin's readiness engine.",
    ),
    "readiness_acute_load": Metric(
        "performance_daily",
        "readiness_acute_load",
        "avg",
        "Acute load",
        "load",
        description="Short-term training load over the past 7 days used by Garmin to calculate readiness.",
    ),
    # Sparse by design: only present on dates Garmin recomputed it.
    "vo2_max": Metric(
        "performance_daily",
        "vo2_max",
        "max",
        "VO2 max",
        "ml/kg/min",
        description="Maximal aerobic capacity estimate (ml O2/kg/min); only written on dates Garmin recomputed it.",
    ),
    "hrv_last_night": Metric(
        "performance_daily",
        "hrv_last_night_avg",
        "avg",
        "HRV overnight",
        "ms",
        description="Average heart-rate variability while you slept, in milliseconds — Garmin's main recovery signal.",
    ),
    "hrv_weekly": Metric(
        "performance_daily",
        "hrv_weekly_avg",
        "avg",
        "HRV weekly average",
        "ms",
        description="Rolling 7-night average HRV used by Garmin to establish your personal baseline.",
    ),
    "endurance_score": Metric(
        "performance_daily",
        "endurance_score",
        "avg",
        "Endurance score",
        "score",
        description="Garmin's endurance fitness score derived from your VO2 max history and long-effort activities.",
    ),
    "hrv_5min_high": Metric(
        "performance_daily",
        "hrv_last_night_5min_high",
        "max",
        "HRV 5-min high",
        "ms",
        description="Highest 5-minute HRV average recorded overnight, capturing your peak parasympathetic recovery.",
    ),
    "hill_score": Metric(
        "performance_daily",
        "hill_score",
        "avg",
        "Hill score",
        "score",
        description="Garmin's composite score for hill-running fitness combining strength and endurance components.",
    ),
    "hill_strength_score": Metric(
        "performance_daily",
        "hill_strength_score",
        "avg",
        "Hill strength",
        "score",
        description="The strength component of hill score, reflecting power output on uphill efforts.",
    ),
    "hill_endurance_score": Metric(
        "performance_daily",
        "hill_endurance_score",
        "avg",
        "Hill endurance",
        "score",
        description="The endurance component of hill score, reflecting sustained aerobic effort on climbs.",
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
        description="Sleep quality score as assessed by Garmin's readiness engine, distinct from the standalone sleep score.",
    ),
    "moderate_intensity_minutes": Metric(
        "performance_daily",
        "moderate_intensity_minutes",
        "sum",
        "Moderate intensity",
        "min",
        description="Daily moderate-aerobic-intensity minutes logged by Garmin; sum over a range toward the WHO 150 min/week guideline.",
    ),
    "vigorous_intensity_minutes": Metric(
        "performance_daily",
        "vigorous_intensity_minutes",
        "sum",
        "Vigorous intensity",
        "min",
        description="Daily vigorous-aerobic-intensity minutes logged by Garmin; vigorous minutes count double toward the WHO 75 min/week guideline.",
    ),
    "fitness_age": Metric(
        "performance_daily",
        "fitness_age",
        "avg",
        "Fitness age",
        "years",
        description="Garmin's estimate of your physiological age based on resting HR, BMI, and vigorous activity minutes.",
    ),
    "running_tolerance": Metric(
        "performance_daily",
        "running_tolerance",
        "avg",
        "Running tolerance",
        "load",
        description="Garmin's estimate of the sustainable weekly running load your body can currently absorb.",
    ),
}

SLEEP_STAGE_METRICS: list[str] = [
    "deep_sleep_hours",
    "light_sleep_hours",
    "rem_sleep_hours",
    "awake_hours",
]

RANGE_DAYS: dict[str, int] = {"7d": 7, "30d": 30, "90d": 90, "1y": 365}


def aggregate(metric_name: str, values: list[float]) -> float:
    """Roll daily values up with the metric's own aggregation: 'run 60 km'
    sums, 'average 8 h sleep' averages, 'max HR' takes the peak."""
    aggregation = METRICS[metric_name].aggregation
    if aggregation == "sum":
        return sum(values)
    if aggregation == "max":
        return max(values)
    return sum(values) / len(values)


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

    metric: str = Field(description="A metric name from the catalogue.")
    compare_to: str | None = Field(
        default=None, description="A second metric overlaid on the same chart."
    )
    range: Literal["7d", "30d", "90d", "1y", "custom"] = "30d"
    start: str | None = Field(
        default=None, description="YYYY-MM-DD; with end, for range 'custom'."
    )
    end: str | None = Field(default=None, description="YYYY-MM-DD.")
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


def resolve_range(spec: ChartSpec, today: date) -> windows.Window:
    if spec.range == "custom":
        return spec.start, spec.end  # type: ignore[return-value]
    return windows.rolling(RANGE_DAYS[spec.range], today)


def _query_series(
    conn: ConnectionLike,
    user_id: int,
    metric_name: str,
    start: str,
    end: str,
    granularity: str,
) -> Series:
    metric = METRICS[metric_name]
    # A week bucket is labelled by its Monday's ISO date: SQLite's 'weekday 0'
    # moves forward to Sunday, so six days back is the Mon-Sun week's start.
    # Unlike strftime('%W'), a week spanning New Year stays one bucket.
    bucket = "date" if granularity == "day" else "date(date, 'weekday 0', '-6 days')"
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
    start, end = resolve_range(spec, today or windows.today())
    names = [spec.metric] + ([spec.compare_to] if spec.compare_to else [])
    return [
        _query_series(conn, user_id, name, start, end, spec.granularity)
        for name in names
    ]
