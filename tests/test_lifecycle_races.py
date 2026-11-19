"""Two requests racing one Goal/Plan transition must serialize: the end state
is always one a serial order could produce.

Deterministic, no threads: a second connection to the same database (another
request's thread) runs the competing transition at the exact moment the
transition under test has read the state it checks — right after the
module's `get`. busy_timeout=0 makes a write that would block fail at once
instead of waiting, so a transition holding the write lock shows up as the
competitor getting 'database is locked'."""

import sqlite3

import pytest

from garmin_dashboard import auth, db, goals, plans
from garmin_dashboard.goals import InvalidTransition, NotFound


@pytest.fixture
def rival(settings, conn):
    other = db.connect(settings.db_path)
    other.execute("PRAGMA busy_timeout=0")
    yield other
    other.close()


@pytest.fixture
def uid(conn):
    return auth.create_user(conn, "u1", "pw123456")


def _compete_after_read(monkeypatch, module, competing) -> list:
    """Run `competing` once, just after the first `module.get` returns.
    The returned list fills with "committed" or the competitor's exception."""
    real_get = module.get
    outcome: list = []

    def get_then_compete(*args, **kwargs):
        found = real_get(*args, **kwargs)
        if not outcome:
            outcome.append(None)  # set first: `competing` calls get too
            try:
                competing()
                outcome[0] = "committed"
            except (sqlite3.OperationalError, InvalidTransition, NotFound) as exc:
                outcome[0] = exc
        return found

    monkeypatch.setattr(module, "get", get_then_compete)
    return outcome


def _goal_spec(target=70000):
    return goals.GoalSpec(
        metric="steps", target=target, comparison="at_least", period="week"
    )


def _plan_spec(name="5k build-up"):
    return plans.PlanSpec(
        name=name,
        start_date="2026-08-03",
        weeks=[
            {
                "week": 1,
                "targets": [
                    {"metric": "steps", "comparison": "at_least", "target": 50000}
                ],
            }
        ],
    )


def _count(conn, table):
    return conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]


def _attempt(transition) -> bool:
    try:
        transition()
    except InvalidTransition, NotFound:
        return False
    return True


def test_discard_racing_accept_never_orphans_an_active_goal(
    conn, rival, uid, monkeypatch
):
    goal_id, plan_id = plans.propose(conn, uid, _goal_spec(), _plan_spec())
    rival_accept = _compete_after_read(
        monkeypatch, plans, lambda: plans.accept(rival, uid, plan_id)
    )

    discarded = _attempt(lambda: plans.discard(conn, uid, plan_id))

    accepted = rival_accept == ["committed"]
    assert discarded != accepted, "exactly one transition may win"
    monkeypatch.undo()
    if discarded:
        assert (_count(conn, "plans"), _count(conn, "goals")) == (0, 0)
    else:
        plan = plans.get(conn, uid, plan_id)
        assert (plan.state, plan.goal.state) == ("active", "active")
        assert plan.goal_id == goal_id


def test_revise_racing_accept_never_rewrites_an_active_plan(
    conn, rival, uid, monkeypatch
):
    _, plan_id = plans.propose(conn, uid, _goal_spec(), _plan_spec())
    rival_accept = _compete_after_read(
        monkeypatch, plans, lambda: plans.accept(rival, uid, plan_id)
    )

    revised = _attempt(
        lambda: plans.revise(
            conn, uid, plan_id, _goal_spec(target=60000), _plan_spec(name="Revised")
        )
    )

    accepted = rival_accept == ["committed"]
    assert revised != accepted, "exactly one transition may win"
    monkeypatch.undo()
    plan = plans.get(conn, uid, plan_id)
    if revised:
        assert (plan.state, plan.name, plan.goal.target) == (
            "proposed",
            "Revised",
            60000,
        )
        assert plan.goal.state == "proposed"
    else:
        assert (plan.state, plan.name, plan.goal.target) == (
            "active",
            "5k build-up",
            70000,
        )
        assert plan.goal.state == "active"


def test_finishing_twice_lets_exactly_one_finish_win(conn, rival, uid, monkeypatch):
    _, plan_id = plans.propose(conn, uid, _goal_spec(), _plan_spec())
    plans.accept(conn, uid, plan_id)
    rival_abandon = _compete_after_read(
        monkeypatch, plans, lambda: plans.finish(rival, uid, plan_id, "abandoned")
    )

    completed = _attempt(lambda: plans.finish(conn, uid, plan_id, "completed"))

    abandoned = rival_abandon == ["committed"]
    assert completed != abandoned, "a finished plan must not move again"
    monkeypatch.undo()
    expected = "completed" if completed else "abandoned"
    assert plans.get(conn, uid, plan_id).state == expected


def test_concurrent_goal_updates_never_lose_one(conn, rival, uid, monkeypatch):
    goal = goals.create(conn, uid, _goal_spec())
    rival_update = _compete_after_read(
        monkeypatch,
        goals,
        lambda: goals.update(rival, uid, goal.id, {"target": 90000}),
    )

    goals.update(conn, uid, goal.id, {"period": "month"})

    monkeypatch.undo()
    stored = goals.get(conn, uid, goal.id)
    assert stored.period == "month"
    if rival_update == ["committed"]:
        assert stored.target == 90000, "the rival's committed update was lost"
    else:
        assert stored.target == 70000


def test_activate_racing_archive_never_writes_an_archived_goal(
    conn, rival, uid, monkeypatch
):
    goal_id = goals.propose(conn, uid, _goal_spec())
    rival_archive = _compete_after_read(
        monkeypatch, goals, lambda: goals.archive(rival, uid, goal_id)
    )

    activated = _attempt(
        lambda: goals.update(conn, uid, goal_id, {"target": 1000}, activate=True)
    )

    archived = rival_archive == ["committed"]
    assert activated != archived, "exactly one transition may win"
    monkeypatch.undo()
    stored = goals.get(conn, uid, goal_id, include_archived=True)
    if activated:
        assert (stored.state, stored.target) == ("active", 1000)
    else:
        assert (stored.state, stored.target) == ("proposed", 70000)


def test_nested_transaction_is_a_savepoint(conn, uid):
    """An inner block's failure, caught by the outer one, undoes only the
    inner writes; the outermost block still commits."""
    with db.transaction(conn):
        goals.create(conn, uid, _goal_spec())
        with pytest.raises(RuntimeError), db.transaction(conn):
            goals.create(conn, uid, _goal_spec(target=1))
            raise RuntimeError("inner")
    assert not conn.in_transaction
    assert [g.target for g in goals.list_goals(conn, uid)] == [70000]
