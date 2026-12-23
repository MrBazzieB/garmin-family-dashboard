"""The CLI's only two commands. `sync --days` is the sole way to backfill
history, so its window has to actually reach sync_user."""

import pytest

from garmin_dashboard import auth, cli, scheduler, sync


@pytest.fixture
def _linked_user(conn):
    user_id = auth.create_user(conn, "alice", "pw123456")
    conn.execute(
        "UPDATE users SET garmin_linked = 1, last_sync_at = datetime('now')"
        " WHERE id = ?",
        (user_id,),
    )
    return user_id


def _capture_windows(monkeypatch) -> list[int | None]:
    """Record the `days` every sync_user call receives."""
    windows: list[int | None] = []

    def fake_sync_user(conn, settings, user_id, days=None, client=None):
        windows.append(days)
        return sync.SyncResult(user_id=user_id, days=0)

    monkeypatch.setattr(sync, "sync_user", fake_sync_user)
    return windows


def test_sync_days_reaches_sync_user(conn, settings, monkeypatch, _linked_user):
    """A backfill is the whole point of the flag. When --days stopped at the
    argument parser, `sync --days 90` silently synced 7 days and the trend
    charts stayed empty with no error to explain why."""
    windows = _capture_windows(monkeypatch)

    assert sync.sync_all(conn, settings, days=90) != []
    assert windows == [90]


def test_sync_defaults_to_seven_days(conn, settings, monkeypatch, _linked_user):
    """Bare `sync` must stay cheap — the default is what the daily run uses."""
    windows = _capture_windows(monkeypatch)

    sync.sync_all(conn, settings)
    assert windows == [7]


def test_the_scheduled_job_never_inherits_a_backfill_window(
    conn, settings, monkeypatch, _linked_user
):
    """The scheduler runs every morning. If it picked up the 365-day backfill
    window it would make thousands of Garmin calls daily to rewrite rows that
    never change, and Garmin would rate-limit the account. Runs the registered
    job itself, not sync_all directly — the job is where the window is chosen."""
    windows = _capture_windows(monkeypatch)

    built = scheduler.build_scheduler(conn, settings)
    job = built.get_job("daily_sync")
    assert job is not None, "daily_sync job was not registered"
    job.func()

    assert windows == [7], "the daily job must not use a backfill-sized window"


def test_cli_main_hands_days_to_sync_all(monkeypatch, tmp_path):
    """The end of the chain: parsing --days is useless if main() doesn't pass it
    on. This is the bug that shipped — `sync --days 90` parsed cleanly, called
    sync_all() with no window, and quietly synced 7 days."""
    seen: dict[str, int] = {}

    def fake_sync_all(conn, settings, days):
        seen["days"] = days
        return []

    monkeypatch.setenv("GARMIN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "sync_all", fake_sync_all)

    assert cli.main(["sync", "--days", "90"]) == 0
    assert seen["days"] == 90


def test_sync_days_is_parsed_off_the_sync_subcommand(monkeypatch):
    """`--days` belongs to `sync`, not to the top-level parser: `serve --days`
    must stay an error rather than silently accepting a meaningless flag."""
    with pytest.raises(SystemExit):
        cli.main(["serve", "--days", "90"])
    with pytest.raises(SystemExit):
        cli.main(["--days", "90", "sync"])


def test_sync_output_reports_detail_count(monkeypatch, tmp_path, capsys):
    """The CLI is the only surface a backfill operator sees. A detail backfill
    that reports nothing looks hung for ~2,400 calls."""
    from garmin_dashboard import auth, cli, db, sync

    # Build an isolated DB with one linked user so the CLI has something to sync.
    setup_conn = db.connect(tmp_path / "garmin.db")
    db.migrate(setup_conn)
    user_id = auth.create_user(setup_conn, "alice", "pw123456")
    setup_conn.execute("UPDATE users SET garmin_linked = 1 WHERE id = ?", (user_id,))
    setup_conn.close()

    def fake_sync_user(conn, settings, user_id, days=None, client=None):
        return sync.SyncResult(
            user_id=user_id, days=2, activities=3, details=3, intraday=5
        )

    monkeypatch.setenv("GARMIN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(sync, "sync_user", fake_sync_user)
    cli.main(["sync"])
    out = capsys.readouterr().out
    assert "3 details" in out
    assert "5 intraday days" in out


def test_reset_password_prints_a_working_one_and_signs_out(
    conn, settings, monkeypatch, capsys
):
    user_id = auth.create_user(conn, "alice", "forgotten-one")
    session = auth.create_session(conn, user_id)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    assert cli.main(["reset-password", "alice"]) == 0
    first_line = capsys.readouterr().out.splitlines()[0]
    password = first_line.removeprefix("New password for alice: ")
    assert auth.authenticate(conn, "alice", password) == user_id
    assert auth.session_user(conn, session) is None
    assert cli.main(["reset-password", "nobody"]) == 1
