"""PlanSpec validation, week-window math, and progress-through-chart_spec.
Progress inherits user_id scoping from chart_spec.execute() — the same
mechanism (and the same test discipline) as goals."""

from datetime import date

import pytest
from pydantic import ValidationError

from garmin_dashboard import auth, goals, plans


def _week(week=1, targets=None):
    return {
        "week": week,
        "targets": targets
        if targets is not None
        else [{"metric": "steps", "comparison": "at_least", "target": 50000}],
    }


def _spec(**over):
    payload = {
        "name": "5k build-up",
        "rationale": "Base then build.",
        "start_date": "2026-08-03",  # a Monday
        "weeks": [_week(1), _week(2)],
    }
    payload.update(over)
    return plans.PlanSpec(**payload)


def test_valid_spec_derives_length_and_end_date():
    spec = _spec()
    assert spec.num_weeks == 2
    assert spec.end_date == "2026-08-16"  # 2 weeks: Mon 03 .. Sun 16


def test_sparse_weeks_are_allowed_and_length_is_max_week():
    spec = _spec(weeks=[_week(1), _week(4)])  # weeks 2-3 are rest weeks
    assert spec.num_weeks == 4
    assert spec.end_date == "2026-08-30"


def test_start_date_must_be_a_monday():
    with pytest.raises(ValidationError, match="Monday"):
        _spec(start_date="2026-08-04")


def test_start_date_must_be_iso():
    with pytest.raises(ValidationError):
        _spec(start_date="next monday")


def test_week_indices_bounded_and_unique():
    with pytest.raises(ValidationError):
        _spec(weeks=[_week(0)])
    with pytest.raises(ValidationError):
        _spec(weeks=[_week(27)])
    with pytest.raises(ValidationError, match="week 1"):
        _spec(weeks=[_week(1), _week(1)])


def test_targets_capped_at_six_and_at_least_one():
    six = [
        {"metric": m, "comparison": "at_least", "target": 1}
        for m in [
            "steps",
            "sleep_hours",
            "distance_km",
            "calories",
            "active_minutes",
            "resting_hr",
            "floors_climbed",
        ]
    ]
    with pytest.raises(ValidationError):
        _spec(weeks=[_week(1, six)])  # 7 targets
    with pytest.raises(ValidationError):
        _spec(weeks=[_week(1, [])])  # a listed week must carry targets


def test_unknown_metric_rejected_with_catalogue():
    with pytest.raises(ValidationError, match="Valid metrics:"):
        _spec(
            weeks=[
                _week(1, [{"metric": "nope", "comparison": "at_least", "target": 1}])
            ]
        )


def test_duplicate_week_metric_comparison_rejected():
    dupe = [
        {"metric": "steps", "comparison": "at_least", "target": 1},
        {"metric": "steps", "comparison": "at_least", "target": 2},
    ]
    with pytest.raises(ValidationError, match="duplicate"):
        _spec(weeks=[_week(1, dupe)])


def test_name_and_rationale_caps():
    with pytest.raises(ValidationError):
        _spec(name="")
    with pytest.raises(ValidationError):
        _spec(name="x" * 81)
    with pytest.raises(ValidationError):
        _spec(rationale="x" * 2001)


def test_week_window():
    assert plans.week_window("2026-08-03", 1) == ("2026-08-03", "2026-08-09")
    assert plans.week_window("2026-08-03", 3) == ("2026-08-17", "2026-08-23")


def test_current_week_inside_and_outside_horizon():
    start, end = "2026-08-03", "2026-08-16"
    assert plans.current_week(start, end, today=date(2026, 8, 3)) == 1
    assert plans.current_week(start, end, today=date(2026, 8, 9)) == 1
    assert plans.current_week(start, end, today=date(2026, 8, 10)) == 2
    assert plans.current_week(start, end, today=date(2026, 8, 16)) == 2
    assert plans.current_week(start, end, today=date(2026, 8, 2)) is None
    assert plans.current_week(start, end, today=date(2026, 8, 17)) is None


