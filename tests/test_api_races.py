"""Races route. Auth scoping is the security-critical assertion: user A must
never see B's races."""

from garmin_dashboard import auth


def _seed_race(conn, user_id, event_id, name, date, **over):
    values = {
        "location": "Cape Town",
        "event_type": "other",
        "target_value": 8.0,
        "target_unit": "kilometer",
    }
    values.update(over)
    conn.execute(
        "INSERT INTO race_events (user_id, event_id, name, date, location,"
        " event_type, target_value, target_unit) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            user_id,
            event_id,
            name,
            date,
            values["location"],
            values["event_type"],
            values["target_value"],
            values["target_unit"],
        ),
    )


def test_races_are_scoped_to_the_session_user(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    theirs = auth.create_user(conn, "them", "pw123456")
    _seed_race(conn, mine, 1, "My Race", "2099-08-15")
    _seed_race(conn, theirs, 2, "Their Race", "2099-08-15")

    names = [r["name"] for r in client.get("/api/races").json()["races"]]
    assert names == ["My Race"]


def test_races_require_a_session(client):
    assert client.get("/api/races").status_code == 401


def test_races_come_back_date_ascending_with_all_fields(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    _seed_race(
        conn,
        mine,
        2,
        "Later",
        "2099-10-18",
        location=None,
        target_value=None,
        target_unit=None,
    )
    _seed_race(conn, mine, 1, "Sooner", "2099-08-15")

    races = client.get("/api/races").json()["races"]
    assert [r["name"] for r in races] == ["Sooner", "Later"]
    assert races[0] == {
        "event_id": 1,
        "name": "Sooner",
        "date": "2099-08-15",
        "location": "Cape Town",
        "event_type": "other",
        "target_value": 8.0,
        "target_unit": "kilometer",
    }
    assert races[1]["location"] is None
    assert races[1]["target_value"] is None


def test_past_races_are_not_returned(client, conn):
    """Sync replaces the list daily, but between syncs a race passes into
    yesterday — the card must not count down to a negative number."""
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    mine = conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]
    _seed_race(conn, mine, 1, "Done", "2020-01-01")
    _seed_race(conn, mine, 2, "Ahead", "2099-08-15")

    names = [r["name"] for r in client.get("/api/races").json()["races"]]
    assert names == ["Ahead"]
