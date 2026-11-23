import secrets
import sqlite3
import time
from pathlib import Path

import bcrypt
from fastapi import HTTPException, Request, Response
from itsdangerous import BadSignature, TimestampSigner, URLSafeTimedSerializer

from garmin_dashboard.db import ConnectionLike

SESSION_COOKIE = "garmin_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 30
_SALT = "garmin-dashboard-session"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


_DUMMY_HASH = hash_password("unknown-user-timing-equalizer")


def create_user(
    conn: ConnectionLike,
    username: str,
    password: str,
    display_name: str | None = None,
) -> int:
    cur = conn.execute(
        "INSERT INTO users (username, password_hash, display_name)"
        " VALUES (?, ?, ?) RETURNING id",
        (username, hash_password(password), display_name or username),
    )
    return int(cur.fetchone()["id"])


def authenticate(conn: ConnectionLike, username: str, password: str) -> int | None:
    row = conn.execute(
        "SELECT id, password_hash FROM users WHERE username = ?", (username,)
    ).fetchone()
    if row is None:
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return int(row["id"])


def user_count(conn: ConnectionLike) -> int:
    return int(conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"])


def get_user(conn: ConnectionLike, user_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def load_or_create_secret(path: Path) -> str:
    if path.exists():
        return path.read_text().strip()
    secret = secrets.token_urlsafe(48)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(secret)
    path.chmod(0o600)
    return secret


def now() -> int:
    """The session clock, in epoch seconds; tests advance it to expire
    sessions."""
    return int(time.time())


class _Signer(TimestampSigner):
    def get_timestamp(self) -> int:
        return now()


def _serializer(secret: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret, salt=_SALT, signer=_Signer)


def create_session(conn: ConnectionLike, user_id: int) -> str:
    """A new revocable session; expired ones are pruned on the way."""
    session_id = secrets.token_urlsafe(32)
    at = now()
    conn.execute(
        "DELETE FROM sessions WHERE last_seen_at <= ?", (at - SESSION_MAX_AGE,)
    )
    conn.execute(
        "INSERT INTO sessions (id, user_id, created_at, last_seen_at)"
        " VALUES (?, ?, ?, ?)",
        (session_id, user_id, at, at),
    )
    return session_id


def session_user(conn: ConnectionLike, session_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id"
        " WHERE sessions.id = ? AND sessions.last_seen_at > ?",
        (session_id, now() - SESSION_MAX_AGE),
    ).fetchone()


def touch_session(conn: ConnectionLike, session_id: str) -> bool:
    """Mark the session seen now; False once it has been revoked."""
    cur = conn.execute(
        "UPDATE sessions SET last_seen_at = ? WHERE id = ?", (now(), session_id)
    )
    return cur.rowcount == 1


def delete_session(conn: ConnectionLike, session_id: str) -> None:
    conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


def sign_session(secret: str, session_id: str) -> str:
    return _serializer(secret).dumps({"session_id": session_id})


def set_session_cookie(request: Request, response: Response, session_id: str) -> None:
    """Persistent (Max-Age), so the session outlives the browser or installed
    app process; re-issued on every /me so an active device stays signed in."""
    response.set_cookie(
        SESSION_COOKIE,
        sign_session(request.app.state.session_secret, session_id),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE,
        secure=request.app.state.settings.secure_cookies,
    )


def clear_session_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        httponly=True,
        samesite="lax",
        secure=request.app.state.settings.secure_cookies,
    )


def start_session(request: Request, response: Response, user_id: int) -> None:
    session_id = create_session(request.app.state.conn, user_id)
    set_session_cookie(request, response, session_id)


def read_session(secret: str, token: str) -> str | None:
    try:
        data = _serializer(secret).loads(token, max_age=SESSION_MAX_AGE)
    except BadSignature:
        return None
    session_id = data.get("session_id") if isinstance(data, dict) else None
    return session_id if isinstance(session_id, str) else None


def current_user(request: Request) -> sqlite3.Row:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    session_id = read_session(request.app.state.session_secret, token)
    if session_id is None:
        raise HTTPException(status_code=401, detail="Invalid session")
    user = session_user(request.app.state.conn, session_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Session ended")
    request.state.session_id = session_id
    return user
