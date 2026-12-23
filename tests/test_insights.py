import json
from datetime import timedelta

import pytest

from garmin_dashboard import auth, fitness, insights, records, relate, year
from garmin_dashboard.user_data import UserData
from tests import seed
from tests.clock import NOW, TODAY


@pytest.fixture
def user(conn):
    return auth.create_user(conn, "ann", "pw123456")


@pytest.fixture
def data(conn, user):
    return UserData(conn, user, NOW)


def _nights(conn, user, last_night: dict, nights: int = 30, first: int = 1):
    """`nights` ordinary nights alternating around HRV 50 and resting HR 50,
    then last night."""
    for offset in range(first, first + nights):
        wobble = 2 if offset % 2 else -2
        seed.put(
            conn,
            "performance_daily",
            user,
            date=seed.day(offset),
            hrv_last_night_avg=50 + wobble,
        )
        seed.put(
            conn, "daily_summary", user, date=seed.day(offset), resting_hr=50 + wobble
        )
    seed.put(
        conn,
        "performance_daily",
        user,
        date=seed.day(0),
        hrv_last_night_avg=last_night.get("hrv"),
        readiness_score=last_night.get("readiness"),
    )
    seed.put(
        conn, "daily_summary", user, date=seed.day(0), resting_hr=last_night.get("rhr")
    )


# --- today -------------------------------------------------------------------


def test_readings_are_judged_against_the_users_own_range(conn, user, data):
    _nights(conn, user, {"hrv": 40, "rhr": 50})
    by_metric = {s.metric: s for s in insights.signals(data)}
    hrv, rhr = by_metric["hrv_last_night"], by_metric["resting_hr"]
    assert (hrv.usual_low, hrv.usual_high) == (48, 52)
    assert (hrv.status, hrv.strain) == ("worse", 5)
    assert (rhr.status, rhr.strain) == ("usual", 0)


def test_direction_follows_the_metric(conn, user, data):
    """High HRV is good, high resting heart rate is not."""
    _nights(conn, user, {"hrv": 60, "rhr": 60})
    statuses = {s.metric: s.status for s in insights.signals(data)}
    assert statuses == {"hrv_last_night": "better", "resting_hr": "worse"}


def test_two_strained_readings_make_the_headline_over_a_high_readiness(
    conn, user, data
):
    _nights(conn, user, {"hrv": 40, "rhr": 58, "readiness": 90})
    today = insights.today(data)
    assert today.headline == "Your body is under strain"
    assert today.summary.startswith("HRV overnight and resting heart rate are both")
    assert today.tone == "watch"


def test_one_strained_reading_is_not_an_alarm(conn, user, data):
    _nights(conn, user, {"hrv": 40, "rhr": 50, "readiness": 80})
    today = insights.today(data)
    assert today.headline == "Mostly ready"
    assert "HRV overnight" in today.summary


def test_ready_means_nothing_stands_out(conn, user, data):
    _nights(conn, user, {"hrv": 50, "rhr": 50, "readiness": 80})
    assert insights.today(data).headline == "Ready for a hard session"


def _resting(conn, user, offsets, bpm):
    for offset in offsets:
        seed.put(conn, "daily_summary", user, date=seed.day(offset), resting_hr=bpm)


def test_a_trend_needs_readings_on_both_sides(conn, user, data):
    _resting(conn, user, range(30), 50)
    _resting(conn, user, [60], 55)
    assert insights.today(data).insights == []
    _resting(conn, user, range(61, 90), 55)
    [trend] = insights.today(data).insights
    assert trend.title == "Resting heart rate is down 5.0 bpm"


def test_nothing_is_judged_without_two_weeks_of_history(conn, user, data):
    _nights(conn, user, {"hrv": 40, "rhr": 58}, nights=13)
    assert insights.signals(data) == []


def test_an_old_reading_is_not_passed_off_as_last_night(conn, user, data):
    _nights(conn, user, {}, nights=30, first=2)
    assert insights.signals(data) == []
    assert insights.today(data).headline == "Nothing from last night yet"


