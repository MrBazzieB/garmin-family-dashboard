"""The window module: every date window the app computes, against a fixed
today. Weeks run Monday-Sunday; bounds are inclusive ISO dates."""

from datetime import date

import pytest

from garmin_dashboard import windows

TODAY = date(2026, 7, 15)  # a Wednesday


def test_rolling_covers_exactly_n_days_ending_today():
    assert windows.rolling(7, TODAY) == ("2026-07-09", "2026-07-15")
    assert windows.rolling(1, TODAY) == ("2026-07-15", "2026-07-15")
    assert windows.rolling(7, TODAY, offset=7) == ("2026-07-02", "2026-07-08")


def test_calendar_period_day_week_month():
    assert windows.calendar_period("day", TODAY) == ("2026-07-15", "2026-07-15")
    assert windows.calendar_period("week", TODAY) == ("2026-07-13", "2026-07-19")
    assert windows.calendar_period("month", TODAY) == ("2026-07-01", "2026-07-31")
    assert windows.calendar_period("month", date(2028, 2, 10)) == (
        "2028-02-01",
        "2028-02-29",
    )
    with pytest.raises(ValueError):
        windows.calendar_period("custom", TODAY)


def test_plan_week_and_length():
    assert windows.plan_week("2026-08-03", 1) == ("2026-08-03", "2026-08-09")
    assert windows.plan_week("2026-08-03", 3) == ("2026-08-17", "2026-08-23")
    assert windows.plan_end("2026-08-03", 2) == "2026-08-16"
    assert windows.plan_weeks("2026-08-03", "2026-08-16") == 2


def test_current_week_inside_and_outside_horizon():
    start, end = "2026-08-03", "2026-08-16"
    assert windows.current_week(start, end, date(2026, 8, 3)) == 1
    assert windows.current_week(start, end, date(2026, 8, 9)) == 1
    assert windows.current_week(start, end, date(2026, 8, 10)) == 2
    assert windows.current_week(start, end, date(2026, 8, 16)) == 2
    assert windows.current_week(start, end, date(2026, 8, 2)) is None
    assert windows.current_week(start, end, date(2026, 8, 17)) is None


def test_retention_cutoff_keeps_n_days_including_today():
    assert windows.retention_cutoff(7, date(2026, 7, 30)) == "2026-07-24"


def test_only_the_window_module_reads_the_clock():
    """Every other module takes `today` as data. SQLite's date('now') is UTC,
    so a calendar date computed in SQL would disagree with local windows."""
    import re
    from pathlib import Path

    package = Path(windows.__file__).parent
    clock = re.compile(r"datetime\.now\(|date(_type)?\.today\(|date\('now'")
    offenders = [
        str(path.relative_to(package))
        for path in package.rglob("*.py")
        if path.name != "windows.py" and clock.search(path.read_text())
    ]
    assert offenders == []
