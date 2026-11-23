import secrets
import sqlite3
from pathlib import Path

import bcrypt
from fastapi import HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer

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


def sign_session(secret: str, user_id: int) -> str:
    return URLSafeTimedSerializer(secret, salt=_SALT).dumps({"user_id": user_id})


def set_session_cookie(response: Response, secret: str, user_id: int) -> None:
    """Persistent (Max-Age), so the session outlives the browser or installed
    app process; re-issued on every /me so an active device stays signed in."""
    response.set_cookie(
        SESSION_COOKIE,
        sign_session(secret, user_id),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE,
    )


def read_session(secret: str, token: str) -> int | None:
    try:
        data = URLSafeTimedSerializer(secret, salt=_SALT).loads(
            token, max_age=SESSION_MAX_AGE
        )
    except BadSignature:
        return None
    user_id = data.get("user_id") if isinstance(data, dict) else None
    return int(user_id) if isinstance(user_id, int) else None


def current_user(request: Request) -> sqlite3.Row:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user_id = read_session(request.app.state.session_secret, token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid session")
    user = get_user(request.app.state.conn, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Unknown user")
    return user
