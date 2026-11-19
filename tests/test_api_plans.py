"""Plans routes. The scoping suite is security-critical: user A must never
read, accept, mutate, or discard user B's plans, and B's synced data must
never move A's actuals."""

from datetime import date, datetime, timedelta

from garmin_dashboard import auth


def _login(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    return conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]


def _monday(weeks_ago: int = 0) -> str:
    today = datetime.now().astimezone().date()
    monday = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks_ago)
    return monday.isoformat()


def _seed_plan(conn, user_id, state="proposed", start=None, weeks=2, name="Plan"):
    """Insert a plan + goal + one steps target per week, directly (the coach
    tool is Task 4; the API never creates plans)."""
    start = start or _monday()
    end = (date.fromisoformat(start) + timedelta(days=weeks * 7 - 1)).isoformat()
    goal_id = conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period, source,"
        " state) VALUES (?, 'steps', 70000, 'at_least', 'week', 'coach',"
        " 'proposed') RETURNING id",
        (user_id,),
    ).fetchone()["id"]
    plan_id = conn.execute(
        "INSERT INTO plans (user_id, goal_id, name, rationale, start_date,"
        " end_date, state) VALUES (?, ?, ?, 'because', ?, ?, ?) RETURNING id",
        (user_id, goal_id, name, start, end, state),
    ).fetchone()["id"]
    for week in range(1, weeks + 1):
        conn.execute(
            "INSERT INTO plan_targets (plan_id, user_id, week, metric,"
            " comparison, target) VALUES (?, ?, ?, 'steps', 'at_least', 50000)",
            (plan_id, user_id, week),
        )
    return plan_id, goal_id


def test_plans_routes_require_a_session(client):
    assert client.get("/api/plans").status_code == 401
    assert client.get("/api/plans/1").status_code == 401
    assert client.post("/api/plans/1/accept").status_code == 401
    assert (
        client.post("/api/plans/1/state", json={"state": "completed"}).status_code
        == 401
    )
    assert client.delete("/api/plans/1").status_code == 401


def test_list_returns_own_plans_newest_first_with_goal_summary(client, conn):
    mine = _login(client, conn)
    _seed_plan(conn, mine, name="First")
    _seed_plan(conn, mine, name="Second")
    listed = client.get("/api/plans").json()["plans"]
    assert [p["name"] for p in listed] == ["Second", "First"]
    assert listed[0]["weeks"] == 2
    assert listed[0]["goal"]["label"] == "Steps"
    assert listed[0]["state"] == "proposed"


def test_detail_computes_weekly_actuals_met_unmet_and_no_data(client, conn):
    mine = _login(client, conn)
    start = _monday(weeks_ago=1)  # week 1 fully in the past, week 2 is current
    plan_id, _ = _seed_plan(conn, mine, state="active", start=start)
    # Week 1: 60,000 steps -> met. Week 2: no rows -> no data.
    for offset in range(6):
        day = (date.fromisoformat(start) + timedelta(days=offset)).isoformat()
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 10000)",
            (mine, day),
        )
    body = client.get(f"/api/plans/{plan_id}").json()
    assert body["current_week"] == 2
    week1, week2 = body["weeks"]
    assert week1["current"] is False and week2["current"] is True
    assert week1["targets"][0]["actual"] == 60000
    assert week1["targets"][0]["met"] is True
    assert week2["targets"][0]["actual"] is None
    assert week2["targets"][0]["met"] is None  # no data, never vacuously unmet


def test_detail_renders_rest_weeks_with_no_targets(client, conn):
    mine = _login(client, conn)
    plan_id, _ = _seed_plan(conn, mine, weeks=3)
    conn.execute("DELETE FROM plan_targets WHERE plan_id = ? AND week = 2", (plan_id,))
    weeks = client.get(f"/api/plans/{plan_id}").json()["weeks"]
    assert [w["week"] for w in weeks] == [1, 2, 3]
    assert weeks[1]["targets"] == []


def test_cross_user_and_never_existed_404_byte_identical(client, conn):
    _login(client, conn)
    theirs = auth.create_user(conn, "them", "pw123456")
    plan_id, _ = _seed_plan(conn, theirs)
    foreign = client.get(f"/api/plans/{plan_id}")
    missing = client.get("/api/plans/99999")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content
    # And the mutating routes.
    assert client.post(f"/api/plans/{plan_id}/accept").status_code == 404
    assert (
        client.post(f"/api/plans/{plan_id}/accept").content
        == client.post("/api/plans/99999/accept").content
    )
    assert client.delete(f"/api/plans/{plan_id}").status_code == 404
    assert (
        client.post(
            f"/api/plans/{plan_id}/state", json={"state": "completed"}
        ).status_code
        == 404
    )
    assert (
        client.post(f"/api/plans/{plan_id}/state", json={"state": "completed"}).content
        == client.post("/api/plans/99999/state", json={"state": "completed"}).content
    )


def test_actuals_never_read_another_users_data(client, conn):
    """Mutation-proof target: dropping the user_id filter in the progress
    path must fail this test (it flows through chart_spec.execute)."""
    mine = _login(client, conn)
    theirs = auth.create_user(conn, "them", "pw123456")
    plan_id, _ = _seed_plan(conn, mine, state="active")
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 99999)",
        (theirs, _monday()),
    )
    week1 = client.get(f"/api/plans/{plan_id}").json()["weeks"][0]
    assert week1["targets"][0]["actual"] is None


