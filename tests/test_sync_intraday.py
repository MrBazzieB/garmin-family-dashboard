"""Intraday sync tier. Payload shapes match live Garmin responses probed
2026-07-30 against both accounts: values arrays are [epoch_ms, value] pairs
(body battery: [epoch_ms, status, value, version]), anchored by
startTimestampGMT, which is local midnight expressed in GMT.
"""

from datetime import UTC, date, datetime, timedelta

from garmin_dashboard import auth, sync
from garmin_dashboard.sync import intraday


def _iso_today(offset_days: int = 0) -> str:
    return (
        datetime.now().astimezone().date() + timedelta(days=offset_days)
    ).isoformat()


def _epoch_ms(iso_gmt: str) -> int:
    return int(datetime.fromisoformat(iso_gmt).replace(tzinfo=UTC).timestamp() * 1000)


class FakeIntradayClient:
    """Serves one synthetic day anchored at a fixed GMT offset.

    The GMT anchor deliberately does not equal 00:00 UTC — offsets must be
    computed against the payload's own startTimestampGMT (local midnight),
    not against a UTC day boundary.
    """

    START_GMT = "2026-07-29T04:00:00.0"  # local midnight, America/New_York (EDT)

    def __init__(
        self, fail_endpoints: set[str] | None = None, empty_spo2: bool = False
    ):
        self.fail_endpoints = fail_endpoints or set()
        self.empty_spo2 = empty_spo2
        self.calls: list[tuple[str, str]] = []

    def _check(self, name: str, day: str):
        self.calls.append((name, day))
        if name in self.fail_endpoints:
            raise RuntimeError(f"{name} returned 500")

    def _anchor(self) -> int:
        return _epoch_ms(self.START_GMT)

    def get_heart_rates(self, cdate):
        self._check("get_heart_rates", cdate)
        start = self._anchor()
        # 00:15 local = 900 s; 06:00 local = 21600 s
        return {
            "startTimestampGMT": self.START_GMT,
            "heartRateValues": [[start + 900_000, 62], [start + 21_600_000, 55]],
        }

    def get_stress_data(self, cdate):
        self._check("get_stress_data", cdate)
        start = self._anchor()
        return {
            "startTimestampGMT": self.START_GMT,
            "stressValuesArray": [
                [start, 31],
                [start + 180_000, -1],  # off-wrist: stored as NULL
                [start + 360_000, 45],
            ],
            "bodyBatteryValuesArray": [
                [start, "MEASURED", 26, 3.0],
                [start + 180_000, "MEASURED", 27, 3.0],
            ],
        }

    def get_spo2_data(self, cdate):
        self._check("get_spo2_data", cdate)
        if self.empty_spo2:
            return {"startTimestampGMT": self.START_GMT, "spO2HourlyAverages": []}
        start = self._anchor()
        return {
            "startTimestampGMT": self.START_GMT,
            "spO2HourlyAverages": [[start + 3_600_000, 98]],
        }

    def get_respiration_data(self, cdate):
        self._check("get_respiration_data", cdate)
        start = self._anchor()
        return {
            "startTimestampGMT": self.START_GMT,
            "respirationValuesArray": [[start + 120_000, 13.0], [start + 240_000, -2]],
        }


def _user(conn) -> int:
    return auth.create_user(conn, "alice", "pw123456")


def _points(conn, user_id, series):
    return conn.execute(
        "SELECT offset_seconds, value FROM intraday_point"
        " WHERE user_id = ? AND series = ? ORDER BY offset_seconds",
        (user_id, series),
    ).fetchall()


def test_offsets_are_from_local_midnight_not_utc(conn):
    user_id = _user(conn)
    client = FakeIntradayClient()
    intraday.sync_intraday(
        conn, user_id, client, ["2026-07-29"], retention_days=7, today=date(2026, 7, 29)
    )
    rows = _points(conn, user_id, "heart_rate")
    # 00:15 local is 900 seconds after the payload's own GMT anchor. If the
    # code anchored at 00:00 UTC instead, this would be 900 + 4*3600.
    assert [row["offset_seconds"] for row in rows] == [900, 21600]
    assert rows[0]["value"] == 62


