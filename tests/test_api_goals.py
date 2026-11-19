"""Goals CRUD routes. Auth scoping is the security-critical suite: user A must
never read, edit, archive, or gain progress from user B's rows."""

from datetime import timedelta

import pytest

from garmin_dashboard import auth
from tests.clock import TODAY

pytestmark = pytest.mark.usefixtures("pinned_today")


def _day(offset: int) -> str:
    return (TODAY - timedelta(days=offset)).isoformat()


def _login(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    return conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]


def _post_goal(client, **over):
    payload = {
        "metric": "steps",
        "target": 10000,
        "comparison": "at_least",
        "period": "week",
    }
    payload.update(over)
    return client.post("/api/goals", json=payload)


def test_goals_routes_require_a_session(client):
    assert client.get("/api/goals").status_code == 401
    assert client.post("/api/goals", json={}).status_code == 401
    assert client.patch("/api/goals/1", json={}).status_code == 401
    assert client.delete("/api/goals/1").status_code == 401


def test_create_then_list_computes_progress(client, conn):
    mine = _login(client, conn)
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 4000)",
        (mine, _day(0)),
    )
    created = _post_goal(client, period="day")
    assert created.status_code == 200
    body = created.json()
    assert body["source"] == "user"
    assert body["state"] == "active"
    assert body["label"] == "Steps"
    listed = client.get("/api/goals").json()["goals"]
    assert len(listed) == 1
    assert listed[0]["current_value"] == 4000
    assert listed[0]["progress_pct"] == 40.0
    assert listed[0]["achieved"] is False


def test_unknown_metric_rejected_with_catalogue(client, conn):
    _login(client, conn)
    response = _post_goal(client, metric="nope")
    assert response.status_code == 422
    assert "Valid metrics:" in str(response.json())


def test_goals_are_scoped_to_the_session_user(client, conn):
    _login(client, conn)
    theirs = auth.create_user(conn, "them", "pw123456")
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period)"
        " VALUES (?, 'steps', 1, 'at_least', 'week')",
        (theirs,),
    )
    _post_goal(client)
    listed = client.get("/api/goals").json()["goals"]
    assert len(listed) == 1
    assert listed[0]["target"] == 10000


def test_progress_never_reads_another_users_data(client, conn):
    """The invariant behind computing progress via chart_spec.execute():
    B's 50,000 steps must not move A's bar."""
    mine = _login(client, conn)
    theirs = auth.create_user(conn, "them", "pw123456")
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 3000)",
        (mine, _day(0)),
    )
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 50000)",
        (theirs, _day(0)),
    )
    _post_goal(client, period="day")
    listed = client.get("/api/goals").json()["goals"]
    assert listed[0]["current_value"] == 3000


def test_cross_user_goal_answers_404_identical_to_missing(client, conn):
    """404, not 403, and byte-identical to a nonexistent id — existence of
    another user's goal must not be leakable."""
    _login(client, conn)
    theirs = auth.create_user(conn, "them", "pw123456")
    row = conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period)"
        " VALUES (?, 'steps', 1, 'at_least', 'week') RETURNING id",
        (theirs,),
    ).fetchone()
    cross = client.patch(f"/api/goals/{row['id']}", json={"target": 5})
    missing = client.patch("/api/goals/999999", json={"target": 5})
    assert cross.status_code == missing.status_code == 404
    assert cross.content == missing.content
    cross_del = client.delete(f"/api/goals/{row['id']}")
    missing_del = client.delete("/api/goals/999999")
    assert cross_del.status_code == missing_del.status_code == 404
    assert cross_del.content == missing_del.content
    # And the row is untouched.
    kept = conn.execute(
        "SELECT target, archived_at FROM goals WHERE id=?", (row["id"],)
    ).fetchone()
    assert kept["target"] == 1 and kept["archived_at"] is None


def test_patch_updates_target_and_revalidates(client, conn):
    _login(client, conn)
    goal_id = _post_goal(client).json()["id"]
    updated = client.patch(f"/api/goals/{goal_id}", json={"target": 12000})
    assert updated.status_code == 200
    assert updated.json()["target"] == 12000
    # A patch that leaves the merged goal invalid is rejected.
    bad = client.patch(f"/api/goals/{goal_id}", json={"period": "custom"})
    assert bad.status_code == 422
    assert "start_date and end_date" in str(bad.json())
    bad_metric = client.patch(f"/api/goals/{goal_id}", json={"metric": "nope"})
    assert bad_metric.status_code == 422
    assert "Valid metrics:" in str(bad_metric.json())


def test_delete_archives_and_preserves_the_row(client, conn):
    _login(client, conn)
    goal_id = _post_goal(client).json()["id"]
    assert client.delete(f"/api/goals/{goal_id}").json() == {"ok": True}
    assert client.get("/api/goals").json()["goals"] == []
    row = conn.execute(
        "SELECT archived_at FROM goals WHERE id=?", (goal_id,)
    ).fetchone()
    assert row is not None and row["archived_at"] is not None
    # Archiving twice is a 404, same shape as never-existed.
    assert client.delete(f"/api/goals/{goal_id}").status_code == 404


