"""Per-day performance tier. Payload shapes match the live Garmin responses
probed on 2026-07-26 against both accounts."""

import pytest

from garmin_dashboard import auth, sync


class FakePerfClient:
    """Per-day Garmin payloads, with per-endpoint failure injection.

    `vo2_dates` is the subset of dates where get_max_metrics returns a reading.
    Garmin only recomputes VO2 max after a qualifying outdoor GPS activity with
    heart rate, so most dates are genuinely empty.
    """

    def __init__(
        self,
        vo2_dates: set[str] | None = None,
        fail_endpoints: set[str] | None = None,
    ):
        self.vo2_dates = vo2_dates
        self.fail_endpoints = fail_endpoints or set()
        self.calls: list[tuple[str, str]] = []

    def _check(self, name: str, day: str):
        self.calls.append((name, day))
        if name in self.fail_endpoints:
            raise RuntimeError(f"{name} returned 500")

    def get_stats_and_body(self, cdate):
        self._check("get_stats_and_body", cdate)
        return {
            "totalSteps": 12384,
            "dailyStepGoal": 10000,
            "restingHeartRate": 52,
            "bodyBatteryMostRecentValue": 68,
            "moderateIntensityMinutes": 32,
            "vigorousIntensityMinutes": 41,
            "intensityMinutesGoal": 150,
        }

    def get_sleep_data(self, cdate):
        self._check("get_sleep_data", cdate)
        return {
            "dailySleepDTO": {
                "sleepTimeSeconds": 27720,
                "sleepScores": {"overall": {"value": 84}},
            },
            "restingHeartRate": 52,
        }

    def get_body_composition(self, startdate, enddate=None):
        self._check("get_body_composition", startdate)
        return {"dateWeightList": []}

    def get_training_readiness(self, cdate):
        self._check("get_training_readiness", cdate)
        return [
            {
                "calendarDate": cdate,
                "score": 75,
                "level": "HIGH",
                "feedbackShort": "WELL_RECOVERED",
                "sleepScore": 78,
                "recoveryTime": 1,
                "acuteLoad": 464,
            }
        ]

    def get_hrv_data(self, cdate):
        self._check("get_hrv_data", cdate)
        return {
            "hrvSummary": {
                "calendarDate": cdate,
                "weeklyAvg": 37,
                "lastNightAvg": 42,
                "lastNight5MinHigh": 68,
                "status": "BALANCED",
            }
        }

    def get_max_metrics(self, cdate):
        self._check("get_max_metrics", cdate)
        if self.vo2_dates is not None and cdate not in self.vo2_dates:
            return []
        return [
            {
                "generic": {
                    "calendarDate": cdate,
                    "vo2MaxPreciseValue": 44.5,
                    "vo2MaxValue": 45.0,
                }
            }
        ]


