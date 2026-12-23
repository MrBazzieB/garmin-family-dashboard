import json
import sqlite3
import time
from datetime import UTC, timedelta

import pytest

from garmin_dashboard import account, auth, db, sync
from garmin_dashboard.api import sync as sync_api
from garmin_dashboard.sync import progress, track
from tests import seed
from tests.clock import NOW, TODAY
from tests.garmin_fakes import ACTIVITY_DETAILS, FakeGarminSource


@pytest.fixture
def user(conn):
    return auth.create_user(conn, "ann", "pw123456")


# --- tracks ------------------------------------------------------------------


def test_a_track_is_read_by_channel_name_not_position():
    parsed = track.parse_track(ACTIVITY_DETAILS)
    assert parsed == {
        "seconds": [0, 12, 16],
        "distance_m": [0, 29, 41],
        "heart_rate": [88, None, 104],
        "speed_mps": [1.44, 2.89, 3.28],
        "lat": [55.46716, 55.46702, None],
        "lon": [-21.33904, -21.33927, None],
    }


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        {"metricDescriptors": None, "activityDetailMetrics": None},
        {"metricDescriptors": [{"key": "directTimestamp"}, "x", None]},
        {
            "metricDescriptors": [{"key": "directTimestamp", "metricsIndex": 5}],
            "activityDetailMetrics": [{"metrics": [1]}, {"metrics": None}, "x"],
        },
    ],
)
def test_a_payload_without_timed_samples_is_an_empty_track(payload):
    assert track.parse_track(payload) == {}


def test_tracks_are_fetched_once_newest_first_and_capped(conn, user, monkeypatch):
    monkeypatch.setattr(track, "MAX_PER_SYNC", 2)
    for offset in range(3):
        seed.activity(conn, user, str(100 + offset), offset)
    client = FakeGarminSource()
    assert track.sync_tracks(conn, user, client) == 2
    assert track.sync_tracks(conn, user, client) == 1
    assert track.sync_tracks(conn, user, client) == 0
    fetched = [args[0] for args in client.calls_to("get_activity_details")]
    assert fetched == ["100", "101", "102"]


def test_a_failed_fetch_is_retried_and_an_empty_one_is_not(conn, user):
    seed.activity(conn, user, "1")
    failing = FakeGarminSource(fail={"get_activity_details"})
    assert track.sync_tracks(conn, user, failing) == 0
    empty = FakeGarminSource({"get_activity_details": {}})
    assert track.sync_tracks(conn, user, empty) == 1
    assert track.sync_tracks(conn, user, FakeGarminSource()) == 0


def test_a_sync_stores_tracks(conn, settings, user):
    result = sync.sync_user(
        conn, settings, user, days=1, client=FakeGarminSource(), today=TODAY
    )
    assert (result.tracks, result.error) == (1, None)
    [row] = conn.execute("SELECT track_json FROM activity_track").fetchall()
    assert json.loads(row["track_json"])["seconds"] == [0, 12, 16]


# --- sleep times -------------------------------------------------------------


def test_sleep_times_are_stored_as_the_wearers_clock(conn, settings, user):
    sync.sync_user(conn, settings, user, days=1, client=FakeGarminSource(), today=TODAY)
    row = conn.execute("SELECT start_local, end_local FROM sleep").fetchone()
    assert tuple(row) == ("2026-07-28 22:30:00", "2026-07-29 06:48:00")


def test_the_migration_fills_in_sleep_times_already_in_raw_json(tmp_path, monkeypatch):
    before = tmp_path / "migrations"
    before.mkdir()
    for path in db.MIGRATIONS_DIR.glob("*.sql"):
        if int(path.name[:3]) < 13:
            (before / path.name).write_text(path.read_text())
    conn = db.connect(tmp_path / "old.db")
    with monkeypatch.context() as patch:
        patch.setattr(db, "MIGRATIONS_DIR", before)
        assert db.migrate(conn) == 12
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('a', 'h')")
    dto = {
        "sleepStartTimestampLocal": 1785277800000,
        "sleepEndTimestampLocal": 1785307680000,
    }
    for offset, raw in enumerate(
        [json.dumps({"dailySleepDTO": dto}), "{broken", None, '{"dailySleepDTO": null}']
    ):
        seed.put(conn, "sleep", 1, date=seed.day(offset), raw_json=raw)
    db.migrate(conn)
    rows = conn.execute(
        "SELECT start_local, end_local FROM sleep ORDER BY date DESC"
    ).fetchall()
    assert [tuple(r) for r in rows] == [
        ("2026-07-28 22:30:00", "2026-07-29 06:48:00"),
        (None, None),
        (None, None),
        (None, None),
    ]


