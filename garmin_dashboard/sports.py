"""Garmin's ~100 activity type keys folded into the few sports people think in."""

from typing import Literal, get_args

Sport = Literal["run", "ride", "swim", "walk", "hike", "strength", "other"]
SPORTS: tuple[Sport, ...] = get_args(Sport)

LABELS: dict[Sport, str] = {
    "run": "Running",
    "ride": "Cycling",
    "swim": "Swimming",
    "walk": "Walking",
    "hike": "Hiking",
    "strength": "Strength",
    "other": "Other",
}

# First match wins. "motorcycling" contains "cycl", so it is ruled out first.
_RULES: tuple[tuple[str, Sport], ...] = (
    ("motor", "other"),
    ("run", "run"),
    ("cycl", "ride"),
    ("bik", "ride"),
    ("bmx", "ride"),
    ("swim", "swim"),
    ("walk", "walk"),
    ("hik", "hike"),
    ("strength", "strength"),
)


def sport_of(activity_type: str | None) -> Sport:
    key = (activity_type or "").lower()
    return next((sport for needle, sport in _RULES if needle in key), "other")


def sql_case(column: str = "activity_type") -> str:
    """sport_of() as a SQL expression, so filters and totals run in SQLite."""
    whens = " ".join(
        f"WHEN lower({column}) LIKE '%{needle}%' THEN '{sport}'"
        for needle, sport in _RULES
    )
    return f"CASE {whens} ELSE 'other' END"
