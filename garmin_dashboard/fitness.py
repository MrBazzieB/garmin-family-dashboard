"""Fitness, fatigue and form: the training-load model TrainingPeaks and
intervals.icu popularised, run on the load Garmin gives every activity.

Fitness is a slow (42-day) exponential average of daily load, fatigue a fast
(7-day) one, and form is fitness minus fatigue. Garmin's load is EPOC-based, not TSS, so the absolute numbers are its
own scale. Form is therefore judged as a share of fitness, which has no scale.

Both averages start from the first load ever synced, not from zero: each is
divided by the weight it has gathered so far. Without that, fitness takes four
months to catch up with fatigue and steady training reads as overreaching.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from garmin_dashboard.user_data import UserData

FITNESS_DAYS = 42
FATIGUE_DAYS = 7

Zone = Literal["overreaching", "building", "steady", "fresh", "detraining"]

# Lower bound of form as a percentage of fitness, first match wins. These are
# intervals.icu's, except its 20 for the top one: two days off after steady
# training reach that, and nobody detrains in a weekend. Four days off reach 35.
_ZONES: tuple[tuple[float, Zone], ...] = (
    (35, "detraining"),
    (5, "fresh"),
    (-10, "steady"),
    (-30, "building"),
)


@dataclass(frozen=True)
class Day:
    date: str
    load: float
    fitness: float
    fatigue: float
    form: float


@dataclass(frozen=True)
class Fitness:
    days: list[Day]
    # Before this date fitness rests on less than its own six weeks and nothing
    # is judged by it; None when there is no load at all.
    settled_from: str | None
    zone: Zone | None
    form_pct: float | None
    # Fitness now minus fitness 28 days ago.
    change_28d: float | None


def zone_of(form_pct: float) -> Zone:
    return next((zone for floor, zone in _ZONES if form_pct >= floor), "overreaching")


def compute(data: UserData, days: int) -> Fitness:
    """The last `days` days, computed from the first load ever recorded so the
    averages are as settled as the history allows."""
    loads = {
        row["date"]: row["load"]
        for row in data.conn.execute(
            "SELECT date, SUM(training_load) AS load FROM activities"
            " WHERE user_id = ? AND training_load > 0 AND date <= ? GROUP BY date",
            (data.user_id, data.today.isoformat()),
        )
    }
    if not loads:
        return Fitness([], None, None, None, None)
    first = date.fromisoformat(min(loads))
    slow = fast = 0.0
    out: list[Day] = []
    for offset in range((data.today - first).days + 1):
        day = (first + timedelta(days=offset)).isoformat()
        load = loads.get(day, 0.0)
        slow += (load - slow) / FITNESS_DAYS
        fast += (load - fast) / FATIGUE_DAYS
        fitness = slow / (1 - (1 - 1 / FITNESS_DAYS) ** (offset + 1))
        fatigue = fast / (1 - (1 - 1 / FATIGUE_DAYS) ** (offset + 1))
        form = fitness - fatigue
        out.append(
            Day(
                day,
                round(load, 1),
                round(fitness, 1),
                round(fatigue, 1),
                round(form, 1),
            )
        )
    settled = first + timedelta(days=FITNESS_DAYS)
    zone = form_pct = change = None
    if settled <= data.today and out[-1].fitness > 0:
        form_pct = round(out[-1].form / out[-1].fitness * 100, 1)
        zone = zone_of(form_pct)
        if len(out) > FITNESS_DAYS + 28:
            change = round(out[-1].fitness - out[-29].fitness, 1)
    return Fitness(out[-days:], settled.isoformat(), zone, form_pct, change)
