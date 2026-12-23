"""Date windows, in one place.

"Today" is the local calendar date, because Garmin keys every daily row by
the wearer's local day. Only now() reads the clock, once per unit of work (a
request reads it in api/deps.now), and everything else takes `today` as a
required argument; SQL receives window bounds as parameters rather than
computing dates itself (SQLite's date('now') is UTC). All windows are
inclusive (start, end) ISO-date pairs; weeks run Monday to Sunday, the same
weeks chart_spec buckets by their Monday.
"""

import calendar
from datetime import date, datetime, timedelta

Window = tuple[str, str]


def now() -> datetime:
    return datetime.now().astimezone()


def today() -> date:
    return now().date()


def rolling(days: int, today: date, offset: int = 0) -> Window:
    """The `days` local days ending `offset` days before today, so
    rolling(7, t, offset=7) is the week before rolling(7, t)."""
    end = today - timedelta(days=offset)
    return (end - timedelta(days=days - 1)).isoformat(), end.isoformat()


def parse_day(value: str) -> date:
    """date.fromisoformat with a message fit for an API error."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{value!r} is not a YYYY-MM-DD date") from None


def shift(day: str, days: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def calendar_period(period: str, today: date) -> Window:
    """The current day, Monday-Sunday week, or month containing today."""
    if period == "day":
        iso = today.isoformat()
        return iso, iso
    if period == "week":
        monday = today - timedelta(days=today.weekday())
        return monday.isoformat(), (monday + timedelta(days=6)).isoformat()
    if period == "month":
        last_day = calendar.monthrange(today.year, today.month)[1]
        return (
            today.replace(day=1).isoformat(),
            today.replace(day=last_day).isoformat(),
        )
    raise ValueError(f"unknown calendar period {period!r}")


def plan_week(start_date: str, week: int) -> Window:
    """Week N's Mon-Sun window, 1-based from a plan's Monday start."""
    start = date.fromisoformat(start_date) + timedelta(days=(week - 1) * 7)
    return start.isoformat(), (start + timedelta(days=6)).isoformat()


def plan_end(start_date: str, weeks: int) -> str:
    return (date.fromisoformat(start_date) + timedelta(days=weeks * 7 - 1)).isoformat()


def plan_weeks(start_date: str, end_date: str) -> int:
    """Number of whole weeks in a plan's stored bounds; inverse of plan_end."""
    span = date.fromisoformat(end_date) - date.fromisoformat(start_date)
    return (span.days + 1) // 7


def current_week(start_date: str, end_date: str, today: date) -> int | None:
    """1-based week index for today, or None outside the plan's horizon."""
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if today < start or today > end:
        return None
    return (today - start).days // 7 + 1


def retention_cutoff(retention_days: int, today: date) -> str:
    """Oldest day still inside the intraday retention window: with 7 days and
    today=2026-07-30 it is 2026-07-24. Any date before it is aged out."""
    return rolling(retention_days, today)[0]