def test_a_brand_new_user_gets_an_answer_not_an_error(data):
    today = insights.today(data)
    assert (today.signals, today.sleep, today.insights) == ([], None, [])


def _sleep(conn, user, offset, start, end, hours=7.0, need=480):
    morning, evening = seed.day(offset), seed.day(offset + 1)
    seed.put(
        conn,
        "sleep",
        user,
        date=morning,
        total_seconds=round(hours * 3600),
        start_local=f"{evening if start > '12' else morning} {start}:00",
        end_local=f"{morning} {end}:00",
        raw_json=json.dumps({"dailySleepDTO": {"sleepNeed": {"actual": need}}}),
    )


def test_bedtimes_either_side_of_midnight_average_to_midnight(conn, user, data):
    _sleep(conn, user, 0, "23:30", "07:00")
    _sleep(conn, user, 1, "00:30", "07:30")
    _sleep(conn, user, 2, "00:00", "06:30")
    week = insights.sleep_week(data)
    assert week.usual_bedtime == "00:00"
    assert week.usual_wake == "07:00"
    assert week.bedtime_spread_minutes == 24
    assert (week.need_hours, week.shortfall_hours) == (8, 3)


def test_a_sleep_shortfall_is_only_claimed_when_every_night_has_a_need(
    conn, user, data
):
    for offset in range(3):
        _sleep(conn, user, offset, "23:00", "05:00", hours=5, need=None)
    week = insights.sleep_week(data)
    assert (week.need_hours, week.shortfall_hours) == (None, None)


# --- fitness and form --------------------------------------------------------


def _load(conn, user, offset, load, name="x"):
    seed.activity(conn, user, f"{name}{offset}", offset, training_load=load)


def test_steady_load_settles_with_fitness_equal_to_fatigue(conn, user, data):
    for offset in range(400):
        _load(conn, user, offset, 50)
    state = fitness.compute(data, 90)
    assert len(state.days) == 90
    now = state.days[-1]
    assert now.fitness == pytest.approx(50, abs=0.1)
    assert now.fatigue == pytest.approx(50, abs=0.1)
    assert (state.zone, state.change_28d) == ("steady", 0)


@pytest.mark.parametrize(("readiness", "shown"), [(85, True), (60, False), (30, False)])
def test_fresh_legs_never_contradict_the_headline(conn, user, data, readiness, shown):
    for offset in range(3, 120):
        _load(conn, user, offset, 60)
    seed.put(
        conn,
        "performance_daily",
        user,
        date=seed.day(0),
        readiness_score=readiness,
    )
    assert fitness.compute(data, 7).zone == "fresh"
    keys = {i.key for i in insights.today(data).insights}
    assert ("form_fresh" in keys) is shown


@pytest.mark.parametrize("days", [1, 10, 43, 75])
def test_steady_training_is_steady_from_the_first_day(conn, user, data, days):
    """Averages that start from zero call the same load every day
    "overreaching" for the first three months."""
    for offset in range(days):
        _load(conn, user, offset, 100)
    state = fitness.compute(data, 7)
    assert (state.days[-1].fitness, state.days[-1].form) == (100, 0)
    assert state.zone == (None if days < 43 else "steady")
    assert state.change_28d in (None, 0)


@pytest.mark.parametrize(
    ("days_off", "zone"), [(0, "steady"), (2, "fresh"), (3, "fresh"), (5, "detraining")]
)
def test_a_weekend_off_is_not_detraining(conn, user, data, days_off, zone):
    for offset in range(days_off, 150):
        _load(conn, user, offset, 60)
    assert fitness.compute(data, 7).zone == zone


def test_a_hard_week_overreaches_and_a_rest_detrains(conn, user, data):
    for offset in range(7, 200):
        _load(conn, user, offset, 50)
    assert fitness.compute(data, 7).zone == "detraining"
    for offset in range(7):
        _load(conn, user, offset, 140)
    assert fitness.compute(data, 7).zone == "overreaching"


