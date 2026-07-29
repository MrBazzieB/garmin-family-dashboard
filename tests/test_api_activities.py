"""Activity detail route. Auth scoping is the security-critical assertion:
another user's activity id answers 404 — indistinguishable from a nonexistent
one, so existence is not leaked either."""

import json

from garmin_dashboard import auth


def _seed_full_activity(conn, user_id, activity_id="23741103846"):
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, start_time_local,"
        " activity_type, name, duration_seconds, distance_m, calories, avg_hr,"
        " max_hr, avg_speed_mps, elevation_gain_m, training_load, detail_synced_at)"
        " VALUES (?, ?, '2026-07-26', '2026-07-26 16:47:58', 'running',"
        " 'Cape Town Running', 4338.0, 10777.0, 783, 153, 175, 2.552, 52.0,"
        " 180.0, datetime('now'))",
        (user_id, activity_id),
    )
    conn.execute(
        "INSERT INTO activity_split (user_id, activity_id, split_index,"
        " distance_m, duration_seconds, avg_speed_mps, avg_hr, max_hr,"
        " elevation_gain_m) VALUES (?, ?, 1, 1000.0, 405.1, 2.468, 133, 155, 12.0)",
        (user_id, activity_id),
    )
    conn.execute(
        "INSERT INTO activity_zone (user_id, activity_id, kind, zone_number,"
        " secs_in_zone, zone_low_boundary) VALUES (?, ?, 'hr', 1, 48.2, 97)",
        (user_id, activity_id),
    )
    conn.execute(
        "INSERT INTO activity_detail (user_id, activity_id, weather_temp_f,"
        " weather_humidity_pct, weather_desc, gear_json)"
        " VALUES (?, ?, 79, 28, 'Clear', ?)",
        (user_id, activity_id, json.dumps([{"uuid": "u-1", "name": "Foxy"}])),
    )


def test_activity_detail_requires_a_session(client):
    assert client.get("/api/activities/123").status_code == 401


def test_activity_detail_returns_all_sections(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    _seed_full_activity(conn, mine)

    body = client.get("/api/activities/23741103846").json()
    assert body["activity"]["name"] == "Cape Town Running"
    assert body["activity"]["max_hr"] == 175
    assert body["splits"][0]["distance_m"] == 1000.0
    assert body["hr_zones"][0]["zone_low_boundary"] == 97
    assert body["power_zones"] == []
    assert body["weather"]["temp_f"] == 79
    assert body["weather"]["description"] == "Clear"
    assert body["gear"] == [{"uuid": "u-1", "name": "Foxy"}]
    assert body["exercise_sets"] is None


def test_another_users_activity_is_a_404_not_a_403(client, conn):
    """404, not 403: a 403 would confirm the activity exists. The response
    must be indistinguishable from an id that was never synced."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    theirs = auth.create_user(conn, "them", "pw123456")
    _seed_full_activity(conn, theirs, "999888777")

    response = client.get("/api/activities/999888777")
    assert response.status_code == 404
    missing = client.get("/api/activities/000000000")
    assert missing.status_code == 404
    assert response.json() == missing.json()


def test_splits_and_zones_are_scoped_even_for_a_shared_activity_id(client, conn):
    """activity_id comes from Garmin and could collide across accounts (it
    can't in practice, but the query must not rely on that). Rows are keyed
    (user_id, activity_id); only the session user's rows may come back."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    theirs = auth.create_user(conn, "them", "pw123456")
    _seed_full_activity(conn, mine, "555")
    conn.execute(
        "INSERT INTO activity_split (user_id, activity_id, split_index, distance_m)"
        " VALUES (?, '555', 2, 9999.0)",
        (theirs,),
    )

    body = client.get("/api/activities/555").json()
    assert len(body["splits"]) == 1
    assert body["splits"][0]["distance_m"] == 1000.0


def test_activity_without_detail_yet_returns_summary_with_empty_sections(client, conn):
    """The backfill takes a while (~2,400 calls); an activity the user opens
    before its detail lands must render its summary, not 404 or 500."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name)"
        " VALUES (?, '111', '2026-07-28', 'indoor_cardio', 'Cardio')",
        (mine,),
    )

    body = client.get("/api/activities/111").json()
    assert body["activity"]["name"] == "Cardio"
    assert body["splits"] == []
    assert body["hr_zones"] == []
    assert body["weather"] is None
    assert body["gear"] == []
