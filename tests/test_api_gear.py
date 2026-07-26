"""Gear route. Auth scoping is the security-critical assertion: user A must
never see B's gear."""

from garmin_dashboard import auth


def _seed_gear(conn, user_id, uuid, name, distance, maximum):
    conn.execute(
        "INSERT INTO gear (user_id, gear_uuid, display_name, gear_type, status,"
        " total_distance, total_activities, maximum_meters)"
        " VALUES (?, ?, ?, 'Shoes', 'active', ?, 40, ?)",
        (user_id, uuid, name, distance, maximum),
    )


def test_gear_is_scoped_to_the_session_user(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    theirs = auth.create_user(conn, "them", "pw123456")
    _seed_gear(conn, mine, "mine-1", "My Shoes", 120000.0, 800000.0)
    _seed_gear(conn, theirs, "theirs-1", "Their Shoes", 999000.0, 800000.0)

    body = client.get("/api/gear").json()
    names = [item["display_name"] for item in body["gear"]]
    assert names == ["My Shoes"]
    assert "Their Shoes" not in names


def test_gear_requires_a_session(client):
    assert client.get("/api/gear").status_code == 401


def test_gear_flags_items_past_their_replacement_threshold(client, conn):
    """maximum_meters is Garmin's own replacement threshold, and is 0 or NULL
    when unset — an unset threshold must never read as 'replace now'."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    _seed_gear(conn, mine, "worn", "Worn Out", 900000.0, 800000.0)
    _seed_gear(conn, mine, "fresh", "Fresh", 100000.0, 800000.0)
    _seed_gear(conn, mine, "nothresh", "No Threshold", 900000.0, 0.0)
    # NULL maximum_meters: sync stores whatever item.get("maximumMeters") returns;
    # a missing key gives None. The `or 0` guard in gear.py handles it, but this
    # test catches any regression that removes it.
    conn.execute(
        "INSERT INTO gear (user_id, gear_uuid, display_name, gear_type, status,"
        " total_distance, total_activities, maximum_meters)"
        " VALUES (?, 'nullthresh', 'Null Threshold', 'Shoes', 'active', 900000.0, 40, NULL)",
        (mine,),
    )

    items = {i["display_name"]: i for i in client.get("/api/gear").json()["gear"]}
    assert items["Worn Out"]["needs_replacement"] is True
    assert items["Fresh"]["needs_replacement"] is False
    assert items["No Threshold"]["needs_replacement"] is False
    assert items["Null Threshold"]["needs_replacement"] is False
