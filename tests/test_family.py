"""Family sharing. This is the one place a user can see another's data, so the
suite is mostly about what must NOT come through."""

import json

import pytest

from garmin_dashboard import auth, family
from garmin_dashboard.api import sync as sync_api
from tests import seed
from tests.clock import TODAY

pytestmark = pytest.mark.usefixtures("pinned_today")

FAMILY = {"to_family": True}
ACCOUNT_ONLY = {"to_family": False}
CATEGORIES = ("movement", "workouts", "sleep", "recovery")


def _user(conn, name: str) -> int:
    """An account with something in every table a member card reads."""
    user_id = auth.create_user(conn, name, "pw123456", name.title())
    seed.put(
        conn,
        "daily_summary",
        user_id,
        date=seed.day(0),
        steps=7000 + user_id,
        step_goal=5000,
        resting_hr=51,
        body_battery_current=64,
    )
    seed.put(
        conn,
        "sleep",
        user_id,
        date=seed.day(0),
        total_seconds=27000,
        sleep_score=83,
    )
    seed.put(conn, "performance_daily", user_id, date=seed.day(0), readiness_score=72)
    seed.activity(conn, user_id, f"act-{user_id}", avg_hr=149, calories=333)
    return user_id


@pytest.fixture
def ann(conn):
    return _user(conn, "ann")


@pytest.fixture
def ben(conn):
    return _user(conn, "ben")


def _as(client, name: str):
    client.cookies.clear()
    response = client.post(
        "/api/auth/login", json={"username": name, "password": "pw123456"}
    )
    assert response.status_code == 200
    return client


def _pair(client):
    """Ann starts a family and Ben joins it. Nobody shares anything."""
    code = _as(client, "ann").post("/api/family/invite", json=FAMILY).json()["code"]
    assert _as(client, "ben").post("/api/family/join", json={"code": code}).is_success


def _share(client, name: str, *categories: str):
    response = _as(client, name).put(
        "/api/family/sharing", json={"categories": list(categories)}
    )
    assert response.is_success


def _member(client, viewer: str, name: str) -> dict:
    members = _as(client, viewer).get("/api/family").json()["members"]
    return next(m for m in members if m["name"] == name)


def test_every_route_needs_a_session_except_the_invite_lookup(client):
    for method, path in (
        ("get", "/api/family"),
        ("post", "/api/family/refresh"),
        ("put", "/api/family/sharing"),
        ("post", "/api/family/invite"),
        ("post", "/api/family/join"),
        ("post", "/api/family/leave"),
        ("put", "/api/family/cheers/1/x"),
        ("post", "/api/family/challenges"),
        ("put", "/api/family/challenges/1/entry"),
        ("delete", "/api/family/challenges/1"),
    ):
        assert getattr(client, method)(path).status_code == 401, path
    assert (
        client.post("/api/family/invite/lookup", json={"code": "nope"}).status_code
        == 404
    )


def test_two_accounts_on_one_server_are_not_a_family(client, ann, ben):
    body = _as(client, "ann").get("/api/family").json()
    assert body["in_family"] is False
    assert body["members"] == body["feed"] == body["challenges"] == []


def test_joining_shows_a_name_and_nothing_else(client, ann, ben):
    _pair(client)
    assert _member(client, "ann", "Ben") == {
        "user_id": ben,
        "name": "Ben",
        "is_me": False,
        "movement": None,
        "workouts": None,
        "sleep": None,
        "recovery": None,
    }
    assert _as(client, "ann").get("/api/family").json()["feed"] == []


@pytest.mark.parametrize("category", CATEGORIES)
def test_a_category_shares_only_itself(client, ann, ben, category):
    _pair(client)
    _share(client, "ben", category)
    member = _member(client, "ann", "Ben")
    shared = {c for c in CATEGORIES if member[c] is not None}
    assert shared == {category}
    feed = client.get("/api/family").json()["feed"]
    assert bool(feed) == (category == "workouts")


def test_sharing_is_one_way(client, ann, ben):
    """Ben sharing with Ann doesn't make Ann share with Ben."""
    _pair(client)
    _share(client, "ben", *CATEGORIES)
    assert _member(client, "ben", "Ann")["movement"] is None


def test_you_see_your_own_card_as_the_others_do(client, ann, ben):
    _pair(client)
    _share(client, "ann", "movement")
    mine = _member(client, "ann", "Ann")
    assert mine["is_me"] is True
    assert mine["movement"]["steps_today"] == 7000 + ann
    assert mine["sleep"] is None


def test_switching_off_takes_effect_at_once(client, ann, ben):
    _pair(client)
    _share(client, "ben", *CATEGORIES)
    _share(client, "ben")
    assert _member(client, "ann", "Ben")["movement"] is None


