from datetime import date

import pytest
from pydantic import ValidationError

from garmin_dashboard import auth, chart_spec


@pytest.fixture
def two_users_with_data(conn):
    mine = auth.create_user(conn, "me", "pw12345")
    theirs = auth.create_user(conn, "them", "pw12345")
    rows = [
        (mine, "2026-07-20", 10000, 50),
        (mine, "2026-07-21", 11000, 51),
        (mine, "2026-07-22", 12000, 52),
        (theirs, "2026-07-20", 3000, 70),
        (theirs, "2026-07-21", 3100, 71),
    ]
    for user_id, day, steps, rhr in rows:
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps, resting_hr)"
            " VALUES (?, ?, ?, ?)",
            (user_id, day, steps, rhr),
        )
    for user_id, day in [(mine, "2026-07-21"), (theirs, "2026-07-21")]:
        conn.execute(
            "INSERT INTO sleep (user_id, date, total_seconds, deep_seconds,"
            " light_seconds, rem_seconds, awake_seconds, sleep_score)"
            " VALUES (?, ?, 27720, 6480, 14040, 5040, 2160, 84)",
            (user_id, day),
        )
    return mine, theirs


def test_unknown_metric_is_rejected():
    with pytest.raises(ValidationError):
        chart_spec.ChartSpec(metric="definitely_not_a_metric")


def test_unknown_chart_type_is_rejected():
    with pytest.raises(ValidationError):
        chart_spec.ChartSpec(metric="steps", chart="pie")


def test_custom_range_requires_start_and_end():
    with pytest.raises(ValidationError):
        chart_spec.ChartSpec(metric="steps", range="custom")


@pytest.mark.parametrize("bad", ["not-a-date", "2026-7-1", "July 20", "x' OR 1=1--"])
def test_malformed_custom_dates_are_rejected_not_silently_empty(bad):
    """An LLM emitting a non-ISO date must get a validation error it can retry on;
    a bound-but-nonsense date would otherwise return a silently blank chart."""
    with pytest.raises(ValidationError):
        chart_spec.ChartSpec(
            metric="steps", range="custom", start=bad, end="2026-07-22"
        )


def test_spec_cannot_carry_a_user_id():
    """user_id must never be model-supplied — it comes from the session only."""
    spec = chart_spec.ChartSpec(metric="steps", user_id=99)
    assert not hasattr(spec, "user_id")


def test_named_ranges_resolve_to_date_bounds():
    spec = chart_spec.ChartSpec(metric="steps", range="7d")
    start, end = chart_spec.resolve_range(spec, today=date(2026, 7, 25))
    assert (start, end) == ("2026-07-19", "2026-07-25")


def test_execute_returns_only_the_requested_users_rows(two_users_with_data, conn):
    """The privacy invariant at the query layer."""
    mine, _theirs = two_users_with_data
    spec = chart_spec.ChartSpec(
        metric="steps", range="custom", start="2026-07-20", end="2026-07-22"
    )
    series = chart_spec.execute(conn, mine, spec)
    values = [point.value for point in series[0].points]
    assert values == [10000, 11000, 12000]
    assert 3000 not in values and 3100 not in values


def test_execute_for_the_other_user_returns_their_own_rows(two_users_with_data, conn):
    _mine, theirs = two_users_with_data
    spec = chart_spec.ChartSpec(
        metric="steps", range="custom", start="2026-07-20", end="2026-07-22"
    )
    series = chart_spec.execute(conn, theirs, spec)
    assert [p.value for p in series[0].points] == [3000, 3100]


def test_compare_to_returns_two_series(two_users_with_data, conn):
    mine, _ = two_users_with_data
    spec = chart_spec.ChartSpec(
        metric="steps",
        compare_to="resting_hr",
        range="custom",
        start="2026-07-20",
        end="2026-07-22",
    )
    series = chart_spec.execute(conn, mine, spec)
    assert [s.metric for s in series] == ["steps", "resting_hr"]
    assert [p.value for p in series[1].points] == [50, 51, 52]


def test_weekly_granularity_aggregates_by_week(two_users_with_data, conn):
    mine, _ = two_users_with_data
    spec = chart_spec.ChartSpec(
        metric="steps",
        range="custom",
        start="2026-07-20",
        end="2026-07-22",
        granularity="week",
    )
    series = chart_spec.execute(conn, mine, spec)
    assert len(series[0].points) == 1
    # steps is a "sum" metric, so a week bucket totals its days (10000+11000+12000)
    # rather than averaging them.
    assert series[0].points[0].value == pytest.approx(33000)


def test_metric_from_the_sleep_table_is_queried_from_that_table(
    two_users_with_data, conn
):
    mine, _ = two_users_with_data
    spec = chart_spec.ChartSpec(
        metric="sleep_hours", range="custom", start="2026-07-20", end="2026-07-22"
    )
    series = chart_spec.execute(conn, mine, spec)
    assert series[0].unit == "h"
    assert series[0].points[0].value == pytest.approx(7.7, abs=0.05)


def test_series_carries_a_human_label_and_unit(two_users_with_data, conn):
    mine, _ = two_users_with_data
    spec = chart_spec.ChartSpec(metric="steps", range="7d")
    series = chart_spec.execute(conn, mine, spec)
    assert series[0].label == "Steps"
    assert series[0].unit == "steps"


def test_every_registered_metric_executes(two_users_with_data, conn):
    """Guards against a registry entry naming a column that does not exist."""
    mine, _ = two_users_with_data
    for name in chart_spec.METRICS:
        spec = chart_spec.ChartSpec(metric=name, range="30d")
        chart_spec.execute(conn, mine, spec)
