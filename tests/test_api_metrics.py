import pytest

from garmin_dashboard import auth


@pytest.fixture
def logged_in_with_data(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    theirs = auth.create_user(conn, "them", "pw123456")
    for user_id, steps in ((mine, 12000), (theirs, 3000)):
        for day in ("2026-07-20", "2026-07-21", "2026-07-22"):
            conn.execute(
                "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
                " resting_hr, body_battery_current) VALUES (?, ?, ?, 10000, 52, 68)",
                (user_id, day, steps),
            )
        conn.execute(
            "INSERT INTO sleep (user_id, date, total_seconds, sleep_score)"
            " VALUES (?, '2026-07-22', 27720, 84)",
            (user_id,),
        )
        conn.execute(
            "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
            " duration_seconds, distance_m) VALUES (?, ?, '2026-07-22', 'running',"
            " 'Run', 2712.4, 8043.2)",
            (user_id, f"a{user_id}"),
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


def test_summary_is_scoped_to_the_session_user(logged_in_with_data, client, conn):
    _, theirs = logged_in_with_data
    conn.execute("UPDATE daily_summary SET steps = 99999 WHERE user_id = ?", (theirs,))
    assert client.get("/api/metrics/summary").json()["steps"] == 12000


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
