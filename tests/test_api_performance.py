"""Performance metrics over the existing /api/metrics surface, plus the
summary fields the new tiles read."""

from datetime import timedelta

import pytest

from garmin_dashboard import auth
from tests.clock import TODAY

pytestmark = pytest.mark.usefixtures("pinned_today")


def _day(offset: int) -> str:
    return (TODAY - timedelta(days=offset)).isoformat()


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
    """Every new user-scoped query in summary() must carry WHERE user_id = ?.
    'theirs' rows are stamped tomorrow so they win any unscoped ORDER BY date DESC.
    The test asserts all four scoped queries (readiness/hrv, vo2_max,
    race_predictions) return mine's values, not theirs'."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    theirs = auth.create_user(conn, "them", "pw123456")

    # theirs: tomorrow-stamped rows win any unscoped ORDER BY date DESC LIMIT 1
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, readiness_score,"
        " readiness_level, readiness_feedback, hrv_status)"
        " VALUES (?, ?, 13, 'LOW', 'EXHAUSTED', 'UNBALANCED')",
        (theirs, _day(-1)),
    )
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, value, measured_on)"
        " VALUES (?, ?, 'vo2_max', 99.9, '2026-01-01')",
        (theirs, _day(-1)),
    )
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, raw_json)"
        " VALUES (?, ?, 'race_predictions', '{\"timeHalfMarathon\": 1}')",
        (theirs, _day(-1)),
    )

    # mine: today's rows with unmistakably different values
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
        " VALUES (?, ?, 'race_predictions', '{\"timeHalfMarathon\": 7252}')",
        (mine, _day(0)),
    )

    body = client.get("/api/metrics/summary").json()
    assert body["readiness_score"] == 84
    assert body["readiness_level"] == "HIGH"
    assert body["readiness_feedback"] == "RESTED_AND_READY"
    assert body["hrv_status"] == "BALANCED"
    assert body["vo2_max"] == pytest.approx(44.4)
    assert body["race_predictions"]["timeHalfMarathon"] == 7252


def test_summary_hrv_status_is_returned_when_readiness_score_is_absent(client, conn):
    """hrv_status comes from a separately guarded endpoint. On a day where
    readiness fetch failed but hrv fetch succeeded, hrv_status must still be
    returned — it must not be silently gated on readiness_score IS NOT NULL."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, hrv_status)"
        " VALUES (?, ?, 'BALANCED')",
        (mine, _day(0)),
    )

    body = client.get("/api/metrics/summary").json()
    assert body["hrv_status"] == "BALANCED"
    assert body["readiness_score"] is None


def test_summary_malformed_race_predictions_json_returns_200_with_null(client, conn):
    """A single malformed raw_json row must not 500 the summary endpoint and
    take down steps, sleep, and resting HR. Missing data is a normal state."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, step_goal)"
        " VALUES (?, ?, 8000, 10000)",
        (mine, _day(0)),
    )
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, raw_json)"
        " VALUES (?, ?, 'race_predictions', 'not json')",
        (mine, _day(0)),
    )

    resp = client.get("/api/metrics/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert body["race_predictions"] is None
    assert body["steps"] == 8000


def test_summary_survives_a_non_finite_race_prediction(client, conn):
    """json.loads accepts the non-standard literal Infinity, which passes the
    isinstance(int, float) filter and then raises OverflowError in int() — not a
    ValueError, so it escaped the guard and 500'd the whole summary, costing the
    user their steps and Body Battery along with the predictions."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, step_goal)"
        " VALUES (?, ?, 8000, 10000)",
        (mine, _day(0)),
    )
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, raw_json)"
        " VALUES (?, ?, 'race_predictions', '{\"time5K\": Infinity}')",
        (mine, _day(0)),
    )

    resp = client.get("/api/metrics/summary")
    assert resp.status_code == 200
    assert resp.json()["race_predictions"] is None
    assert resp.json()["steps"] == 8000


def test_summary_race_predictions_whitelist_strips_junk_keys(client, conn):
    """The whitelist stops arbitrary Garmin payload keys from leaking into the
    API surface. A junk key present in raw_json must be absent from the response."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, raw_json)"
        " VALUES (?, ?, 'race_predictions',"
        ' \'{"time5K": 1464, "timeHalfMarathon": 7252, "vo2MaxValue": "44"}\')',
        (mine, _day(0)),
    )

    body = client.get("/api/metrics/summary").json()
    assert body["race_predictions"]["time5K"] == 1464
    assert body["race_predictions"]["timeHalfMarathon"] == 7252
    assert "vo2MaxValue" not in body["race_predictions"]