def test_target_progress_flows_through_chart_spec(conn):
    """Seed a week of steps; the actual is the metric's own aggregation (sum)
    over exactly that window — day 8 must not leak in."""
    uid = auth.create_user(conn, "u1", "pw123456")
    for day, steps in [
        ("2026-08-03", 4000),
        ("2026-08-04", 6000),
        ("2026-08-10", 9999),
    ]:
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, ?)",
            (uid, day, steps),
        )
    target = plans.TargetSpec(metric="steps", comparison="at_least", target=50000)
    progress = plans.target_progress(conn, uid, target, ("2026-08-03", "2026-08-09"))
    assert progress.current_value == 10000
    assert progress.achieved is False
    assert progress.progress_pct == 20.0


def test_target_progress_is_scoped_to_the_user(conn):
    """The scoping invariant, mutation-proven at the API layer in Task 3:
    B's data must not move A's actual."""
    a = auth.create_user(conn, "a", "pw123456")
    b = auth.create_user(conn, "b", "pw123456")
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, '2026-08-03', 99999)",
        (b,),
    )
    target = plans.TargetSpec(metric="steps", comparison="at_least", target=50000)
    progress = plans.target_progress(conn, a, target, ("2026-08-03", "2026-08-09"))
    assert progress.current_value is None  # no data, never B's


def test_no_data_is_null_not_zero(conn):
    uid = auth.create_user(conn, "u1", "pw123456")
    target = plans.TargetSpec(metric="resting_hr", comparison="at_most", target=55)
    progress = plans.target_progress(conn, uid, target, ("2026-08-03", "2026-08-09"))
    assert progress.current_value is None
    assert progress.progress_pct is None
    assert progress.achieved is False  # never vacuously met


def _goal_spec():
    return goals.GoalSpec(
        metric="steps", target=70000, comparison="at_least", period="week"
    )


def test_propose_writes_goal_and_plan_atomically(conn):
    uid = auth.create_user(conn, "u1", "pw123456")
    goal_id, plan_id = plans.propose(conn, uid, _goal_spec(), _spec())
    goal = conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
    assert (goal["source"], goal["state"]) == ("coach", "proposed")
    plan = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
    assert plan["state"] == "proposed"
    assert plan["goal_id"] == goal_id
    assert plan["end_date"] == "2026-08-16"
    targets = conn.execute(
        "SELECT * FROM plan_targets WHERE plan_id = ? ORDER BY week", (plan_id,)
    ).fetchall()
    assert len(targets) == 2
    assert all(t["user_id"] == uid for t in targets)


def test_propose_rolls_back_whole_on_failure(conn, monkeypatch):
    """Atomicity: if inserting targets blows up, neither the goal nor the plan
    row survives — no orphaned proposal halves."""
    uid = auth.create_user(conn, "u1", "pw123456")
    real_execute = conn.execute

    def exploding(sql, *args):
        if "INSERT INTO plan_targets" in sql:
            raise RuntimeError("boom")
        return real_execute(sql, *args)

    monkeypatch.setattr(conn, "execute", exploding)
    with pytest.raises(RuntimeError):
        plans.propose(conn, uid, _goal_spec(), _spec())
    monkeypatch.undo()
    assert conn.execute("SELECT COUNT(*) AS n FROM goals").fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM plans").fetchone()["n"] == 0


def test_revise_swaps_targets_goal_and_metadata(conn):
    uid = auth.create_user(conn, "u1", "pw123456")
    goal_id, plan_id = plans.propose(conn, uid, _goal_spec(), _spec())
    revised_goal = goals.GoalSpec(
        metric="steps", target=60000, comparison="at_least", period="week"
    )
    revised = _spec(
        name="Gentler build-up",
        weeks=[
            _week(1, [{"metric": "steps", "comparison": "at_least", "target": 30000}])
        ],
    )
    plans.revise(conn, uid, plan_id, revised_goal, revised)
    plan = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
    assert plan["name"] == "Gentler build-up"
    assert plan["end_date"] == "2026-08-09"  # now 1 week
    goal = conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
    assert goal["target"] == 60000
    assert goal["state"] == "proposed"  # revision never activates
    targets = conn.execute(
        "SELECT * FROM plan_targets WHERE plan_id = ?", (plan_id,)
    ).fetchall()
    assert len(targets) == 1
    assert targets[0]["target"] == 30000


