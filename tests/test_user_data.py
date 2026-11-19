"""UserData: the per-user read module behind /summary and the Coach. Scoping
is enforced here, so this is where it is tested — once, for every concept."""

import json
from datetime import date, timedelta

import pytest

from garmin_dashboard import auth
from garmin_dashboard.api import deps
from garmin_dashboard.coach import snapshot
from garmin_dashboard.user_data import UserData

TODAY = date(2026, 8, 12)


def _day(offset: int) -> str:
    return (TODAY - timedelta(days=offset)).isoformat()


def _seed_everything(conn, user_id, n):
    """One row in every table UserData reads, carrying the marker n."""
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, step_goal, resting_hr,"
        " body_battery_current) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, _day(0), n, n, n, n),
    )
    conn.execute(
        "INSERT INTO sleep (user_id, date, total_seconds) VALUES (?, ?, ?)",
        (user_id, _day(0), n * 3600),
    )
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, readiness_score,"
        " hrv_status, endurance_score) VALUES (?, ?, ?, ?, ?)",
        (user_id, _day(0), n, f"S{n}", n),
    )
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, value, raw_json)"
        " VALUES (?, ?, 'vo2_max', ?, NULL)",
        (user_id, _day(0), n),
    )
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, raw_json)"
        " VALUES (?, ?, 'race_predictions', ?)",
        (user_id, _day(0), json.dumps({"time5K": n})),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, name) VALUES (?, ?, ?, ?)",
        (user_id, f"a{n}", _day(0), f"act{n}"),
    )
    conn.execute(
        "INSERT INTO race_events (user_id, event_id, name, date) VALUES (?, ?, ?, ?)",
        (user_id, n, f"race{n}", _day(-3)),
    )
    UserData(conn, user_id, TODAY).update_setting("coach", lambda _: {"n": n})


def test_every_read_is_scoped_to_its_user(conn):
    a = auth.create_user(conn, "a", "pw123456")
    b = auth.create_user(conn, "b", "pw123456")
    _seed_everything(conn, a, 1)
    _seed_everything(conn, b, 2)
    data = UserData(conn, a, TODAY)
    assert data.latest_daily().steps == 1
    assert data.latest("sleep_hours").value == 1
    assert data.latest_readiness().score == 1
    assert data.latest_hrv().status == "S1"
    assert data.latest_vo2_max().value == 1
    assert data.race_predictions() == {"time5K": 1}
    assert data.rolling_avg("steps", 7) == 1
    assert [x.name for x in data.recent_activities()] == ["act1"]
    assert [r.name for r in data.upcoming_races()] == ["race1"]
    assert data.setting("coach") == {"n": 1}


def test_latest_readiness_skips_rows_without_a_score(conn):
    uid = auth.create_user(conn, "a", "pw123456")
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, readiness_score,"
        " readiness_level) VALUES (?, ?, 71, 'MODERATE')",
        (uid, _day(1)),
    )
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, hrv_status)"
        " VALUES (?, ?, 'BALANCED')",
        (uid, _day(0)),
    )
    data = UserData(conn, uid, TODAY)
    assert (data.latest_readiness().score, data.latest_readiness().date) == (
        71,
        _day(1),
    )
    assert data.latest_hrv().status == "BALANCED"


def test_rolling_avg_covers_exactly_n_local_days(conn):
    uid = auth.create_user(conn, "a", "pw123456")
    for offset, steps in [(0, 1000), (6, 3000), (7, 99999)]:
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, ?)",
            (uid, _day(offset), steps),
        )
    data = UserData(conn, uid, TODAY)
    assert data.rolling_avg("steps", 7) == 2000
    assert data.rolling_avg("steps", 7, offset=7) == 99999
    assert data.rolling_avg("sleep_hours", 7) is None


def test_upcoming_races_start_today(conn):
    uid = auth.create_user(conn, "a", "pw123456")
    for event_id, offset in [(1, 1), (2, 0), (3, -1)]:
        conn.execute(
            "INSERT INTO race_events (user_id, event_id, name, date)"
            " VALUES (?, ?, 'r', ?)",
            (uid, event_id, _day(offset)),
        )
    races = UserData(conn, uid, TODAY).upcoming_races()
    assert [r.date for r in races] == [_day(0), _day(-1)]


def test_update_setting_keeps_other_keys_and_rolls_back_on_error(conn):
    uid = auth.create_user(conn, "a", "pw123456")
    data = UserData(conn, uid, TODAY)
    data.update_setting("coach", lambda _: {"model": "m"})
    data.update_setting("dashboard_layout", lambda _: {"cards": []})
    assert data.setting("coach") == {"model": "m"}

    def boom(_):
        raise RuntimeError("merge failed")

    with pytest.raises(RuntimeError):
        data.update_setting("coach", boom)
    assert data.setting("coach") == {"model": "m"}
    assert data.setting("dashboard_layout") == {"cards": []}


def test_unreadable_settings_blob_reads_as_empty(conn):
    uid = auth.create_user(conn, "a", "pw123456")
    conn.execute(
        "INSERT INTO user_settings (user_id, raw_json) VALUES (?, 'not json')", (uid,)
    )
    data = UserData(conn, uid, TODAY)
    assert data.setting("coach") is None
    data.update_setting("coach", lambda _: {"model": "m"})
    assert data.setting("coach") == {"model": "m"}


def test_coach_snapshot_and_summary_agree_on_readiness(app, client, conn):
    """Today's performance_daily row exists (hrv written) but has no
    readiness_score; yesterday's has one. The dashboard tile and the Coach
    must report the same readiness — not a value on one and 'no data' on
    the other."""
    app.dependency_overrides[deps.today] = lambda: TODAY
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    uid = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    today = TODAY
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, readiness_score,"
        " readiness_level) VALUES (?, ?, 64, 'MODERATE')",
        (uid, (today - timedelta(days=1)).isoformat()),
    )
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, hrv_status)"
        " VALUES (?, ?, 'BALANCED')",
        (uid, today.isoformat()),
    )
    summary = client.get("/api/metrics/summary").json()
    snap = snapshot.build_snapshot(UserData(conn, uid, today))
    assert summary["readiness_score"] == 64
    readiness_line = next(
        line for line in snap.splitlines() if "training readiness" in line
    )
    assert "64 (MODERATE)" in readiness_line
