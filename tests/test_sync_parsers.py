"""Payload parsers, tested directly: payload in, row out, no database.

Garmin payload surprises have caused most sync fixes, so each quirk gets a
small fixture here rather than an end-to-end sync to reach it.
"""

import json

import pytest

from garmin_dashboard.sync import activity, daily, gear, intraday, snapshot
from tests.garmin_fakes import (
    ACTIVITY,
    ACTIVITY_GEAR,
    GEAR,
    HEART_RATES,
    INTRADAY_START_GMT,
    OUTDOOR_WEATHER,
    STATS,
    STRESS,
    TRAINING_STATUS,
    epoch_ms,
    max_metrics,
)


def test_daily_summary_maps_the_stats_payload():
    row = daily.parse_daily_summary("2026-07-29", STATS)
    assert row["date"] == "2026-07-29"
    assert row["steps"] == 12384
    assert row["active_minutes"] == 30  # highlyActiveSeconds // 60
    assert row["body_battery_current"] == 68
    assert json.loads(row["raw_json"]) == STATS


def test_daily_summary_with_no_active_seconds_stores_null_not_zero():
    row = daily.parse_daily_summary("2026-07-29", {"totalSteps": 10})
    assert row["active_minutes"] is None


@pytest.mark.parametrize("payload", [None, [], "maintenance"])
def test_daily_summary_of_a_non_dict_is_no_row(payload):
    assert daily.parse_daily_summary("2026-07-29", payload) is None


def test_a_night_without_sleep_is_no_row():
    """Garmin answers the envelope with sleepTimeSeconds null on a night the
    watch was off; that is no sleep row, not a row of NULLs."""
    payload = {"dailySleepDTO": {"sleepTimeSeconds": None}}
    assert daily.parse_sleep("2026-07-29", payload) is None
    assert daily.parse_sleep("2026-07-29", {}) is None


def test_sleep_takes_the_overall_score_and_resting_hr():
    payload = {
        "dailySleepDTO": {
            "sleepTimeSeconds": 27720,
            "sleepScores": {"overall": {"value": 84}},
        },
        "restingHeartRate": 52,
    }
    row = daily.parse_sleep("2026-07-29", payload)
    assert row["total_seconds"] == 27720
    assert row["sleep_score"] == 84
    assert row["resting_hr"] == 52
    assert row["deep_seconds"] is None


def test_performance_day_with_nothing_from_garmin_is_no_row():
    assert daily.parse_performance_day("2026-07-29", [], {}, [], None) is None
    assert daily.parse_performance_day("2026-07-29", None, None, None, None) is None


def test_performance_day_takes_the_first_readiness_row_and_the_hrv_summary():
    row = daily.parse_performance_day(
        "2026-07-29",
        readiness=[{"score": 75, "level": "HIGH"}, {"score": 1}],
        hrv={"hrvSummary": {"lastNightAvg": 42, "status": "BALANCED"}},
        max_metrics=[],
        stats=None,
    )
    assert row["readiness_score"] == 75
    assert row["readiness_level"] == "HIGH"
    assert row["hrv_last_night_avg"] == 42
    assert "vo2_max" not in row
    assert json.loads(row["raw_json"]).keys() == {"training_readiness", "hrv_summary"}


def test_performance_day_stores_the_precise_vo2_max():
    row = daily.parse_performance_day(
        "2026-07-29", [], {}, max_metrics("2026-07-29", vo2=44.5), None
    )
    assert row["vo2_max"] == pytest.approx(44.5)


@pytest.mark.parametrize(
    ("readiness", "hrv", "metrics"),
    [
        ({"score": 75}, ["not", "a", "dict"], {"generic": {"vo2MaxPreciseValue": 1}}),
        ([None], "hrv", [None]),
        (["unexpected"], {"hrvSummary": None}, ["unexpected"]),
    ],
)
def test_performance_day_trusts_no_shape(readiness, hrv, metrics):
    """Unparseable means "no reading", never an exception: an exception here
    would cost the day its intensity minutes too."""
    row = daily.parse_performance_day(
        "2026-07-29", readiness, hrv, metrics, {"moderateIntensityMinutes": 32}
    )
    assert row["moderate_intensity_minutes"] == 32
    assert "readiness_score" not in row
    assert "hrv_status" not in row
    assert "vo2_max" not in row


