from datetime import UTC, datetime, timedelta

import pytest

from garmin_dashboard import auth
from garmin_dashboard.api import deps
from tests.clock import TODAY

pytestmark = pytest.mark.usefixtures("pinned_today")


def _day(offset: int) -> str:
    """Return an ISO date string offset days before today (negative = future)."""
    return (TODAY - timedelta(days=offset)).isoformat()


@pytest.fixture
def logged_in_with_data(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    theirs = auth.create_user(conn, "them", "pw123456")

    # mine: three current-week rows (steps=12000, resting_hr=52, body_battery=68)
    for offset in (2, 1, 0):
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
            " resting_hr, body_battery_current) VALUES (?, ?, 12000, 10000, 52, 68)",
            (mine, _day(offset)),
        )
    # mine: last-week row — AVG(steps)=6000 → delta = (12000-6000)/6000*100 = 100.0
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
        " resting_hr, body_battery_current) VALUES (?, ?, 6000, 10000, 52, 68)",
        (mine, _day(10)),
    )

    # theirs: matching current-week rows with unmistakably different values
    for offset in (2, 1, 0):
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
            " resting_hr, body_battery_current) VALUES (?, ?, 3000, 10000, 99, 5)",
            (theirs, _day(offset)),
        )
    # theirs: newer tie-break row (_day(-1) = tomorrow) — wins ORDER BY date DESC LIMIT 1
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
        " resting_hr, body_battery_current) VALUES (?, ?, 50000, 10000, 99, 5)",
        (theirs, _day(-1)),
    )
    # theirs: last-week row — unscoped last_week avg ≠ mine's 6000, breaking delta
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, step_goal,"
        " resting_hr, body_battery_current) VALUES (?, ?, 50000, 10000, 99, 5)",
        (theirs, _day(9)),
    )

    # sleep: mine today (7.7h); theirs tomorrow (1h) — newer, unmistakably different
    conn.execute(
        "INSERT INTO sleep (user_id, date, total_seconds, sleep_score)"
        " VALUES (?, ?, 27720, 84)",
        (mine, _day(0)),
    )
    conn.execute(
        "INSERT INTO sleep (user_id, date, total_seconds, sleep_score)"
        " VALUES (?, ?, 3600, 10)",
        (theirs, _day(-1)),
    )

    # activities: one per user, both today
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
        " duration_seconds, distance_m) VALUES (?, ?, ?, 'running', 'Run', 2712.4, 8043.2)",
        (mine, f"a{mine}", _day(0)),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
        " duration_seconds, distance_m) VALUES (?, ?, ?, 'running', 'Run', 2712.4, 8043.2)",
        (theirs, f"a{theirs}", _day(0)),
    )
    return mine, theirs


def _login(client, conn):
    auth.create_user(conn, "me", "pw123456")
    client.post("/api/auth/login", json={"username": "me", "password": "pw123456"})


def test_catalog_lists_available_metrics(client, conn):
    _login(client, conn)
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
            "start": _day(2),
            "end": _day(0),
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
    assert len(body["body_battery_sparkline"]) >= 3
    assert all(p["value"] == 68 for p in body["body_battery_sparkline"])


def test_summary_is_scoped_to_the_session_user(logged_in_with_data, client):
    """Privacy invariant: every query in summary() must carry a user_id filter.

    theirs has a newer daily_summary row (_day(-1), tomorrow) with steps=50000/
    resting_hr=99/body_battery=5, and a newer sleep row (_day(-1)) with
    total_seconds=3600 (1h). Removing user_id from any single query would make
    one of the assertions below fail.

    The delta queries are pinned: mine has this_week avg=12000 and last_week
    avg=6000 → steps_delta_pct=100.0. theirs has last_week avg=50000, so an
    unscoped last_week avg diverges sharply, changing the delta.
    """
    body = client.get("/api/metrics/summary").json()
    # latest daily_summary query (metrics.py line 85)
    assert body["date"] == _day(0)
    assert body["steps"] == 12000
    assert body["resting_hr"] == 52
    assert body["body_battery"] == 68
    # sleep query (metrics.py line 88)
    assert body["sleep_hours"] == pytest.approx(7.7, abs=0.05)
    # sparkline (chart_spec.execute scopes by user_id; theirs has value=5)
    # non-vacuous: require >= 3 points so an empty list cannot pass
    assert len(body["body_battery_sparkline"]) >= 3
    assert all(p["value"] == 68 for p in body["body_battery_sparkline"])
    # delta queries (metrics.py lines 97 and 102)
    # mine: this_week avg=12000, last_week avg=6000 → 100.0
    # unscoped last_week would mix in theirs' 50000 row → delta ≠ 100.0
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


def test_catalog_carries_description_and_category(client, conn):
    _login(client, conn)
    metrics = client.get("/api/metrics/catalog").json()["metrics"]
    assert len(metrics) == 40
    by_category = {}
    for m in metrics:
        assert m["description"], f"{m['name']} has no description"
        by_category.setdefault(m["category"], 0)
        by_category[m["category"]] += 1
    assert by_category == {
        "Daily activity": 11,
        "Sleep": 7,
        "Performance & readiness": 16,
        "Body composition": 3,
        "Activities": 3,
    }


def test_a_zero_step_week_is_a_100_pct_drop_not_missing(app, client, conn):
    """A synced week of 0 steps is data: -100%, not a hidden delta. A zero
    last week has no baseline to divide by, so it stays null."""
    app.dependency_overrides[deps.now] = lambda: datetime(2026, 7, 15, 12, tzinfo=UTC)
    _login(client, conn)
    uid = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]

    def seed(day, steps):
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, ?)",
            (uid, day, steps),
        )

    seed("2026-07-14", 0)  # this rolling week
    seed("2026-07-05", 8000)  # the week before
    assert client.get("/api/metrics/summary").json()["steps_delta_pct"] == -100.0

    conn.execute("UPDATE daily_summary SET steps = 0 WHERE user_id = ?", (uid,))
    assert client.get("/api/metrics/summary").json()["steps_delta_pct"] is None


def test_a_day_that_has_only_started_does_not_drag_the_week_down(client, conn):
    _login(client, conn)
    uid = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    for offset in range(1, 15):
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 8000)",
            (uid, _day(offset)),
        )
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 150)",
        (uid, _day(0)),
    )
    assert client.get("/api/metrics/summary").json()["steps_delta_pct"] == 0


def test_summary_says_which_night_the_sleep_is_from(client, conn):
    _login(client, conn)
    uid = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    conn.execute(
        "INSERT INTO sleep (user_id, date, total_seconds) VALUES (?, ?, 27000)",
        (uid, _day(3)),
    )
    body = client.get("/api/metrics/summary").json()
    assert (body["sleep_hours"], body["sleep_date"]) == (7.5, _day(3))
