from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from itsdangerous import URLSafeTimedSerializer

from garmin_dashboard import auth
from garmin_dashboard.app import create_app
from garmin_dashboard.config import Settings

DAY = 60 * 60 * 24
LOGIN = {"username": "alice", "password": "pw123456"}


def test_login_sets_session_and_me_returns_user(client, conn):
    auth.create_user(conn, "alice", "pw123456", display_name="Brian")
    assert client.get("/api/auth/me").status_code == 401

    response = client.post(
        "/api/auth/login", json={"username": "alice", "password": "pw123456"}
    )
    assert response.status_code == 200
    assert auth.SESSION_COOKIE in response.cookies

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "alice"
    assert me.json()["display_name"] == "Brian"
    assert "password_hash" not in me.json()


def test_login_with_bad_password_returns_401_and_no_cookie(client, conn):
    auth.create_user(conn, "alice", "pw123456")
    response = client.post(
        "/api/auth/login", json={"username": "alice", "password": "wrong"}
    )
    assert response.status_code == 401
    assert auth.SESSION_COOKIE not in response.cookies


def test_logout_clears_the_session(client, conn):
    auth.create_user(conn, "alice", "pw123456")
    client.post("/api/auth/login", json={"username": "alice", "password": "pw123456"})
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_forged_session_cookie_is_rejected(client, conn):
    """Sessions must be signed — a hand-written cookie must not authenticate."""
    auth.create_user(conn, "alice", "pw123456")
    client.cookies.set(auth.SESSION_COOKIE, '{"user_id": 1}')
    assert client.get("/api/auth/me").status_code == 401


def test_session_signed_with_a_different_secret_is_rejected(client, conn):
    user_id = auth.create_user(conn, "alice", "pw123456")
    session_id = auth.create_session(conn, user_id)
    client.cookies.set(
        auth.SESSION_COOKIE, auth.sign_session("attacker-secret", session_id)
    )
    assert client.get("/api/auth/me").status_code == 401


