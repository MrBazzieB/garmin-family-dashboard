import pytest

from garmin_dashboard import auth, garmin_client
from garmin_dashboard.api import setup as setup_api
from garmin_dashboard.api import sync as sync_api


@pytest.fixture(autouse=True)
def clear_pending():
    setup_api.PENDING_LINKS.clear()
    yield
    setup_api.PENDING_LINKS.clear()


def test_status_reports_setup_needed_when_no_users_exist(client):
    body = client.get("/api/setup/status").json()
    assert body["needs_setup"] is True


def test_status_reports_setup_complete_once_a_user_exists(client, conn):
    auth.create_user(conn, "alice", "pw123456")
    assert client.get("/api/setup/status").json()["needs_setup"] is False


def test_create_account_logs_the_new_user_in(client):
    response = client.post(
        "/api/setup/account",
        json={"username": "alice", "password": "pw123456", "display_name": "Brian"},
    )
    assert response.status_code == 200
    assert client.get("/api/auth/me").json()["username"] == "alice"


def test_duplicate_username_is_rejected(client):
    client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )
    response = client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )
    assert response.status_code == 409


def test_short_password_is_rejected(client):
    response = client.post(
        "/api/setup/account", json={"username": "a", "password": "short"}
    )
    assert response.status_code == 422


def test_password_floor_is_eight_characters(client):
    """Pins the boundary so the floor can't be quietly lowered to fit a fixture."""
    assert (
        client.post(
            "/api/setup/account", json={"username": "a", "password": "pw12345"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/setup/account", json={"username": "a", "password": "pw123456"}
        ).status_code
        == 200
    )


def test_registration_can_be_disabled_after_the_first_user(app, client, conn):
    auth.create_user(conn, "first", "pw123456")
    app.state.settings.allow_registration = False
    response = client.post(
        "/api/setup/account", json={"username": "second", "password": "pw123456"}
    )
    assert response.status_code == 403


def test_first_user_can_register_even_when_registration_is_disabled(app, client):
    """Otherwise a fresh install with registration off could never be set up."""
    app.state.settings.allow_registration = False
    assert (
        client.post(
            "/api/setup/account", json={"username": "first", "password": "pw123456"}
        ).status_code
        == 200
    )


def test_garmin_link_requires_authentication(client):
    response = client.post(
        "/api/setup/garmin", json={"email": "a@b.com", "password": "x"}
    )
    assert response.status_code == 401


def test_successful_garmin_link_marks_the_user_linked(client, conn, monkeypatch):
    client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )
    monkeypatch.setattr(
        garmin_client,
        "start_link",
        lambda *a, **k: garmin_client.LinkResult(status="linked", display_name="Brian"),
    )
    response = client.post(
        "/api/setup/garmin", json={"email": "a@b.com", "password": "garmin-pw"}
    )
    assert response.json()["status"] == "linked"
    row = conn.execute("SELECT * FROM users WHERE username='alice'").fetchone()
    assert row["garmin_linked"] == 1


def test_garmin_password_is_never_persisted(client, conn, monkeypatch):
    """Spec non-negotiable: only tokens are stored, never credentials."""
    client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )
    monkeypatch.setattr(
        garmin_client,
        "start_link",
        lambda *a, **k: garmin_client.LinkResult(status="linked", display_name="Brian"),
    )
    client.post(
        "/api/setup/garmin", json={"email": "a@b.com", "password": "sekrit-garmin"}
    )
    dump = " ".join(
        str(value)
        for row in conn.execute("SELECT * FROM users")
        for value in tuple(row)
    )
    assert "sekrit-garmin" not in dump
    assert setup_api.PENDING_LINKS == {}


