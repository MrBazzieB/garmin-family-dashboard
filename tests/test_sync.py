from datetime import date
from types import SimpleNamespace

import pytest
from garminconnect import GarminConnectAuthenticationError

from garmin_dashboard import auth, garmin_client, sync
from tests.garmin_fakes import STATS, TODAY, FakeGarminSource, server_error


def _failing_on(dates: set[str]):
    def stats(cdate):
        if cdate in dates:
            raise server_error("get_stats_and_body")
        return STATS

    return stats


class _WithoutEndpoint(FakeGarminSource):
    """A source missing one endpoint, as if garminconnect renamed it."""

    def __init__(self, missing: str, **kwargs):
        super().__init__(**kwargs)
        self.missing = missing

    def __getattribute__(self, name):
        if name == object.__getattribute__(self, "missing"):
            raise AttributeError(name)
        return super().__getattribute__(name)


def _user_row(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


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
    dates = sync.dates_to_sync(3, today=TODAY)
    client = FakeGarminSource({"get_stats_and_body": _failing_on({dates[1]})})
    result = sync.sync_user(conn, settings, user_id, days=3, client=client, today=TODAY)

    rows = conn.execute("SELECT COUNT(*) AS c FROM daily_summary").fetchone()["c"]
    assert rows == 2
    assert result.days == 2
    # A Garmin 500 is an endpoint failure, not a sync failure.
    assert result.error is None
    row = _user_row(conn, user_id)
    assert row["last_sync_error"] is None
    assert row["garmin_status"] == "ok"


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


@pytest.mark.parametrize(
    "exc",
    [
        GarminConnectAuthenticationError("Authentication failed: API Error 401"),
        TypeError("unsupported operand"),
        KeyError("calendarDate"),
        AttributeError("'list' object has no attribute 'get'"),
    ],
    ids=["auth", "type-error", "key-error", "attribute-error"],
)
def test_guarded_lets_auth_failures_and_bugs_through(exc):
    """Only Garmin endpoint errors are absorbed. Swallowing an auth failure
    would fail every later call silently; swallowing a bug would sync None
    forever with the user's status reading 'ok'."""
    client = FakeGarminSource(fail={"get_hrv_data": exc})

    with pytest.raises(type(exc)):
        sync.guarded(client.get_hrv_data, "2026-07-29")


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


def test_a_missing_endpoint_is_reported_by_sync_user(conn, settings):
    """The AttributeError must reach the user's sync status, not just a log
    line: last_sync_error set, result.error populated, garmin_status not 'ok'.
    Every other tier still syncs."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    conn.execute("UPDATE users SET garmin_status = 'ok' WHERE id = ?", (user_id,))
    client = _WithoutEndpoint("get_hrv_data")

    result = sync.sync_user(conn, settings, user_id, days=2, client=client)

    assert result.error is not None
    assert "AttributeError" in result.error
    assert "get_hrv_data" in result.error
    row = _user_row(conn, user_id)
    assert row["last_sync_error"] == result.error
    assert row["garmin_status"] == "sync_error"
    assert row["last_sync_at"] is not None
    # Isolation: the bug cost the daily tier, not the activities or snapshot.
    assert result.activities == 1
    assert result.intraday == 2
    snapshots = conn.execute(
        "SELECT COUNT(*) AS c FROM performance_snapshot WHERE user_id = ?",
        (user_id,),
    ).fetchone()["c"]
    assert snapshots > 0


def test_a_programming_error_in_a_tier_is_reported_not_cleared(
    conn, settings, monkeypatch
):
    """A bug used to be logged by the tier handler and then overwritten by
    last_sync_error = NULL, garmin_status = 'ok'."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    conn.execute(
        "UPDATE users SET last_sync_error = NULL, garmin_status = 'ok' WHERE id = ?",
        (user_id,),
    )

    def broken(*args, **kwargs):
        raise TypeError("'int' object is not subscriptable")

    monkeypatch.setattr(sync.snapshot, "sync_ranges", broken)
    result = sync.sync_user(conn, settings, user_id, days=1, client=FakeGarminSource())

    assert (
        result.error
        == "range sync failed: TypeError: 'int' object is not subscriptable"
    )
    assert result.days == 1
    row = _user_row(conn, user_id)
    assert row["last_sync_error"] == result.error
    assert row["garmin_status"] == "sync_error"


def test_repeated_failures_are_summarised_in_one_error(conn, settings):
    """A bug in the per-day tier fails every day the same way; the stored
    error names the first and counts the rest rather than growing per day."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    client = _WithoutEndpoint("get_sleep_data")

    result = sync.sync_user(conn, settings, user_id, days=3, client=client)

    assert result.error.startswith("daily sync for ")
    assert result.error.endswith("(and 2 more)")


def test_an_auth_failure_mid_sync_marks_the_user_for_relinking(conn, settings):
    """Garmin answering 401 means the stored tokens are dead: every later call
    fails the same way. The sync stops and the user is told to relink rather
    than absorbing hundreds of 401s with garmin_status 'ok'."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    conn.execute("UPDATE users SET garmin_status = 'ok' WHERE id = ?", (user_id,))
    client = FakeGarminSource(
        fail={
            "get_stats_and_body": GarminConnectAuthenticationError(
                "Authentication failed: API Error 401"
            )
        }
    )

    result = sync.sync_user(conn, settings, user_id, days=3, client=client)

    assert result.error is not None
    assert "API Error 401" in result.error
    row = _user_row(conn, user_id)
    assert row["garmin_status"] == "token_expired"
    assert row["last_sync_error"] == result.error
    # The first 401 ended the sync: no further calls hammer Garmin.
    assert [call.method for call in client.calls] == [
        "get_activities_by_date",
        "get_stats_and_body",
    ]


def test_sync_user_reads_the_clock_once(conn, settings, monkeypatch):
    """Every tier works from one `today`. If dates_to_sync, the intraday
    retention cutoff and prune each read the clock, a sync running across
    midnight would fetch one window and prune against another."""
    reads = []
    days = iter([date(2026, 7, 29), date(2026, 7, 30), date(2026, 7, 31)])

    def ticking_today():
        reads.append(1)
        return next(days)

    monkeypatch.setattr(sync.windows, "today", ticking_today)
    user_id = auth.create_user(conn, "alice", "pw123456")
    client = FakeGarminSource()

    result = sync.sync_user(conn, settings, user_id, days=2, client=client)

    assert len(reads) == 1
    assert result.error is None
    # Newest first: a long backfill shows recent days while it runs.
    assert client.calls_to("get_stats_and_body") == [("2026-07-29",), ("2026-07-28",)]
    assert client.calls_to("get_heart_rates") == [("2026-07-28",), ("2026-07-29",)]
    assert client.calls_to("get_training_status") == [("2026-07-29",)]


def test_sync_user_uses_the_today_it_is_given(conn, settings, monkeypatch):
    def no_clock():
        raise AssertionError("sync_user read the clock despite being given today")

    monkeypatch.setattr(sync.windows, "today", no_clock)
    user_id = auth.create_user(conn, "alice", "pw123456")
    client = FakeGarminSource()

    sync.sync_user(conn, settings, user_id, days=1, client=client, today=TODAY)

    assert client.calls_to("get_stats_and_body") == [("2026-07-29",)]
