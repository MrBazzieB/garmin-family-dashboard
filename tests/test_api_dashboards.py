"""Dashboards CRUD. Auth scoping is the security-critical suite: user A must
never read, replace, or delete user B's dashboards, and ids must not be
probeable (404 bodies byte-identical to never-existed)."""


def _login(client, conn, username="me"):
    client.post(
        "/api/setup/account", json={"username": username, "password": "pw123456"}
    )
    return conn.execute(
        "SELECT id FROM users WHERE username = ?", (username,)
    ).fetchone()["id"]


def _chart(metric="steps", title="Steps"):
    return {"title": title, "spec": {"metric": metric, "range": "30d", "chart": "bar"}}


def test_dashboards_routes_require_a_session(client):
    assert client.get("/api/dashboards").status_code == 401
    assert client.post("/api/dashboards", json={"name": "x"}).status_code == 401
    assert client.get("/api/dashboards/1").status_code == 401
    assert client.put("/api/dashboards/1", json={"name": "x"}).status_code == 401
    assert client.delete("/api/dashboards/1").status_code == 401


def test_create_get_list_roundtrip(client, conn):
    _login(client, conn)
    created = client.post(
        "/api/dashboards", json={"name": "Training", "charts": [_chart()]}
    )
    assert created.status_code == 200
    body = created.json()
    assert body["name"] == "Training"
    assert body["charts"][0]["title"] == "Steps"
    assert body["charts"][0]["spec"]["metric"] == "steps"

    fetched = client.get(f"/api/dashboards/{body['id']}").json()
    assert fetched["charts"] == body["charts"]

    listed = client.get("/api/dashboards").json()["dashboards"]
    assert listed == [
        {
            "id": body["id"],
            "name": "Training",
            "chart_count": 1,
            "created_at": body["created_at"],
            "updated_at": body["updated_at"],
        }
    ]


def test_put_replaces_and_preserves_order(client, conn):
    _login(client, conn)
    dash = client.post("/api/dashboards", json={"name": "d"}).json()
    charts = [
        _chart("steps", "A"),
        _chart("sleep_hours", "B"),
        _chart("resting_hr", "C"),
    ]
    updated = client.put(
        f"/api/dashboards/{dash['id']}", json={"name": "d2", "charts": charts}
    ).json()
    assert updated["name"] == "d2"
    assert [c["title"] for c in updated["charts"]] == ["A", "B", "C"]
    # Reorder is just another PUT; order in the array IS display order.
    reordered = client.put(
        f"/api/dashboards/{dash['id']}",
        json={"name": "d2", "charts": [charts[2], charts[0], charts[1]]},
    ).json()
    assert [c["title"] for c in reordered["charts"]] == ["C", "A", "B"]


def test_delete_hard_deletes(client, conn):
    _login(client, conn)
    dash = client.post("/api/dashboards", json={"name": "d"}).json()
    assert client.delete(f"/api/dashboards/{dash['id']}").json() == {"ok": True}
    assert client.get(f"/api/dashboards/{dash['id']}").status_code == 404
    assert conn.execute("SELECT COUNT(*) AS n FROM dashboards").fetchone()["n"] == 0


def test_validation_rejects_bad_payloads(client, conn):
    _login(client, conn)
    assert client.post("/api/dashboards", json={"name": "   "}).status_code == 422
    assert client.post("/api/dashboards", json={"name": "x" * 81}).status_code == 422
    too_many = [_chart(title=f"c{i}") for i in range(25)]
    assert (
        client.post(
            "/api/dashboards", json={"name": "d", "charts": too_many}
        ).status_code
        == 422
    )
    bad_metric = client.post(
        "/api/dashboards", json={"name": "d", "charts": [_chart(metric="nope")]}
    )
    assert bad_metric.status_code == 422
    assert "Valid metrics:" in str(bad_metric.json())


def test_cross_user_ids_404_byte_identically(client, conn):
    _login(client, conn, "alice")
    dash = client.post("/api/dashboards", json={"name": "private"}).json()
    client.post("/api/auth/logout")
    _login(client, conn, "bob")

    foreign = client.get(f"/api/dashboards/{dash['id']}")
    missing = client.get("/api/dashboards/999999")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content

    put_foreign = client.put(f"/api/dashboards/{dash['id']}", json={"name": "hax"})
    put_missing = client.put("/api/dashboards/999999", json={"name": "hax"})
    assert put_foreign.status_code == put_missing.status_code == 404
    assert put_foreign.content == put_missing.content

    del_foreign = client.delete(f"/api/dashboards/{dash['id']}")
    del_missing = client.delete("/api/dashboards/999999")
    assert del_foreign.status_code == del_missing.status_code == 404
    assert del_foreign.content == del_missing.content

    # And alice's dashboard is untouched and invisible to bob's list.
    assert client.get("/api/dashboards").json()["dashboards"] == []
    row = conn.execute("SELECT name FROM dashboards").fetchone()
    assert row["name"] == "private"
