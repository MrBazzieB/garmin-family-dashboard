"""Snapshot and range tiers. One call covers many days, so these run once per
sync rather than once per day."""

import pytest

from garmin_dashboard import auth, sync
from garmin_dashboard.sync import races as races_mod

# Every endpoint this client intentionally exposes. Any attribute access
# outside this set is recorded and will fail the read-only assertion.
_READ_ONLY_ENDPOINTS = frozenset(
    {
        "get_stats_and_body",
        "get_sleep_data",
        "get_body_composition",
        "get_training_readiness",
        "get_hrv_data",
        "get_max_metrics",
        "get_activities_by_date",
        "get_hill_score",
        "get_endurance_score",
        "get_running_tolerance",
        "get_training_status",
        "get_race_predictions",
        "get_cycling_ftp",
        "get_fitnessage_data",
        "get_lactate_threshold",
        "get_user_profile",
        "get_gear",
        "get_gear_stats",
        # Intraday tier (Task 2): four read calls per day.
        "get_heart_rates",
        "get_stress_data",
        "get_spo2_data",
        "get_respiration_data",
        # Races tier: one passthrough call for the calendar service.
        "connectapi",
    }
)


class FakeSnapshotClient:
    def __init__(self, no_vo2: bool = False, fail_endpoints: set[str] | None = None):
        self.no_vo2 = no_vo2
        self.fail_endpoints = fail_endpoints or set()
        self.calls: list[str] = []

    def __getattr__(self, name: str):
        # Reached only for attributes not defined on the class. Records the
        # access so the read-only assertion can catch any write method call,
        # including ones nobody thought to name in the allowlist.
        self.calls.append(name)
        raise AttributeError(name)

    def _check(self, name):
        self.calls.append(name)
        if name in self.fail_endpoints:
            raise RuntimeError(f"{name} returned 500")

    # --- per-day tier: minimal, so the range/snapshot writes are isolated
    def get_stats_and_body(self, cdate):
        self._check("get_stats_and_body")
        return {"totalSteps": 100}

    def get_sleep_data(self, cdate):
        self._check("get_sleep_data")
        return {}

    def get_body_composition(self, startdate, enddate=None):
        self._check("get_body_composition")
        return {
            "dateWeightList": [
                {"calendarDate": "2026-01-14", "weight": 73300.0, "bmi": 23.2}
            ]
        }

    def get_training_readiness(self, cdate):
        self._check("get_training_readiness")
        return []

    def get_hrv_data(self, cdate):
        self._check("get_hrv_data")
        return {}

    def get_max_metrics(self, cdate):
        self._check("get_max_metrics")
        return []

    def get_activities_by_date(self, startdate, enddate=None):
        self._check("get_activities_by_date")
        return []

    # --- range tier
    def get_hill_score(self, startdate, enddate=None):
        self._check("get_hill_score")
        return {
            "hillScoreDTOList": [
                {
                    "calendarDate": startdate,
                    "overallScore": 58,
                    "strengthScore": 50,
                    "enduranceScore": 41,
                },
                {
                    "calendarDate": enddate,
                    "overallScore": 57,
                    "strengthScore": 49,
                    "enduranceScore": 40,
                },
            ]
        }

    def get_endurance_score(self, startdate, enddate=None):
        self._check("get_endurance_score")
        return {"groupMap": {startdate: {"groupAverage": 5405, "groupMax": 5500}}}

    def get_running_tolerance(self, startdate, enddate, aggregation="weekly"):
        self._check("get_running_tolerance")
        return [{"calendarDate": startdate, "tolerance": 44000}]

    # --- snapshot tier
    def get_training_status(self, cdate):
        self._check("get_training_status")
        if self.no_vo2:
            return {"mostRecentVO2Max": {"generic": None}}
        return {
            "mostRecentVO2Max": {
                "generic": {"calendarDate": "2026-07-19", "vo2MaxPreciseValue": 44.4}
            }
        }

    def get_race_predictions(self, startdate=None, enddate=None, _type=None):
        self._check("get_race_predictions")
        return {
            "time5K": 1464,
            "time10K": 3115,
            "timeHalfMarathon": 7252,
            "timeMarathon": 16982,
        }

    def get_cycling_ftp(self):
        self._check("get_cycling_ftp")
        return {"functionalThresholdPower": 158, "calendarDate": "2021-05-17T07:01:11"}

    def get_fitnessage_data(self, cdate):
        self._check("get_fitnessage_data")
        return {"chronologicalAge": 39, "fitnessAge": 36.53}

    def get_lactate_threshold(
        self, latest=True, start_date=None, end_date=None, aggregation="daily"
    ):
        self._check("get_lactate_threshold")
        return {
            "speed_and_heart_rate": {
                "speed": 0.308,
                "heartRate": 176,
                "calendarDate": "2026-07-25T13:30:40",
            },
            "power": {"functionalThresholdPower": 326},
        }

    def get_user_profile(self):
        self._check("get_user_profile")
        return {"id": 76162738}

    def get_gear(self, userProfileNumber):
        self._check("get_gear")
        return [
            {
                "uuid": "d900ae31",
                "gearMakeName": "Other",
                "gearModelName": "Unknown Shoes",
                "customMakeModel": "OnCloud Flow",
                "displayName": "",
                "gearTypeName": "Shoes",
                "gearStatusName": "retired",
                "dateBegin": "2019-10-07T22:00:00.0",
                "dateEnd": "2020-03-14T08:51:27.0",
                "maximumMeters": 644000.0,
            }
        ]

    def get_gear_stats(self, gearUUID):
        self._check("get_gear_stats")
        return {"totalDistance": 494579.46, "totalActivities": 52}

    def connectapi(self, path):
        assert path == races_mod.EVENTS_PATH, (
            f"connectapi called with unexpected path {path!r}; expected {races_mod.EVENTS_PATH!r}"
        )
        self._check("connectapi")
        return []


