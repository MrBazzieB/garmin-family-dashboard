from datetime import date
from types import SimpleNamespace

import pytest

from garmin_dashboard import auth, garmin_client, sync
from tests.garmin_fakes import STATS, FakeGarminSource


def _failing_on(dates: set[str]):
    def stats(cdate):
        if cdate in dates:
            raise RuntimeError("garmin hiccup")
        return STATS

    return stats


def test_dates_to_sync_returns_most_recent_days_as_iso_strings():
    dates = sync.dates_to_sync(3, today=date(2026, 7, 25))
    assert dates == ["2026-07-23", "2026-07-24", "2026-07-25"]


def test_sync_writes_daily_summary_sleep_and_activities(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    result = sync.sync_user(conn, settings, user_id, days=2, client=FakeGarminSource())

    assert result.error is None
    assert result.days == 2
    daily = conn.execute(
        "SELECT * FROM daily_summary WHERE user_id = ? ORDER BY date", (user_id,)
    ).fetchall()
    assert len(daily) == 2
    assert daily[0]["steps"] == 12384
    assert daily[0]["resting_hr"] == 52
    assert daily[0]["body_battery_current"] == 68
    assert daily[0]["raw_json"] is not None

    sleep_rows = conn.execute(
        "SELECT * FROM sleep WHERE user_id = ?", (user_id,)
    ).fetchall()
    assert sleep_rows[0]["total_seconds"] == 27720
    assert sleep_rows[0]["sleep_score"] == 84

    activity = conn.execute(
        "SELECT * FROM activities WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert activity["activity_type"] == "running"
    assert activity["distance_m"] == pytest.approx(8043.2)


def test_repeated_sync_does_not_duplicate_rows(conn, settings):
    """Idempotency matters because the daily job re-pulls recent days to catch
    late device uploads."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(conn, settings, user_id, days=3, client=FakeGarminSource())
    sync.sync_user(conn, settings, user_id, days=3, client=FakeGarminSource())

    counts = {
        table: conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
        for table in ("daily_summary", "sleep", "activities")
    }
    assert counts["daily_summary"] == 3
    assert counts["sleep"] == 3
    assert counts["activities"] == 1


def test_one_bad_day_does_not_abort_the_whole_sync(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    dates = sync.dates_to_sync(3, today=None)
    client = FakeGarminSource({"get_stats_and_body": _failing_on({dates[1]})})
    result = sync.sync_user(conn, settings, user_id, days=3, client=client)

    rows = conn.execute("SELECT COUNT(*) AS c FROM daily_summary").fetchone()["c"]
    assert rows == 2
    assert result.days == 2
    assert result.error is None


def test_sync_records_success_timestamp_and_clears_previous_error(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    conn.execute(
        "UPDATE users SET last_sync_error = 'old failure' WHERE id = ?", (user_id,)
    )
    sync.sync_user(conn, settings, user_id, days=1, client=FakeGarminSource())
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    assert row["last_sync_at"] is not None
    assert row["last_sync_error"] is None


def test_expired_token_is_recorded_as_a_reconnect_prompt(conn, settings, monkeypatch):
    user_id = auth.create_user(conn, "alice", "pw123456")

    def raise_expired(*args, **kwargs):
        raise garmin_client.TokenExpiredError("tokens rejected")

    monkeypatch.setattr(garmin_client, "load_client", raise_expired)
    result = sync.sync_user(conn, settings, user_id, days=1)

    assert result.error is not None
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    assert row["garmin_status"] == "token_expired"
    assert row["last_sync_error"]


def test_sync_all_isolates_failures_between_users(conn, settings, monkeypatch):
    """The core multi-user requirement: one broken account must not block the
    other person's sync."""
    good = auth.create_user(conn, "good", "pw123456")
    bad = auth.create_user(conn, "bad", "pw123456")
    conn.execute("UPDATE users SET garmin_linked = 1")

    def fake_load(tokens_dir, user_id, **kwargs):
        if user_id == bad:
            raise garmin_client.TokenExpiredError("nope")
        return FakeGarminSource()

    monkeypatch.setattr(garmin_client, "load_client", fake_load)
    results = {r.user_id: r for r in sync.sync_all(conn, settings)}

    assert results[good].error is None
    assert results[good].days > 0
    assert results[bad].error is not None


def test_sync_all_skips_users_without_a_linked_garmin_account(conn, settings):
    auth.create_user(conn, "unlinked", "pw123456")
    assert sync.sync_all(conn, settings) == []


def test_package_split_preserves_the_public_import_surface():
    """cli.py, scheduler.py, api/sync.py and api/setup.py all import these
    names directly. The package split must not break any of them."""
    from garmin_dashboard import sync as sync_pkg

    for name in ("sync_user", "sync_all", "SyncResult", "dates_to_sync", "_upsert"):
        assert hasattr(sync_pkg, name), f"sync.{name} disappeared in the split"

    from garmin_dashboard.sync import sync_all, sync_user  # noqa: F401

    assert callable(sync_pkg.guarded)


def test_guarded_swallows_endpoint_failures_and_returns_none(caplog):
    """Per-endpoint isolation: HRV failing must not cost that day its steps.
    guarded() is the primitive that makes that possible."""
    client = FakeGarminSource(fail={"get_hrv_data"})

    assert sync.guarded(client.get_hrv_data, "2026-07-29") is None
    assert "get_hrv_data" in caplog.text
    assert sync.guarded(client.get_stats_and_body, "2026-07-29") == STATS


def test_a_missing_endpoint_fails_loudly_instead_of_syncing_none(conn):
    """Only the call is guarded. The method is bound at the call site, so a
    source without an endpoint — garminconnect renaming one upstream, say —
    raises instead of turning into a silent None on every sync forever.
    (test_sync_source.py catches the rename before it ships.)"""
    user_id = auth.create_user(conn, "alice", "pw123456")
    source = FakeGarminSource()
    renamed = SimpleNamespace(
        get_stats_and_body=source.get_stats_and_body,
        get_sleep_data=source.get_sleep_data,
        get_training_readiness=source.get_training_readiness,
    )

    with pytest.raises(AttributeError, match="get_hrv_data"):
        sync.daily.sync_day(conn, user_id, renamed, "2026-07-29")
