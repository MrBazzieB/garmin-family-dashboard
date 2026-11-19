"""Per-activity detail sync. The two invariants that matter most:
detail is fetched ONCE per activity (immutable after upload), and a total
fetch failure leaves the gate open so the activity retries next sync."""

import json

from garmin_dashboard import auth
from garmin_dashboard.sync import activity as activity_sync
from tests.garmin_fakes import FakeGarminSource

INDOOR_WEATHER = {
    "temp": None,
    "apparentTemp": None,
    "relativeHumidity": None,
    "windSpeed": None,
    "weatherTypeDTO": None,
}

STRENGTH_SETS = {
    "exerciseSets": [
        {
            "exercises": [
                {"category": "LATERAL_RAISE", "name": None, "probability": 51.56}
            ],
            "duration": 3968.289,
            "repetitionCount": 5,
            "weight": None,
            "setType": "ACTIVE",
        }
    ]
}

DETAIL_ENDPOINTS = (
    "get_activity_splits",
    "get_activity_hr_in_timezones",
    "get_activity_power_in_timezones",
    "get_activity_weather",
    "get_activity_exercise_sets",
    "get_activity_gear",
)


def _seed_activity(conn, user_id, activity_id, date="2026-07-26"):
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name)"
        " VALUES (?, ?, ?, 'running', 'Run')",
        (user_id, activity_id, date),
    )


def test_detail_lands_splits_zones_weather_and_gear(conn):
    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "23741103846")
    client = FakeGarminSource()

    count = activity_sync.sync_activity_details(conn, user_id, client)
    assert count == 1

    splits = conn.execute(
        "SELECT * FROM activity_split WHERE user_id = ? ORDER BY split_index",
        (user_id,),
    ).fetchall()
    assert len(splits) == 2
    assert splits[0]["distance_m"] == 1000.0
    assert splits[0]["avg_hr"] == 133
    assert splits[0]["avg_power"] == 276.0
    assert splits[1]["avg_power"] is None  # absent key must not become 0

    zones = conn.execute(
        "SELECT kind, COUNT(*) AS c FROM activity_zone WHERE user_id = ?"
        " GROUP BY kind ORDER BY kind",
        (user_id,),
    ).fetchall()
    assert [(z["kind"], z["c"]) for z in zones] == [("hr", 5), ("power", 2)]

    detail = conn.execute(
        "SELECT * FROM activity_detail WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert detail["weather_temp_f"] == 79
    assert detail["weather_desc"] == "Clear"
    gear = json.loads(detail["gear_json"])
    # Same gear_name() as the gear tier: customMakeModel over displayName.
    assert gear == [
        {
            "uuid": "494a889fe6534786a32504ba9391f0e7",
            "name": "Specialized Turbo Levo Expert Carbon",
        }
    ]

    stamped = conn.execute(
        "SELECT detail_synced_at FROM activities WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert stamped["detail_synced_at"] is not None


def test_detail_is_fetched_once_per_activity(conn):
    """THE gate. Without it every historical activity re-fetches 6 endpoints
    on every daily sync — 394 activities × 6 calls, every morning, forever."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "23741103846")

    first = FakeGarminSource()
    activity_sync.sync_activity_details(conn, user_id, first)
    assert len(first.calls) == 6

    second = FakeGarminSource()
    count = activity_sync.sync_activity_details(conn, user_id, second)
    assert count == 0
    assert second.calls == []


def test_total_failure_leaves_the_gate_open_for_retry(conn):
    """If Garmin was down for the whole fetch, stamping detail_synced_at
    would permanently skip the activity — it would never get detail."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "23741103846")

    activity_sync.sync_activity_details(
        conn, user_id, FakeGarminSource(fail=DETAIL_ENDPOINTS)
    )
    row = conn.execute(
        "SELECT detail_synced_at FROM activities WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert row["detail_synced_at"] is None

    # Garmin recovers; the same activity is picked up again.
    count = activity_sync.sync_activity_details(conn, user_id, FakeGarminSource())
    assert count == 1


def test_one_failing_endpoint_does_not_cost_the_rest(conn):
    """Per-endpoint isolation, same rule as the daily tier: weather failing
    must not cost the activity its splits and zones."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "23741103846")

    activity_sync.sync_activity_details(
        conn, user_id, FakeGarminSource(fail={"get_activity_weather"})
    )
    assert conn.execute("SELECT COUNT(*) AS c FROM activity_split").fetchone()["c"] == 2
    detail = conn.execute("SELECT * FROM activity_detail").fetchone()
    assert detail["weather_temp_f"] is None
    assert detail["gear_json"] is not None
    stamped = conn.execute(
        "SELECT detail_synced_at FROM activities WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert stamped["detail_synced_at"] is not None


def test_indoor_activity_writes_no_weather_and_empty_sections(conn):
    """All-null weather, empty power zones, null exerciseSets, [] gear —
    the NORMAL state for an indoor activity, not an error."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "23764593378")
    client = FakeGarminSource(
        {
            "get_activity_weather": INDOOR_WEATHER,
            "get_activity_power_in_timezones": [],
            "get_activity_gear": [],
        }
    )

    count = activity_sync.sync_activity_details(conn, user_id, client)
    assert count == 1
    detail = conn.execute("SELECT * FROM activity_detail").fetchone()
    assert detail["weather_temp_f"] is None
    assert detail["weather_desc"] is None
    assert detail["gear_json"] is None
    power = conn.execute(
        "SELECT COUNT(*) AS c FROM activity_zone WHERE kind = 'power'"
    ).fetchone()
    assert power["c"] == 0


def test_strength_sets_are_stored(conn):
    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "23666332417")
    client = FakeGarminSource({"get_activity_exercise_sets": STRENGTH_SETS})

    activity_sync.sync_activity_details(conn, user_id, client)
    detail = conn.execute("SELECT * FROM activity_detail").fetchone()
    sets = json.loads(detail["exercise_sets_json"])
    assert sets[0]["repetitionCount"] == 5
    assert sets[0]["exercises"][0]["category"] == "LATERAL_RAISE"


def test_detail_sync_processes_newest_first(conn):
    """394 already-synced activities backfill on the first run after M9
    ships. Newest-first means the activities the user actually opens get
    their detail soonest if that long run is interrupted."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "old", date="2026-06-01")
    _seed_activity(conn, user_id, "new", date="2026-07-28")
    client = FakeGarminSource()

    activity_sync.sync_activity_details(conn, user_id, client)
    assert client.calls[0].args == ("new",)


def test_sync_user_reports_detail_count(conn, settings):
    """sync_user must orchestrate detail sync and surface the count, so the
    CLI can print it (verify the surface, not just the function beneath)."""
    from garmin_dashboard import sync

    user_id = auth.create_user(conn, "alice", "pw123456")
    result = sync.sync_user(conn, settings, user_id, days=2, client=FakeGarminSource())
    assert result.details == 1  # the fake returns one activity


def test_a_failed_activity_list_still_syncs_detail_and_the_rest(conn, settings):
    """get_activities_by_date is guarded like every other endpoint: its
    failure costs the window's new activities, not the sync."""
    from garmin_dashboard import sync

    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "23741103846")
    client = FakeGarminSource(fail={"get_activities_by_date"})

    result = sync.sync_user(conn, settings, user_id, days=2, client=client)
    assert result.error is None
    assert result.activities == 0
    assert result.details == 1
    assert result.days == 2