def test_range_endpoints_are_called_once_not_once_per_day(conn, settings):
    """get_hill_score(start, end) returns one row per day for the whole window
    in a single call. Calling it per day would cost 365 requests for data two
    calls already cover."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    client = FakeSnapshotClient()
    sync.sync_user(conn, settings, user_id, days=5, client=client)

    for endpoint in (
        "get_hill_score",
        "get_endurance_score",
        "get_running_tolerance",
        "get_body_composition",
    ):
        assert client.calls.count(endpoint) == 1, f"{endpoint} was not range-tiered"
    assert client.calls.count("get_stats_and_body") == 5


def test_hill_score_range_writes_one_performance_row_per_day(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    days = sync.dates_to_sync(5)
    sync.sync_user(conn, settings, user_id, days=5, client=FakeSnapshotClient())

    rows = {
        row["date"]: row
        for row in conn.execute(
            "SELECT date, hill_score, hill_strength_score FROM performance_daily"
            " WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    }
    assert rows[days[0]]["hill_score"] == 58
    assert rows[days[0]]["hill_strength_score"] == 50
    assert rows[days[-1]]["hill_score"] == 57


def test_every_range_and_merge_write_actually_lands(conn, settings):
    """Counting the calls proves the tiering; it does not prove the data was
    stored. Without value assertions, deleting any one of these writes leaves
    the suite green while the metric silently disappears from every chart."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    days = sync.dates_to_sync(5)
    sync.sync_user(conn, settings, user_id, days=5, client=FakeSnapshotClient())

    # endurance_score is keyed by the week-start date the groupMap uses, and
    # running_tolerance by the week's calendarDate — both days[0] in the fake.
    first = conn.execute(
        "SELECT * FROM performance_daily WHERE user_id = ? AND date = ?",
        (user_id, days[0]),
    ).fetchone()
    assert first["endurance_score"] == 5405
    assert first["running_tolerance"] == pytest.approx(44000)

    # fitness_age is merged onto today's row from the snapshot tier.
    today = conn.execute(
        "SELECT * FROM performance_daily WHERE user_id = ? AND date = ?",
        (user_id, days[-1]),
    ).fetchone()
    assert today["fitness_age"] == pytest.approx(36.53)
    assert today["chronological_age"] == 39

    weigh_in = conn.execute(
        "SELECT * FROM body_comp WHERE user_id = ? AND date = '2026-01-14'",
        (user_id,),
    ).fetchone()
    assert weigh_in["weight_g"] == pytest.approx(73300.0)
    assert weigh_in["bmi"] == pytest.approx(23.2)


