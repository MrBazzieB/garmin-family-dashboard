import json

import pytest

from garmin_dashboard import auth, sports
from tests import seed

pytestmark = pytest.mark.usefixtures("pinned_today")

TYPES = {
    "running": "run",
    "treadmill_running": "run",
    "trail_running": "run",
    "cycling": "ride",
    "road_biking": "ride",
    "bmx": "ride",
    "e_bike_mountain": "ride",
    "lap_swimming": "swim",
    "open_water_swimming": "swim",
    "walking": "walk",
    "hiking": "hike",
    "strength_training": "strength",
    "yoga": "other",
    "motorcycling": "other",
    None: "other",
}


def test_sql_and_python_agree_on_every_sport(conn):
    for activity_type, sport in TYPES.items():
        assert sports.sport_of(activity_type) == sport, activity_type
        row = conn.execute(
            f"SELECT {sports.sql_case('t')} AS s FROM (SELECT ? AS t)", (activity_type,)
        ).fetchone()
        assert row["s"] == sport, activity_type


@pytest.fixture
def me(client):
    response = client.post(
        "/api/setup/account", json={"username": "me", "password": "pw123456"}
    )
    return response.json()["id"]


def _ids(client, query="") -> list[str]:
    response = client.get(f"/api/activities{query}")
    assert response.status_code == 200, response.text
    return [a["activity_id"] for a in response.json()["activities"]]


def test_the_log_needs_a_session(client):
    assert client.get("/api/activities").status_code == 401


def test_filters_sorting_paging_and_totals(client, conn, me):
    seed.activity(conn, me, "a", 1, distance_m=5000, duration_seconds=1500)
    seed.activity(conn, me, "b", 2, distance_m=9000, name="Beach 100% run")
    seed.activity(conn, me, "c", 3, activity_type="cycling", distance_m=40000)
    seed.activity(conn, me, "d", 40, distance_m=7000)
    assert _ids(client) == ["a", "b", "c", "d"]
    assert _ids(client, "?sport=run") == ["a", "b", "d"]
    assert _ids(client, "?q=BEACH") == ["b"]
    assert _ids(client, "?q=100%25") == ["b"]
    assert _ids(client, "?q=%25") == ["b"], "a percent sign is not a wildcard"
    assert _ids(client, f"?start={seed.day(3)}&end={seed.day(2)}") == ["b", "c"]
    assert _ids(client, "?sort=farthest") == ["c", "b", "d", "a"]
    assert _ids(client, "?limit=2&offset=1") == ["b", "c"]
    body = client.get("/api/activities?sport=run&limit=1").json()
    assert body["totals"]["count"] == 3
    assert body["totals"]["distance_m"] == 21000
    assert body["sports"] == ["run", "ride"]


def test_the_log_shows_only_mine(client, conn, me):
    other = auth.create_user(conn, "other", "pw123456")
    seed.activity(conn, other, "theirs")
    body = client.get("/api/activities").json()
    assert body["activities"] == [] and body["sports"] == []
    assert body["totals"]["count"] == 0


def test_bad_query_values_are_rejected(client, me):
    for query in ("?sport=chess", "?sort=random", "?start=yesterday", "?limit=0"):
        assert client.get(f"/api/activities{query}").status_code == 422, query


def test_an_activity_is_compared_with_others_like_it(client, conn, me):
    seed.activity(conn, me, "this", 5, distance_m=10000)
    seed.activity(conn, me, "near", 1, distance_m=10900, activity_type="trail_running")
    seed.activity(conn, me, "far", 2, distance_m=14000)
    seed.activity(conn, me, "ride", 3, distance_m=10000, activity_type="cycling")
    seed.activity(conn, me, "nospeed", 4, distance_m=10000, avg_speed_mps=None)
    body = client.get("/api/activities/this").json()
    assert [a["activity_id"] for a in body["similar"]] == ["this", "near"]
    assert body["sport"] == "run"
    assert client.get("/api/activities/far").json()["similar"] == []


def test_an_old_activity_stays_in_its_own_comparison(client, conn, me):
    for offset in range(25):
        seed.activity(conn, me, f"n{offset}", offset)
    seed.activity(conn, me, "old", 300)
    similar = client.get("/api/activities/old").json()["similar"]
    assert len(similar) == 20
    assert similar[0]["activity_id"] == "old"


def test_the_track_is_served_when_there_is_one(client, conn, me):
    seed.activity(conn, me, "a")
    assert client.get("/api/activities/a").json()["track"] is None
    seed.put(conn, "activity_track", me, activity_id="a", track_json="{}")
    assert client.get("/api/activities/a").json()["track"] is None
    track = {"seconds": [0, 5], "heart_rate": [90, None]}
    conn.execute("UPDATE activity_track SET track_json = ?", (json.dumps(track),))
    served = client.get("/api/activities/a").json()["track"]
    assert served["heart_rate"] == [90, None]
    assert served["lat"] is None
