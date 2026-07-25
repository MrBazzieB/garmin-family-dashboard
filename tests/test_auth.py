from garmin_dashboard import auth


def test_hash_is_not_plaintext_and_verifies():
    hashed = auth.hash_password("correct horse")
    assert hashed != "correct horse"
    assert auth.verify_password("correct horse", hashed) is True
    assert auth.verify_password("wrong", hashed) is False


def test_hashes_are_salted_so_identical_passwords_differ():
    assert auth.hash_password("same") != auth.hash_password("same")


def test_create_user_then_authenticate(conn):
    user_id = auth.create_user(conn, "alice", "pw123456", display_name="Brian")
    assert auth.authenticate(conn, "alice", "pw123456") == user_id
    assert auth.authenticate(conn, "alice", "nope") is None
    assert auth.authenticate(conn, "ghost", "pw123456") is None


def test_password_is_never_stored_in_the_database(conn):
    """A DB dump must not reveal the password — the whole point of hashing."""
    auth.create_user(conn, "alice", "pw123456")
    row = conn.execute("SELECT * FROM users WHERE username='alice'").fetchone()
    assert "pw123456" not in " ".join(str(v) for v in tuple(row))


def test_user_count_tracks_registrations(conn):
    assert auth.user_count(conn) == 0
    auth.create_user(conn, "a", "pw123456")
    auth.create_user(conn, "b", "pw123456")
    assert auth.user_count(conn) == 2


def test_unknown_username_still_hashes_so_timing_does_not_leak_accounts(
    conn, monkeypatch
):
    """Skipping the hash on a miss makes unknown usernames measurably faster."""
    calls = []
    real = auth.verify_password
    monkeypatch.setattr(
        auth,
        "verify_password",
        lambda pw, h: calls.append(h) or real(pw, h),
    )
    auth.create_user(conn, "alice", "pw123456")
    assert auth.authenticate(conn, "ghost", "pw123456") is None
    assert len(calls) == 1


def test_expired_session_cookie_is_rejected(monkeypatch):
    token = auth.sign_session("secret", 1)
    assert auth.read_session("secret", token) == 1
    monkeypatch.setattr(auth, "SESSION_MAX_AGE", -1)
    assert auth.read_session("secret", token) is None


def test_secret_is_generated_once_and_reused(tmp_path):
    path = tmp_path / "session_secret"
    first = auth.load_or_create_secret(path)
    assert path.exists()
    assert auth.load_or_create_secret(path) == first
    assert len(first) >= 32