def test_a_shared_workout_carries_no_heart_rate_calories_or_route(client, ann, ben):
    _pair(client)
    _share(client, "ben", "workouts")
    [item] = _as(client, "ann").get("/api/family").json()["feed"]
    assert item["name"] == f"Run act-{ben}"
    assert not {"avg_hr", "calories", "track", "training_load"} & set(item)
    assert "149" not in json.dumps(item)
    # And the activity page itself stays private.
    assert client.get(f"/api/activities/act-{ben}").status_code == 404


def test_leaving_removes_you_everywhere_and_forgets_your_choices(
    client, conn, ann, ben
):
    _pair(client)
    _share(client, "ben", "workouts")
    _as(client, "ann").put(f"/api/family/cheers/{ben}/act-{ben}", json={"on": True})
    assert _as(client, "ben").post("/api/family/leave").json()["in_family"] is False
    body = _as(client, "ann").get("/api/family").json()
    assert [m["name"] for m in body["members"]] == ["Ann"]
    assert body["feed"] == []
    for table in ("family_members", "family_sharing"):
        rows = conn.execute(f"SELECT * FROM {table} WHERE user_id = ?", (ben,))
        assert rows.fetchall() == []
    assert conn.execute("SELECT * FROM family_cheers").fetchall() == []


def test_sharing_needs_a_family(client, ann):
    response = _as(client, "ann").put(
        "/api/family/sharing", json={"categories": ["movement"]}
    )
    assert response.status_code == 404


# --- invites -----------------------------------------------------------------


def test_an_invite_names_its_sender_and_works_once(client, conn, ann, ben):
    _user(conn, "cat")
    code = _as(client, "ann").post("/api/family/invite", json=FAMILY).json()["code"]
    client.cookies.clear()
    looked_up = client.post("/api/family/invite/lookup", json={"code": code})
    assert looked_up.json() == {"invited_by": "Ann", "to_family": True}
    join = {"code": code}
    assert _as(client, "ben").post("/api/family/join", json=join).status_code == 200
    assert _as(client, "cat").post("/api/family/join", json=join).status_code == 404


def test_an_invite_expires(client, conn, ann, ben, monkeypatch):
    code = _as(client, "ann").post("/api/family/invite", json=FAMILY).json()["code"]
    later = auth.now() + family.INVITE_SECONDS
    _as(client, "ben")
    monkeypatch.setattr(auth, "now", lambda: later)
    assert client.post("/api/family/join", json={"code": code}).status_code == 404


def test_a_new_invite_cancels_the_old_one(client, ann, ben):
    old = _as(client, "ann").post("/api/family/invite", json=FAMILY).json()["code"]
    client.post("/api/family/invite", json=FAMILY)
    response = _as(client, "ben").post("/api/family/join", json={"code": old})
    assert response.status_code == 404


def test_the_database_holds_no_usable_invite_code(client, conn, ann):
    code = _as(client, "ann").post("/api/family/invite", json=FAMILY).json()["code"]
    [row] = conn.execute("SELECT * FROM family_invites").fetchall()
    assert code not in tuple(row)


def test_you_must_leave_a_family_before_joining_another(client, conn, ann, ben):
    _pair(client)
    _user(conn, "cat")
    code = _as(client, "cat").post("/api/family/invite", json=FAMILY).json()["code"]
    response = _as(client, "ben").post("/api/family/join", json={"code": code})
    assert response.status_code == 409


# --- registering with an invite ----------------------------------------------


def test_invite_only_registration(client, app, conn, ann):
    app.state.settings.allow_registration = "invite"
    code = _as(client, "ann").post("/api/family/invite", json=FAMILY).json()["code"]
    client.cookies.clear()
    account = {"username": "dee", "password": "pw123456", "display_name": "Dee"}

    assert client.get("/api/setup/status").json()["allow_registration"] is False
    assert client.post("/api/setup/account", json=account).status_code == 403
    # A name that is taken and one that isn't get the same answer, or a
    # made-up code would list the household.
    for username in ("dee", "ann"):
        bad = client.post(
            "/api/setup/account",
            json=account | {"username": username, "invite": "wrong"},
        )
        assert bad.status_code == 404
    # The failed attempt left no half-made account behind.
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1

    good = client.post("/api/setup/account", json=account | {"invite": code})
    assert good.status_code == 200
    names = [m["name"] for m in client.get("/api/family").json()["members"]]
    assert names == ["Ann", "Dee"]