def test_snapshot_tier_stores_race_predictions_ftp_and_latest_vo2(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(conn, settings, user_id, days=2, client=FakeSnapshotClient())

    rows = {
        row["kind"]: row
        for row in conn.execute(
            "SELECT * FROM performance_snapshot WHERE user_id = ?", (user_id,)
        ).fetchall()
    }
    assert rows["race_predictions"]["raw_json"]
    assert rows["cycling_ftp"]["value"] == pytest.approx(158)
    # The tile must be able to say "44.4 · measured 19 Jul" rather than
    # implying it is today's reading.
    assert rows["vo2_max"]["value"] == pytest.approx(44.4)
    assert rows["vo2_max"]["measured_on"] == "2026-07-19"
    assert rows["lactate_threshold"]["value"] == pytest.approx(176)


def test_resyncing_the_same_day_updates_the_snapshot_row(conn, settings):
    """Snapshot rows are keyed (user_id, date, kind), so a second sync on the
    same day must update rather than duplicate."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(conn, settings, user_id, days=1, client=FakeSnapshotClient())
    sync.sync_user(conn, settings, user_id, days=1, client=FakeSnapshotClient())

    count = conn.execute(
        "SELECT COUNT(*) AS c FROM performance_snapshot WHERE user_id = ?", (user_id,)
    ).fetchone()["c"]
    kinds = conn.execute(
        "SELECT COUNT(DISTINCT kind) AS c FROM performance_snapshot WHERE user_id = ?",
        (user_id,),
    ).fetchone()["c"]
    assert count == kinds
    # At least the core kinds must have been written; without this, count==kinds
    # passes trivially when a wrong conflict target causes all inserts to fail.
    assert kinds >= 4


def test_gear_is_stored_with_mileage_and_never_written_back(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    client = FakeSnapshotClient()
    sync.sync_user(conn, settings, user_id, days=1, client=client)

    row = conn.execute("SELECT * FROM gear WHERE user_id = ?", (user_id,)).fetchone()
    assert row["gear_uuid"] == "d900ae31"
    # displayName is "" on real payloads; customMakeModel carries the name.
    assert row["display_name"] == "OnCloud Flow"
    assert row["gear_type"] == "Shoes"
    assert row["status"] == "retired"
    assert row["total_distance"] == pytest.approx(494579.46)
    assert row["total_activities"] == 52
    assert row["maximum_meters"] == pytest.approx(644000.0)
    # Read-only invariant: every attribute touched must be in the read-only
    # allowlist. __getattr__ fires for any unknown attribute and records it,
    # so this catches any write call including ones not explicitly named.
    assert set(client.calls) <= _READ_ONLY_ENDPOINTS, (
        f"Non-read endpoints called: {set(client.calls) - _READ_ONLY_ENDPOINTS}"
    )


def test_a_user_with_no_vo2_max_gets_no_snapshot_row_for_it(conn, settings):
    """User 1 on this machine has mostRecentVO2Max.generic = null. The absence
    of a row is what the tile's empty state reads."""
    user_id = auth.create_user(conn, "indoor", "pw123456")
    result = sync.sync_user(
        conn, settings, user_id, days=2, client=FakeSnapshotClient(no_vo2=True)
    )

    assert result.error is None
    row = conn.execute(
        "SELECT * FROM performance_snapshot WHERE user_id = ? AND kind = 'vo2_max'",
        (user_id,),
    ).fetchone()
    assert row is None
    # The other snapshot kinds still land.
    assert (
        conn.execute(
            "SELECT COUNT(*) AS c FROM performance_snapshot WHERE user_id = ?",
            (user_id,),
        ).fetchone()["c"]
        > 0
    )


def test_vo2_falls_back_to_the_last_measured_day_when_today_has_no_status(
    conn, settings
):
    """Garmin has not computed today's training status until later in the day,
    so mostRecentVO2Max is null every morning — verified live 2026-07-26 on an
    account with a 44.6 reading the day before. Without the fallback no
    snapshot row is ever written and the tile shows "no VO2 max yet" for a
    user who has one."""

    class YesterdayOnlyClient(FakeSnapshotClient):
        def __init__(self, measured_on: str):
            super().__init__(no_vo2=True)
            self.measured_on = measured_on

        def get_max_metrics(self, cdate):
            self._check("get_max_metrics")
            if cdate != self.measured_on:
                return []
            return [{"generic": {"vo2MaxPreciseValue": 44.6, "calendarDate": cdate}}]

    days = sync.dates_to_sync(3)
    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(
        conn, settings, user_id, days=3, client=YesterdayOnlyClient(days[-2])
    )

    row = conn.execute(
        "SELECT * FROM performance_snapshot WHERE user_id = ? AND kind = 'vo2_max'",
        (user_id,),
    ).fetchone()
    assert row is not None, (
        "no snapshot row, so /api/metrics/summary reports no VO2 max"
    )
    assert row["value"] == pytest.approx(44.6)
    # Stamped with the day it was measured, not today — the tile says
    # "measured 26 Jul", never implying it is a reading from today.
    assert row["measured_on"] == days[-2]
    assert row["date"] == days[-1]


def test_the_vo2_fallback_never_reads_another_users_reading(conn, settings):
    """The fallback queries performance_daily, so it must be user-scoped like
    every other query in the project. Unscoped, one household member's VO2 max
    appears on the other's dashboard tile — the exact cross-user leak the
    private-dashboard requirement exists to prevent."""
    other = auth.create_user(conn, "bob", "pw123456")
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, vo2_max)"
        " VALUES (?, '2026-07-20', 55.5)",
        (other,),
    )
    indoor = auth.create_user(conn, "indoor", "pw123456")
    sync.sync_user(
        conn, settings, indoor, days=2, client=FakeSnapshotClient(no_vo2=True)
    )

    row = conn.execute(
        "SELECT * FROM performance_snapshot WHERE user_id = ? AND kind = 'vo2_max'",
        (indoor,),
    ).fetchone()
    assert row is None, f"leaked another user's VO2 max: {row and row['value']}"


