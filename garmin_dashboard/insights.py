"""What is worth knowing today, without an LLM: last night against this
person's own normal, and the few things that changed.

Every statement is arithmetic on synced data. "Usual" is always the user's own
last BASELINE_DAYS days, never a population norm, and anything that can't be
judged yet (new watch, missed night) is left out rather than guessed.
"""

import math
from dataclasses import dataclass
from datetime import date
from typing import Literal

from garmin_dashboard import chart_spec, fitness, records, windows
from garmin_dashboard.user_data import UserData

BASELINE_DAYS = 60
MIN_BASELINE_READINGS = 14

Tone = Literal["good", "watch", "info"]


@dataclass(frozen=True)
class Signal:
    """One overnight reading against the user's usual range (mean ± 1 SD)."""

    metric: str
    label: str
    unit: str
    date: str
    value: float
    usual_low: float
    usual_high: float
    status: Literal["better", "usual", "worse"]
    # Standard deviations from the mean, positive when it is the worse side.
    strain: float


@dataclass(frozen=True)
class Sleep:
    """The last seven nights."""

    nights: int
    average_hours: float
    # Garmin's own nightly recommendation, averaged; None on watches without it.
    need_hours: float | None
    shortfall_hours: float | None
    usual_bedtime: str | None
    usual_wake: str | None
    # How far a typical night's bedtime strays from the usual one.
    bedtime_spread_minutes: int | None


@dataclass(frozen=True)
class Insight:
    key: str
    tone: Tone
    title: str
    detail: str
    link: str | None = None


@dataclass(frozen=True)
class Today:
    date: str
    headline: str
    summary: str
    tone: Tone
    signals: list[Signal]
    sleep: Sleep | None
    insights: list[Insight]


# metric -> whether a higher reading is the worse one.
_SIGNALS = {
    "hrv_last_night": False,
    "resting_hr": True,
    "sleep_hours": False,
    "respiration": True,
}
# Breathing slower than usual isn't an achievement, just not a warning.
_NO_BETTER_SIDE = {"respiration"}
# The ones that move together when the body is fighting something. Short sleep
# on its own is not in that group.
_STRAIN_METRICS = {"hrv_last_night", "resting_hr", "respiration"}
STRAIN_THRESHOLD = 1.5


def _inline(label: str) -> str:
    """A label inside a sentence: "Resting heart rate" loses its capital,
    "HRV overnight" keeps it."""
    return label if label[1:2].isupper() else label[:1].lower() + label[1:]


def _sentence(words: list[str]) -> str:
    text = ", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else words[0]
    return text[0].upper() + text[1:]


def signals(data: UserData) -> list[Signal]:
    """Readings from this morning, or yesterday's while today's hasn't synced."""
    yesterday, today = windows.rolling(2, data.today)
    out = []
    for metric, higher_is_worse in _SIGNALS.items():
        latest = data.latest(metric)
        if latest is None or not yesterday <= latest.date <= today:
            continue
        m = chart_spec.METRICS[metric]
        values = [
            row["value"] * m.scale
            for row in data.conn.execute(
                f"SELECT {m.column} AS value FROM {m.table} WHERE user_id = ?"
                f" AND {m.column} IS NOT NULL AND date >= ? AND date < ?",
                (
                    data.user_id,
                    windows.shift(latest.date, -BASELINE_DAYS),
                    latest.date,
                ),
            )
        ]
        if len(values) < MIN_BASELINE_READINGS:
            continue
        mean = sum(values) / len(values)
        deviation = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))
        if deviation == 0:
            continue
        status = "usual"
        strain = (latest.value - mean) / deviation * (1 if higher_is_worse else -1)
        if strain > 1:
            status = "worse"
        elif strain < -1 and metric not in _NO_BETTER_SIDE:
            status = "better"
        out.append(
            Signal(
                metric=metric,
                label=m.label,
                unit=m.unit,
                date=latest.date,
                value=round(latest.value, 1),
                usual_low=round(mean - deviation, 1),
                usual_high=round(mean + deviation, 1),
                status=status,
                strain=round(strain, 2),
            )
        )
    return out


def _clock(minutes: float) -> str:
    whole = round(minutes) % 1440
    return f"{whole // 60:02d}:{whole % 60:02d}"


def _minutes_from_midnight(stamp: str, day: str) -> float:
    """Minutes after `day` began; an evening bedtime the day before is
    negative, so 23:50 and 00:10 average to midnight, not noon."""
    days = (date.fromisoformat(stamp[:10]) - date.fromisoformat(day)).days
    return days * 1440 + int(stamp[11:13]) * 60 + int(stamp[14:16])


