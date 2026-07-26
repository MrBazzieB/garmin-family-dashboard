"""Performance metrics over the existing /api/metrics surface, plus the
summary fields the new tiles read."""

from datetime import datetime, timedelta

import pytest

from garmin_dashboard import auth


def _day(offset: int) -> str:
    return (datetime.now().astimezone().date() - timedelta(days=offset)).isoformat()


def test_performance_series_is_scoped_to_the_session_user(client, conn):
    """The critical invariant, extended to performance_daily. Their values are
    unmistakably different so an unscoped query cannot accidentally pass."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    theirs = auth.create_user(conn, "them", "pw123456")
    for offset in (1, 0):
        conn.execute(
            "INSERT INTO performance_daily (user_id, date, readiness_score, vo2_max)"
            " VALUES (?, ?, 75, 44.5)",
            (mine, _day(offset)),
        )
        conn.execute(
            "INSERT INTO performance_daily (user_id, date, readiness_score, vo2_max)"
            " VALUES (?, ?, 12, 99.9)",
            (theirs, _day(offset)),
        )

    body = client.post(
        "/api/metrics/series", json={"metric": "training_readiness", "range": "7d"}
    ).json()
    values = [p["value"] for p in body["series"][0]["points"]]
    assert values == [75, 75]
    assert 12 not in values


def test_summary_exposes_readiness_and_vo2_max_with_its_measurement_date(client, conn):
    """The tile must be able to say "44.4 · measured 19 Jul" rather than
    implying the number is today's reading."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, readiness_score,"
        " readiness_level, readiness_feedback, hrv_status)"
        " VALUES (?, ?, 84, 'HIGH', 'RESTED_AND_READY', 'BALANCED')",
        (mine, _day(0)),
    )
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, value, measured_on)"
        " VALUES (?, ?, 'vo2_max', 44.4, '2026-07-19')",
        (mine, _day(0)),
    )
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, raw_json)"
        " VALUES (?, ?, 'race_predictions',"
        ' \'{"time5K": 1464, "timeHalfMarathon": 7252}\')',
        (mine, _day(0)),
    )

    body = client.get("/api/metrics/summary").json()
    assert body["readiness_score"] == 84
    assert body["readiness_level"] == "HIGH"
    assert body["readiness_feedback"] == "RESTED_AND_READY"
    assert body["vo2_max"] == pytest.approx(44.4)
    assert body["vo2_max_measured_on"] == "2026-07-19"
    assert body["hrv_status"] == "BALANCED"
    assert body["race_predictions"]["timeHalfMarathon"] == 7252


def test_summary_vo2_max_is_null_for_a_user_who_has_none(client, conn):
    """One live account is in exactly this state. Null, not zero — the tile
    renders an honest empty state from it."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, readiness_score)"
        " VALUES (?, ?, 60)",
        (mine, _day(0)),
    )

    body = client.get("/api/metrics/summary").json()
    assert body["vo2_max"] is None
    assert body["vo2_max_measured_on"] is None
    assert body["readiness_score"] == 60


def test_summary_snapshot_fields_are_scoped_to_the_session_user(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    theirs = auth.create_user(conn, "them", "pw123456")
    # Theirs is stamped tomorrow, so it wins any unscoped ORDER BY date DESC.
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, value, measured_on)"
        " VALUES (?, ?, 'vo2_max', 99.9, '2026-01-01')",
        (theirs, _day(-1)),
    )
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, value, measured_on)"
        " VALUES (?, ?, 'vo2_max', 44.4, '2026-07-19')",
        (mine, _day(0)),
    )

    body = client.get("/api/metrics/summary").json()
    assert body["vo2_max"] == pytest.approx(44.4)
