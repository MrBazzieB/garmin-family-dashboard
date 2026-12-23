"""A user's own account: password, sessions, taking their data out, leaving."""

import csv
import io
import json
import zipfile
from typing import IO

from garmin_dashboard import auth, db, family, garmin_client
from garmin_dashboard.config import Settings
from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync import progress

# Sign-in secrets, and other people's names on cheers and invites.
_NOT_EXPORTED = {"sessions", "family_invites", "family_cheers"}


def change_password(
    conn: ConnectionLike, user_id: int, password: str, keep_session: str | None
) -> None:
    """Set a new password and sign out everywhere else: a password is usually
    changed because someone else might know the old one."""
    conn.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (auth.hash_password(password), user_id),
    )
    end_other_sessions(conn, user_id, keep_session)


def end_other_sessions(
    conn: ConnectionLike, user_id: int, keep_session: str | None
) -> int:
    return conn.execute(
        "DELETE FROM sessions WHERE user_id = ? AND id IS NOT ?",
        (user_id, keep_session),
    ).rowcount


def delete(conn: ConnectionLike, settings: Settings, user_id: int) -> None:
    """Every table cascades from users, so this removes all of it; the Garmin
    token lives on disk and goes too. A sync in progress stops at its next
    step and clears up any token it saved in the meantime."""
    progress.cancel(settings.db_path, user_id)
    with db.transaction(conn):
        # Hands challenges over to the family; the cascade would delete them.
        family.leave(conn, user_id)
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    garmin_client.forget_tokens(settings.tokens_dir, user_id)


def exported_tables(conn: ConnectionLike) -> list[str]:
    """Every table of user data, found in the schema so a new one is exported
    without anyone remembering to list it."""
    names = [
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        )
    ]
    return [
        name
        for name in names
        if name not in _NOT_EXPORTED and "user_id" in _columns(conn, name)
    ]


def _columns(conn: ConnectionLike, table: str) -> list[str]:
    return [row["name"] for row in conn.execute(f"PRAGMA table_info({table})")]


def _settings_without_key(raw: str | None) -> str | None:
    """user_settings holds the coach's API key; an export gets mailed around."""
    try:
        settings = json.loads(raw or "")
    except ValueError:
        return None
    if isinstance(settings, dict) and isinstance(settings.get("coach"), dict):
        settings["coach"].pop("api_key", None)
    return json.dumps(settings)


def export(conn: ConnectionLike, user_id: int, out: IO[bytes]) -> None:
    """One CSV per table, zipped into `out`. Garmin's raw payloads are left out:
    everything read from them is already a column."""
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for table in exported_tables(conn):
            is_settings = table == "user_settings"
            columns = [
                c
                for c in _columns(conn, table)
                if c != "user_id" and (c != "raw_json" or is_settings)
            ]
            rows = conn.execute(
                f"SELECT {', '.join(columns)} FROM {table} WHERE user_id = ?",
                (user_id,),
            )
            with (
                archive.open(f"{table}.csv", "w", force_zip64=True) as raw,
                io.TextIOWrapper(raw, encoding="utf-8", newline="") as text,
            ):
                writer = csv.writer(text)
                writer.writerow(columns)
                for row in rows:
                    values = dict(row)
                    if is_settings:
                        values["raw_json"] = _settings_without_key(row["raw_json"])
                    writer.writerow([_safe_cell(values[c]) for c in columns])


def _safe_cell(value):
    """Text a spreadsheet would run as a formula (an activity can be named
    "=HYPERLINK(...)") is prefixed so it stays text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value