def sleep_week(data: UserData) -> Sleep | None:
    start, end = windows.rolling(7, data.today)
    rows = data.conn.execute(
        "SELECT date, total_seconds, start_local, end_local,"
        " CASE WHEN json_valid(raw_json) THEN"
        " json_extract(raw_json, '$.dailySleepDTO.sleepNeed.actual') END AS need"
        " FROM sleep WHERE user_id = ? AND date BETWEEN ? AND ?"
        " AND total_seconds IS NOT NULL",
        (data.user_id, start, end),
    ).fetchall()
    if len(rows) < 3:
        return None
    hours = [row["total_seconds"] / 3600 for row in rows]
    needs = [row["need"] / 60 for row in rows if isinstance(row["need"], (int, float))]
    need = shortfall = None
    if len(needs) == len(rows):
        need = round(sum(needs) / len(needs), 1)
        shortfall = round(max(0.0, sum(needs) - sum(hours)), 1)
    timed = [row for row in rows if row["start_local"] and row["end_local"]]
    bedtime = wake = spread = None
    if len(timed) >= 3:
        starts = [_minutes_from_midnight(r["start_local"], r["date"]) for r in timed]
        ends = [_minutes_from_midnight(r["end_local"], r["date"]) for r in timed]
        mean = sum(starts) / len(starts)
        bedtime = _clock(mean)
        wake = _clock(sum(ends) / len(ends))
        spread = round(math.sqrt(sum((s - mean) ** 2 for s in starts) / len(starts)))
    return Sleep(
        nights=len(rows),
        average_hours=round(sum(hours) / len(hours), 1),
        need_hours=need,
        shortfall_hours=shortfall,
        usual_bedtime=bedtime,
        usual_wake=wake,
        bedtime_spread_minutes=spread,
    )


def _sleep_insights(sleep: Sleep | None) -> list[Insight]:
    if sleep is None:
        return []
    out = []
    if sleep.shortfall_hours is not None and sleep.shortfall_hours >= 5:
        out.append(
            Insight(
                "sleep_shortfall",
                "watch",
                f"{sleep.shortfall_hours:g} hours short on sleep this week",
                f"You averaged {sleep.average_hours:g} h a night; Garmin suggested"
                f" {sleep.need_hours:g} h.",
                "/?detail=sleep_hours&range=30d",
            )
        )
    if (sleep.bedtime_spread_minutes or 0) >= 60:
        out.append(
            Insight(
                "irregular_bedtime",
                "watch",
                "Your bedtime is moving around",
                f"Around {sleep.usual_bedtime} on average this week, give or take"
                f" {sleep.bedtime_spread_minutes} minutes.",
            )
        )
    return out


def _training_insights(data: UserData, tone: Tone) -> list[Insight]:
    """`tone` is the headline's: "go hard" under "take it easy" helps nobody."""
    state = fitness.compute(data, 1)
    if state.zone == "overreaching":
        return [
            Insight(
                "form_overreaching",
                "watch",
                "Training load is well above what you're used to",
                "The last week was much heavier than your six-week average. An"
                " easy day or two now protects the work you've done.",
                "/insights",
            )
        ]
    if state.zone == "detraining":
        return [
            Insight(
                "form_detraining",
                "info",
                "You're very fresh",
                "Little load lately, so fatigue is gone and fitness is slowly"
                " fading. Ideal before a race; otherwise a good time to build.",
                "/insights",
            )
        ]
    if state.zone == "fresh" and tone == "good":
        return [
            Insight(
                "form_fresh",
                "good",
                "You're fresh",
                "Fatigue has cleared faster than fitness: a good day for a hard"
                " session or a race.",
                "/insights",
            )
        ]
    return []


# metric -> (smallest change worth mentioning, whether lower is better, name,
# days with a reading that the last 30 must have; the 90 before need twice
# that). VO2 max is only measured on days with a suitable run or ride.
_TRENDS = {
    "resting_hr": (2.0, True, "Resting heart rate", 15),
    "hrv_last_night": (4.0, False, "Overnight HRV", 15),
    "vo2_max": (1.0, False, "VO2 max", 3),
}


def _trend_insights(data: UserData) -> list[Insight]:
    """The last 30 days against the 90 before them."""
    out = []
    for metric, (threshold, lower_is_better, name, enough) in _TRENDS.items():
        now = data.rolling_avg(metric, 30, min_days=enough)
        before = data.rolling_avg(metric, 90, offset=30, min_days=enough * 2)
        if now is None or before is None or abs(now - before) < threshold:
            continue
        change = now - before
        better = (change < 0) == lower_is_better
        unit = chart_spec.METRICS[metric].unit
        out.append(
            Insight(
                f"trend_{metric}",
                "good" if better else "watch",
                f"{name} is {'up' if change > 0 else 'down'} {abs(change):.1f} {unit}",
                f"{now:.1f} over the last 30 days, {before:.1f} over the 90"
                " before that.",
                f"/?detail={metric}&range=1y",
            )
        )
    return out


