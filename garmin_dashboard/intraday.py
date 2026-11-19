"""Intraday query layer, mirroring chart_spec.py's structure and guarantees.

ChartSpec asks "many days, one value each"; IntradaySpec asks "one day, many
points within it" — a separate spec and endpoint rather than a resolution flag,
so neither type pretends to be two things.
"""

import math
from dataclasses import dataclass
from datetime import date as date_type

from pydantic import BaseModel, ConfigDict, Field, field_validator

from garmin_dashboard.db import ConnectionLike


@dataclass(frozen=True)
class SeriesDef:
    label: str
    unit: str


INTRADAY_SERIES: dict[str, SeriesDef] = {
    "heart_rate": SeriesDef("Heart rate", "bpm"),
    "stress": SeriesDef("Stress", "score"),
    "body_battery": SeriesDef("Body Battery", "%"),
    "spo2": SeriesDef("SpO2", "%"),
    "respiration": SeriesDef("Respiration", "brpm"),
}

# Downsampling is server-side and not caller-controllable: a day of heart rate
# is ~720 points and five series is ~3,600, which Recharts on a phone will not
# enjoy. No request field influences the bucket width.
TARGET_POINTS = 180


class IntradayPoint(BaseModel):
    offset_seconds: int
    value: float | None


class IntradaySeries(BaseModel):
    series: str
    label: str
    unit: str
    points: list[IntradayPoint]


class IntradaySpec(BaseModel):
    """One day of intraday series. Deliberately has no user_id: scoping is
    applied by execute() from the session, never by the caller or a model."""

    model_config = ConfigDict(extra="ignore")

    date: str = Field(description="YYYY-MM-DD.")
    series: list[str] = Field(
        default_factory=lambda: list(INTRADAY_SERIES),
        description="Any of: " + ", ".join(INTRADAY_SERIES) + ". Default: all.",
    )

    @field_validator("date")
    @classmethod
    def iso_date(cls, value: str) -> str:
        try:
            parsed = date_type.fromisoformat(value)
        except ValueError:
            raise ValueError(f"{value!r} is not a YYYY-MM-DD date") from None
        return parsed.isoformat()

    @field_validator("series")
    @classmethod
    def known_series(cls, value: list[str]) -> list[str]:
        for name in value:
            if name not in INTRADAY_SERIES:
                raise ValueError(
                    f"Unknown series {name!r}."
                    f" Valid series: {', '.join(sorted(INTRADAY_SERIES))}"
                )
        return value


def _query_series(
    conn: ConnectionLike, user_id: int, name: str, date: str
) -> IntradaySeries:
    definition = INTRADAY_SERIES[name]
    row = conn.execute(
        "SELECT COUNT(*) AS n, MAX(offset_seconds) AS max_offset"
        " FROM intraday_point WHERE user_id = ? AND date = ? AND series = ?",
        (user_id, date, name),
    ).fetchone()
    count, max_offset = row["n"], row["max_offset"]

    if count <= TARGET_POINTS:
        rows = conn.execute(
            "SELECT offset_seconds, value FROM intraday_point"
            " WHERE user_id = ? AND date = ? AND series = ?"
            " ORDER BY offset_seconds",
            (user_id, date, name),
        ).fetchall()
        points = [
            IntradayPoint(offset_seconds=r["offset_seconds"], value=r["value"])
            for r in rows
        ]
    else:
        bucket = max(1, math.ceil((max_offset + 1) / TARGET_POINTS))
        # AVG ignores NULLs; a bucket of pure off-wrist gaps stays NULL, so the
        # chart shows a gap rather than a fabricated reading.
        rows = conn.execute(
            "SELECT MIN(offset_seconds) AS offset_seconds, AVG(value) AS value"
            " FROM intraday_point"
            " WHERE user_id = ? AND date = ? AND series = ?"
            " GROUP BY offset_seconds / ? ORDER BY offset_seconds",
            (user_id, date, name, bucket),
        ).fetchall()
        points = [
            IntradayPoint(offset_seconds=r["offset_seconds"], value=r["value"])
            for r in rows
        ]
    return IntradaySeries(
        series=name, label=definition.label, unit=definition.unit, points=points
    )


def execute(
    conn: ConnectionLike, user_id: int, spec: IntradaySpec
) -> list[IntradaySeries]:
    """The only path to intraday data. user_id comes from the session."""
    return [_query_series(conn, user_id, name, spec.date) for name in spec.series]