def test_accept_activates_plan_and_goal_together(client, conn):
    mine = _login(client, conn)
    plan_id, goal_id = _seed_plan(conn, mine)
    body = client.post(f"/api/plans/{plan_id}/accept").json()
    assert body["state"] == "active"
    assert body["goal"]["state"] == "active"
    goal = conn.execute("SELECT state FROM goals WHERE id = ?", (goal_id,)).fetchone()
    assert goal["state"] == "active"


def test_accept_on_non_proposed_is_409(client, conn):
    mine = _login(client, conn)
    plan_id, _ = _seed_plan(conn, mine, state="active")
    assert client.post(f"/api/plans/{plan_id}/accept").status_code == 409


def test_state_transitions_legal_and_illegal(client, conn):
    mine = _login(client, conn)
    plan_id, _ = _seed_plan(conn, mine, state="active")
    done = client.post(f"/api/plans/{plan_id}/state", json={"state": "completed"})
    assert done.status_code == 200
    assert done.json()["state"] == "completed"
    # completed -> abandoned is illegal; so is any transition from proposed.
    assert (
        client.post(
            f"/api/plans/{plan_id}/state", json={"state": "abandoned"}
        ).status_code
        == 409
    )
    proposed_id, _ = _seed_plan(conn, mine)
    assert (
        client.post(
            f"/api/plans/{proposed_id}/state", json={"state": "completed"}
        ).status_code
        == 409
    )
    # The request body is validated: 'active' is not a reachable state here.
    assert (
        client.post(f"/api/plans/{plan_id}/state", json={"state": "active"}).status_code
        == 422
    )


def test_delete_discards_proposed_plan_and_its_goal(client, conn):
    mine = _login(client, conn)
    plan_id, goal_id = _seed_plan(conn, mine)
    assert client.delete(f"/api/plans/{plan_id}").json() == {"ok": True}
    assert (
        conn.execute(
            "SELECT COUNT(*) AS n FROM plans WHERE id = ?", (plan_id,)
        ).fetchone()["n"]
        == 0
    )
    assert (
        conn.execute(
            "SELECT COUNT(*) AS n FROM goals WHERE id = ?", (goal_id,)
        ).fetchone()["n"]
        == 0
    )
    assert (
        conn.execute(
            "SELECT COUNT(*) AS n FROM plan_targets WHERE plan_id = ?", (plan_id,)
        ).fetchone()["n"]
        == 0
    )


def test_delete_on_active_plan_is_409(client, conn):
    mine = _login(client, conn)
    plan_id, _ = _seed_plan(conn, mine, state="active")
    assert client.delete(f"/api/plans/{plan_id}").status_code == 409


# ---------------------------------------------------------------------------
# Task 5: suggest-workouts route
# ---------------------------------------------------------------------------


def test_suggest_workouts_503_when_unconfigured(client, conn):
    mine = _login(client, conn)
    plan_id, _ = _seed_plan(conn, mine, state="active")
    response = client.post(f"/api/plans/{plan_id}/suggest-workouts?week=1")
    assert response.status_code == 503


def test_suggest_workouts_week_out_of_range_is_422(client, conn, monkeypatch):
    from garmin_dashboard import coach, llm

    mine = _login(client, conn)
    plan_id, _ = _seed_plan(conn, mine, state="active", weeks=2)
    monkeypatch.setattr(
        coach,
        "load_coach_config",
        lambda *a: llm.LLMConfig(
            provider="openai_compatible", api_url="http://x", model="m", api_key=None
        ),
    )
    assert (
        client.post(f"/api/plans/{plan_id}/suggest-workouts?week=3").status_code == 422
    )
    assert (
        client.post(f"/api/plans/{plan_id}/suggest-workouts?week=0").status_code == 422
    )


def test_suggest_workouts_returns_prose_and_stores_nothing(client, conn, monkeypatch):
    from garmin_dashboard import coach, llm

    mine = _login(client, conn)
    plan_id, _ = _seed_plan(conn, mine, state="active")
    monkeypatch.setattr(
        coach,
        "load_coach_config",
        lambda *a: llm.LLMConfig(
            provider="openai_compatible", api_url="http://x", model="m", api_key=None
        ),
    )
    monkeypatch.setattr(
        coach, "run_suggest_workouts", lambda *a, **k: "## Week 1\n- easy run"
    )
    body = client.post(f"/api/plans/{plan_id}/suggest-workouts?week=1").json()
    assert body == {"suggestion": "## Week 1\n- easy run"}
    assert conn.execute("SELECT COUNT(*) AS n FROM chat_messages").fetchone()["n"] == 0


def test_suggest_workouts_404_house_pattern(client, conn, monkeypatch):
    from garmin_dashboard import coach, llm

    _login(client, conn)
    theirs = auth.create_user(conn, "them", "pw123456")
    plan_id, _ = _seed_plan(conn, theirs, state="active")
    monkeypatch.setattr(
        coach,
        "load_coach_config",
        lambda *a: llm.LLMConfig(
            provider="openai_compatible", api_url="http://x", model="m", api_key=None
        ),
    )
    foreign = client.post(f"/api/plans/{plan_id}/suggest-workouts?week=1")
    missing = client.post("/api/plans/99999/suggest-workouts?week=1")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content


def test_routes_read_today_from_the_one_clock_dependency(app, client, conn):
    """Overriding deps.today moves every window the routes compute."""
    from garmin_dashboard.api import deps

    mine = _login(client, conn)
    plan_id, _ = _seed_plan(conn, mine, state="active", start="2026-08-03")
    app.dependency_overrides[deps.today] = lambda: date(2026, 8, 12)
    try:
        body = client.get(f"/api/plans/{plan_id}").json()
    finally:
        app.dependency_overrides.clear()
    assert body["current_week"] == 2
    assert [w["current"] for w in body["weeks"]] == [False, True]