def _event_insights(data: UserData) -> list[Insight]:
    out = []
    week_ago = windows.shift(data.today.isoformat(), -7)
    # A first-ever effort beats nothing, so it isn't news.
    fresh = [
        r
        for r in records.personal_records(data)
        if r.date >= week_ago and r.previous is not None
    ]
    if fresh:
        out.append(
            Insight(
                "new_records",
                "good",
                "New personal best" + ("s" if len(fresh) > 1 else "") + " this week",
                _sentence([_inline(r.label) for r in fresh[:3]]) + ".",
                "/insights",
            )
        )
    races = data.upcoming_races()
    if races:
        days = (date.fromisoformat(races[0].date) - data.today).days
        if days <= 14:
            when = {0: "today", 1: "tomorrow"}.get(days, f"in {days} days")
            out.append(
                Insight(
                    "race",
                    "info",
                    f"{races[0].name} is {when}",
                    "Keep the load light and the bedtime regular.",
                )
            )
    streak = records.step_goal_streak(data)
    if streak.current >= 3:
        at_best = streak.current == streak.best and streak.current > 3
        out.append(
            Insight(
                "step_streak",
                "good",
                f"{streak.current} days in a row at your step goal",
                "That's your longest streak yet."
                if at_best
                else f"Your longest is {streak.best}.",
            )
        )
    for row in data.conn.execute(
        "SELECT display_name, total_distance, maximum_meters FROM gear"
        " WHERE user_id = ? AND status IS NOT 'retired' AND maximum_meters > 0"
        " AND total_distance >= maximum_meters * 0.9",
        (data.user_id,),
    ):
        out.append(
            Insight(
                f"gear_{row['display_name']}",
                "watch",
                f"{row['display_name'] or 'Your gear'} is nearly worn out",
                f"{row['total_distance'] / 1000:.0f} of"
                f" {row['maximum_meters'] / 1000:.0f} km.",
            )
        )
    return out


def _headline(data: UserData, found: list[Signal]) -> tuple[str, str, Tone]:
    strained = [
        s for s in found if s.metric in _STRAIN_METRICS and s.strain >= STRAIN_THRESHOLD
    ]
    if len(strained) >= 2:
        summary = (
            f"{_sentence([_inline(s.label) for s in strained[:2]])} are both well outside your usual"
            " range. That can follow hard training, alcohol or poor sleep, or come"
            " before getting sick. Go easy today."
        )
        return "Your body is under strain", summary, "watch"
    worse = [_inline(s.label) for s in found if s.status == "worse"]
    readiness = data.latest_readiness()
    if readiness and readiness.date == data.today.isoformat():
        score = f"Training readiness is {readiness.score}"
        if readiness.score >= 75 and worse:
            summary = (
                f"{score}, but outside your usual range: {', '.join(worse)}. Warm up"
                " and see how you feel before going hard."
            )
            return "Mostly ready", summary, "info"
        if readiness.score >= 75:
            summary = f"{score} and nothing stands out against it."
            return "Ready for a hard session", summary, "good"
        if readiness.score < 50:
            summary = f"{score}. Rest, or keep it short and relaxed."
            return "Take it easy today", summary, "watch"
        summary = f"{score}: fine for easy or moderate work."
        return "A steady day", summary, "info"
    if not found:
        summary = (
            "Wear your watch overnight and sync it. Your readings are compared"
            " with your own normal once there are two weeks of them."
        )
        return "Nothing from last night yet", summary, "info"
    if worse:
        summary = f"Outside your usual range: {', '.join(worse)}."
        return "Mostly normal, with something to watch", summary, "watch"
    summary = "Last night's readings look like a normal night for you."
    return "All in your usual range", summary, "good"


def today(data: UserData) -> Today:
    found = signals(data)
    headline, summary, tone = _headline(data, found)
    sleep = sleep_week(data)
    insights = [
        *_sleep_insights(sleep),
        *_training_insights(data, tone),
        *_event_insights(data),
        *_trend_insights(data),
    ]
    order: dict[Tone, int] = {"watch": 0, "good": 1, "info": 2}
    return Today(
        date=data.today.isoformat(),
        headline=headline,
        summary=summary,
        tone=tone,
        signals=found,
        sleep=sleep,
        insights=sorted(insights, key=lambda i: order[i.tone]),
    )