# ---------------------------------------------------------------------------
# Lifecycle, through the module interface
# ---------------------------------------------------------------------------


def test_proposal_reads_back_with_its_goal_and_weeks(conn):
    uid = auth.create_user(conn, "u1", "pw123456")
    goal_id, plan_id = plans.propose(conn, uid, _goal_spec(), _spec())
    plan = plans.get(conn, uid, plan_id)
    assert (plan.state, plan.goal_id, plan.num_weeks) == ("proposed", goal_id, 2)
    assert plan.goal.awaits_plan is True
    weeks = plans.weeks(conn, uid, plan, today=date(2026, 8, 11))
    assert [(w.week, w.start, w.current) for w in weeks] == [
        (1, "2026-08-03", False),
        (2, "2026-08-10", True),
    ]
    assert weeks[0].targets[0].met is None  # no data, never vacuously unmet


def test_accept_activates_plan_and_goal_together(conn):
    uid = auth.create_user(conn, "u1", "pw123456")
    _, plan_id = plans.propose(conn, uid, _goal_spec(), _spec())
    plan = plans.accept(conn, uid, plan_id)
    assert plan.state == "active"
    assert plan.goal.state == "active"
    assert plan.goal.awaits_plan is False
    with pytest.raises(plans.InvalidTransition):
        plans.accept(conn, uid, plan_id)


def test_only_proposed_plans_can_be_revised_or_discarded(conn):
    uid = auth.create_user(conn, "u1", "pw123456")
    _, plan_id = plans.propose(conn, uid, _goal_spec(), _spec())
    plans.accept(conn, uid, plan_id)
    with pytest.raises(plans.InvalidTransition, match="active"):
        plans.revise(conn, uid, plan_id, _goal_spec(), _spec())
    with pytest.raises(plans.InvalidTransition):
        plans.discard(conn, uid, plan_id)


def test_finish_moves_active_plans_only(conn):
    uid = auth.create_user(conn, "u1", "pw123456")
    _, plan_id = plans.propose(conn, uid, _goal_spec(), _spec())
    with pytest.raises(plans.InvalidTransition):
        plans.finish(conn, uid, plan_id, "completed")
    plans.accept(conn, uid, plan_id)
    assert plans.finish(conn, uid, plan_id, "abandoned").state == "abandoned"
    with pytest.raises(plans.InvalidTransition):
        plans.finish(conn, uid, plan_id, "completed")


def test_discard_removes_plan_goal_and_targets(conn):
    uid = auth.create_user(conn, "u1", "pw123456")
    goal_id, plan_id = plans.propose(conn, uid, _goal_spec(), _spec())
    plans.discard(conn, uid, plan_id)
    with pytest.raises(plans.NotFound):
        plans.get(conn, uid, plan_id)
    with pytest.raises(goals.NotFound):
        goals.get(conn, uid, goal_id, include_archived=True)
    assert conn.execute("SELECT COUNT(*) AS n FROM plan_targets").fetchone()["n"] == 0


def test_lifecycle_is_scoped_to_the_user(conn):
    a = auth.create_user(conn, "a", "pw123456")
    b = auth.create_user(conn, "b", "pw123456")
    _, plan_id = plans.propose(conn, b, _goal_spec(), _spec())
    for transition in (
        lambda: plans.get(conn, a, plan_id),
        lambda: plans.accept(conn, a, plan_id),
        lambda: plans.discard(conn, a, plan_id),
        lambda: plans.revise(conn, a, plan_id, _goal_spec(), _spec()),
    ):
        with pytest.raises(plans.NotFound):
            transition()
    assert plans.list_plans(conn, a) == []
    assert plans.get(conn, b, plan_id).state == "proposed"


def test_num_weeks_inverts_spec_end_date():
    spec = _spec(weeks=[_week(1), _week(4)])
    assert plans.num_weeks(spec.start_date, spec.end_date) == spec.num_weeks == 4