def test_a_cookie_naming_a_user_instead_of_a_session_is_rejected(client, conn, app):
    """Cookies from before server-side sessions signed {"user_id": ...}; they
    no longer authenticate (the user signs in once more)."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    legacy = URLSafeTimedSerializer(
        app.state.session_secret, salt="garmin-dashboard-session"
    ).dumps({"user_id": user_id})
    assert _me_with(client, legacy).status_code == 401


def _session_max_age(response) -> int | None:
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(f"{auth.SESSION_COOKIE}="):
            for part in header.split(";"):
                name, _, value = part.strip().partition("=")
                if name.lower() == "max-age":
                    return int(value)
    return None


def test_login_and_signup_set_a_persistent_thirty_day_cookie(client, conn):
    """A session cookie (no Max-Age) dies when an installed phone app is
    closed; the cookie must outlive the app process."""
    signup = client.post(
        "/api/setup/account", json={"username": "alice", "password": "pw123456"}
    )
    assert _session_max_age(signup) == auth.SESSION_MAX_AGE == 60 * 60 * 24 * 30
    login = client.post(
        "/api/auth/login", json={"username": "alice", "password": "pw123456"}
    )
    assert _session_max_age(login) == auth.SESSION_MAX_AGE


def test_opening_the_app_renews_the_session(client, conn):
    """Every app open calls /me; renewing there keeps a regularly used device
    signed in indefinitely instead of expiring 30 days after sign-in."""
    auth.create_user(conn, "alice", "pw123456")
    client.post("/api/auth/login", json={"username": "alice", "password": "pw123456"})
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert _session_max_age(me) == auth.SESSION_MAX_AGE
    assert client.get("/api/auth/me").status_code == 200


def test_me_without_a_session_sets_no_cookie(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert _session_max_age(response) is None


def _me_with(client, token):
    client.cookies.clear()
    client.cookies.set(auth.SESSION_COOKIE, token)
    return client.get("/api/auth/me")


def test_logout_revokes_every_token_for_the_session(client, conn):
    """A /me authenticated before a logout but answered after it re-issues
    the cookie the logout just cleared. Revoking the session server-side
    makes that cookie, like the original, worthless."""
    auth.create_user(conn, "alice", "pw123456")
    original = client.post("/api/auth/login", json=LOGIN).cookies[auth.SESSION_COOKIE]
    reissued = client.get("/api/auth/me").cookies[auth.SESSION_COOKIE]
    assert client.post("/api/auth/logout").status_code == 200

    for stale in (original, reissued):
        response = _me_with(client, stale)
        assert response.status_code == 401
        assert _session_max_age(response) is None


def test_a_me_racing_a_logout_does_not_reissue_the_cookie(client, conn, app):
    """The race itself: the session ends after /me authenticated but before
    it renews."""
    auth.create_user(conn, "alice", "pw123456")
    client.post("/api/auth/login", json=LOGIN)

    def authenticated_then_logged_out(request: Request):
        user = auth.current_user(request)
        conn.execute("DELETE FROM sessions")
        return user

    app.dependency_overrides[auth.current_user] = authenticated_then_logged_out
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert _session_max_age(response) is None


def test_logging_out_one_device_keeps_the_others_signed_in(client, conn, app):
    auth.create_user(conn, "alice", "pw123456")
    with TestClient(app) as phone:
        phone.post("/api/auth/login", json=LOGIN)
        client.post("/api/auth/login", json=LOGIN)
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/auth/me").status_code == 401
        assert phone.get("/api/auth/me").status_code == 200


def _fake_clock(monkeypatch):
    clock = {"now": 1_800_000_000}
    monkeypatch.setattr(auth, "now", lambda: clock["now"])
    return clock


def test_renewal_keeps_a_session_alive_past_the_original_expiry(
    client, conn, monkeypatch
):
    clock = _fake_clock(monkeypatch)
    auth.create_user(conn, "alice", "pw123456")
    original = client.post("/api/auth/login", json=LOGIN).cookies[auth.SESSION_COOKIE]
    clock["now"] += auth.SESSION_MAX_AGE - DAY
    renewed = client.get("/api/auth/me").cookies[auth.SESSION_COOKIE]
    assert renewed != original

    clock["now"] += 2 * DAY
    assert _me_with(client, renewed).status_code == 200
    assert _me_with(client, original).status_code == 401


def test_an_idle_session_expires(client, conn, monkeypatch):
    clock = _fake_clock(monkeypatch)
    auth.create_user(conn, "alice", "pw123456")
    client.post("/api/auth/login", json=LOGIN)
    clock["now"] += auth.SESSION_MAX_AGE + 1
    assert client.get("/api/auth/me").status_code == 401


def _session_cookie_attributes(response) -> list[str] | None:
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(f"{auth.SESSION_COOKIE}="):
            return [part.strip().lower() for part in header.split(";")]
    return None


@pytest.mark.parametrize("secure", [False, True])
def test_session_cookies_are_secure_only_when_configured(tmp_path, secure):
    """Behind HTTPS the cookie must never travel over plain HTTP; on a plain
    HTTP LAN a Secure cookie would never be sent back at all."""
    app = create_app(
        Settings(data_dir=tmp_path, secure_cookies=secure, allow_registration=True)
    )
    auth.create_user(app.state.conn, "alice", "pw123456")
    with TestClient(app, base_url="https://testserver") as client:
        responses = [
            client.post(
                "/api/setup/account", json={"username": "bob", "password": "pw123456"}
            ),
            client.post("/api/auth/login", json=LOGIN),
            client.get("/api/auth/me"),
            client.post("/api/auth/logout"),
        ]
    for response in responses:
        assert ("secure" in _session_cookie_attributes(response)) is secure


def _try(client, username, password):
    return client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )


def test_guessing_a_password_is_slowed_down(client, conn, monkeypatch):
    auth.create_user(conn, "alice", "pw123456")
    auth.create_user(conn, "bob", "pw123456")
    start = auth.now()
    monkeypatch.setattr(auth, "now", lambda: start)
    for _ in range(auth.LoginThrottle.MAX_FAILURES):
        assert _try(client, "alice", "guess").status_code == 401
    locked = _try(client, "alice", "pw123456")
    assert locked.status_code == 429
    assert locked.headers["retry-after"] == str(auth.LoginThrottle.WINDOW)
    assert "15 minutes" in locked.json()["detail"]
    # Only that name is locked, and only for a while.
    assert _try(client, "bob", "pw123456").status_code == 200
    monkeypatch.setattr(auth, "now", lambda: start + auth.LoginThrottle.WINDOW)
    assert _try(client, "alice", "pw123456").status_code == 200


def test_a_burst_of_parallel_guesses_gets_no_extra_tries(client, conn):
    """Counted before the slow password check, not after it."""
    auth.create_user(conn, "alice", "pw123456")
    with ThreadPoolExecutor(30) as pool:
        codes = list(
            pool.map(lambda _: _try(client, "alice", "guess").status_code, range(40))
        )
    assert codes.count(401) == auth.LoginThrottle.MAX_FAILURES
    assert codes.count(429) == 30


def test_an_endless_username_is_not_worth_remembering(client):
    assert _try(client, "a" * 257, "guess").status_code == 422


def test_the_lockout_does_not_reveal_which_names_exist(client, conn):
    auth.create_user(conn, "alice", "pw123456")
    answers = []
    for name in ("alice", "nobody"):
        for _ in range(auth.LoginThrottle.MAX_FAILURES):
            _try(client, name, "guess")
        answers.append(_try(client, name, "guess").status_code)
    assert answers == [429, 429]


def test_signing_in_clears_earlier_typos(client, conn):
    auth.create_user(conn, "alice", "pw123456")
    for _ in range(3):
        for _ in range(auth.LoginThrottle.MAX_FAILURES - 1):
            _try(client, "alice", "typo")
        assert _try(client, "alice", "pw123456").status_code == 200