# --- one sync at a time ------------------------------------------------------


def test_a_second_sync_for_the_same_user_does_nothing(conn, settings, user):
    claimed = progress.claim(settings.db_path, user)
    client = FakeGarminSource()
    result = sync.sync_user(conn, settings, user, days=1, client=client)
    assert result.skipped is True
    assert client.calls == []
    # The holder of the claim still gets to run, and releases it.
    sync.sync_user(conn, settings, user, days=1, client=client, claimed=claimed)
    assert client.calls
    assert progress.running(settings.db_path, user) is None


def test_the_claim_is_released_when_a_sync_blows_up(conn, settings, user):
    def broken(user_id):
        raise RuntimeError("boom")

    settings.garmin_source = broken
    with pytest.raises(RuntimeError):
        sync.sync_user(conn, settings, user, days=1)
    assert progress.running(settings.db_path, user) is None


def test_progress_counts_days_while_they_are_fetched(conn, settings, user):
    seen = []

    def stats(day):
        now = progress.running(settings.db_path, user)
        seen.append((now.stage, now.done, now.total))
        return {}

    client = FakeGarminSource({"get_stats_and_body": stats})
    sync.sync_user(conn, settings, user, days=3, client=client, today=TODAY)
    assert seen == [("days", 0, 3), ("days", 1, 3), ("days", 2, 3)]


def test_a_late_second_release_leaves_a_newer_sync_alone(settings, user):
    first = progress.claim(settings.db_path, user)
    progress.release(settings.db_path, user, first)
    second = progress.claim(settings.db_path, user)
    progress.release(settings.db_path, user, first)
    assert progress.running(settings.db_path, user) is second


def test_a_sync_stops_when_its_account_is_deleted(conn, settings, user):
    """garminconnect saves refreshed tokens while a sync runs, so the sync has
    to clear up after itself once the account is gone."""
    tokens = settings.tokens_dir / str(user)

    def stats(day):
        if client.calls_to("get_stats_and_body") == [(day,)]:
            account.delete(conn, settings, user)
        tokens.mkdir(parents=True, exist_ok=True)
        (tokens / "garmin_tokens.json").write_text("{}")
        return {}

    client = FakeGarminSource({"get_stats_and_body": stats})
    result = sync.sync_user(conn, settings, user, days=300, client=client)
    assert result.skipped is True
    assert len(client.calls_to("get_stats_and_body")) == 1
    assert not tokens.exists()
    assert progress.running(settings.db_path, user) is None


# --- how far back ------------------------------------------------------------


@pytest.mark.parametrize(
    ("last_sync_at", "at_least", "expected"),
    [
        ("2026-08-12 06:00:00", 2, 2),
        ("2026-08-11 06:00:00", 2, 3),
        ("2026-08-11 06:00:00", 7, 7),
        ("2026-07-13 06:00:00", 2, 32),
        ("2020-01-01 06:00:00", 7, 365),
        ("2026-08-11 06:00:00", 900, 900),
        (None, 7, 365),
        (None, 900, 900),
    ],
)
def test_a_sync_reaches_back_to_the_last_one(
    settings, last_sync_at, at_least, expected
):
    """After a month switched off, "the last two days" would mark the user as
    up to date and leave the month missing for good."""
    assert sync.days_needed(settings, last_sync_at, at_least, TODAY) == expected