@pytest.mark.parametrize(
    ("item", "name"),
    [
        # displayName is "" on real payloads; the typed name wins.
        ({"customMakeModel": " OnCloud Flow ", "displayName": "Foxy"}, "OnCloud Flow"),
        ({"customMakeModel": "", "displayName": " Foxy "}, "Foxy"),
        (
            {"displayName": "", "gearMakeName": "Other", "gearModelName": "Shoes"},
            "Other Shoes",
        ),
        ({"gearModelName": "Shoes"}, "Shoes"),
        ({"customMakeModel": None, "displayName": None}, None),
    ],
)
def test_gear_name_prefers_what_the_user_typed(item, name):
    assert gear.gear_name(item) == name


def test_gear_row_carries_stats_only_when_the_stats_call_succeeded():
    """A transient get_gear_stats 500 must not null-out last sync's mileage,
    so the stats columns are absent — not None — and the upsert keeps them."""
    item = GEAR[0]
    with_stats = gear.parse_gear(item, {"totalDistance": 4.5, "totalActivities": 2})
    assert with_stats["total_distance"] == 4.5
    assert with_stats["total_activities"] == 2
    assert with_stats["date_begin"] == "2019-10-07"

    without = gear.parse_gear(item, None)
    assert "total_distance" not in without
    assert "total_activities" not in without
    assert without["display_name"] == "OnCloud Flow"


@pytest.mark.parametrize("item", [{"displayName": "No uuid"}, None, "gear"])
def test_gear_without_a_uuid_is_no_row(item):
    assert gear.parse_gear(item, {}) is None


def test_activities_take_their_date_from_the_local_start_time():
    rows = activity.parse_activities([ACTIVITY], fallback_date="2026-07-29")
    assert rows[0]["activity_id"] == "555001"
    assert rows[0]["date"] == "2026-07-24"
    assert rows[0]["activity_type"] == "running"


def test_activities_skip_items_that_cannot_be_keyed():
    payload = [
        {"activityName": "No id"},
        "not a dict",
        {"activityId": 7, "activityType": None},
    ]
    rows = activity.parse_activities(payload, fallback_date="2026-07-29")
    assert [r["activity_id"] for r in rows] == ["7"]
    assert rows[0]["date"] == "2026-07-29"  # no start time: the window's end
    assert rows[0]["activity_type"] is None


@pytest.mark.parametrize("payload", [None, {}, "maintenance"])
def test_a_non_list_activity_payload_is_no_rows(payload):
    assert activity.parse_activities(payload, fallback_date="2026-07-29") == []


def test_splits_fall_back_to_position_and_skip_junk_laps():
    rows = activity.parse_splits(
        {"lapDTOs": [{"distance": 1000.0}, None, {"lapIndex": 9, "averagePower": 276}]}
    )
    assert [r["split_index"] for r in rows] == [1, 9]
    assert rows[0]["avg_power"] is None  # absent key must not become 0
    assert activity.parse_splits(None) == []
    assert activity.parse_splits({"lapDTOs": None}) == []


def test_zones_need_a_zone_number_and_keep_their_kind():
    rows = activity.parse_zones(
        [{"zoneNumber": 1, "secsInZone": 48.1}, {"secsInZone": 3}],
        {"not": "a list"},
    )
    assert rows == [
        {
            "kind": "hr",
            "zone_number": 1,
            "secs_in_zone": 48.1,
            "zone_low_boundary": None,
        }
    ]


def test_detail_of_an_indoor_activity_has_no_weather_or_gear():
    row = activity.parse_activity_detail(
        splits={},
        hr_zones=[],
        power_zones=[],
        weather={"temp": None, "weatherTypeDTO": None},
        sets={"exerciseSets": None},
        gear=[],
    )
    assert row["weather_temp_f"] is None
    assert row["weather_desc"] is None
    assert row["gear_json"] is None
    assert row["exercise_sets_json"] is None


def test_detail_drops_garmins_unknown_weather_description():
    row = activity.parse_activity_detail(
        None,
        None,
        None,
        {"temp": 60, "weatherTypeDTO": {"desc": "Unknown"}},
        None,
        None,
    )
    assert row["weather_temp_f"] == 60
    assert row["weather_desc"] is None


