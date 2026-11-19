"""Auth scoping for intraday routes — the security-critical suite for M10.
User A must never read B's intraday points, aggregates, or activities."""

from datetime import timedelta

import pytest

from garmin_dashboard import auth
from tests.clock import TODAY

pytestmark = pytest.mark.usefixtures("pinned_today")


def _register(client, conn, username):
    """Create a user and log them in via the session cookie."""
    auth.create_user(conn, username, "pw123456")
    client.post("/api/auth/login", json={"username": username, "password": "pw123456"})


def _login(client, username):
    client.post("/api/auth/login", json={"username": username, "password": "pw123456"})


def _iso_today(offset_days: int = 0) -> str:
    return (TODAY + timedelta(days=offset_days)).isoformat()


def _seed_day(conn, user_id, date, series="heart_rate", points=((900, 62.0),)):
    conn.execute(
        "INSERT OR REPLACE INTO intraday_day (user_id, date, series, point_count)"
        " VALUES (?, ?, ?, ?)",
        (user_id, date, series, len(points)),
    )
    conn.executemany(
        "INSERT OR REPLACE INTO intraday_point"
        " (user_id, date, series, offset_seconds, value) VALUES (?, ?, ?, ?, ?)",
        [(user_id, date, series, o, v) for o, v in points],
    )


def _user_id(conn, username):
    return conn.execute(
        "SELECT id FROM users WHERE username = ?", (username,)
    ).fetchone()["id"]


def test_day_requires_auth(client):
    response = client.post("/api/intraday/day", json={"date": "2026-07-29"})
    assert response.status_code == 401


def test_available_requires_auth(client):
    response = client.get("/api/intraday/available?start=2026-07-01&end=2026-07-30")
    assert response.status_code == 401


def test_day_returns_series_aggregates_and_activities(client, conn):
    _register(client, conn, "a")
    user_id = _user_id(conn, "a")
    today = _iso_today()
    _seed_day(conn, user_id, today)
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, resting_hr, avg_stress,"
        " body_battery_high, body_battery_low) VALUES (?, ?, 12000, 52, 27, 90, 21)",
        (user_id, today),
    )
    conn.execute(
        "INSERT INTO sleep (user_id, date, total_seconds, sleep_score)"
        " VALUES (?, ?, 27720, 84)",
        (user_id, today),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, start_time_local,"
        " activity_type, name, duration_seconds)"
        " VALUES (?, '111', ?, ? || ' 08:01:33', 'running', 'Morning run', 1800)",
        (user_id, today, today),
    )
    response = client.post("/api/intraday/day", json={"date": today})
    assert response.status_code == 200
    body = response.json()
    assert body["retention_days"] == 7
    assert body["aged_out"] is False
    assert body["has_intraday"] is True
    by_name = {s["series"]: s for s in body["series"]}
    assert by_name["heart_rate"]["points"] == [{"offset_seconds": 900, "value": 62.0}]
    assert body["aggregates"]["steps"] == 12000
    assert body["aggregates"]["sleep_hours"] == 27720 / 3600
    assert body["aggregates"]["sleep_score"] == 84
    assert body["activities"][0]["activity_id"] == "111"


def test_day_never_returns_another_users_data(client, conn):
    _register(client, conn, "a")
    _register(client, conn, "b")  # second registration logs "b" in
    user_a = _user_id(conn, "a")
    today = _iso_today()
    _seed_day(conn, user_a, today)
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 12000)",
        (user_a, today),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, duration_seconds)"
        " VALUES (?, '111', ?, 1800)",
        (user_a, today),
    )
    _login(client, "b")
    response = client.post("/api/intraday/day", json={"date": today})
    assert response.status_code == 200
    body = response.json()
    assert all(s["points"] == [] for s in body["series"])
    assert body["has_intraday"] is False
    assert body["aggregates"]["steps"] is None
    assert body["activities"] == []


def test_old_date_is_aged_out_recent_empty_date_is_not(client, conn):
    _register(client, conn, "a")
    old = client.post("/api/intraday/day", json={"date": _iso_today(-30)}).json()
    assert old["aged_out"] is True
    assert old["has_intraday"] is False
    recent = client.post("/api/intraday/day", json={"date": _iso_today()}).json()
    # Within the window with no data: "no data", not "aged out".
    assert recent["aged_out"] is False


def test_day_rejects_unknown_series_and_bad_date(client, conn):
    _register(client, conn, "a")
    bad_series = client.post(
        "/api/intraday/day", json={"date": _iso_today(), "series": ["steps"]}
    )
    assert bad_series.status_code == 422
    bad_date = client.post("/api/intraday/day", json={"date": "yesterday"})
    assert bad_date.status_code == 422


def test_available_lists_only_dates_with_points_for_session_user(client, conn):
    _register(client, conn, "a")
    _register(client, conn, "b")
    user_a, user_b = _user_id(conn, "a"), _user_id(conn, "b")
    d1, d2, d3 = _iso_today(-2), _iso_today(-1), _iso_today()
    _seed_day(conn, user_a, d1)
    _seed_day(conn, user_a, d2, points=())  # fetched-but-empty: not available
    _seed_day(conn, user_b, d3)
    _login(client, "a")
    response = client.get(f"/api/intraday/available?start={d1}&end={d3}")
    assert response.status_code == 200
    assert response.json()["dates"] == [d1]


def test_available_rejects_bad_dates(client, conn):
    _register(client, conn, "a")
    response = client.get("/api/intraday/available?start=nope&end=2026-07-30")
    assert response.status_code == 422


def test_retention_cutoff_boundary(client, conn):
    """With retention_days=7, today-6 is exactly at the cutoff (aged_out: false)
    and today-7 is one day past it (aged_out: true). No intraday data is seeded
    so the boundary is a pure statement about the retention window."""
    _register(client, conn, "a")
    # Exactly at the cutoff: oldest day still inside the window.
    at_cutoff = _iso_today(-(7 - 1))
    resp = client.post("/api/intraday/day", json={"date": at_cutoff}).json()
    assert resp["aged_out"] is False, f"expected aged_out=false at cutoff {at_cutoff}"
    # One day older: outside the window.
    past_cutoff = _iso_today(-7)
    resp = client.post("/api/intraday/day", json={"date": past_cutoff}).json()
    assert resp["aged_out"] is True, f"expected aged_out=true past cutoff {past_cutoff}"