def test_mfa_flow_completes_the_link(client, conn, monkeypatch):
    client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )
    sentinel = object()
    monkeypatch.setattr(
        garmin_client,
        "start_link",
        lambda *a, **k: garmin_client.LinkResult(
            status="mfa_required", pending_client=sentinel
        ),
    )
    first = client.post(
        "/api/setup/garmin", json={"email": "a@b.com", "password": "garmin-pw"}
    )
    assert first.json()["status"] == "mfa_required"
    row = conn.execute("SELECT garmin_linked FROM users").fetchone()
    assert row["garmin_linked"] == 0

    captured = {}

    def fake_complete(pending, mfa_code, tokens_dir, user_id, **kw):
        captured.update(pending=pending, mfa_code=mfa_code, user_id=user_id)
        return garmin_client.LinkResult(status="linked", display_name="Brian")

    monkeypatch.setattr(garmin_client, "complete_mfa", fake_complete)
    second = client.post("/api/setup/garmin/mfa", json={"code": "123456"})
    assert second.json()["status"] == "linked"
    assert captured["mfa_code"] == "123456"
    assert captured["pending"] is sentinel, "must resume the client start_link returned"
    assert (
        conn.execute("SELECT garmin_linked FROM users").fetchone()["garmin_linked"] == 1
    )
    assert setup_api.PENDING_LINKS == {}, "pending client must be released"


def test_a_failed_mfa_code_clears_the_pending_link(client, monkeypatch):
    """The MFA session is single-use server-side; leaving it parked would let a
    second wrong code retry against dead state and report a confusing error."""
    client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )
    monkeypatch.setattr(
        garmin_client,
        "start_link",
        lambda *a, **k: garmin_client.LinkResult(
            status="mfa_required", pending_client=object()
        ),
    )
    client.post("/api/setup/garmin", json={"email": "a@b.com", "password": "garmin-pw"})

    def raise_link_error(*args, **kwargs):
        raise garmin_client.GarminLinkError("MFA verification failed")

    monkeypatch.setattr(garmin_client, "complete_mfa", raise_link_error)
    assert (
        client.post("/api/setup/garmin/mfa", json={"code": "000000"}).status_code == 400
    )
    assert setup_api.PENDING_LINKS == {}


def test_mfa_without_a_pending_link_is_rejected(client):
    client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )
    assert (
        client.post("/api/setup/garmin/mfa", json={"code": "123456"}).status_code == 400
    )


def test_bad_garmin_credentials_return_400(client, monkeypatch):
    client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )

    def raise_link_error(*args, **kwargs):
        raise garmin_client.GarminLinkError("invalid credentials")

    monkeypatch.setattr(garmin_client, "start_link", raise_link_error)
    response = client.post(
        "/api/setup/garmin", json={"email": "a@b.com", "password": "wrong"}
    )
    assert response.status_code == 400
    assert "invalid credentials" in response.json()["detail"]


def test_a_password_bcrypt_cannot_take_is_rejected_not_a_server_error(client):
    """bcrypt raises on more than 72 bytes, and an emoji is four of them."""
    for password in ("a" * 73, "\N{RUNNER}" * 19):
        response = client.post(
            "/api/setup/account", json={"username": "a", "password": password}
        )
        assert response.status_code == 422
        assert "72 bytes" in response.json()["detail"][0]["msg"]


def _link(client, monkeypatch) -> list[int]:
    """Link Garmin with a stubbed login; returns the `days` each sync got."""
    windows = []
    monkeypatch.setattr(
        garmin_client,
        "start_link",
        lambda *a, **k: garmin_client.LinkResult(status="linked", display_name="B"),
    )
    monkeypatch.setattr(
        sync_api, "sync_user", lambda *a, days, claimed: windows.append(days)
    )
    client.post("/api/setup/garmin", json={"email": "a@b.com", "password": "pw"})
    return windows


def test_a_first_link_pulls_the_whole_history(client, monkeypatch, held_syncs):
    client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )
    windows = _link(client, monkeypatch)
    held_syncs.run()
    assert windows == [365]


def test_relinking_only_fills_the_gap_since_the_last_sync(
    client, conn, monkeypatch, pinned_today, held_syncs
):
    """Expired tokens are routine; redoing a year of calls each time is not."""
    client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )
    conn.execute(
        "UPDATE users SET last_sync_at = ?", (f"{pinned_today:%Y-%m-02} 12:00:00",)
    )
    windows = _link(client, monkeypatch)
    held_syncs.run()
    assert windows == [10 + 2]