def test_detail_names_gear_with_the_shared_gear_name():
    row = activity.parse_activity_detail(
        None, None, None, OUTDOOR_WEATHER, None, ACTIVITY_GEAR + [{"displayName": "x"}]
    )
    assert json.loads(row["gear_json"]) == [
        {
            "uuid": "494a889fe6534786a32504ba9391f0e7",
            "name": "Specialized Turbo Levo Expert Carbon",
        }
    ]
    assert row["weather_desc"] == "Clear"


def test_body_composition_is_one_row_per_dated_weigh_in():
    rows = snapshot.parse_body_composition(
        {
            "dateWeightList": [
                {"calendarDate": "2026-01-14", "weight": 73300.0, "bmi": 23.2},
                {"weight": 1.0},  # undated: can't be keyed
                None,
            ]
        }
    )
    assert [(r["date"], r["weight_g"], r["bmi"]) for r in rows] == [
        ("2026-01-14", 73300.0, 23.2)
    ]
    assert snapshot.parse_body_composition(None) == []


def test_hill_scores_are_one_row_per_day():
    rows = snapshot.parse_hill_scores(
        {
            "hillScoreDTOList": [
                {"calendarDate": "2026-07-28", "overallScore": 58, "strengthScore": 50},
                {"overallScore": 1},
            ]
        }
    )
    assert rows == [
        {
            "date": "2026-07-28",
            "hill_score": 58,
            "hill_strength_score": 50,
            "hill_endurance_score": None,
        }
    ]


def test_endurance_scores_are_keyed_by_week_start():
    rows = snapshot.parse_endurance_scores(
        {"groupMap": {"2026-07-20": {"groupAverage": 5405}, "2026-07-27": None}}
    )
    assert rows == [
        {"date": "2026-07-20", "endurance_score": 5405},
        {"date": "2026-07-27", "endurance_score": None},
    ]
    assert snapshot.parse_endurance_scores({"groupMap": []}) == []


def test_running_tolerance_trusts_no_shape():
    payload = [{"calendarDate": "2026-07-20", "tolerance": 44000}, "x", {}]
    assert snapshot.parse_running_tolerance(payload) == [
        {"date": "2026-07-20", "running_tolerance": 44000}
    ]
    assert snapshot.parse_running_tolerance({"not": "a list"}) == []


def test_vo2_max_comes_with_the_day_it_was_measured():
    vo2 = snapshot.parse_vo2_max(TRAINING_STATUS)
    assert vo2.kind == "vo2_max"
    assert vo2.value == pytest.approx(44.4)
    assert vo2.measured_on == "2026-07-19"


@pytest.mark.parametrize(
    "status",
    [
        {"mostRecentVO2Max": {"generic": None}},  # every morning, and indoor users
        {"mostRecentVO2Max": None},
        {"mostRecentVO2Max": {"generic": {"vo2MaxPreciseValue": None}}},
        None,
    ],
)
def test_no_vo2_max_reading_is_no_snapshot(status):
    assert snapshot.parse_vo2_max(status) is None


def test_cycling_ftp_takes_the_first_reading_of_a_list():
    ftp = snapshot.parse_cycling_ftp(
        [{"functionalThresholdPower": 158, "calendarDate": "2021-05-17T07:01:11"}]
    )
    assert ftp.value == 158
    assert ftp.measured_on == "2021-05-17"
    assert snapshot.parse_cycling_ftp([]) is None
    assert snapshot.parse_cycling_ftp({}) is None


def test_lactate_threshold_is_the_threshold_heart_rate():
    lactate = snapshot.parse_lactate_threshold(
        {"speed_and_heart_rate": {"heartRate": 176, "calendarDate": "2026-07-25T13:30"}}
    )
    assert lactate.value == 176
    assert lactate.measured_on == "2026-07-25"
    assert snapshot.parse_lactate_threshold({"speed_and_heart_rate": None}) is None


def test_fitness_age_needs_a_payload():
    age = snapshot.parse_fitness_age({"fitnessAge": 36.53, "chronologicalAge": 39})
    assert age.value == pytest.approx(36.53)
    assert snapshot.parse_fitness_age({}) is None


def test_intraday_offsets_are_from_the_payloads_own_anchor():
    points = intraday.parse_series(HEART_RATES, "heartRateValues")
    # 00:15 local is 900 s after the payload's local-midnight anchor; a UTC
    # anchor would make it 900 + 4 * 3600.
    assert points == [(900, 62), (21600, 55)]