def test_form_is_the_difference_shown_beside_it(conn, user, data):
    for offset in range(60):
        _load(conn, user, offset, 30 + offset % 5 * 20)
    for day in fitness.compute(data, 60).days:
        assert day.form == pytest.approx(day.fitness - day.fatigue, abs=0.11)


def test_no_verdict_until_the_averages_have_settled(conn, user, data):
    for offset in range(20):
        _load(conn, user, offset, 80)
    state = fitness.compute(data, 90)
    assert (state.zone, state.form_pct) == (None, None)
    assert state.settled_from == (TODAY + timedelta(days=23)).isoformat()


# --- records -----------------------------------------------------------------


def _run(conn, user, activity_id, offset, **splits):
    seed.activity(
        conn,
        user,
        activity_id,
        offset,
        raw_json=json.dumps({f"fastestSplit_{k[1:]}": v for k, v in splits.items()}),
    )


def test_a_fastest_split_inside_a_longer_run_counts(conn, user, data):
    _run(conn, user, "old", 30, _5000=1500, _1000=280)
    _run(conn, user, "half", 10, _5000=1440, _10000=3000)
    _run(conn, user, "easy", 1, _5000=1700)
    found = {r.key: r for r in records.personal_records(data)}
    five = found["run_5000"]
    assert (five.value, five.previous, five.activity_id) == (1440, 1500, "half")
    assert found["run_10000"].previous is None
    assert "run_42195" not in found


def test_equalling_a_record_does_not_move_its_date(conn, user, data):
    for offset, steps in ((9, 20000), (5, 21000), (2, 21000)):
        seed.put(conn, "daily_summary", user, date=seed.day(offset), steps=steps)
    [steps] = [r for r in records.personal_records(data) if r.key == "steps"]
    assert (steps.date, steps.value, steps.previous) == (seed.day(5), 21000, 20000)


def test_lowest_resting_heart_rate_is_the_record(conn, user, data):
    for offset, rhr in ((3, 50), (2, 46), (1, 55)):
        seed.put(conn, "daily_summary", user, date=seed.day(offset), resting_hr=rhr)
    [best] = [r for r in records.personal_records(data) if r.key == "resting_hr"]
    assert best.value == 46


def test_malformed_raw_json_costs_only_its_own_activity(conn, user, data):
    seed.activity(conn, user, "bad", 3, raw_json="{oops")
    _run(conn, user, "good", 2, _1000=300)
    assert "run_1000" in {r.key for r in records.personal_records(data)}


def _step_days(conn, user, *offsets, goal=10000):
    for offset in offsets:
        seed.put(
            conn,
            "daily_summary",
            user,
            date=seed.day(offset),
            steps=goal,
            step_goal=goal,
        )


def test_a_streak_survives_a_today_that_is_not_done_yet(conn, user, data):
    _step_days(conn, user, 1, 2, 3, 10, 11, 12, 13)
    streak = records.step_goal_streak(data)
    assert (streak.current, streak.best, streak.best_ended) == (3, 4, seed.day(10))


def test_a_streak_ends_after_a_missed_day(conn, user, data):
    _step_days(conn, user, 2, 3, 4)
    assert records.step_goal_streak(data).current == 0


def test_week_streaks_count_weeks_not_activities(conn, user, data):
    """TODAY is a Wednesday with nothing recorded this week yet."""
    for offset in (3, 5, 12, 19, 40):
        seed.activity(conn, user, f"r{offset}", offset)
    streak = records.active_weeks_streak(data)
    assert (streak.current, streak.best) == (3, 3)
    assert streak.best_ended == seed.day(3)


# --- relate ------------------------------------------------------------------


def test_correlation_handles_direction_ties_and_constants():
    assert relate.correlation([1, 2, 3, 4], [10, 20, 30, 400]) == pytest.approx(1)
    assert relate.correlation([1, 2, 3], [3, 2, 1]) == pytest.approx(-1)
    assert relate.correlation([1, 1, 2, 2], [1, 1, 2, 2]) == pytest.approx(1)
    assert relate.correlation([5, 5, 5], [1, 2, 3]) is None


