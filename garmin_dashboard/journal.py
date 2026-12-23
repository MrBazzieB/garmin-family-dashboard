"""Daily journal, and what each tag does to the night that follows.

A tag on Tuesday is compared with Wednesday's readings: Garmin files a night's
sleep, HRV and resting heart rate under the morning it ends on.
"""

import math
from dataclasses import dataclass, replace
from datetime import date as date_type
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from garmin_dashboard import chart_spec, db, windows
from garmin_dashboard.user_data import UserData

SUGGESTED_TAGS = (
    "alcohol",
    "late meal",
    "late caffeine",
    "late screen time",
    "stressful day",
    "sick",
    "sore",
    "travel",
    "nap",
    "stretching",
    "meditation",
    "sauna",
)

MAX_TAGS = 12
TAG_MAX_LEN = 30
NOTE_MAX_LEN = 2000

# metric -> whether a higher reading is the better one.
_NEXT_MORNING = {
    "hrv_last_night": True,
    "resting_hr": False,
    "sleep_score": True,
    "sleep_hours": True,
    "training_readiness": True,
}

# Fewer mornings than this on either side and the averages say nothing.
MIN_DAYS = 5

# Of the differences called better or worse, the share allowed to be chance.
FALSE_DISCOVERY_RATE = 0.05


class EntryIn(BaseModel):
    """Changes to one day; a field left out stays as it is."""

    model_config = ConfigDict(extra="forbid")

    mood: int | None = Field(default=None, ge=1, le=5)
    note: str | None = Field(default=None, max_length=NOTE_MAX_LEN)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS)

    @field_validator("note")
    @classmethod
    def blank_note_is_none(cls, value: str | None) -> str | None:
        return (value or "").strip() or None

    @field_validator("tags")
    @classmethod
    def normalise_tags(cls, value: list[str]) -> list[str]:
        """Case and spacing don't make a different tag, or "Alcohol" and
        "alcohol " would each get half the evidence."""
        tags = []
        for raw in value:
            tag = " ".join(raw.split()).lower()
            if not tag:
                raise ValueError("a tag can't be blank")
            if len(tag) > TAG_MAX_LEN:
                raise ValueError(f"a tag is at most {TAG_MAX_LEN} characters")
            if tag not in tags:
                tags.append(tag)
        return tags


@dataclass(frozen=True)
class Entry:
    date: str
    mood: int | None
    note: str | None
    tags: list[str]


def save(data: UserData, day: str, changes: EntryIn) -> Entry:
    """Change the fields that were given and keep the rest: the dashboard card
    has no note field, and must not erase one written elsewhere. A day left
    with nothing in it is removed: a blank save isn't evidence of a day without
    any tags."""
    key = (data.user_id, day)
    with db.transaction(data.conn):
        stored = next(iter(entries(data, day, day)), Entry(day, None, None, []))
        entry = replace(stored, **changes.model_dump(exclude_unset=True))
        data.conn.execute(
            "DELETE FROM journal_tags WHERE user_id = ? AND date = ?", key
        )
        if entry.mood is None and entry.note is None and not entry.tags:
            data.conn.execute(
                "DELETE FROM journal_days WHERE user_id = ? AND date = ?", key
            )
        else:
            data.conn.execute(
                "INSERT INTO journal_days (user_id, date, mood, note)"
                " VALUES (?, ?, ?, ?) ON CONFLICT(user_id, date) DO UPDATE SET"
                " mood = excluded.mood, note = excluded.note,"
                " updated_at = datetime('now')",
                (*key, entry.mood, entry.note),
            )
            data.conn.executemany(
                "INSERT INTO journal_tags (user_id, date, tag) VALUES (?, ?, ?)",
                [(*key, tag) for tag in entry.tags],
            )
    return replace(entry, tags=sorted(entry.tags))


def entries(data: UserData, start: str, end: str) -> list[Entry]:
    """Newest first."""
    window = (data.user_id, start, end)
    tags: dict[str, list[str]] = {}
    for row in data.conn.execute(
        "SELECT date, tag FROM journal_tags WHERE user_id = ?"
        " AND date BETWEEN ? AND ? ORDER BY tag",
        window,
    ):
        tags.setdefault(row["date"], []).append(row["tag"])
    rows = data.conn.execute(
        "SELECT date, mood, note FROM journal_days WHERE user_id = ?"
        " AND date BETWEEN ? AND ? ORDER BY date DESC",
        window,
    ).fetchall()
    return [
        Entry(r["date"], r["mood"], r["note"], tags.get(r["date"], [])) for r in rows
    ]


def tag_choices(data: UserData) -> list[str]:
    """The user's own tags, most used first, then the suggestions they haven't
    used yet."""
    used = [
        row["tag"]
        for row in data.conn.execute(
            "SELECT tag FROM journal_tags WHERE user_id = ? GROUP BY tag"
            " ORDER BY COUNT(*) DESC, tag",
            (data.user_id,),
        )
    ]
    return used + [t for t in SUGGESTED_TAGS if t not in used]