def test_intraday_off_wrist_markers_become_gaps():
    assert [v for _, v in intraday.parse_series(STRESS, "stressValuesArray")] == [
        31,
        None,
        45,
    ]


def test_body_battery_reads_the_level_column():
    points = intraday.parse_series(STRESS, "bodyBatteryValuesArray", value_index=2)
    assert points == [(0, 26), (180, 27)]


def test_intraday_points_before_the_anchor_or_malformed_are_dropped():
    start = epoch_ms(INTRADAY_START_GMT)
    payload = {
        "startTimestampGMT": INTRADAY_START_GMT,
        "heartRateValues": [
            [start - 60_000, 70],  # the previous day
            None,
            [start],
            [None, 60],
            [start + 60_000, 61],
        ],
    }
    assert intraday.parse_series(payload, "heartRateValues") == [(60, 61)]


def test_a_day_without_an_anchor_is_not_a_series_but_no_values_is_empty():
    assert intraday.parse_series(None, "heartRateValues") is None
    assert intraday.parse_series({"heartRateValues": []}, "heartRateValues") is None
    anchored = {"startTimestampGMT": INTRADAY_START_GMT, "spO2HourlyAverages": None}
    assert intraday.parse_series(anchored, "spO2HourlyAverages") == []


# Malformed nested shapes. Each of these used to raise (AttributeError,
# TypeError or ValueError) out of the parser, costing the whole day, window or
# tier; now an oddly shaped field reads as absent and a malformed item is
# skipped.


def test_daily_summary_with_non_numeric_active_seconds_is_null():
    row = daily.parse_daily_summary("2026-07-29", {"highlyActiveSeconds": "1800"})
    assert row["active_minutes"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"dailySleepDTO": [{"sleepTimeSeconds": 27720}]},
        {"dailySleepDTO": "27720"},
    ],
    ids=["dto-list", "dto-string"],
)
def test_sleep_with_a_malformed_dto_is_no_row(payload):
    assert daily.parse_sleep("2026-07-29", payload) is None


@pytest.mark.parametrize(
    "scores",
    [[{"overall": {"value": 84}}], {"overall": "84"}, {"overall": [84]}, "84"],
    ids=["scores-list", "overall-string", "overall-list", "scores-string"],
)
def test_sleep_with_malformed_scores_keeps_the_night_without_a_score(scores):
    payload = {"dailySleepDTO": {"sleepTimeSeconds": 27720, "sleepScores": scores}}
    row = daily.parse_sleep("2026-07-29", payload)
    assert row["total_seconds"] == 27720
    assert row["sleep_score"] is None


@pytest.mark.parametrize(
    ("hrv", "metrics"),
    [
        ({"hrvSummary": "BALANCED"}, [{"generic": "44.5"}]),
        ({"hrvSummary": ["BALANCED"]}, [{"generic": [44.5]}]),
    ],
    ids=["nested-string", "nested-list"],
)
def test_performance_day_with_malformed_nested_hrv_and_vo2_keeps_the_rest(hrv, metrics):
    row = daily.parse_performance_day(
        "2026-07-29", [{"score": 75}], hrv, metrics, {"moderateIntensityMinutes": 32}
    )
    assert row["readiness_score"] == 75
    assert row["moderate_intensity_minutes"] == 32
    assert "hrv_status" not in row
    assert "vo2_max" not in row


def test_one_malformed_activity_does_not_cost_the_window():
    payload = [
        {"activityId": 1, "startTimeLocal": 1753771860000},  # epoch, not a string
        {"activityId": 2, "startTimeLocal": "yesterday morning"},
        {"activityId": 3, "startTimeLocal": ["2026-07-24 06:31:00"]},
        {"activityId": 4, "activityType": "running"},  # type not an object
        ACTIVITY,
    ]
    rows = activity.parse_activities(payload, fallback_date="2026-07-29")
    assert [r["activity_id"] for r in rows] == ["4", "555001"]
    assert rows[0]["date"] == "2026-07-29"
    assert rows[0]["activity_type"] is None
    assert rows[1]["start_time_local"] == "2026-07-24 06:31:00"