def test_the_daily_run_fills_gaps_too(conn, settings, user, monkeypatch):
    windows = []
    monkeypatch.setattr(sync.windows, "today", lambda: TODAY)
    monkeypatch.setattr(
        sync,
        "sync_user",
        lambda *a, days, **k: windows.append(days) or sync.SyncResult(user_id=user),
    )
    conn.execute("UPDATE users SET garmin_linked = 1")
    for last_sync_at in (None, "2026-07-13 06:00:00", "2026-08-11 05:00:00"):
        conn.execute("UPDATE users SET last_sync_at = ?", (last_sync_at,))
        sync.sync_all(conn, settings)
    assert windows == [365, 32, 7]


# --- the route ---------------------------------------------------------------


@pytest.fixture
def started(client, conn, monkeypatch, pinned_today, held_syncs):
    """Sign in a linked user; collects the `days` of every sync that ran."""
    windows = []
    monkeypatch.setattr(
        sync_api,
        "sync_user",
        lambda conn, settings, user_id, days, claimed: windows.append((user_id, days)),
    )
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    conn.execute("UPDATE users SET garmin_linked = 1, garmin_status = 'ok'")
    return windows


def _last_sync(conn, minutes_ago: int) -> None:
    then = NOW.astimezone(UTC) - timedelta(minutes=minutes_ago)
    conn.execute("UPDATE users SET last_sync_at = ?", (f"{then:%Y-%m-%d %H:%M:%S}",))


def test_sync_now_answers_before_the_sync_runs(client, conn, started, held_syncs):
    """A proxy gives up on a request long before a slow sync is done."""
    auth.create_user(conn, "other", "pw123456")
    _last_sync(conn, 1)
    response = client.post("/api/sync")
    assert response.status_code == 202
    assert response.json()["running"] is True
    assert started == []
    client.post("/api/sync")
    held_syncs.run()
    assert started == [(1, 7)]
    assert client.get("/api/sync").json()["running"] is False


def test_opening_the_app_syncs_only_when_the_data_is_old(
    client, conn, started, held_syncs
):
    url = "/api/sync?only_if_stale=true"
    _last_sync(conn, 119)
    assert client.post(url).json()["running"] is False
    _last_sync(conn, 121)
    assert client.post(url).json()["running"] is True
    held_syncs.run()
    assert started == [(1, 2)]


@pytest.mark.parametrize(
    "why", ["garmin_linked = 0", "garmin_status = 'token_expired'"]
)
def test_opening_the_app_never_retries_an_account_that_needs_relinking(
    client, conn, started, held_syncs, why
):
    _last_sync(conn, 9999)
    conn.execute(f"UPDATE users SET {why}")
    client.post("/api/sync?only_if_stale=true")
    assert held_syncs.started == []


def test_refresh_on_open_can_be_switched_off(client, conn, app, started, held_syncs):
    app.state.settings.refresh_after_minutes = 0
    _last_sync(conn, 9999)
    client.post("/api/sync?only_if_stale=true")
    assert held_syncs.started == []


def test_a_sync_that_blows_up_is_reported_and_releases_its_user(
    client, conn, started, held_syncs, monkeypatch
):
    """Otherwise the user would stay "syncing" until the server restarts, and
    every later sync would quietly do nothing."""

    def locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(sync_api, "sync_user", locked)
    client.post("/api/sync")
    held_syncs.run()
    status = client.get("/api/sync").json()
    assert (status["running"], status["last_sync_error"]) == (
        False,
        "database is locked",
    )
    client.post("/api/sync")
    assert len(held_syncs.started) == 1


def test_a_real_sync_thread_finishes_and_lets_go(client, conn, settings, pinned_today):
    """The one test with the thread not held: the wiring itself."""
    settings.garmin_source = lambda user_id: FakeGarminSource()
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    conn.execute("UPDATE users SET garmin_linked = 1, last_sync_at = datetime('now')")
    client.post("/api/sync")
    deadline = time.monotonic() + 20
    while client.get("/api/sync").json()["running"]:
        assert time.monotonic() < deadline, "the sync never finished"
        time.sleep(0.02)
    assert conn.execute("SELECT COUNT(*) FROM daily_summary").fetchone()[0] == 7