def test_todays_status_wins_over_the_stored_fallback(conn, settings):
    """Once Garmin computes today's status its reading is authoritative; the
    fallback must not shadow a fresher value."""

    class FreshStatusClient(FakeSnapshotClient):
        def get_max_metrics(self, cdate):
            self._check("get_max_metrics")
            return [{"generic": {"vo2MaxPreciseValue": 40.0, "calendarDate": cdate}}]

    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(conn, settings, user_id, days=2, client=FreshStatusClient())

    row = conn.execute(
        "SELECT * FROM performance_snapshot WHERE user_id = ? AND kind = 'vo2_max'",
        (user_id,),
    ).fetchone()
    assert row["value"] == pytest.approx(44.4)
    assert row["measured_on"] == "2026-07-19"


def test_a_failing_snapshot_endpoint_does_not_block_the_others(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    client = FakeSnapshotClient(fail_endpoints={"get_race_predictions", "get_gear"})
    result = sync.sync_user(conn, settings, user_id, days=1, client=client)

    assert result.error is None
    kinds = {
        row["kind"]
        for row in conn.execute(
            "SELECT kind FROM performance_snapshot WHERE user_id = ?", (user_id,)
        ).fetchall()
    }
    assert "race_predictions" not in kinds
    assert {"cycling_ftp", "fitness_age", "vo2_max"} <= kinds
    # get_gear failed, so no gear row must exist for this user.
    assert (
        conn.execute(
            "SELECT COUNT(*) AS c FROM gear WHERE user_id = ?", (user_id,)
        ).fetchone()["c"]
        == 0
    )


def test_snapshot_and_range_failures_do_not_fail_the_whole_sync(conn, settings):
    """A user whose client lacks the performance endpoints entirely (the
    original FakeGarminData shape) must still sync dailies."""

    class MinimalClient:
        def get_stats_and_body(self, cdate):
            return {"totalSteps": 500}

        def get_sleep_data(self, cdate):
            return {}

        def get_activities_by_date(self, startdate, enddate=None):
            return []

    user_id = auth.create_user(conn, "alice", "pw123456")
    result = sync.sync_user(conn, settings, user_id, days=2, client=MinimalClient())
    assert result.error is None
    assert result.days == 2
    assert (
        conn.execute(
            "SELECT COUNT(*) AS c FROM daily_summary WHERE user_id = ?", (user_id,)
        ).fetchone()["c"]
        == 2
    )