def test_letting_a_friend_in_does_not_let_them_into_the_family(
    client, app, conn, ann, ben
):
    """Under invite-only, someone outside the household still needs a link.
    It must not show them what the household shares, or the other way round."""
    app.state.settings.allow_registration = "invite"
    _pair(client)
    _share(client, "ben", *CATEGORIES)
    invite = _as(client, "ann").post("/api/family/invite", json=ACCOUNT_ONLY)
    code = invite.json()["code"]
    client.cookies.clear()
    looked_up = client.post("/api/family/invite/lookup", json={"code": code})
    assert looked_up.json() == {"invited_by": "Ann", "to_family": False}

    account = {"username": "dee", "password": "pw123456", "invite": code}
    assert client.post("/api/setup/account", json=account).status_code == 200
    body = client.get("/api/family").json()
    assert (body["in_family"], body["members"], body["feed"]) == (False, [], [])
    names = [m["name"] for m in _as(client, "ann").get("/api/family").json()["members"]]
    assert names == ["Ann", "Ben"]

    client.cookies.clear()
    again = client.post("/api/setup/account", json=account | {"username": "eve"})
    assert again.status_code == 404


def test_an_account_link_does_not_start_or_join_a_family(client, ann, ben):
    code = _as(client, "ann").post("/api/family/invite", json=ACCOUNT_ONLY).json()
    assert client.get("/api/family").json()["in_family"] is False
    assert _as(client, "ben").post("/api/family/join", json=code).status_code == 409
    # Opening it by mistake doesn't use it up.
    assert client.post("/api/family/invite/lookup", json=code).status_code == 200


def test_the_two_kinds_of_link_do_not_cancel_each_other(client, ann):
    _as(client, "ann")
    links = [
        client.post("/api/family/invite", json=kind).json()
        for kind in (ACCOUNT_ONLY, FAMILY, ACCOUNT_ONLY)
    ]
    alive = [
        client.post("/api/family/invite/lookup", json=link).is_success for link in links
    ]
    assert alive == [False, True, True]


def test_closed_registration_stays_closed_even_with_an_invite(client, app, ann):
    app.state.settings.allow_registration = False
    code = _as(client, "ann").post("/api/family/invite", json=FAMILY).json()["code"]
    client.cookies.clear()
    response = client.post(
        "/api/setup/account",
        json={"username": "dee", "password": "pw123456", "invite": code},
    )
    assert response.status_code == 403


# --- cheers ------------------------------------------------------------------


def test_cheering_a_shared_workout(client, ann, ben):
    _pair(client)
    _share(client, "ben", "workouts")
    url = f"/api/family/cheers/{ben}/act-{ben}"
    [item] = _as(client, "ann").put(url, json={"on": True}).json()["feed"]
    assert (item["cheers"], item["cheered_by_me"]) == (["Ann"], True)
    [item] = client.put(url, json={"on": False}).json()["feed"]
    assert (item["cheers"], item["cheered_by_me"]) == ([], False)


def test_what_you_cannot_see_you_cannot_cheer_and_cannot_tell_apart(
    client, conn, ann, ben
):
    """Not shared, not in the family, and not existing all answer the same."""
    _pair(client)
    outsider = _user(conn, "eve")
    _as(client, "ann")
    answers = {
        client.put(f"/api/family/cheers/{path}", json={"on": True}).text
        for path in (f"{ben}/act-{ben}", f"{outsider}/act-{outsider}", "999/none")
    }
    assert answers == {'{"detail":"Workout not found"}'}


# --- challenges --------------------------------------------------------------


def _challenge(**over) -> dict:
    return {
        "name": "Step week",
        "metric": "steps",
        "mode": "race",
        "start_date": seed.day(2),
        "end_date": seed.day(-4),
    } | over


def test_joining_a_challenge_shares_that_total_and_nothing_else(client, ann, ben):
    _pair(client)
    _as(client, "ann").post("/api/family/challenges", json=_challenge())
    [before] = _as(client, "ben").get("/api/family").json()["challenges"]
    assert [e["name"] for e in before["entrants"]] == ["Ann"]
    assert before["joined"] is False

    url = f"/api/family/challenges/{before['id']}/entry"
    client.put(url, json={"on": True})
    [after] = _as(client, "ann").get("/api/family").json()["challenges"]
    assert [(e["name"], e["total"]) for e in after["entrants"]] == [
        ("Ben", 7000 + ben),
        ("Ann", 7000 + ann),
    ]
    assert after["days_left"] == 5
    assert _member(client, "ann", "Ben")["movement"] is None


