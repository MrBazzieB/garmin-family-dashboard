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
