import sqlite3

import pytest

from garmin_dashboard import db


def test_migrate_creates_expected_tables(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    names = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"users", "daily_summary", "sleep", "activities", "body_comp"} <= names


def test_migrate_is_idempotent(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    first = db.migrate(conn)
    second = db.migrate(conn)
    assert first == second == 1


def test_connection_uses_wal_and_row_factory(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    db.migrate(conn)
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('a', 'h')")
    row = conn.execute("SELECT username FROM users").fetchone()
    assert row["username"] == "a"


def test_every_data_table_has_user_id_foreign_key(tmp_path):
    """The privacy invariant: data rows must be attributable to one user and
    must not survive that user's deletion."""
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    for table in ("daily_summary", "sleep", "activities", "body_comp"):
        columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        assert "user_id" in columns, f"{table} is missing user_id"
        fks = list(conn.execute(f"PRAGMA foreign_key_list({table})"))
        assert any(fk["table"] == "users" for fk in fks), f"{table} lacks users FK"


def test_user_deletion_cascades_to_data(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    cur = conn.execute(
        "INSERT INTO users (username, password_hash) VALUES ('a', 'h') RETURNING id"
    )
    user_id = cur.fetchone()["id"]
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, '2026-07-01', 100)",
        (user_id,),
    )
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    assert conn.execute("SELECT COUNT(*) AS c FROM daily_summary").fetchone()["c"] == 0


def test_duplicate_username_rejected(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('a', 'h')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('a', 'h2')")
