import random

import pytest

from garmin_dashboard import auth, journal
from garmin_dashboard.coach import snapshot, tools
from garmin_dashboard.user_data import UserData
from tests import seed
from tests.clock import NOW, TODAY

pytestmark = pytest.mark.usefixtures("pinned_today")


@pytest.fixture
def data(conn):
    return UserData(conn, auth.create_user(conn, "ann", "pw123456"), NOW)


def _save(data, offset, **entry):
    return journal.save(data, seed.day(offset), journal.EntryIn(**entry))


def _hrv(data, offset, value):
    seed.put(
        data.conn,
        "performance_daily",
        data.user_id,
        date=seed.day(offset),
        hrv_last_night_avg=value,
    )


def test_tags_are_normalised_so_evidence_is_not_split(data):
    entry = _save(data, 0, tags=["  Late   Meal", "late meal", "Alcohol"])
    assert entry.tags == ["alcohol", "late meal"]


def test_a_save_changes_only_the_fields_it_was_given(data):
    """The dashboard card has no note field. It must not erase the note."""
    _save(data, 0, mood=4, note="good", tags=["nap"])
    _save(data, 0, tags=["travel"])
    [entry] = journal.entries(data, seed.day(7), seed.day(0))
    assert (entry.mood, entry.note, entry.tags) == (4, "good", ["travel"])
    _save(data, 0, mood=None)
    [entry] = journal.entries(data, seed.day(7), seed.day(0))
    assert (entry.mood, entry.note) == (None, "good")


def test_a_day_left_with_nothing_in_it_is_removed(data):
    _save(data, 0, mood=4, tags=["nap"])
    _save(data, 0, mood=None, tags=[], note="   ")
    assert journal.entries(data, seed.day(7), seed.day(0)) == []


def test_a_tag_is_compared_with_the_next_morning(data):
    """Drinking on odd days, low HRV on the mornings after."""
    for offset in range(1, 21):
        tags = ["alcohol"] if offset % 2 else ["stretching"]
        _save(data, offset, tags=tags)
        _hrv(data, offset - 1, (40 if offset % 2 else 60) + offset % 3)
    by_tag = {i.tag: i for i in journal.impact(data)}
    [effect] = by_tag["alcohol"].effects
    assert effect.metric == "hrv_last_night"
    assert (effect.with_tag, effect.without_tag) == (41.0, 61.1)
    assert (effect.verdict, effect.days_with, effect.days_without) == ("worse", 10, 10)
    assert by_tag["stretching"].effects[0].verdict == "better"


def test_a_difference_within_the_noise_is_unclear(data):
    for offset in range(1, 21):
        _save(data, offset, mood=3, tags=["nap"] if offset % 2 else [])
        _hrv(data, offset - 1, 50 + (offset * 7) % 11)
    [impact] = journal.impact(data)
    assert impact.effects[0].verdict == "unclear"


def test_a_dozen_random_tags_do_not_produce_findings(data):
    """Sixty comparisons at the usual 1 in 20 would make about three of these
    look real by luck."""
    rng = random.Random(7)
    for offset in range(1, 61):
        _save(
            data,
            offset,
            mood=3,
            tags=[f"t{n}" for n in range(12) if rng.random() < 0.2],
        )
        seed.put(
            data.conn,
            "performance_daily",
            data.user_id,
            date=seed.day(offset - 1),
            hrv_last_night_avg=round(rng.gauss(50, 5)),
            readiness_score=round(rng.gauss(70, 10)),
        )
        seed.put(
            data.conn,
            "sleep",
            data.user_id,
            date=seed.day(offset - 1),
            sleep_score=round(rng.gauss(80, 6)),
            total_seconds=round(rng.gauss(27000, 2000)),
        )
    effects = [e for i in journal.impact(data) for e in i.effects]
    assert len(effects) > 40
    assert {e.verdict for e in effects} == {"unclear"}


def test_the_t_distribution_matches_published_tables():
    for df, five_percent, one_percent in (
        (1, 12.706, 63.657),
        (4, 2.776, 4.604),
        (5, 2.571, 4.032),
        (30, 2.042, 2.750),
    ):
        assert journal._two_sided_p(five_percent, df) == pytest.approx(0.05, abs=1e-4)
        assert journal._two_sided_p(-one_percent, df) == pytest.approx(0.01, abs=1e-4)


def test_days_without_an_entry_are_not_evidence(data):
    for offset in range(1, 7):
        _save(data, offset, tags=["alcohol"])
    for offset in range(40):
        _hrv(data, offset, 50 + offset % 4)
    [impact] = journal.impact(data)
    assert (impact.days, impact.effects) == (6, [])


def test_your_own_tags_come_first(data):
    _save(data, 0, tags=["choir practice", "nap"])
    _save(data, 1, tags=["choir practice"])
    choices = journal.tag_choices(data)
    assert choices[:2] == ["choir practice", "nap"]
    assert choices.count("nap") == 1


def test_the_coach_sees_tags_but_never_notes(data):
    _save(data, 1, note="argued with my boss", tags=["stressful day"])
    text = snapshot.build_snapshot(data)
    assert f"{seed.day(1)} stressful day" in text
    assert "argued" not in text
    result = tools._tool_get_journal_impact(tools.ToolContext(data), {})
    assert "argued" not in result


def _signed_in(client):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    return client


def test_routes_need_a_session(client):
    assert client.get("/api/journal").status_code == 401
    assert client.get("/api/journal/impact").status_code == 401
    assert client.patch(f"/api/journal/{TODAY}", json={}).status_code == 401


def test_a_saved_day_comes_back_and_stays_mine(client, data):
    _save(data, 0, note="ann's secret", tags=["sick"])
    _signed_in(client).patch(
        f"/api/journal/{TODAY}", json={"mood": 5, "tags": ["sauna"], "note": "hi"}
    )
    [entry] = client.get("/api/journal").json()["entries"]
    assert entry == {"date": f"{TODAY}", "mood": 5, "note": "hi", "tags": ["sauna"]}
    assert client.get("/api/journal").json()["tag_choices"][0] == "sauna"
    assert [t["tag"] for t in client.get("/api/journal/impact").json()["tags"]] == [
        "sauna"
    ]


@pytest.mark.parametrize("day", ["2026-08-13", "2026-02-31", "today"])
def test_only_days_that_have_happened(client, day):
    assert _signed_in(client).patch(f"/api/journal/{day}", json={}).status_code == 422


@pytest.mark.parametrize(
    "entry", [{"mood": 6}, {"tags": ["  "]}, {"tags": ["x" * 31]}, {"tag": ["nap"]}]
)
def test_bad_entries_are_rejected(client, entry):
    response = _signed_in(client).patch(f"/api/journal/{TODAY}", json=entry)
    assert response.status_code == 422