def test_the_next_day_option_pairs_a_day_with_the_one_after(conn, user, data):
    # 7 and 20 share no factor, so every value appears once and in no order
    # that repeats from one day to the next.
    steps = {offset: 1000 * (offset * 7 % 20) for offset in range(20)}
    for offset, count in steps.items():
        seed.put(conn, "daily_summary", user, date=seed.day(offset), steps=count)
        if offset:
            seed.put(
                conn,
                "performance_daily",
                user,
                date=seed.day(offset - 1),
                hrv_last_night_avg=30 + count // 1000,
            )
    spec = relate.RelateSpec(x="steps", y="hrv_last_night", lag_days=1)
    found = relate.relate(data, spec)
    assert len(found.pairs) == 19
    assert all(p.y == 30 + p.x / 1000 for p in found.pairs)
    assert (found.correlation, found.strength) == (1, "strong")


def test_a_coefficient_chance_could_explain_is_no_link():
    assert relate.strength_of(0.35, 20, 20) == "none"
    assert relate.strength_of(0.35, 200, 200) == "moderate"
    assert relate.strength_of(0.9, 5, 5) == "too_few_days"


def test_two_slow_drifts_are_not_a_link():
    """Weight and VO2 max can both creep up for half a year without having
    anything to do with each other."""
    up = [offset + offset % 3 for offset in range(180)]
    also_up = [2 * offset + offset % 5 for offset in range(180)]
    r = relate.correlation(up, also_up)
    independent = relate.independent_days(up, also_up)
    assert r > 0.95
    assert independent < 5
    assert relate.strength_of(r, 180, independent) == "none"


# --- year in review ----------------------------------------------------------


def test_a_year_in_progress_is_compared_over_the_same_dates(conn, user, data):
    seed.put(conn, "daily_summary", user, date="2025-01-01", steps=1)
    seed.activity(conn, user, "now", 10, distance_m=10000)
    seed.activity(conn, user, "then", 375, distance_m=8000)
    seed.activity(conn, user, "later-last-year", 300, distance_m=99000)
    review = year.review(data, TODAY.year)
    assert review.totals.distance_m == 10000
    assert review.previous.distance_m == 8000
    assert review.years == [2026, 2025]
    assert review.months[7].count == 1


def test_no_comparison_with_a_year_that_was_only_partly_synced(conn, user, data):
    seed.put(conn, "daily_summary", user, date="2025-07-01", steps=1)
    seed.activity(conn, user, "now", 10)
    seed.activity(conn, user, "then", 375)
    assert year.review(data, TODAY.year).previous is None


def test_one_big_day_is_not_listed_three_times(conn, user, data):
    seed.activity(
        conn,
        user,
        "epic",
        5,
        distance_m=90000,
        duration_seconds=20000,
        training_load=400,
    )
    assert [h.label for h in year.review(data, TODAY.year).highlights] == ["Farthest"]


# --- routes ------------------------------------------------------------------

ROUTES = (
    ("get", "/api/insights/today", None),
    ("get", "/api/insights/fitness", None),
    ("get", "/api/insights/records", None),
    ("get", "/api/insights/year/2026", None),
    ("post", "/api/insights/relate", {"x": "steps", "y": "sleep_hours"}),
)


def _call(client, method, path, body):
    kwargs = {"json": body} if body else {}
    return getattr(client, method)(path, **kwargs)


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_routes_need_a_session_and_show_only_my_data(
    client, conn, pinned_today, method, path, body
):
    assert _call(client, method, path, body).status_code == 401
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    empty = _call(client, method, path, body)
    assert empty.status_code == 200
    other = auth.create_user(conn, "other", "pw123456")
    _nights(conn, other, {"hrv": 40, "rhr": 58, "readiness": 90})
    _run(conn, other, "theirs", 3, _5000=1400)
    conn.execute("UPDATE activities SET training_load = 90")
    assert _call(client, method, path, body).json() == empty.json()


def test_a_year_that_has_not_happened_is_not_found(client, pinned_today):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    assert client.get("/api/insights/year/2027").status_code == 404