def test_negative_values_stored_as_null_gaps(conn):
    user_id = _user(conn)
    intraday.sync_intraday(
        conn, user_id, FakeIntradayClient(), ["2026-07-29"], 7, today=date(2026, 7, 29)
    )
    stress = _points(conn, user_id, "stress")
    assert [row["value"] for row in stress] == [31, None, 45]
    resp = _points(conn, user_id, "respiration")
    assert [row["value"] for row in resp] == [13.0, None]


def test_body_battery_series_comes_from_stress_payload(conn):
    user_id = _user(conn)
    client = FakeIntradayClient()
    intraday.sync_intraday(
        conn, user_id, client, ["2026-07-29"], 7, today=date(2026, 7, 29)
    )
    bb = _points(conn, user_id, "body_battery")
    assert [(row["offset_seconds"], row["value"]) for row in bb] == [(0, 26), (180, 27)]
    # get_body_battery returns ~6 summary points per day (measured 2026-07-30);
    # the real intraday array rides in the stress payload. Calling it would be
    # one wasted request per day per user.
    called = {name for name, _ in client.calls}
    assert "get_body_battery" not in called
    assert "get_body_battery_events" not in called


def test_ledger_rows_written_with_point_counts(conn):
    user_id = _user(conn)
    intraday.sync_intraday(
        conn,
        user_id,
        FakeIntradayClient(empty_spo2=True),
        ["2026-07-29"],
        7,
        today=date(2026, 7, 29),
    )
    rows = conn.execute(
        "SELECT series, point_count FROM intraday_day WHERE user_id = ? ORDER BY series",
        (user_id,),
    ).fetchall()
    counts = {row["series"]: row["point_count"] for row in rows}
    # Empty SpO2 still writes its ledger row with 0 points: "fetched, nothing
    # there" must stay distinguishable from "never fetched".
    assert counts == {
        "heart_rate": 2,
        "stress": 3,
        "body_battery": 2,
        "spo2": 0,
        "respiration": 2,
    }


def test_endpoint_failure_costs_only_its_own_series(conn):
    user_id = _user(conn)
    client = FakeIntradayClient(fail_endpoints={"get_heart_rates"})
    intraday.sync_intraday(
        conn, user_id, client, ["2026-07-29"], 7, today=date(2026, 7, 29)
    )
    assert _points(conn, user_id, "heart_rate") == []
    assert len(_points(conn, user_id, "stress")) == 3
    # No ledger row for the failed series — next sync retries it.
    ledger = conn.execute(
        "SELECT series FROM intraday_day WHERE user_id = ?", (user_id,)
    ).fetchall()
    assert "heart_rate" not in {row["series"] for row in ledger}


def test_resync_is_idempotent(conn):
    user_id = _user(conn)
    for _ in range(2):
        intraday.sync_intraday(
            conn,
            user_id,
            FakeIntradayClient(),
            ["2026-07-29"],
            7,
            today=date(2026, 7, 29),
        )
    assert len(_points(conn, user_id, "heart_rate")) == 2
    count = conn.execute(
        "SELECT COUNT(*) AS c FROM intraday_day WHERE user_id = ?", (user_id,)
    ).fetchone()["c"]
    assert count == 5


def test_only_retention_window_days_are_fetched(conn):
    user_id = _user(conn)
    client = FakeIntradayClient()
    days = [_iso_today(-offset) for offset in range(29, -1, -1)]  # 30-day backfill
    intraday.sync_intraday(conn, user_id, client, days, retention_days=7)
    fetched = {day for _, day in client.calls}
    # Intraday costs 4 calls per day; fetching a day the very next prune would
    # delete is pure waste. Only the last 7 days of the window are fetched.
    assert fetched == set(days[-7:])


