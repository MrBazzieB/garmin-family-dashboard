"""Dashboard layout persistence. Scoping: layouts live in user_settings
keyed by user_id; user A's layout must never surface for user B."""

import json


def _login(client, conn, username="me"):
    client.post(
        "/api/setup/account", json={"username": username, "password": "pw123456"}
    )
    return conn.execute(
        "SELECT id FROM users WHERE username = ?", (username,)
    ).fetchone()["id"]


def test_layout_routes_require_a_session(client):
    assert client.get("/api/dashboard-layout").status_code == 401
    assert client.put("/api/dashboard-layout", json={"cards": []}).status_code == 401


def test_default_layout_is_null(client, conn):
    _login(client, conn)
    assert client.get("/api/dashboard-layout").json() == {"cards": None}


def test_put_get_roundtrip_preserves_order_and_kinds(client, conn):
    _login(client, conn)
    cards = [
        {"kind": "builtin", "id": "steps_tile"},
        {
            "kind": "custom",
            "title": "Weight",
            "spec": {"metric": "weight_kg", "range": "90d", "chart": "line"},
        },
        {"kind": "builtin", "id": "goals"},
    ]
    put = client.put("/api/dashboard-layout", json={"cards": cards})
    assert put.status_code == 200
    got = client.get("/api/dashboard-layout").json()["cards"]
    assert [c["kind"] for c in got] == ["builtin", "custom", "builtin"]
    assert got[0]["id"] == "steps_tile"
    assert got[1]["title"] == "Weight"
    assert got[1]["spec"]["metric"] == "weight_kg"


def test_layout_validation(client, conn):
    _login(client, conn)
    put = lambda cards: client.put("/api/dashboard-layout", json={"cards": cards})
    assert put([{"kind": "builtin", "id": "NOT A SLUG!"}]).status_code == 422
    assert (
        put([{"kind": "custom", "title": "", "spec": {"metric": "steps"}}]).status_code
        == 422
    )
    assert (
        put([{"kind": "custom", "title": "t", "spec": {"metric": "nope"}}]).status_code
        == 422
    )
    too_many = [{"kind": "builtin", "id": f"card_{i}"} for i in range(41)]
    assert put(too_many).status_code == 422


def test_layout_coexists_with_coach_settings(client, conn):
    """Both features share user_settings.raw_json; writing one must not
    clobber the other."""
    uid = _login(client, conn)
    client.put(
        "/api/coach/settings",
        json={"provider": "local", "api_url": "http://x/v1", "model": "m"},
    )
    client.put(
        "/api/dashboard-layout", json={"cards": [{"kind": "builtin", "id": "goals"}]}
    )
    raw = json.loads(
        conn.execute(
            "SELECT raw_json FROM user_settings WHERE user_id = ?", (uid,)
        ).fetchone()["raw_json"]
    )
    assert raw["coach"]["provider"] == "local"
    assert raw["dashboard_layout"]["cards"][0]["id"] == "goals"


def test_corrupt_stored_layout_degrades_to_default(client, conn):
    uid = _login(client, conn)
    conn.execute(
        "INSERT INTO user_settings (user_id, raw_json, synced_at) VALUES (?, ?,"
        " datetime('now')) ON CONFLICT(user_id) DO UPDATE SET raw_json ="
        " excluded.raw_json",
        (uid, json.dumps({"dashboard_layout": {"cards": [{"kind": "alien"}]}})),
    )
    assert client.get("/api/dashboard-layout").json() == {"cards": None}


def test_non_dict_stored_layout_degrades_to_default(client, conn):
    uid = _login(client, conn)
    conn.execute(
        "INSERT INTO user_settings (user_id, raw_json, synced_at) VALUES (?, ?,"
        " datetime('now')) ON CONFLICT(user_id) DO UPDATE SET raw_json ="
        " excluded.raw_json",
        (uid, json.dumps({"dashboard_layout": "oops"})),
    )
    assert client.get("/api/dashboard-layout").json() == {"cards": None}


def test_layouts_are_per_user(client, conn):
    _login(client, conn, "alice")
    client.put(
        "/api/dashboard-layout",
        json={"cards": [{"kind": "builtin", "id": "steps_tile"}]},
    )
    client.post("/api/auth/logout")
    _login(client, conn, "bob")
    assert client.get("/api/dashboard-layout").json() == {"cards": None}
