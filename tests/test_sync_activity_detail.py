"""Per-activity detail sync. The two invariants that matter most:
detail is fetched ONCE per activity (immutable after upload), and a total
fetch failure leaves the gate open so the activity retries next sync."""

import json

from garmin_dashboard import auth
from garmin_dashboard.sync import activity as activity_sync

RUN_SPLITS = {
    "activityId": 23741103846,
    "lapDTOs": [
        {
            "lapIndex": 1,
            "distance": 1000.0,
            "duration": 405.131,
            "movingDuration": 395.0,
            "elevationGain": 12.0,
            "elevationLoss": 4.0,
            "averageSpeed": 2.468,
            "maxSpeed": 3.023,
            "averageHR": 133.0,
            "maxHR": 155.0,
            "averagePower": 276.0,
            "calories": 68.0,
        },
        {
            "lapIndex": 2,
            "distance": 1000.0,
            "duration": 357.799,
            "movingDuration": 355.0,
            "elevationGain": 1.0,
            "elevationLoss": 4.0,
            "averageSpeed": 2.795,
            "averageHR": 140.0,
            "maxHR": 158.0,
            "calories": 65.0,
        },
    ],
}

HR_ZONES = [
    {"zoneNumber": 1, "secsInZone": 48.158, "zoneLowBoundary": 97},
    {"zoneNumber": 2, "secsInZone": 133.955, "zoneLowBoundary": 116},
    {"zoneNumber": 3, "secsInZone": 1133.235, "zoneLowBoundary": 135},
    {"zoneNumber": 4, "secsInZone": 2555.035, "zoneLowBoundary": 154},
    {"zoneNumber": 5, "secsInZone": 10.99, "zoneLowBoundary": 174},
]

POWER_ZONES = [
    {"zoneNumber": 1, "secsInZone": 316.101, "zoneLowBoundary": 209},
    {"zoneNumber": 2, "secsInZone": 1079.002, "zoneLowBoundary": 260},
]

OUTDOOR_WEATHER = {
    "temp": 79,
    "apparentTemp": 79,
    "relativeHumidity": 28,
    "windSpeed": 4,
    "weatherTypeDTO": {"desc": "Clear"},
}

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

GEAR = [
    {
        "uuid": "494a889fe6534786a32504ba9391f0e7",
        "displayName": "Foxy",
        "customMakeModel": "Specialized Turbo Levo Expert Carbon",
        "gearMakeName": "Other",
        "gearModelName": "Unknown Bike",
    }
]


class FakeDetailClient:
    """Mirrors the live payload shapes probed 2026-07-29. Counts calls so the
    fetched-once test can assert zero on the second sync."""

    def __init__(self, fail_all=False, fail_endpoints=None):
        self.fail_all = fail_all
        self.fail_endpoints = fail_endpoints or set()
        self.calls: list[tuple[str, str]] = []

    def _serve(self, method, activity_id, payload):
        self.calls.append((method, str(activity_id)))
        if self.fail_all or method in self.fail_endpoints:
            raise RuntimeError("garmin 500")
        return payload

    def get_activity_splits(self, activity_id):
        return self._serve("get_activity_splits", activity_id, RUN_SPLITS)

    def get_activity_hr_in_timezones(self, activity_id):
        return self._serve("get_activity_hr_in_timezones", activity_id, HR_ZONES)

    def get_activity_power_in_timezones(self, activity_id):
        return self._serve("get_activity_power_in_timezones", activity_id, POWER_ZONES)

    def get_activity_weather(self, activity_id):
        return self._serve("get_activity_weather", activity_id, OUTDOOR_WEATHER)

    def get_activity_exercise_sets(self, activity_id):
        return self._serve(
            "get_activity_exercise_sets", activity_id, {"exerciseSets": None}
        )

    def get_activity_gear(self, activity_id):
        return self._serve("get_activity_gear", activity_id, GEAR)


def _seed_activity(conn, user_id, activity_id, date="2026-07-26"):
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name)"
        " VALUES (?, ?, ?, 'running', 'Run')",
        (user_id, activity_id, date),
    )


def test_detail_lands_splits_zones_weather_and_gear(conn):
    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "23741103846")
    client = FakeDetailClient()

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
    # Name preference matches _sync_gear: customMakeModel over displayName.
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

    first = FakeDetailClient()
    activity_sync.sync_activity_details(conn, user_id, first)
    assert len(first.calls) == 6

    second = FakeDetailClient()
    count = activity_sync.sync_activity_details(conn, user_id, second)
    assert count == 0
    assert second.calls == []


def test_total_failure_leaves_the_gate_open_for_retry(conn):
    """If Garmin was down for the whole fetch, stamping detail_synced_at
    would permanently skip the activity — it would never get detail."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "23741103846")

    activity_sync.sync_activity_details(conn, user_id, FakeDetailClient(fail_all=True))
    row = conn.execute(
        "SELECT detail_synced_at FROM activities WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert row["detail_synced_at"] is None

    # Garmin recovers; the same activity is picked up again.
    count = activity_sync.sync_activity_details(conn, user_id, FakeDetailClient())
    assert count == 1


def test_one_failing_endpoint_does_not_cost_the_rest(conn):
    """Per-endpoint isolation, same rule as the daily tier: weather failing
    must not cost the activity its splits and zones."""
    user_id = auth.create_user(conn, "alice", "pw123456")
    _seed_activity(conn, user_id, "23741103846")

    activity_sync.sync_activity_details(
        conn, user_id, FakeDetailClient(fail_endpoints={"get_activity_weather"})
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
    client = FakeDetailClient()
    client.get_activity_weather = lambda aid: INDOOR_WEATHER
    client.get_activity_power_in_timezones = lambda aid: []
    client.get_activity_gear = lambda aid: []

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
    client = FakeDetailClient()
    client.get_activity_exercise_sets = lambda aid: STRENGTH_SETS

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
    client = FakeDetailClient()

    activity_sync.sync_activity_details(conn, user_id, client)
    first_detailed = client.calls[0][1]
    assert first_detailed == "new"


def test_sync_user_reports_detail_count(conn, settings):
    """sync_user must orchestrate detail sync and surface the count, so the
    CLI can print it (verify the surface, not just the function beneath)."""
    from garmin_dashboard import sync
    from tests.test_sync import FakeGarminData

    user_id = auth.create_user(conn, "alice", "pw123456")
    client = FakeGarminData()
    detail = FakeDetailClient()
    for method in (
        "get_activity_splits",
        "get_activity_hr_in_timezones",
        "get_activity_power_in_timezones",
        "get_activity_weather",
        "get_activity_exercise_sets",
        "get_activity_gear",
    ):
        setattr(client, method, getattr(detail, method))

    result = sync.sync_user(conn, settings, user_id, days=2, client=client)
    assert result.details == 1  # FakeGarminData returns one activity
