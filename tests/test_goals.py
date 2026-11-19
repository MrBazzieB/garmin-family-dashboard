"""Goal spec + progress layer. Progress flows through chart_spec.execute(),
so goals inherit the user_id scoping instead of adding a second SQL path —
the auth-scoping test here is the security-critical one."""

from datetime import date

import pytest
from pydantic import ValidationError

from garmin_dashboard import goals

TODAY = date(2026, 7, 15)  # a Wednesday


def _seed_steps(conn, user_id, day, steps):
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, ?)",
        (user_id, day, steps),
    )


def _seed_rhr(conn, user_id, day, rhr):
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, resting_hr) VALUES (?, ?, ?)",
        (user_id, day, rhr),
    )


def _user(conn, name):
    return conn.execute(
        "INSERT INTO users (username, password_hash) VALUES (?, 'h') RETURNING id",
        (name,),
    ).fetchone()["id"]


def test_unknown_metric_rejected_with_catalogue_listing():
    """The same retryable error shape ChartSpec uses — M12's coach relies on
    the message listing valid names so the model can self-correct."""
    with pytest.raises(ValidationError, match="Valid metrics:.*steps"):
        goals.GoalSpec(metric="nope", target=1, comparison="at_least")


def test_target_must_be_positive():
    with pytest.raises(ValidationError, match="greater than 0"):
        goals.GoalSpec(metric="steps", target=0, comparison="at_least")


def test_custom_period_requires_bounds():
    with pytest.raises(ValidationError, match="start_date and end_date"):
        goals.GoalSpec(metric="steps", target=1, comparison="at_least", period="custom")


def test_resolve_window_day_week_month_custom():
    assert goals.resolve_window("day", None, None, TODAY) == (
        "2026-07-15",
        "2026-07-15",
    )
    # Weeks start Monday, matching chart_spec's %W bucketing.
    assert goals.resolve_window("week", None, None, TODAY) == (
        "2026-07-13",
        "2026-07-19",
    )
    assert goals.resolve_window("month", None, None, TODAY) == (
        "2026-07-01",
        "2026-07-31",
    )
    assert goals.resolve_window("custom", "2026-06-01", "2026-06-14", TODAY) == (
        "2026-06-01",
        "2026-06-14",
    )


def test_sum_metric_sums_over_the_window(conn):
    """'Run 60 km in July' semantics: sum metrics accumulate across the window."""
    uid = _user(conn, "a")
    _seed_steps(conn, uid, "2026-07-13", 4000)
    _seed_steps(conn, uid, "2026-07-14", 5000)
    _seed_steps(conn, uid, "2026-07-20", 9999)  # outside this week
    spec = goals.GoalSpec(
        metric="steps", target=10000, comparison="at_least", period="week"
    )
    progress = goals.compute_progress(conn, uid, spec, TODAY)
    assert progress.current_value == 9000
    assert progress.progress_pct == 90.0
    assert progress.achieved is False


def test_avg_metric_averages_over_the_window(conn):
    """'Average 8 h sleep this month' semantics: avg metrics don't accumulate."""
    uid = _user(conn, "a")
    _seed_rhr(conn, uid, "2026-07-13", 50)
    _seed_rhr(conn, uid, "2026-07-14", 54)
    spec = goals.GoalSpec(
        metric="resting_hr", target=52, comparison="at_most", period="week"
    )
    progress = goals.compute_progress(conn, uid, spec, TODAY)
    assert progress.current_value == 52.0
    assert progress.achieved is True  # 52 <= 52


def test_at_most_reports_progress_in_the_right_direction(conn):
    """The comparison must matter: the same numbers flip `achieved` when the
    comparison flips. Mutation target: hardcode the at_least branch in
    compute_progress and both halves of this test cannot stay green."""
    uid = _user(conn, "a")
    _seed_rhr(conn, uid, "2026-07-14", 50)
    under = goals.GoalSpec(
        metric="resting_hr", target=52, comparison="at_most", period="week"
    )
    assert goals.compute_progress(conn, uid, under, TODAY).achieved is True
    over = goals.GoalSpec(
        metric="resting_hr", target=48, comparison="at_most", period="week"
    )
    assert goals.compute_progress(conn, uid, over, TODAY).achieved is False
    # Identical data, at_least: the verdicts invert.
    assert (
        goals.compute_progress(
            conn,
            uid,
            goals.GoalSpec(
                metric="resting_hr", target=52, comparison="at_least", period="week"
            ),
            TODAY,
        ).achieved
        is False
    )
    assert (
        goals.compute_progress(
            conn,
            uid,
            goals.GoalSpec(
                metric="resting_hr", target=48, comparison="at_least", period="week"
            ),
            TODAY,
        ).achieved
        is True
    )


