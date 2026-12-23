import csv
import io
import json
import zipfile

import pytest

from garmin_dashboard import account, auth
from tests import seed


@pytest.fixture
def me(client):
    response = client.post(
        "/api/setup/account", json={"username": "ann", "password": "pw123456"}
    )
    return response.json()["id"]


def _login(client, password: str) -> int:
    return client.post(
        "/api/auth/login", json={"username": "ann", "password": password}
    ).status_code


def test_account_routes_need_a_session(client):
    assert client.post("/api/account/password", json={}).status_code == 401
    assert client.post("/api/account/sign-out-others").status_code == 401
    assert client.post("/api/account/delete", json={}).status_code == 401
    assert client.get("/api/account/export").status_code == 401


def test_changing_the_password_signs_out_everywhere_else(client, conn, app, me):
    elsewhere = auth.create_session(conn, me)
    response = client.post(
        "/api/account/password",
        json={"current_password": "pw123456", "new_password": "a-better-one"},
    )
    assert response.status_code == 200
    assert auth.session_user(conn, elsewhere) is None
    assert client.get("/api/auth/me").status_code == 200
    client.cookies.clear()
    assert _login(client, "pw123456") == 401
    assert _login(client, "a-better-one") == 200


def test_the_current_password_is_required(client, me):
    """403, not 401: a 401 would throw a signed-in user out to /login."""
    wrong = client.post(
        "/api/account/password",
        json={"current_password": "guess", "new_password": "a-better-one"},
    )
    assert wrong.status_code == 403
    delete = client.post("/api/account/delete", json={"password": "guess"})
    assert delete.status_code == 403
    assert client.get("/api/auth/me").status_code == 200


def test_a_new_password_follows_the_sign_up_rules(client, me):
    for new in ("short", "x" * 73):
        response = client.post(
            "/api/account/password",
            json={"current_password": "pw123456", "new_password": new},
        )
        assert response.status_code == 422


def test_guessing_through_a_signed_in_session_is_throttled_too(client, me):
    for _ in range(auth.LoginThrottle.MAX_FAILURES):
        client.post("/api/account/delete", json={"password": "guess"})
    response = client.post("/api/account/delete", json={"password": "pw123456"})
    assert response.status_code == 429


def test_signing_out_other_devices_keeps_this_one(client, conn, me):
    auth.create_session(conn, me)
    auth.create_session(conn, me)
    assert client.post("/api/account/sign-out-others").json() == {"ended": 2}
    assert client.get("/api/auth/me").status_code == 200


def test_deleting_an_account_leaves_nothing_but_the_others(client, conn, settings, me):
    other = auth.create_user(conn, "ben", "pw123456")
    for user_id in (me, other):
        seed.activity(conn, user_id, "same-id")
        seed.put(conn, "journal_days", user_id, date=seed.day(0), note="x")
    tokens = settings.tokens_dir / str(me)
    tokens.mkdir(parents=True)
    (tokens / "garmin_tokens.json").write_text("{}")

    response = client.post("/api/account/delete", json={"password": "pw123456"})

    assert response.status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert not tokens.exists()
    for table in account.exported_tables(conn):
        owners = {r[0] for r in conn.execute(f"SELECT user_id FROM {table}")}
        assert me not in owners, table
    assert conn.execute("SELECT username FROM users").fetchone()[0] == "ben"
    assert conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0] == 1


def _export(client) -> dict[str, list[list[str]]]:
    response = client.get("/api/account/export")
    assert response.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    return {
        name: list(csv.reader(io.StringIO(archive.read(name).decode())))
        for name in archive.namelist()
    }


def test_an_export_holds_every_table_and_only_my_rows(client, conn, me):
    other = auth.create_user(conn, "ben", "pw123456")
    seed.activity(conn, me, "mine", name="My run")
    seed.activity(conn, other, "theirs", name="Not mine")
    files = _export(client)
    header, *rows = files["activities.csv"]
    assert [row[header.index("name")] for row in rows] == ["My run"]
    assert {"sleep.csv", "goals.csv", "journal_days.csv", "chat_messages.csv"} <= set(
        files
    )
    assert not any("Not mine" in str(rows) for rows in files.values())


def test_an_export_carries_no_secrets(client, conn, me):
    seed.put(
        conn,
        "user_settings",
        me,
        raw_json=json.dumps({"coach": {"model": "m", "api_key": "sk-secret"}}),
    )
    files = _export(client)
    assert "sessions.csv" not in files
    assert "sk-secret" not in str(files)
    assert '"model": "m"' in str(files["user_settings.csv"])


def test_a_cell_a_spreadsheet_would_execute_is_defused(client, conn, me):
    seed.activity(conn, me, "a", name='=HYPERLINK("http://evil","x")')
    seed.activity(conn, me, "b", name="-5 min easy", elevation_gain_m=-3.5)
    header, *rows = _export(client)["activities.csv"]
    names = {row[header.index("name")] for row in rows}
    assert names == {'\'=HYPERLINK("http://evil","x")', "'-5 min easy"}
    assert "-3.5" in {row[header.index("elevation_gain_m")] for row in rows}