def test_a_challenge_counts_only_its_own_dates(client, conn, ann):
    for offset, steps in ((1, 100), (2, 200), (3, 4000)):
        seed.put(conn, "daily_summary", ann, date=seed.day(offset), steps=steps)
    _as(client, "ann").post("/api/family/invite", json=FAMILY)
    body = client.post(
        "/api/family/challenges",
        json=_challenge(start_date=seed.day(2), end_date=seed.day(1)),
    ).json()
    [challenge] = body["challenges"]
    assert challenge["total"] == 300
    assert challenge["status"] == "finished"


def test_only_the_creator_deletes_and_other_families_cannot_touch_it(
    client, conn, ann, ben
):
    _pair(client)
    body = _as(client, "ann").post("/api/family/challenges", json=_challenge()).json()
    challenge_id = body["challenges"][0]["id"]
    url = f"/api/family/challenges/{challenge_id}"
    assert _as(client, "ben").delete(url).status_code == 404
    _user(conn, "eve")
    _as(client, "eve").post("/api/family/invite", json=FAMILY)
    assert client.put(f"{url}/entry", json={"on": True}).status_code == 404
    assert _as(client, "ann").delete(url).json()["challenges"] == []


@pytest.mark.parametrize(
    "over",
    [
        {"metric": "weight_kg"},
        {"metric": "resting_hr"},
        {"mode": "together"},
        {"end_date": seed.day(3)},
        {"end_date": seed.day(-120)},
        {"start_date": "tomorrow"},
        {"name": "  "},
    ],
    ids=["private", "average", "no-target", "backwards", "too-long", "date", "blank"],
)
def test_bad_challenges_are_rejected(client, ann, over):
    _as(client, "ann").post("/api/family/invite", json=FAMILY)
    response = client.post("/api/family/challenges", json=_challenge(**over))
    assert response.status_code == 422


def test_the_week_runs_monday_to_sunday(client, conn, ann):
    """TODAY is a Wednesday; last Sunday's steps belong to last week."""
    assert TODAY.weekday() == 2
    seed.put(conn, "daily_summary", ann, date=seed.day(2), steps=100)
    seed.put(conn, "daily_summary", ann, date=seed.day(3), steps=9999)
    _as(client, "ann").post("/api/family/invite", json=FAMILY)
    _share(client, "ann", "movement")
    movement = _member(client, "ann", "Ann")["movement"]
    assert movement["steps_this_week"] == 100 + 7000 + ann
    assert [d["steps"] for d in movement["days"]] == [
        100,
        None,
        7000 + ann,
        *[None] * 4,
    ]


# --- keeping the board fresh -------------------------------------------------


@pytest.fixture
def synced(monkeypatch):
    """Ids of the users whose sync ran."""
    ids = []
    monkeypatch.setattr(
        sync_api,
        "sync_user",
        lambda conn, settings, user_id, days, claimed: ids.append(user_id),
    )
    return ids


def test_looking_at_the_board_refreshes_only_members_with_old_data(
    client, conn, ann, ben, synced, held_syncs
):
    _user(conn, "eve")
    _pair(client)
    conn.execute(
        "UPDATE users SET garmin_linked = 1, last_sync_at = '2026-08-12 01:00:00'"
    )
    conn.execute(
        "UPDATE users SET last_sync_at = '2026-08-12 07:00:00' WHERE id = ?", (ann,)
    )
    body = _as(client, "ann").post("/api/family/refresh").json()
    assert body["refreshing"] is True
    held_syncs.run()
    assert synced == [ben]
    assert client.get("/api/family").json()["refreshing"] is False


def test_refreshing_without_a_family_is_harmless(client, ann, synced, held_syncs):
    body = _as(client, "ann").post("/api/family/refresh").json()
    assert (body["in_family"], held_syncs.started) == (False, [])


# --- what a leaver leaves behind ---------------------------------------------


@pytest.mark.parametrize("how", ["leave", "delete"])
def test_a_leavers_challenge_goes_to_whoever_was_there_longest(
    client, conn, ann, ben, how
):
    """Otherwise it stays on the board with nobody able to end it."""
    _pair(client)
    _as(client, "ben").post("/api/family/challenges", json=_challenge())
    if how == "leave":
        client.post("/api/family/leave")
    else:
        client.post("/api/account/delete", json={"password": "pw123456"})
    [challenge] = _as(client, "ann").get("/api/family").json()["challenges"]
    assert (challenge["mine"], challenge["entrants"]) == (True, [])
    response = client.delete(f"/api/family/challenges/{challenge['id']}")
    assert response.json()["challenges"] == []


def test_the_last_one_out_takes_the_challenges_along(client, conn, ann):
    _as(client, "ann").post("/api/family/invite", json=FAMILY)
    client.post("/api/family/challenges", json=_challenge())
    client.post("/api/family/leave")
    assert conn.execute("SELECT * FROM family_challenges").fetchall() == []
