from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from garmin_dashboard import auth, chart_spec

TODAY = date(2026, 7, 25)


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
    series = chart_spec.execute(conn, mine, spec, TODAY)
    values = [point.value for point in series[0].points]
    assert values == [10000, 11000, 12000]
    assert 3000 not in values and 3100 not in values


def test_execute_for_the_other_user_returns_their_own_rows(two_users_with_data, conn):
    _mine, theirs = two_users_with_data
    spec = chart_spec.ChartSpec(
        metric="steps", range="custom", start="2026-07-20", end="2026-07-22"
    )
    series = chart_spec.execute(conn, theirs, spec, TODAY)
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
    series = chart_spec.execute(conn, mine, spec, TODAY)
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
    series = chart_spec.execute(conn, mine, spec, TODAY)
    assert len(series[0].points) == 1
    # steps is a "sum" metric, so a week bucket totals its days (10000+11000+12000)
    # rather than averaging them.
    assert series[0].points[0].value == pytest.approx(33000)


def test_a_week_spanning_new_year_is_one_bucket_labelled_by_its_monday(conn):
    """strftime('%W') would split Mon 2020-12-28 .. Sun 2021-01-03 into
    2020-W52 and 2021-W00."""
    user_id = auth.create_user(conn, "me", "pw12345")
    for day in ("2020-12-27", "2020-12-28", "2020-12-31", "2021-01-01", "2021-01-03"):
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 1000)",
            (user_id, day),
        )
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps)"
        " VALUES (?, '2021-01-04', 5000)",
        (user_id,),
    )
    spec = chart_spec.ChartSpec(
        metric="steps",
        range="custom",
        start="2020-12-21",
        end="2021-01-10",
        granularity="week",
    )
    points = chart_spec.execute(conn, user_id, spec, date(2021, 1, 10))[0].points
    assert [(p.date, p.value) for p in points] == [
        ("2020-12-21", 1000),  # Sunday 12-27 belongs to the week before
        ("2020-12-28", 4000),
        ("2021-01-04", 5000),
    ]


def test_metric_from_the_sleep_table_is_queried_from_that_table(
    two_users_with_data, conn
):
    mine, _ = two_users_with_data
    spec = chart_spec.ChartSpec(
        metric="sleep_hours", range="custom", start="2026-07-20", end="2026-07-22"
    )
    series = chart_spec.execute(conn, mine, spec, TODAY)
    assert series[0].unit == "h"
    assert series[0].points[0].value == pytest.approx(7.7, abs=0.05)


def test_series_carries_a_human_label_and_unit(two_users_with_data, conn):
    mine, _ = two_users_with_data
    spec = chart_spec.ChartSpec(metric="steps", range="7d")
    series = chart_spec.execute(conn, mine, spec, TODAY)
    assert series[0].label == "Steps"
    assert series[0].unit == "steps"


def test_every_registered_metric_executes(two_users_with_data, conn):
    """Guards against a registry entry naming a column that does not exist."""
    mine, _ = two_users_with_data
    for name in chart_spec.METRICS:
        spec = chart_spec.ChartSpec(metric=name, range="30d")
        chart_spec.execute(conn, mine, spec, TODAY)


def test_performance_metrics_are_in_the_catalogue():
    """New metrics must register in METRICS rather than getting bespoke
    endpoints — that is what earns them cards and drill-downs for free."""
    expected = {
        "training_readiness",
        "readiness_recovery_time",
        "readiness_acute_load",
        "readiness_sleep_score",
        "vo2_max",
        "hrv_last_night",
        "hrv_weekly",
        "hrv_5min_high",
        "endurance_score",
        "hill_score",
        "hill_strength_score",
        "hill_endurance_score",
        "moderate_intensity_minutes",
        "vigorous_intensity_minutes",
        "fitness_age",
        "running_tolerance",
    }
    assert expected <= set(chart_spec.METRICS)
    for name in expected:
        assert chart_spec.METRICS[name].table == "performance_daily"
        assert chart_spec.METRICS[name].label
        # A text column charted as a series would break _query_series's
        # aggregation, so status/level/feedback are deliberately not metrics.
        assert not chart_spec.METRICS[name].column.endswith(
            ("_status", "_level", "_feedback")
        )


def test_performance_series_reads_performance_daily(conn):
    user_id = auth.create_user(conn, "alice", "pw123456")
    today = TODAY
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, readiness_score, vo2_max)"
        " VALUES (?, ?, 75, 44.5)",
        (user_id, today.isoformat()),
    )
    series = chart_spec.execute(
        conn,
        user_id,
        chart_spec.ChartSpec(metric="training_readiness", range="7d"),
        TODAY,
    )
    assert series[0].points[-1].value == 75
    assert series[0].unit == "score"


def test_vo2_max_gaps_are_omitted_not_zero_filled(conn):
    """A sparse measurement series must render as gaps. _query_series already
    filters NULLs; this pins that behaviour for the metric it matters most for."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    today = TODAY
    for offset, vo2 in ((3, 44.5), (2, None), (1, None), (0, 44.8)):
        conn.execute(
            "INSERT INTO performance_daily (user_id, date, vo2_max) VALUES (?, ?, ?)",
            (user_id, (today - timedelta(days=offset)).isoformat(), vo2),
        )
    series = chart_spec.execute(
        conn, user_id, chart_spec.ChartSpec(metric="vo2_max", range="7d"), TODAY
    )
    assert len(series[0].points) == 2
    assert [p.value for p in series[0].points] == pytest.approx([44.5, 44.8])


def test_every_metric_has_a_description():
    """The /data explorer renders these; a blank one is a hole in the UI."""
    missing = [n for n, m in chart_spec.METRICS.items() if not m.description]
    assert missing == []


def test_performance_daily_is_scoped_to_session_user(conn):
    """Auth invariant: performance_daily rows must never leak across users.

    Two users share the same date with different readiness_score values.
    execute() for user A must return only A's value; user B's value must
    never appear in A's series.
    """
    user_a = auth.create_user(conn, "user_a", "pw123456")
    user_b = auth.create_user(conn, "user_b", "pw123456")
    today = TODAY
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, readiness_score)"
        " VALUES (?, ?, 80)",
        (user_a, today.isoformat()),
    )
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, readiness_score)"
        " VALUES (?, ?, 30)",
        (user_b, today.isoformat()),
    )
    spec = chart_spec.ChartSpec(metric="training_readiness", range="7d")

    series_a = chart_spec.execute(conn, user_a, spec, TODAY)
    values_a = [p.value for p in series_a[0].points]
    assert values_a == [80]
    assert 30 not in values_a

    series_b = chart_spec.execute(conn, user_b, spec, TODAY)
    values_b = [p.value for p in series_b[0].points]
    assert values_b == [30]
    assert 80 not in values_b
