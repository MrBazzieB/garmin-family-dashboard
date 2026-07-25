from datetime import datetime, timedelta

import pytest

from garmin_dashboard import auth


@pytest.fixture
def logged_in_with_data(client, conn):
    # Dynamic dates for delta-pinning rows (DTZ011: use astimezone, not date.today())
    today = datetime.now().astimezone().date()
    last_week_mine = (today - timedelta(days=10)).isoformat()
    last_week_theirs = (today - timedelta(days=9)).isoformat()

    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    theirs = auth.create_user(conn, "them", "pw123456")

    # mine: static rows 2026-07-20..22 with known values (assertions depend on these)
    for day in ("2026-07-20", "2026-07-21", "2026-07-22"):
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
            " resting_hr, body_battery_current) VALUES (?, ?, 12000, 10000, 52, 68)",
            (mine, day),
        )
    # mine: last_week delta row — steps=6000 → delta = (12000-6000)/6000*100 = 100.0
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
        " resting_hr, body_battery_current) VALUES (?, ?, 6000, 10000, 52, 68)",
        (mine, last_week_mine),
    )

    # theirs: rows on 2026-07-20..22 with unmistakably different values
    for day in ("2026-07-20", "2026-07-21", "2026-07-22"):
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
            " resting_hr, body_battery_current) VALUES (?, ?, 3000, 10000, 99, 5)",
            (theirs, day),
        )
    # theirs: newer row at 2026-07-23 — wins any tie-break in the latest query
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
        " resting_hr, body_battery_current) VALUES (?, '2026-07-23', 50000, 10000, 99, 5)",
        (theirs,),
    )
    # theirs: last_week delta row with very different steps
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
        " resting_hr, body_battery_current) VALUES (?, ?, 50000, 10000, 99, 5)",
        (theirs, last_week_theirs),
    )

    # sleep: mine on 2026-07-22 (7.7h); theirs on 2026-07-23 (1h) — newer, different
    conn.execute(
        "INSERT INTO sleep (user_id, date, total_seconds, sleep_score)"
        " VALUES (?, '2026-07-22', 27720, 84)",
        (mine,),
    )
    conn.execute(
        "INSERT INTO sleep (user_id, date, total_seconds, sleep_score)"
        " VALUES (?, '2026-07-23', 3600, 10)",
        (theirs,),
    )

    # activities: one per user
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
        " duration_seconds, distance_m) VALUES (?, ?, '2026-07-22', 'running',"
        " 'Run', 2712.4, 8043.2)",
        (mine, f"a{mine}"),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
        " duration_seconds, distance_m) VALUES (?, ?, '2026-07-22', 'running',"
        " 'Run', 2712.4, 8043.2)",
        (theirs, f"a{theirs}"),
    )
    return mine, theirs


def test_catalog_lists_available_metrics(client, conn):
    auth.create_user(conn, "me", "pw123456")
    client.post("/api/auth/login", json={"username": "me", "password": "pw123456"})
    body = client.get("/api/metrics/catalog").json()
    names = {m["name"] for m in body["metrics"]}
    assert {"steps", "sleep_hours", "resting_hr"} <= names
    assert all({"name", "label", "unit"} <= set(m) for m in body["metrics"])


def test_series_requires_authentication(client):
    assert (
        client.post("/api/metrics/series", json={"metric": "steps"}).status_code == 401
    )


def test_series_returns_only_the_session_users_data(logged_in_with_data, client):
    """The privacy invariant, asserted through the HTTP layer."""
    response = client.post(
        "/api/metrics/series",
        json={
            "metric": "steps",
            "range": "custom",
            "start": "2026-07-20",
            "end": "2026-07-22",
        },
    )
    assert response.status_code == 200
    values = [p["value"] for p in response.json()["series"][0]["points"]]
    assert values == [12000, 12000, 12000]
    assert 3000 not in values


def test_invalid_metric_returns_422_with_a_helpful_message(logged_in_with_data, client):
    response = client.post("/api/metrics/series", json={"metric": "bogus"})
    assert response.status_code == 422
    assert "bogus" in response.text


def test_summary_returns_todays_headline_numbers(logged_in_with_data, client):
    body = client.get("/api/metrics/summary").json()
    assert body["steps"] == 12000
    assert body["resting_hr"] == 52
    assert body["body_battery"] == 68
    assert body["sleep_hours"] == pytest.approx(7.7, abs=0.05)
    assert len(body["body_battery_sparkline"]) >= 1


def test_summary_is_scoped_to_the_session_user(logged_in_with_data, client):
    """Privacy invariant: every query in summary() must carry a user_id filter.

    theirs has a newer daily_summary row (2026-07-23) with steps=50000/resting_hr=99/
    body_battery=5, and a newer sleep row (2026-07-23) with total_seconds=3600 (1h).
    Removing user_id from any single query would make one of these assertions fail.

    The delta queries are pinned separately: mine has this_week avg=12000 and
    last_week avg=6000 → steps_delta_pct=100.0. theirs has last_week avg=50000,
    so unscoped delta would differ sharply.
    """
    body = client.get("/api/metrics/summary").json()
    # latest daily_summary query (line 85 in metrics.py)
    assert body["date"] == "2026-07-22"
    assert body["steps"] == 12000
    assert body["resting_hr"] == 52
    assert body["body_battery"] == 68
    # sleep query (line 88 in metrics.py)
    assert body["sleep_hours"] == pytest.approx(7.7, abs=0.05)
    # sparkline (via chart_spec.execute, scoped by user_id passed to execute)
    # theirs has body_battery=5; unscoped avg or extra points would break this
    assert all(p["value"] == 68 for p in body["body_battery_sparkline"])
    # delta queries (lines 97 and 102 in metrics.py)
    # mine: this_week avg=12000, last_week avg=6000 → delta=100.0
    # theirs: last_week avg=50000; unscoped last_week avg=(6000+50000)/2=28000 → delta≠100.0
    assert body["steps_delta_pct"] == pytest.approx(100.0)


def test_summary_on_an_empty_account_returns_nulls_not_an_error(client):
    client.post(
        "/api/setup/account", json={"username": "fresh", "password": "pw123456"}
    )
    body = client.get("/api/metrics/summary").json()
    assert body["steps"] is None
    assert body["body_battery_sparkline"] == []


def test_activities_are_scoped_and_limited(logged_in_with_data, client):
    body = client.get("/api/metrics/activities?limit=5").json()
    assert len(body["activities"]) == 1
    assert body["activities"][0]["activity_type"] == "running"
    assert body["activities"][0]["name"] == "Run"
