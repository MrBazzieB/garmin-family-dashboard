from datetime import date

import pytest

from garmin_dashboard import auth, garmin_client, sync


class FakeGarminData:
    """Returns plausible Garmin payloads; counts calls so tests can assert scope."""

    def __init__(self, fail_dates: set[str] | None = None):
        self.fail_dates = fail_dates or set()
        self.stats_calls: list[str] = []

    def get_stats_and_body(self, cdate):
        self.stats_calls.append(cdate)
        if cdate in self.fail_dates:
            raise RuntimeError("garmin hiccup")
        return {
            "totalSteps": 12384,
            "dailyStepGoal": 10000,
            "totalDistanceMeters": 9012.5,
            "totalKilocalories": 2450,
            "highlyActiveSeconds": 1800,
            "floorsAscended": 12,
            "restingHeartRate": 52,
            "minHeartRate": 48,
            "maxHeartRate": 151,
            "averageStressLevel": 31,
            "bodyBatteryHighestValue": 92,
            "bodyBatteryLowestValue": 24,
            "bodyBatteryMostRecentValue": 68,
            "weight": 81200.0,
            "bmi": 24.1,
            "bodyFat": 18.4,
        }

    def get_sleep_data(self, cdate):
        return {
            "dailySleepDTO": {
                "sleepTimeSeconds": 27720,
                "deepSleepSeconds": 6480,
                "lightSleepSeconds": 14040,
                "remSleepSeconds": 5040,
                "awakeSleepSeconds": 2160,
                "sleepScores": {"overall": {"value": 84}},
                "averageRespirationValue": 14.2,
            },
            "restingHeartRate": 52,
        }

    def get_activities_by_date(self, startdate, enddate=None):
        return [
            {
                "activityId": 555001,
                "startTimeLocal": "2026-07-24 06:31:00",
                "activityType": {"typeKey": "running"},
                "activityName": "Morning Run",
                "duration": 2712.4,
                "distance": 8043.2,
                "calories": 612,
                "averageHR": 148,
                "maxHR": 172,
                "averageSpeed": 2.96,
                "elevationGain": 84.0,
                "activityTrainingLoad": 121.5,
            }
        ]

    def get_body_composition(self, startdate, enddate=None):
        return {
            "dateWeightList": [
                {
                    "calendarDate": startdate,
                    "weight": 81200.0,
                    "bmi": 24.1,
                    "bodyFat": 18.4,
                    "bodyWater": 55.2,
                    "muscleMass": 34100.0,
                    "boneMass": 3400.0,
                }
            ]
        }


def test_dates_to_sync_returns_most_recent_days_as_iso_strings():
    dates = sync.dates_to_sync(3, today=date(2026, 7, 25))
    assert dates == ["2026-07-23", "2026-07-24", "2026-07-25"]


def test_sync_writes_daily_summary_sleep_and_activities(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    result = sync.sync_user(conn, settings, user_id, days=2, client=FakeGarminData())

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
    sync.sync_user(conn, settings, user_id, days=3, client=FakeGarminData())
    sync.sync_user(conn, settings, user_id, days=3, client=FakeGarminData())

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
    client = FakeGarminData(fail_dates={dates[1]})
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
    sync.sync_user(conn, settings, user_id, days=1, client=FakeGarminData())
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
        return FakeGarminData()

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
    from garmin_dashboard import sync as sync_pkg

    class Client:
        def boom(self):
            raise RuntimeError("garmin 500")

        def ok(self, value):
            return value + 1

    client = Client()
    assert sync_pkg.guarded(client, "boom") is None
    assert "boom" in caplog.text
    assert sync_pkg.guarded(client, "ok", 1) == 2


def test_guarded_treats_a_missing_endpoint_as_a_failure(caplog):
    """The method is resolved by name INSIDE the try. Binding it at the call
    site (`guarded(client.get_hrv_data, ...)`) would raise AttributeError
    outside the guard, and every existing test fake — which has none of the new
    performance endpoints — would lose its whole day."""
    from garmin_dashboard import sync as sync_pkg

    class Bare:
        pass

    assert sync_pkg.guarded(Bare(), "get_hrv_data") is None
    assert "get_hrv_data" in caplog.text