def test_per_day_sync_writes_readiness_hrv_and_intensity_minutes(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(conn, settings, user_id, days=2, client=FakePerfClient())

    rows = conn.execute(
        "SELECT * FROM performance_daily WHERE user_id = ? ORDER BY date", (user_id,)
    ).fetchall()
    assert len(rows) == 2
    assert rows[0]["readiness_score"] == 75
    assert rows[0]["readiness_level"] == "HIGH"
    assert rows[0]["readiness_feedback"] == "WELL_RECOVERED"
    assert rows[0]["hrv_last_night_avg"] == 42
    assert rows[0]["hrv_status"] == "BALANCED"
    # Intensity minutes come from the stats_and_body payload already fetched,
    # not from a separate get_intensity_minutes_data call. Verified identical
    # across 20 day/user pairs on 2026-07-26.
    assert rows[0]["moderate_intensity_minutes"] == 32
    assert rows[0]["vigorous_intensity_minutes"] == 41


def test_intensity_minutes_endpoint_is_never_called(conn, settings):
    """get_intensity_minutes_data duplicates fields stats_and_body already
    returns. Calling it would cost 365 extra requests per backfill for
    identical data."""
    client = FakePerfClient()
    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(conn, settings, user_id, days=3, client=client)

    assert not any(name == "get_intensity_minutes_data" for name, _ in client.calls)
    assert not hasattr(client, "get_intensity_minutes_data")


def test_vo2_max_is_not_carried_forward_across_dates_without_a_reading(conn, settings):
    """Garmin recomputes VO2 max only after a qualifying outdoor activity.
    Filling the gaps with the last known value would turn a sparse measurement
    series into a staircase implying readings that never happened."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    days = sync.dates_to_sync(5)
    client = FakePerfClient(vo2_dates={days[0], days[4]})
    sync.sync_user(conn, settings, user_id, days=5, client=client)

    values = {
        row["date"]: row["vo2_max"]
        for row in conn.execute(
            "SELECT date, vo2_max FROM performance_daily WHERE user_id = ?", (user_id,)
        ).fetchall()
    }
    assert values[days[0]] == pytest.approx(44.5)
    assert values[days[4]] == pytest.approx(44.5)
    for day in days[1:4]:
        assert values[day] is None, f"{day} should have no VO2 max reading"


def test_vo2_max_stores_the_precise_value_not_the_rounded_one(conn, settings):
    """vo2MaxValue rounds 44.5 to 45.0, hiding most real movement in a metric
    that changes by tenths."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(conn, settings, user_id, days=1, client=FakePerfClient())
    value = conn.execute(
        "SELECT vo2_max FROM performance_daily WHERE user_id = ?", (user_id,)
    ).fetchone()["vo2_max"]
    assert value == pytest.approx(44.5)


@pytest.mark.parametrize(
    "payload",
    [
        {"generic": {"vo2MaxPreciseValue": 44.5}},  # the annotated -> dict shape
        [None],
        ["unexpected"],
        [{"generic": None}],
        {},
    ],
    ids=["dict", "list-of-none", "list-of-str", "generic-null", "empty-dict"],
)
def test_a_malformed_max_metrics_payload_still_writes_the_days_other_metrics(
    conn, settings, payload
):
    """garminconnect annotates get_max_metrics -> dict but the live payload is a
    list, so neither shape can be trusted. A dict raises KeyError: 0 and a
    [None] raises AttributeError — both after guarded() has returned, so the
    per-day handler in sync_user swallows them and the user loses that day's
    readiness, HRV, and intensity minutes as well as the VO2 max."""

    class MalformedMetricsClient(FakePerfClient):
        def get_max_metrics(self, cdate):
            self._check("get_max_metrics", cdate)
            return payload

    user_id = auth.create_user(conn, "alice", "pw123456")
    result = sync.sync_user(
        conn, settings, user_id, days=2, client=MalformedMetricsClient()
    )

    assert result.error is None
    rows = conn.execute(
        "SELECT * FROM performance_daily WHERE user_id = ?", (user_id,)
    ).fetchall()
    assert len(rows) == 2, "the malformed payload cost the day its whole perf row"
    assert rows[0]["readiness_score"] == 75
    assert rows[0]["hrv_status"] == "BALANCED"
    assert rows[0]["moderate_intensity_minutes"] == 32
    # Unparseable means "no reading", never a guessed value.
    assert rows[0]["vo2_max"] is None


def test_one_failing_endpoint_does_not_cost_the_day_its_other_metrics(conn, settings):
    """Per-endpoint isolation. Before this, an HRV 500 aborted the whole day
    and the user silently lost their step count."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    client = FakePerfClient(fail_endpoints={"get_hrv_data"})
    result = sync.sync_user(conn, settings, user_id, days=2, client=client)

    assert result.days == 2
    steps = conn.execute(
        "SELECT steps FROM daily_summary WHERE user_id = ?", (user_id,)
    ).fetchone()["steps"]
    assert steps == 12384

    perf = conn.execute(
        "SELECT * FROM performance_daily WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert perf["readiness_score"] == 75
    assert perf["hrv_last_night_avg"] is None


def test_a_user_with_no_vo2_max_at_all_syncs_cleanly(conn, settings):
    """One of the two live accounts is in exactly this state — indoor training
    only, so Garmin has never computed a VO2 max. It must not error."""
    user_id = auth.create_user(conn, "indoor", "pw123456")
    result = sync.sync_user(
        conn, settings, user_id, days=3, client=FakePerfClient(vo2_dates=set())
    )

    assert result.error is None
    assert result.days == 3
    rows = conn.execute(
        "SELECT vo2_max FROM performance_daily WHERE user_id = ?", (user_id,)
    ).fetchall()
    assert len(rows) == 3
    assert all(row["vo2_max"] is None for row in rows)


def test_repeated_sync_updates_performance_rows_without_duplicating(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(conn, settings, user_id, days=3, client=FakePerfClient())
    sync.sync_user(conn, settings, user_id, days=3, client=FakePerfClient())
    count = conn.execute(
        "SELECT COUNT(*) AS c FROM performance_daily WHERE user_id = ?", (user_id,)
    ).fetchone()["c"]
    assert count == 3