def test_proposed_goal_is_inert_until_accepted(client, conn):
    """A coach-proposed row must not show progress or read as active until the
    user's Accept — M12's cost of a misreading model is one card state.
    Mutation target: return progress for proposed rows and this fails."""
    mine = _login(client, conn)
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 4000)",
        (mine, _day(0)),
    )
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period, source, state)"
        " VALUES (?, 'steps', 10000, 'at_least', 'day', 'coach', 'proposed')",
        (mine,),
    )
    listed = client.get("/api/goals").json()["goals"]
    assert len(listed) == 1
    proposed = listed[0]
    assert proposed["state"] == "proposed"
    assert proposed["source"] == "coach"
    assert proposed["current_value"] is None
    assert proposed["progress_pct"] is None
    assert proposed["achieved"] is False
    # Accept is a normal authenticated PATCH; progress starts computing.
    accepted = client.patch(f"/api/goals/{proposed['id']}", json={"state": "active"})
    assert accepted.status_code == 200
    assert accepted.json()["state"] == "active"
    assert accepted.json()["current_value"] == 4000


def test_state_can_only_move_to_active(client, conn):
    """'proposed' is not a value a user request may set — the only writer of
    proposed rows is the M12 coach path."""
    _login(client, conn)
    goal_id = _post_goal(client).json()["id"]
    response = client.patch(f"/api/goals/{goal_id}", json={"state": "proposed"})
    assert response.status_code == 422


def test_patch_with_explicit_null_state_does_not_500(client, conn):
    """Explicit JSON null for 'state' is a common client habit (e.g. JSON Merge
    Patch clients zero out unchanged fields). It must not write NULL into the NOT
    NULL column and 500 — the goal should stay 'active' and return 200."""
    _login(client, conn)
    goal_id = _post_goal(client).json()["id"]
    response = client.patch(f"/api/goals/{goal_id}", json={"state": None})
    assert response.status_code == 200
    assert response.json()["state"] == "active"


def test_list_orders_active_first_then_newest(client, conn):
    """The card renders in list order: proposals sit below live goals, and among
    active goals the most recently created appears first."""
    mine = _login(client, conn)
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period,"
        " source, state, created_at)"
        " VALUES (?, 'steps', 5000, 'at_least', 'week', 'user', 'active',"
        " '2026-07-01 10:00:00')",
        (mine,),
    )
    older_active_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period,"
        " source, state, created_at)"
        " VALUES (?, 'steps', 8000, 'at_least', 'week', 'user', 'active',"
        " '2026-07-02 10:00:00')",
        (mine,),
    )
    newer_active_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period,"
        " source, state)"
        " VALUES (?, 'steps', 12000, 'at_least', 'week', 'coach', 'proposed')",
        (mine,),
    )
    proposed_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    ids = [g["id"] for g in client.get("/api/goals").json()["goals"]]
    assert ids == [newer_active_id, older_active_id, proposed_id]


def test_at_most_goal_direction_over_the_api(client, conn):
    mine = _login(client, conn)
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, resting_hr) VALUES (?, ?, 50)",
        (mine, _day(0)),
    )
    created = _post_goal(
        client, metric="resting_hr", target=52, comparison="at_most", period="day"
    )
    assert created.json()["achieved"] is True
    assert created.json()["progress_pct"] == 96.2


def test_goal_of_a_pending_plan_cannot_be_accepted_alone(client, conn):
    """A plan's goal was proposed with the plan and activates with it — a PATCH
    must not activate it on its own (accept the plan instead)."""
    from garmin_dashboard import goals, plans

    mine = _login(client, conn)
    today = TODAY
    monday = (today - timedelta(days=today.weekday())).isoformat()
    goal_id, plan_id = plans.propose(
        conn,
        mine,
        goals.GoalSpec(metric="steps", target=70000, comparison="at_least"),
        plans.PlanSpec(
            name="P",
            start_date=monday,
            weeks=[
                {
                    "week": 1,
                    "targets": [
                        {"metric": "steps", "comparison": "at_least", "target": 1}
                    ],
                }
            ],
        ),
    )
    listed = client.get("/api/goals").json()["goals"]
    assert (listed[0]["plan_id"], listed[0]["plan_state"]) == (plan_id, "proposed")
    response = client.patch(f"/api/goals/{goal_id}", json={"state": "active"})
    assert response.status_code == 409
    assert client.delete(f"/api/goals/{goal_id}").status_code == 409
    assert goals.get(conn, mine, goal_id).state == "proposed"
    assert client.post(f"/api/plans/{plan_id}/accept").status_code == 200
    assert client.get("/api/goals").json()["goals"][0]["state"] == "active"
