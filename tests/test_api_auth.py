from garmin_dashboard import auth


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
    client.cookies.set(
        auth.SESSION_COOKIE, auth.sign_session("attacker-secret", user_id)
    )
    assert client.get("/api/auth/me").status_code == 401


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
