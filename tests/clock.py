"""The fixed instant route tests build relative dates from. With the real clock
a run straddling midnight could seed rows for one day and query another."""

from datetime import datetime, timedelta, timezone

NOW = datetime(
    2026, 8, 12, 9, 30, tzinfo=timezone(timedelta(hours=2))
)  # a Wednesday morning
TODAY = NOW.date()
