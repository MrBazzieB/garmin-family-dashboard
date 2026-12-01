import sqlite3
import threading

import pytest

from garmin_dashboard import db


def test_migrate_creates_expected_tables(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    names = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {
        "users",
        "sessions",
        "daily_summary",
        "sleep",
        "activities",
        "body_comp",
    } <= names


def test_migrate_is_idempotent(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    first = db.migrate(conn)
    second = db.migrate(conn)
    assert first == second == 11


def test_migration_numbers_are_unique():
    """migrate() records only the number, so a second file with a number
    already applied is skipped silently — two lines of work that each added
    an 010 would leave every database missing one of them."""
    numbers = [int(p.name.split("_", 1)[0]) for p in db.MIGRATIONS_DIR.glob("*.sql")]
    assert len(numbers) == len(set(numbers))


def test_connection_uses_wal_and_row_factory(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    db.migrate(conn)
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('a', 'h')")
    row = conn.execute("SELECT username FROM users").fetchone()
    assert row["username"] == "a"


def test_every_data_table_has_user_id_foreign_key(tmp_path):
    """The privacy invariant: data rows must be attributable to one user and
    must not survive that user's deletion.

    Discovered from the schema rather than listed, so a table added by a future
    migration is covered without anyone remembering to extend this test."""
    conn = db.connect(tmp_path / "test.db")
    db.migrate(conn)
    # users owns the rows; schema_version is migration bookkeeping; sqlite_sequence
    # is SQLite's own AUTOINCREMENT counter table.
    exempt = {"users", "schema_version", "sqlite_sequence"}
    tables = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    } - exempt
    assert len(tables) >= 8, f"expected the known data tables, found {sorted(tables)}"
    for table in sorted(tables):
        columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        assert "user_id" in columns, f"{table} is missing user_id"
        fks = list(conn.execute(f"PRAGMA foreign_key_list({table})"))
        assert any(fk["table"] == "users" for fk in fks), f"{table} lacks users FK"
        assert all(
            fk["on_delete"] == "CASCADE" for fk in fks if fk["table"] == "users"
        ), f"{table} keeps rows after its user is deleted"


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


def test_migration_002_creates_performance_tables(tmp_path):
    """Every new table must carry user_id — the project's core privacy
    invariant. A table without it cannot be scoped to a session user."""
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)

    for table in ("performance_daily", "performance_snapshot", "gear", "user_settings"):
        columns = {
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        assert "user_id" in columns, f"{table} is not user-scoped"

    daily = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(performance_daily)").fetchall()
    }
    assert {
        "readiness_score",
        "readiness_level",
        "readiness_feedback",
        "vo2_max",
        "hrv_last_night_avg",
        "hrv_status",
        "endurance_score",
        "hill_score",
        "moderate_intensity_minutes",
        "vigorous_intensity_minutes",
        "fitness_age",
        "running_tolerance",
    } <= daily

    activities = {
        row["name"] for row in conn.execute("PRAGMA table_info(activities)").fetchall()
    }
    assert "detail_synced_at" in activities


def test_migration_002_snapshot_is_keyed_by_kind(tmp_path):
    """One row per (user, date, kind) so race predictions and FTP coexist for
    the same day instead of overwriting each other."""
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('a', 'x')")
    for kind in ("race_predictions", "cycling_ftp"):
        conn.execute(
            "INSERT INTO performance_snapshot (user_id, date, kind, raw_json)"
            " VALUES (1, '2026-07-26', ?, '{}')",
            (kind,),
        )
    count = conn.execute("SELECT COUNT(*) AS c FROM performance_snapshot").fetchone()[
        "c"
    ]
    assert count == 2


def test_migration_003_creates_activity_depth_tables(tmp_path):
    """Every new table must carry user_id — the project's core privacy
    invariant. A table without it cannot be scoped to a session user."""
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)

    for table in ("activity_split", "activity_zone", "activity_detail"):
        columns = {
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        assert "user_id" in columns, f"{table} is missing user_id"

    split_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(activity_split)").fetchall()
    }
    assert {
        "activity_id",
        "split_index",
        "distance_m",
        "duration_seconds",
        "avg_hr",
        "avg_power",
        "elevation_gain_m",
    } <= split_cols

    zone_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(activity_zone)").fetchall()
    }
    assert {
        "activity_id",
        "kind",
        "zone_number",
        "secs_in_zone",
        "zone_low_boundary",
    } <= zone_cols

    detail_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(activity_detail)").fetchall()
    }
    assert {
        "activity_id",
        "weather_temp_f",
        "weather_desc",
        "gear_json",
        "exercise_sets_json",
        "raw_json",
    } <= detail_cols


