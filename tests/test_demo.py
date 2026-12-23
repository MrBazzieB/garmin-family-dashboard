"""The demo family goes through the real sync, so these also exercise the whole
pipeline on months of plausible data."""

import typing

import pytest

from garmin_dashboard import auth, demo, insights, journal, windows
from garmin_dashboard.sync.source import GarminSource
from garmin_dashboard.user_data import UserData
from tests.clock import NOW, TODAY
from tests.test_sync_source import _call_shape


@pytest.fixture
def seeded(conn, settings, monkeypatch):
    monkeypatch.setattr(windows, "now", lambda: NOW)
    monkeypatch.setattr(demo, "HISTORY_DAYS", 120)
    settings.garmin_source = lambda user_id: demo.source_for(conn, user_id)
    demo.seed(conn, settings)
    return settings


@pytest.mark.parametrize("person", demo.PEOPLE, ids=lambda p: p.username)
def test_the_demo_answers_every_endpoint(person):
    source = demo.DemoGarmin(person, TODAY)
    activity_id = next(iter(source._activities))
    for name in typing.get_protocol_members(GarminSource):
        args, kwargs = _call_shape(name)
        if name.startswith("get_activity_"):
            args[0] = activity_id
        if name == "get_gear_stats":
            args = [source._gear()[0]["uuid"]]
        getattr(source, name)(*args, **kwargs)


def test_everyone_syncs_cleanly_and_the_pages_have_something_to_show(conn, seeded):
    for row in conn.execute("SELECT * FROM users"):
        assert (row["garmin_status"], row["last_sync_error"]) == ("ok", None)
        today = insights.today(UserData(conn, row["id"], NOW))
        assert len(today.signals) == 4
        assert today.sleep.nights == 7


def test_the_journal_finds_the_effect_the_demo_was_built_with(conn, seeded):
    alex = UserData(conn, 1, NOW)
    [alcohol] = [i for i in journal.impact(alex) if i.tag == "alcohol"]
    hrv = next(e for e in alcohol.effects if e.metric == "hrv_last_night")
    assert hrv.verdict == "worse"


def test_seeding_never_touches_a_database_in_use(conn, settings):
    auth.create_user(conn, "real", "pw123456")
    demo.seed(conn, settings)
    assert auth.user_count(conn) == 1


def test_sync_now_works_in_the_demo(client, seeded):
    client.post("/api/auth/login", json={"username": "sam", "password": demo.PASSWORD})
    client.post("/api/sync")
    assert client.get("/api/sync").json()["last_sync_error"] is None
