"""Races sync: replace-all mirror of /calendar-service/events. The endpoint
has no named getter in garminconnect 0.3.6, so the step goes through the
library's public connectapi() passthrough (verified live 2026-08-01)."""

import sqlite3

import pytest

from garmin_dashboard import auth
from garmin_dashboard.sync import races
from tests.garmin_fakes import FakeGarminSource


def _event(event_id=28079597, **over):
    base = {
        "id": event_id,
        "eventName": "HYROX",
        "date": "2026-08-15",
        "location": "Cape Town",
        "eventType": "other",
        "completionTarget": {"value": 8.0, "unit": "kilometer"},
    }
    base.update(over)
    return base


def _calendar(payload):
    """A source whose calendar-service passthrough answers `payload`."""
    return FakeGarminSource({"connectapi": payload})


def _rows(conn, user_id):
    return conn.execute(
        "SELECT * FROM race_events WHERE user_id = ? ORDER BY date", (user_id,)
    ).fetchall()


def test_sync_races_writes_the_upcoming_list(conn):
    uid = auth.create_user(conn, "a", "pw123456")
    client = _calendar([_event(), _event(2, eventName="Two Oceans", date="2027-04-04")])

    count = races.sync_races(conn, uid, client)

    assert count == 2
    assert client.calls_to("connectapi") == [("/calendar-service/events",)]
    rows = _rows(conn, uid)
    assert [r["name"] for r in rows] == ["HYROX", "Two Oceans"]
    assert rows[0]["date"] == "2026-08-15"
    assert rows[0]["location"] == "Cape Town"
    assert rows[0]["target_value"] == 8.0
    assert rows[0]["target_unit"] == "kilometer"


def test_sync_races_replaces_rather_than_accumulates(conn):
    """A race cancelled (or passed into history) upstream must disappear
    locally — mirroring the current list is the contract."""
    uid = auth.create_user(conn, "a", "pw123456")
    races.sync_races(conn, uid, _calendar([_event(), _event(2, eventName="Gone")]))
    races.sync_races(conn, uid, _calendar([_event()]))

    rows = _rows(conn, uid)
    assert [r["name"] for r in rows] == ["HYROX"]


def test_failed_fetch_keeps_the_previous_list(conn):
    """Per-user error isolation: a Garmin hiccup must not wipe the card."""
    uid = auth.create_user(conn, "a", "pw123456")
    races.sync_races(conn, uid, _calendar([_event()]))
    count = races.sync_races(conn, uid, FakeGarminSource(fail={"connectapi"}))

    assert count == 0
    assert [r["name"] for r in _rows(conn, uid)] == ["HYROX"]


def test_empty_list_clears_the_previous_list(conn):
    """[] is a real answer (no upcoming races), distinct from a failure."""
    uid = auth.create_user(conn, "a", "pw123456")
    races.sync_races(conn, uid, _calendar([_event()]))
    races.sync_races(conn, uid, _calendar([]))

    assert _rows(conn, uid) == []


def test_non_list_payload_keeps_the_previous_list(conn):
    uid = auth.create_user(conn, "a", "pw123456")
    races.sync_races(conn, uid, _calendar([_event()]))
    count = races.sync_races(conn, uid, _calendar({"error": "maintenance"}))

    assert count == 0
    assert [r["name"] for r in _rows(conn, uid)] == ["HYROX"]


def test_malformed_events_are_skipped_not_fatal(conn):
    """Trust no shape: one bad event must not cost the user the rest."""
    uid = auth.create_user(conn, "a", "pw123456")
    payload = [
        _event(),
        "not a dict",
        _event(3, eventName=None),  # no name
        _event(4, date="August 15th"),  # unparseable date
        {"id": None, "eventName": "X", "date": "2026-09-01"},  # no id
        _event(5, eventName="No Target", date="2026-09-05", completionTarget=None),
        _event(
            6,
            eventName="Weird Target",
            date="2026-09-06",
            completionTarget={"value": "8k"},
        ),
    ]
    count = races.sync_races(conn, uid, _calendar(payload))

    rows = _rows(conn, uid)
    assert count == 3
    assert [r["name"] for r in rows] == ["HYROX", "No Target", "Weird Target"]
    assert rows[1]["target_value"] is None
    assert rows[2]["target_value"] is None


def test_all_malformed_payload_keeps_the_previous_list(conn):
    """If every event in a non-empty payload fails parsing, the previous list
    must survive — the call is indistinguishable from a schema change, not from
    Garmin confirming 'no races'."""
    uid = auth.create_user(conn, "a", "pw123456")
    races.sync_races(conn, uid, _calendar([_event()]))
    # All three events are malformed: no id, no name, and bad date.
    count = races.sync_races(
        conn,
        uid,
        _calendar(
            [
                {"id": None, "eventName": "X", "date": "2026-09-01"},  # no valid id
                {"id": 2, "eventName": None, "date": "2026-09-02"},  # no name
                _event(3, date="not-a-date"),  # bad date
            ]
        ),
    )

    assert count == 0
    assert [r["name"] for r in _rows(conn, uid)] == ["HYROX"]


def test_a_failed_replace_rolls_back_to_the_previous_list(conn):
    """Delete + insert is one transaction: a write that fails partway (here a
    duplicate event id hitting the primary key) must not leave the user with
    an empty or half-written list."""
    uid = auth.create_user(conn, "a", "pw123456")
    races.sync_races(conn, uid, _calendar([_event()]))

    with pytest.raises(sqlite3.IntegrityError):
        races.sync_races(conn, uid, _calendar([_event(7), _event(7)]))

    assert [r["event_id"] for r in _rows(conn, uid)] == [28079597]
    assert not conn.in_transaction


def test_sync_races_only_touches_the_given_user(conn):
    """The privacy invariant applied to the replace-all DELETE."""
    a = auth.create_user(conn, "a", "pw123456")
    b = auth.create_user(conn, "b", "pw123456")
    races.sync_races(conn, a, _calendar([_event(eventName="A's race")]))
    races.sync_races(conn, b, _calendar([_event(2, eventName="B's race")]))
    races.sync_races(conn, a, _calendar([]))

    assert _rows(conn, a) == []
    assert [r["name"] for r in _rows(conn, b)] == ["B's race"]


def test_sync_user_runs_the_races_step(conn, settings, monkeypatch):
    """sync_user must actually call the step — and a bug in it must not
    poison the rest of the sync (per-step isolation), though it is reported."""
    from garmin_dashboard import sync as sync_mod

    uid = auth.create_user(conn, "a", "pw123456")
    calls = []

    def fake_sync_races(conn_, user_id, client):
        calls.append(user_id)
        raise RuntimeError("races blew up")

    monkeypatch.setattr(sync_mod.races, "sync_races", fake_sync_races)
    result = sync_mod.sync_user(conn, settings, uid, days=1, client=FakeGarminSource())

    assert calls == [uid]
    assert result.error == "race sync failed: RuntimeError: races blew up"
    assert result.days == 1