def test_per_thread_connection_no_interleaving(tmp_path):
    """PerThreadConnection must give each thread its own sqlite3.Connection.

    Before this class, one shared connection with check_same_thread=False caused
    concurrent execute() calls to interleave cursor state, producing 629 exceptions
    and 465 corrupted rows (None ids) in a 16-thread × 200-read stress test.
    The per-thread fix guarantees zero exceptions and every row intact.

    This test is the mutation proof target: reverting db.py to return a shared
    connection makes it fail with exceptions and/or bad rows.
    """
    db_path = tmp_path / "test.db"
    setup_conn = db.connect(db_path)
    db.migrate(setup_conn)
    cur = setup_conn.execute(
        "INSERT INTO users (username, password_hash) VALUES ('u', 'h') RETURNING id"
    )
    user_id = cur.fetchone()["id"]
    setup_conn.close()

    pt_conn = db.PerThreadConnection(db_path)

    n_threads = 16
    n_reads = 200
    failures = []

    def reader():
        for _ in range(n_reads):
            try:
                row = pt_conn.execute(
                    "SELECT id FROM users WHERE id = ?", (user_id,)
                ).fetchone()
                if row is None or row["id"] != user_id:
                    failures.append(f"bad_row={row!r}")
            except Exception as exc:  # noqa: BLE001 — intentional: catch any interleaving error
                failures.append(f"exc={exc!r}")

    threads = [threading.Thread(target=reader) for _ in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert failures == [], (
        f"{len(failures)} failures out of {n_threads * n_reads} reads: "
        f"{failures[:5]!r}{'...' if len(failures) > 5 else ''}"
    )


def test_migration_creates_intraday_tables(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    assert {"intraday_day", "intraday_point"} <= tables
    # The ledger is keyed per series-day; points add offset_seconds.
    day_cols = [row["name"] for row in conn.execute("PRAGMA table_info(intraday_day)")]
    point_cols = [
        row["name"] for row in conn.execute("PRAGMA table_info(intraday_point)")
    ]
    assert {"user_id", "date", "series", "point_count", "raw_json"} <= set(day_cols)
    assert {"user_id", "date", "series", "offset_seconds", "value"} <= set(point_cols)


def test_migration_005_creates_goals_table(tmp_path):
    """Goals carry source/state from day one so M12's coach-proposed goals
    don't need a retrofit, and archived_at so DELETE preserves history."""
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(goals)")}
    assert {
        "id",
        "user_id",
        "metric",
        "target",
        "comparison",
        "period",
        "start_date",
        "end_date",
        "source",
        "state",
        "created_at",
        "archived_at",
    } <= cols
    # CHECK constraints hold the state machine's vocabulary at the schema level.
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('a', 'h')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO goals (user_id, metric, target, comparison, period)"
            " VALUES (1, 'steps', 10000, 'roughly', 'week')"
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO goals (user_id, metric, target, comparison, period, state)"
            " VALUES (1, 'steps', 10000, 'at_least', 'week', 'done')"
        )


def test_migration_006_creates_chat_messages(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(chat_messages)")}
    assert cols == {"id", "user_id", "role", "content", "created_at"}


def test_migration_007_creates_dashboards(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(dashboards)")}
    assert cols == {
        "id",
        "user_id",
        "name",
        "charts_json",
        "created_at",
        "updated_at",
    }


def test_migration_008_creates_plan_tables(tmp_path):
    """Plans are chat-negotiated: state starts at 'proposed' and only the
    user's Accept activates. Targets cascade off both the plan and the user."""
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    plan_cols = {r["name"] for r in conn.execute("PRAGMA table_info(plans)")}
    assert plan_cols == {
        "id",
        "user_id",
        "goal_id",
        "name",
        "rationale",
        "start_date",
        "end_date",
        "state",
        "created_at",
    }
    target_cols = {r["name"] for r in conn.execute("PRAGMA table_info(plan_targets)")}
    assert target_cols == {
        "id",
        "plan_id",
        "user_id",
        "week",
        "metric",
        "comparison",
        "target",
    }
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('a', 'h')")
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period)"
        " VALUES (1, 'steps', 10000, 'at_least', 'week')"
    )
    # CHECK constraints hold the state machine's vocabulary at the schema level.
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO plans (user_id, goal_id, name, start_date, end_date, state)"
            " VALUES (1, 1, 'p', '2026-08-03', '2026-08-30', 'paused')"
        )
    conn.execute(
        "INSERT INTO plans (user_id, goal_id, name, start_date, end_date)"
        " VALUES (1, 1, 'p', '2026-08-03', '2026-08-30')"
    )
    assert conn.execute("SELECT state FROM plans").fetchone()["state"] == "proposed"
    conn.execute(
        "INSERT INTO plan_targets (plan_id, user_id, week, metric, comparison, target)"
        " VALUES (1, 1, 1, 'steps', 'at_least', 50000)"
    )
    with pytest.raises(
        sqlite3.IntegrityError
    ):  # UNIQUE (plan_id, week, metric, comparison)
        conn.execute(
            "INSERT INTO plan_targets (plan_id, user_id, week, metric, comparison, target)"
            " VALUES (1, 1, 1, 'steps', 'at_least', 60000)"
        )


def test_deleting_a_goal_cascades_its_plan(tmp_path):
    """Spec error table: 'Goal deleted while plan proposed → CASCADE removes
    plan (FK)'. Also the mechanism the discard endpoint relies on."""
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('a', 'h')")
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period)"
        " VALUES (1, 'steps', 10000, 'at_least', 'week')"
    )
    conn.execute(
        "INSERT INTO plans (user_id, goal_id, name, start_date, end_date)"
        " VALUES (1, 1, 'p', '2026-08-03', '2026-08-30')"
    )
    conn.execute(
        "INSERT INTO plan_targets (plan_id, user_id, week, metric, comparison, target)"
        " VALUES (1, 1, 1, 'steps', 'at_least', 50000)"
    )
    conn.execute("DELETE FROM goals WHERE id = 1")
    assert conn.execute("SELECT COUNT(*) AS n FROM plans").fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM plan_targets").fetchone()["n"] == 0


def test_migration_011_creates_profile_tables(tmp_path):
    """The athlete profile has three independently-owned parts: the AI text
    (generation or the user editing), the user's notes (user only), and
    memories (the remember tool or the user deleting). Memories are rows so
    they can be deleted one at a time."""
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    profile_cols = {
        r["name"] for r in conn.execute("PRAGMA table_info(athlete_profile)")
    }
    assert profile_cols == {
        "user_id",
        "ai_text",
        "ai_generated_at",
        "ai_model",
        "user_notes",
        "updated_at",
    }
    memory_cols = {r["name"] for r in conn.execute("PRAGMA table_info(coach_memories)")}
    assert memory_cols == {"id", "user_id", "content", "created_at"}