@pytest.mark.parametrize("laps", [7, "laps", {"lapIndex": 1}])
def test_splits_with_a_non_list_lap_array_are_no_rows(laps):
    assert activity.parse_splits({"lapDTOs": laps}) == []


@pytest.mark.parametrize(
    ("weather_type", "desc"),
    [
        ("Clear", None),
        (["Clear"], None),
        ({"desc": 7}, None),
        ({"desc": " Clear "}, "Clear"),
    ],
    ids=["string", "list", "non-string-desc", "padded"],
)
def test_detail_with_malformed_weather_keeps_the_temperature(weather_type, desc):
    row = activity.parse_activity_detail(
        ["not", "splits"],
        None,
        None,
        {"temp": 70, "weatherTypeDTO": weather_type},
        ["not", "sets"],
        "not gear",
    )
    assert row["weather_temp_f"] == 70
    assert row["weather_desc"] == desc
    assert row["exercise_sets_json"] is None
    assert row["gear_json"] is None


def test_gear_with_malformed_fields_still_gets_a_row():
    item = {
        "uuid": "d900ae31",
        "customMakeModel": 42,
        "displayName": ["Foxy"],
        "gearMakeName": "Other",
        "gearModelName": {"name": "Shoes"},
        "dateBegin": 1570485600000,
        "dateEnd": "retired",
    }
    row = gear.parse_gear(item, ["not", "stats"])
    assert row["display_name"] == "Other"
    assert row["date_begin"] is None
    assert row["date_end"] is None
    assert "total_distance" not in row


@pytest.mark.parametrize("uuid", [{"id": "d900ae31"}, 42, ""])
def test_gear_with_a_non_string_uuid_is_no_row(uuid):
    assert gear.parse_gear({"uuid": uuid}, {}) is None


def test_range_parsers_skip_malformed_dates_and_containers():
    bad_dates = [{"calendarDate": 20260714}, {"calendarDate": "soon"}]
    assert snapshot.parse_body_composition({"dateWeightList": bad_dates}) == []
    assert snapshot.parse_body_composition({"dateWeightList": "none"}) == []
    assert snapshot.parse_hill_scores({"hillScoreDTOList": bad_dates}) == []
    assert snapshot.parse_hill_scores({"hillScoreDTOList": {"x": 1}}) == []
    assert snapshot.parse_running_tolerance(bad_dates) == []
    assert snapshot.parse_endurance_scores(
        {"groupMap": {"week 30": {"groupAverage": 1}, "2026-07-20": "5405"}}
    ) == [{"date": "2026-07-20", "endurance_score": None}]


@pytest.mark.parametrize(
    "status",
    [{"mostRecentVO2Max": "44.4"}, {"mostRecentVO2Max": [{"generic": {}}]}],
    ids=["string", "list"],
)
def test_vo2_max_with_a_malformed_status_is_no_snapshot(status):
    assert snapshot.parse_vo2_max(status) is None


def test_vo2_max_with_a_malformed_measured_date_keeps_the_value():
    status = {
        "mostRecentVO2Max": {
            "generic": {"vo2MaxPreciseValue": 44.4, "calendarDate": 20260719}
        }
    }
    vo2 = snapshot.parse_vo2_max(status)
    assert vo2.value == pytest.approx(44.4)
    assert vo2.measured_on is None


@pytest.mark.parametrize(
    "anchor",
    ["not-a-datetime", 1753761600000, ["2026-07-29T04:00:00.0"]],
    ids=["invalid-string", "epoch-number", "list"],
)
def test_intraday_with_an_unparseable_anchor_is_not_a_series(anchor):
    payload = {"startTimestampGMT": anchor, "heartRateValues": [[1, 60]]}
    assert intraday.parse_series(payload, "heartRateValues") is None


def test_intraday_non_numeric_values_become_gaps():
    start = epoch_ms(INTRADAY_START_GMT)
    payload = {
        "startTimestampGMT": INTRADAY_START_GMT,
        "heartRateValues": [[start, "62"], [start + 60_000, {"bpm": 61}]],
    }
    assert intraday.parse_series(payload, "heartRateValues") == [(0, None), (60, None)]
    assert (
        intraday.parse_series(
            {"startTimestampGMT": INTRADAY_START_GMT, "heartRateValues": "none"},
            "heartRateValues",
        )
        == []
    )
