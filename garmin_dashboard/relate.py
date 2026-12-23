"""Do two metrics move together? Pairs of daily values, optionally with the
second one a day later ("does today's stress show up in tomorrow's HRV?")."""

import math
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from garmin_dashboard import chart_spec, windows
from garmin_dashboard.user_data import UserData

# Below this many paired days a coefficient is mostly noise.
MIN_PAIRS = 14

Strength = Literal["too_few_days", "none", "weak", "moderate", "strong"]


class RelateSpec(BaseModel):
    """No user_id, like ChartSpec: scoping comes from the session."""

    x: str
    y: str
    lag_days: Literal[0, 1] = 0
    days: int = Field(default=180, ge=30, le=1095)

    @field_validator("x", "y")
    @classmethod
    def known_metric(cls, value: str) -> str:
        if value not in chart_spec.METRICS:
            raise ValueError(f"Unknown metric {value!r}")
        return value


class Pair(BaseModel):
    date: str
    x: float
    y: float


class Relation(BaseModel):
    pairs: list[Pair]
    # Spearman's rank correlation: one freak day can't create a relationship.
    correlation: float | None
    strength: Strength


def _ranks(values: list[float]) -> list[float]:
    """Average ranks, so tied values share one."""
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2
        i = j + 1
    return ranks


def correlation(xs: list[float], ys: list[float]) -> float | None:
    """None when either side never changes."""
    rx, ry = _ranks(xs), _ranks(ys)
    mean = (len(xs) - 1) / 2
    cov = sum((a - mean) * (b - mean) for a, b in zip(rx, ry, strict=True))
    spread = math.sqrt(
        sum((a - mean) ** 2 for a in rx) * sum((b - mean) ** 2 for b in ry)
    )
    return cov / spread if spread else None


def _persistence(values: list[float]) -> float:
    """How much a day's rank repeats the day before's: 0 not at all, 1 fully."""
    ranks = _ranks(values)
    mean = (len(ranks) - 1) / 2
    spread = sum((r - mean) ** 2 for r in ranks)
    if spread == 0:
        return 0.0
    return sum((a - mean) * (b - mean) for a, b in pairwise(ranks)) / spread


def independent_days(xs: list[float], ys: list[float]) -> float:
    """How many independent days these are worth (Bartlett). Weight today is
    nearly weight yesterday: 180 days of two slow drifts hold only a handful of
    separate observations, and any two drifts line up by accident."""
    shared = max(0.0, _persistence(xs) * _persistence(ys))
    return len(xs) * (1 - shared) / (1 + shared)


def strength_of(r: float | None, n: int, independent: float) -> Strength:
    if n < MIN_PAIRS or r is None:
        return "too_few_days"
    # A coefficient this small could easily be chance.
    if independent <= 3 or abs(r) < max(0.1, 2 / math.sqrt(independent - 1)):
        return "none"
    if abs(r) < 0.3:
        return "weak"
    return "moderate" if abs(r) < 0.5 else "strong"


def _daily(data: UserData, metric: str, days: int) -> dict[str, float]:
    start, end = windows.rolling(days, data.today)
    series = chart_spec.execute(
        data.conn,
        data.user_id,
        chart_spec.ChartSpec(metric=metric, range="custom", start=start, end=end),
        data.today,
    )[0]
    return {p.date: p.value for p in series.points if p.value is not None}


def relate(data: UserData, spec: RelateSpec) -> Relation:
    xs = _daily(data, spec.x, spec.days)
    ys = _daily(data, spec.y, spec.days)
    pairs = [
        Pair(date=day, x=x, y=y)
        for day, x in xs.items()
        if (y := ys.get(windows.shift(day, spec.lag_days))) is not None
    ]
    x_values, y_values = [p.x for p in pairs], [p.y for p in pairs]
    r = correlation(x_values, y_values) if pairs else None
    return Relation(
        pairs=pairs,
        correlation=None if r is None else round(r, 2),
        strength=strength_of(
            r, len(pairs), independent_days(x_values, y_values) if pairs else 0
        ),
    )