def test_progress_is_scoped_to_the_user(conn):
    """User B's rows must never leak into A's progress. Progress flows through
    chart_spec.execute(), so this proves the goal layer inherited its scoping."""
    a = _user(conn, "a")
    b = _user(conn, "b")
    _seed_steps(conn, a, "2026-07-14", 3000)
    _seed_steps(conn, b, "2026-07-14", 50000)
    spec = goals.GoalSpec(
        metric="steps", target=10000, comparison="at_least", period="week"
    )
    assert goals.compute_progress(conn, a, spec, TODAY).current_value == 3000


def test_no_data_yields_null_progress_not_zero(conn):
    """An empty window is 'no data yet', not 0% — a 0 would read as a fact,
    and for at_most it would read as vacuously achieved."""
    uid = _user(conn, "a")
    spec = goals.GoalSpec(
        metric="steps", target=10000, comparison="at_least", period="week"
    )
    progress = goals.compute_progress(conn, uid, spec, TODAY)
    assert progress.current_value is None
    assert progress.progress_pct is None
    assert progress.achieved is False


def test_max_metric_takes_the_window_peak(conn):
    """Max aggregation must use the highest value, not the sum. Seeding two days
    with 150 and 172 must yield 172, not 322 (sum) or 161 (avg). Mutation target:
    replace max() with sum() and this test fails while sum/avg tests stay green."""
    uid = _user(conn, "a")
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, max_hr) VALUES (?, ?, 150)",
        (uid, "2026-07-13"),
    )
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, max_hr) VALUES (?, ?, 172)",
        (uid, "2026-07-14"),
    )
    spec = goals.GoalSpec(
        metric="max_hr", target=180, comparison="at_most", period="week"
    )
    progress = goals.compute_progress(conn, uid, spec, TODAY)
    assert progress.current_value == 172


def test_progress_over_100_pct_is_reported_not_capped(conn):
    """The API reports the truth; capping at 100 is the frontend bar's job."""
    uid = _user(conn, "a")
    _seed_steps(conn, uid, "2026-07-14", 15000)
    spec = goals.GoalSpec(
        metric="steps", target=10000, comparison="at_least", period="week"
    )
    assert goals.compute_progress(conn, uid, spec, TODAY).progress_pct == 150.0


# ---------------------------------------------------------------------------
# Lifecycle, through the module interface
# ---------------------------------------------------------------------------


def _steps_goal(**over):
    return goals.GoalSpec(metric="steps", target=10000, comparison="at_least", **over)


def test_user_goals_start_active_and_coach_goals_proposed(conn):
    uid = _user(conn, "a")
    mine = goals.create(conn, uid, _steps_goal())
    assert (mine.source, mine.state) == ("user", "active")
    proposed = goals.get(conn, uid, goals.propose(conn, uid, _steps_goal()))
    assert (proposed.source, proposed.state) == ("coach", "proposed")
    assert goals.progress(conn, uid, proposed) is None  # inert until accepted
    assert goals.progress(conn, uid, mine, TODAY).current_value is None


def test_activating_a_standalone_proposal(conn):
    uid = _user(conn, "a")
    goal_id = goals.propose(conn, uid, _steps_goal())
    assert goals.update(conn, uid, goal_id, {}, activate=True).state == "active"


def test_a_pending_plans_goal_cannot_be_activated_or_archived_alone(conn):
    from garmin_dashboard import plans

    uid = _user(conn, "a")
    plan_spec = plans.PlanSpec(
        name="P",
        start_date="2026-07-13",
        weeks=[
            {
                "week": 1,
                "targets": [{"metric": "steps", "comparison": "at_least", "target": 1}],
            }
        ],
    )
    goal_id, plan_id = plans.propose(conn, uid, _steps_goal(), plan_spec)
    with pytest.raises(goals.InvalidTransition, match="accept"):
        goals.update(conn, uid, goal_id, {}, activate=True)
    with pytest.raises(goals.InvalidTransition):
        goals.archive(conn, uid, goal_id)
    assert goals.get(conn, uid, goal_id).state == "proposed"
    # Accepting the plan is the way in; afterwards the goal is an ordinary one.
    plans.accept(conn, uid, plan_id)
    goals.archive(conn, uid, goal_id)
    with pytest.raises(goals.NotFound):
        goals.get(conn, uid, goal_id)


def test_update_revalidates_the_merged_goal(conn):
    uid = _user(conn, "a")
    goal = goals.create(conn, uid, _steps_goal())
    with pytest.raises(ValidationError, match="start_date and end_date"):
        goals.update(conn, uid, goal.id, {"period": "custom"})
    assert goals.update(conn, uid, goal.id, {"target": 12000}).target == 12000


def test_lifecycle_is_scoped_to_the_user(conn):
    a = _user(conn, "a")
    b = _user(conn, "b")
    theirs = goals.create(conn, b, _steps_goal())
    with pytest.raises(goals.NotFound):
        goals.get(conn, a, theirs.id)
    with pytest.raises(goals.NotFound):
        goals.update(conn, a, theirs.id, {"target": 1})
    with pytest.raises(goals.NotFound):
        goals.archive(conn, a, theirs.id)
    assert goals.list_goals(conn, a) == []