def test_prune_deletes_points_and_ledger_older_than_cutoff(conn):
    user_id = _user(conn)
    # keep_day is the oldest day inside the 7-day window (cutoff = today - 6).
    # old_day is one day before the cutoff so < vs <= is distinguishable.
    keep_day, old_day = _iso_today(-6), _iso_today(-7)
    for day in (keep_day, old_day):
        conn.execute(
            "INSERT INTO intraday_day (user_id, date, series, point_count)"
            " VALUES (?, ?, 'heart_rate', 1)",
            (user_id, day),
        )
        conn.execute(
            "INSERT INTO intraday_point (user_id, date, series, offset_seconds, value)"
            " VALUES (?, ?, 'heart_rate', 900, 60)",
            (user_id, day),
        )
    deleted = intraday.prune(conn, user_id, retention_days=7)
    assert deleted == 1
    remaining_dates = {
        row["date"]
        for row in conn.execute(
            "SELECT date FROM intraday_point WHERE user_id = ?", (user_id,)
        ).fetchall()
    }
    assert remaining_dates == {keep_day}
    ledger_dates = {
        row["date"]
        for row in conn.execute(
            "SELECT date FROM intraday_day WHERE user_id = ?", (user_id,)
        ).fetchall()
    }
    assert ledger_dates == {keep_day}


def test_prune_scopes_to_the_given_user(conn):
    user_a = auth.create_user(conn, "a", "pw123456")
    user_b = auth.create_user(conn, "b", "pw123456")
    old_day = _iso_today(-10)
    for uid in (user_a, user_b):
        conn.execute(
            "INSERT INTO intraday_point (user_id, date, series, offset_seconds, value)"
            " VALUES (?, ?, 'heart_rate', 0, 50)",
            (uid, old_day),
        )
    intraday.prune(conn, user_a, retention_days=7)
    survivors = conn.execute("SELECT user_id FROM intraday_point").fetchall()
    assert {row["user_id"] for row in survivors} == {user_b}


class FakeFullClient(FakeIntradayClient):
    """Adds the daily-tier methods sync_user calls so it can run end to end."""

    def get_stats_and_body(self, cdate):
        return {"totalSteps": 100}

    def get_sleep_data(self, cdate):
        return {}

    def get_training_readiness(self, cdate):
        return []

    def get_hrv_data(self, cdate):
        return {}

    def get_max_metrics(self, cdate):
        return []

    def get_activities_by_date(self, start, end):
        return []

    def get_body_composition(self, start, end=None):
        return {"dateWeightList": []}

    def get_endurance_score(self, start, end=None):
        return None

    def get_hill_score(self, start, end=None):
        return None

    def get_running_tolerance(self, start, end=None):
        return None

    def get_race_predictions(self):
        return None

    def get_training_status(self, cdate):
        return None

    def get_fitnessage_data(self, cdate):
        return None

    def get_cycling_ftp(self):
        return None

    def get_lactate_threshold(self, latest=True):
        return None

    def get_user_profile(self):
        return {}

    def get_gear(self, profile_id):
        return []


def test_sync_user_reports_intraday_days_and_prunes(conn, settings):
    user_id = _user(conn)
    result = sync.sync_user(conn, settings, user_id, days=3, client=FakeFullClient())
    assert result.intraday == 3
    # Seed one stale row, then confirm the next sync_user prunes it.
    old_day = _iso_today(-30)
    conn.execute(
        "INSERT INTO intraday_point (user_id, date, series, offset_seconds, value)"
        " VALUES (?, ?, 'heart_rate', 0, 50)",
        (user_id, old_day),
    )
    sync.sync_user(conn, settings, user_id, days=1, client=FakeFullClient())
    stale = conn.execute(
        "SELECT COUNT(*) AS c FROM intraday_point WHERE user_id = ? AND date = ?",
        (user_id, old_day),
    ).fetchone()["c"]
    assert stale == 0
