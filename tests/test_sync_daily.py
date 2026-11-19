"""Per-day performance tier. Payload shapes match the live Garmin responses
probed on 2026-07-26 against both accounts."""

import pytest

from garmin_dashboard import auth, sync
from tests.garmin_fakes import TODAY, FakeGarminSource, max_metrics


def _vo2_on(dates: set[str]):
    """get_max_metrics with a reading only on `dates`. Garmin recomputes VO2
    max only after a qualifying outdoor GPS activity with heart rate, so most
    dates are genuinely empty."""

    def payload(cdate):
        return max_metrics(cdate) if cdate in dates else []

    return payload


def test_per_day_sync_writes_readiness_hrv_and_intensity_minutes(conn, settings):
    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(conn, settings, user_id, days=2, client=FakeGarminSource())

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
    client = FakeGarminSource()
    user_id = auth.create_user(conn, "alice", "pw123456")
    sync.sync_user(conn, settings, user_id, days=3, client=client)

    assert "get_intensity_minutes_data" not in {call.method for call in client.calls}
    assert client.unexpected == []


def test_vo2_max_is_not_carried_forward_across_dates_without_a_reading(conn, settings):
    """Garmin recomputes VO2 max only after a qualifying outdoor activity.
    Filling the gaps with the last known value would turn a sparse measurement
    series into a staircase implying readings that never happened."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    days = sync.dates_to_sync(5, TODAY)
    client = FakeGarminSource({"get_max_metrics": _vo2_on({days[0], days[4]})})
    sync.sync_user(conn, settings, user_id, days=5, client=client, today=TODAY)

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
    sync.sync_user(conn, settings, user_id, days=1, client=FakeGarminSource())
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

    user_id = auth.create_user(conn, "alice", "pw123456")
    result = sync.sync_user(
        conn,
        settings,
        user_id,
        days=2,
        client=FakeGarminSource({"get_max_metrics": payload}),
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
    client = FakeGarminSource(fail={"get_hrv_data"})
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
        conn,
        settings,
        user_id,
        days=3,
        client=FakeGarminSource({"get_max_metrics": []}),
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
    sync.sync_user(conn, settings, user_id, days=3, client=FakeGarminSource())
    sync.sync_user(conn, settings, user_id, days=3, client=FakeGarminSource())
    count = conn.execute(
        "SELECT COUNT(*) AS c FROM performance_daily WHERE user_id = ?", (user_id,)
    ).fetchone()["c"]
    assert count == 3


def test_malformed_nested_payloads_cost_only_their_own_fields(conn, settings):
    """A nested field of the wrong shape used to raise out of the parser:
    the day lost its sleep and performance rows and, now that bugs are
    reported, the sync would be marked failed for Garmin's odd payload."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    client = FakeGarminSource(
        {
            "get_sleep_data": {"dailySleepDTO": [{"sleepTimeSeconds": 27720}]},
            "get_hrv_data": {"hrvSummary": "BALANCED"},
        }
    )
    result = sync.sync_user(conn, settings, user_id, days=2, client=client)

    assert result.error is None
    assert result.days == 2
    perf = conn.execute(
        "SELECT * FROM performance_daily WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert perf["readiness_score"] == 75
    assert perf["hrv_status"] is None
    sleep_rows = conn.execute(
        "SELECT COUNT(*) AS c FROM sleep WHERE user_id = ?", (user_id,)
    ).fetchone()["c"]
    assert sleep_rows == 0
