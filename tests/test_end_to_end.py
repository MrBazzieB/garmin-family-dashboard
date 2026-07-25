"""One test that walks the whole product the way a household would use it."""

from garmin_dashboard import auth, garmin_client
from garmin_dashboard.api import setup as setup_api


def test_two_people_set_up_sync_and_see_only_their_own_data(client, conn, monkeypatch):
    monkeypatch.setattr(
        garmin_client,
        "start_link",
        lambda *a, **k: garmin_client.LinkResult(status="linked", display_name="Brian"),
    )
    monkeypatch.setattr(setup_api, "_run_first_sync", lambda app, user_id: None)

    assert client.get("/api/setup/status").json()["needs_setup"] is True

    client.post(
        "/api/setup/account",
        json={"username": "brian", "password": "pw123456", "display_name": "Brian"},
    )
    client.post("/api/setup/garmin", json={"email": "b@x.com", "password": "gpw"})
    brian = conn.execute("SELECT id FROM users WHERE username='brian'").fetchone()["id"]

    partner = auth.create_user(conn, "sam", "pw123456", display_name="Sam")
    for user_id, steps in ((brian, 12000), (partner, 3000)):
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps, resting_hr,"
            " body_battery_current) VALUES (?, '2026-07-24', ?, 52, 68)",
            (user_id, steps),
        )

    body = client.post(
        "/api/metrics/series",
        json={
            "metric": "steps",
            "range": "custom",
            "start": "2026-07-24",
            "end": "2026-07-24",
        },
    ).json()
    assert [p["value"] for p in body["series"][0]["points"]] == [12000]

    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"username": "sam", "password": "pw123456"})
    body = client.post(
        "/api/metrics/series",
        json={
            "metric": "steps",
            "range": "custom",
            "start": "2026-07-24",
            "end": "2026-07-24",
        },
    ).json()
    assert [p["value"] for p in body["series"][0]["points"]] == [3000]
    assert client.get("/api/metrics/summary").json()["steps"] == 3000