@dataclass(frozen=True)
class Effect:
    metric: str
    label: str
    unit: str
    with_tag: float
    without_tag: float
    days_with: int
    days_without: int
    verdict: Literal["better", "worse", "unclear"]


@dataclass(frozen=True)
class TagImpact:
    tag: str
    days: int
    effects: list[Effect]


def _two_sided_p(t: float, df: int) -> float:
    """Chance of a t at least this far from zero, for whole degrees of freedom
    (Abramowitz & Stegun 26.7.3 and 26.7.4)."""
    angle = math.atan(abs(t) / math.sqrt(df))
    cos2 = math.cos(angle) ** 2
    term = total = 1.0
    if df % 2:
        for k in range(3, df - 1, 2):
            term *= cos2 * (k - 1) / k
            total += term
        tail = math.sin(angle) * math.cos(angle) * total if df > 1 else 0.0
        return 1 - 2 / math.pi * (angle + tail)
    for k in range(2, df - 1, 2):
        term *= cos2 * (k - 1) / k
        total += term
    return 1 - math.sin(angle) * total


def _chance(a: list[float], b: list[float]) -> float:
    """Welch's t-test: how likely two samples of the same thing are to differ
    this much. 1 when neither side varies at all, which says nothing."""

    def summary(values: list[float]) -> tuple[float, float, int]:
        mean = sum(values) / len(values)
        spread = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
        return mean, spread / len(values), len(values) - 1

    (mean_a, error_a, df_a), (mean_b, error_b, df_b) = summary(a), summary(b)
    error = error_a + error_b
    if error == 0:
        return 1.0
    df = error**2 / (error_a**2 / df_a + error_b**2 / df_b)
    return _two_sided_p((mean_a - mean_b) / math.sqrt(error), max(1, int(df)))


def _cutoff(chances: list[float]) -> float:
    """Benjamini-Hochberg: the largest chance that still counts as a finding.
    A dozen tags against five readings is sixty comparisons, and at the usual
    1 in 20 three of them would look real by luck alone."""
    ranked = sorted(chances)
    passing = [
        p
        for rank, p in enumerate(ranked, start=1)
        if p <= FALSE_DISCOVERY_RATE * rank / len(ranked)
    ]
    return passing[-1] if passing else -1.0


def impact(data: UserData) -> list[TagImpact]:
    """Mornings after each tag against mornings after journaled days without
    it. Days with no entry count for neither side: not writing "alcohol" down
    is not the same as not drinking.

    A difference is called better or worse only when it is unlikely to be
    chance given how many comparisons are on the page; the rest are "unclear"
    rather than findings."""
    journal = entries(data, "0001-01-01", data.today.isoformat())
    if not journal:
        return []
    readings: dict[str, dict[str, float]] = {}
    for metric in _NEXT_MORNING:
        m = chart_spec.METRICS[metric]
        readings[metric] = {
            row["date"]: row["value"] * m.scale
            for row in data.conn.execute(
                f"SELECT date, {m.column} AS value FROM {m.table}"
                f" WHERE user_id = ? AND {m.column} IS NOT NULL AND date > ?",
                (data.user_id, journal[-1].date),
            )
        }

    def mornings_after(days: list[str], metric: str) -> list[float]:
        found = (readings[metric].get(windows.shift(d, 1)) for d in days)
        return [v for v in found if v is not None]

    tagged_days = {
        tag: [e.date for e in journal if tag in e.tags]
        for tag in sorted({t for e in journal for t in e.tags})
    }
    samples: dict[tuple[str, str], tuple[list[float], list[float]]] = {}
    for tag, tagged in tagged_days.items():
        untagged = [e.date for e in journal if tag not in e.tags]
        for metric in _NEXT_MORNING:
            pair = mornings_after(tagged, metric), mornings_after(untagged, metric)
            if min(map(len, pair)) >= MIN_DAYS:
                samples[tag, metric] = pair
    chances = {key: _chance(*pair) for key, pair in samples.items()}
    cutoff = _cutoff(list(chances.values()))

    impacts = {tag: TagImpact(tag, len(days), []) for tag, days in tagged_days.items()}
    for (tag, metric), (after, otherwise) in samples.items():
        with_tag, without_tag = (sum(v) / len(v) for v in (after, otherwise))
        verdict = "unclear"
        if chances[tag, metric] <= cutoff:
            better = (with_tag > without_tag) == _NEXT_MORNING[metric]
            verdict = "better" if better else "worse"
        m = chart_spec.METRICS[metric]
        impacts[tag].effects.append(
            Effect(
                metric,
                m.label,
                m.unit,
                round(with_tag, 1),
                round(without_tag, 1),
                len(after),
                len(otherwise),
                verdict,
            )
        )
    return sorted(impacts.values(), key=lambda i: (not i.effects, -i.days))


def valid_day(value: str, today: date_type) -> str | None:
    """The normalised date, or None when it isn't one or hasn't happened."""
    try:
        day = date_type.fromisoformat(value)
    except ValueError:
        return None
    return day.isoformat() if day <= today else None
