"""One complete fake for sync's GarminSource protocol.

Default payloads mirror the live Garmin response shapes probed 2026-07-26
to 2026-08-01 against both household accounts: one plausible user, every
endpoint answering. Tests override only the endpoints they are about.
"""

import copy
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from typing import Any, NamedTuple

from garminconnect import GarminConnectConnectionError

STATS = {
    "totalSteps": 12384,
    "dailyStepGoal": 10000,
    "totalDistanceMeters": 9012.5,
    "totalKilocalories": 2450,
    "highlyActiveSeconds": 1800,
    "floorsAscended": 12,
    "restingHeartRate": 52,
    "minHeartRate": 48,
    "maxHeartRate": 151,
    "averageStressLevel": 31,
    "bodyBatteryHighestValue": 92,
    "bodyBatteryLowestValue": 24,
    "bodyBatteryMostRecentValue": 68,
    "moderateIntensityMinutes": 32,
    "vigorousIntensityMinutes": 41,
    "intensityMinutesGoal": 150,
}

SLEEP = {
    "dailySleepDTO": {
        "sleepTimeSeconds": 27720,
        "deepSleepSeconds": 6480,
        "lightSleepSeconds": 14040,
        "remSleepSeconds": 5040,
        "awakeSleepSeconds": 2160,
        "sleepStartTimestampLocal": 1785277800000,
        "sleepEndTimestampLocal": 1785307680000,
        "sleepScores": {"overall": {"value": 84}},
        "averageRespirationValue": 14.2,
    },
    "restingHeartRate": 52,
}

ACTIVITY = {
    "activityId": 555001,
    "startTimeLocal": "2026-07-24 06:31:00",
    "activityType": {"typeKey": "running"},
    "activityName": "Morning Run",
    "duration": 2712.4,
    "distance": 8043.2,
    "calories": 612,
    "averageHR": 148,
    "maxHR": 172,
    "averageSpeed": 2.96,
    "elevationGain": 84.0,
    "activityTrainingLoad": 121.5,
}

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

ACTIVITY_GEAR = [
    {
        "uuid": "494a889fe6534786a32504ba9391f0e7",
        "displayName": "Foxy",
        "customMakeModel": "Specialized Turbo Levo Expert Carbon",
        "gearMakeName": "Other",
        "gearModelName": "Unknown Bike",
    }
]

TRAINING_STATUS = {
    "mostRecentVO2Max": {
        "generic": {"calendarDate": "2026-07-19", "vo2MaxPreciseValue": 44.4}
    }
}

GEAR = [
    {
        "uuid": "d900ae31",
        "gearMakeName": "Other",
        "gearModelName": "Unknown Shoes",
        "customMakeModel": "OnCloud Flow",
        "displayName": "",
        "gearTypeName": "Shoes",
        "gearStatusName": "retired",
        "dateBegin": "2019-10-07T22:00:00.0",
        "dateEnd": "2020-03-14T08:51:27.0",
        "maximumMeters": 644000.0,
    }
]

# Shape recorded from a live run: samples are positional, and the order of the
# channels differs by device. Timestamps are floats.
ACTIVITY_DETAILS = {
    "activityId": 555001,
    "metricDescriptors": [
        {"metricsIndex": 0, "key": "directSpeed", "unit": {"key": "mps"}},
        {"metricsIndex": 1, "key": "directTimestamp", "unit": {"key": "gmt"}},
        {"metricsIndex": 2, "key": "sumDistance", "unit": {"key": "meter"}},
        {"metricsIndex": 3, "key": "directHeartRate", "unit": {"key": "bpm"}},
        {"metricsIndex": 4, "key": "directLatitude", "unit": {"key": "dd"}},
        {"metricsIndex": 5, "key": "directLongitude", "unit": {"key": "dd"}},
        {"metricsIndex": 6, "key": "directPower", "unit": {"key": "watt"}},
    ],
    "activityDetailMetrics": [
        {"metrics": [1.437, 1.769520487e12, 0.0, 88.0, 55.467160, -21.339040, None]},
        {"metrics": [2.893, 1.769520499e12, 28.93, None, 55.467020, -21.339269, None]},
        {"metrics": [3.284, 1.769520503e12, 41.2, 104.0, None, None, None]},
    ],
}

# The fixed "today" for tests that care which dates a sync covers: the day
# the intraday payloads below are anchored to.
TODAY = date(2026, 7, 29)

# Local midnight in America/New_York (EDT), expressed in GMT. Deliberately not
# 00:00 UTC: intraday offsets must be computed against the payload's own
# anchor, not a UTC day boundary.
INTRADAY_START_GMT = "2026-07-29T04:00:00.0"


def epoch_ms(iso_gmt: str) -> int:
    return int(datetime.fromisoformat(iso_gmt).replace(tzinfo=UTC).timestamp() * 1000)


_START = epoch_ms(INTRADAY_START_GMT)

HEART_RATES = {
    "startTimestampGMT": INTRADAY_START_GMT,
    # 00:15 local = 900 s; 06:00 local = 21600 s
    "heartRateValues": [[_START + 900_000, 62], [_START + 21_600_000, 55]],
}

STRESS = {
    "startTimestampGMT": INTRADAY_START_GMT,
    "stressValuesArray": [
        [_START, 31],
        [_START + 180_000, -1],  # off-wrist: stored as NULL
        [_START + 360_000, 45],
    ],
    "bodyBatteryValuesArray": [
        [_START, "MEASURED", 26, 3.0],
        [_START + 180_000, "MEASURED", 27, 3.0],
    ],
}

SPO2 = {
    "startTimestampGMT": INTRADAY_START_GMT,
    "spO2HourlyAverages": [[_START + 3_600_000, 98]],
}

RESPIRATION = {
    "startTimestampGMT": INTRADAY_START_GMT,
    "respirationValuesArray": [[_START + 120_000, 13.0], [_START + 240_000, -2]],
}


def _readiness(cdate: str) -> list[dict[str, Any]]:
    return [
        {
            "calendarDate": cdate,
            "score": 75,
            "level": "HIGH",
            "feedbackShort": "WELL_RECOVERED",
            "sleepScore": 78,
            "recoveryTime": 1,
            "acuteLoad": 464,
        }
    ]


def _hrv(cdate: str) -> dict[str, Any]:
    return {
        "hrvSummary": {
            "calendarDate": cdate,
            "weeklyAvg": 37,
            "lastNightAvg": 42,
            "lastNight5MinHigh": 68,
            "status": "BALANCED",
        }
    }


def max_metrics(cdate: str, vo2: float = 44.5) -> list[dict[str, Any]]:
    # The live payload is a list, whatever garminconnect's annotation says.
    return [
        {
            "generic": {
                "calendarDate": cdate,
                "vo2MaxPreciseValue": vo2,
                "vo2MaxValue": float(round(vo2)),
            }
        }
    ]


def _body_composition(startdate: str, enddate: str) -> dict[str, Any]:
    return {
        "dateWeightList": [
            {
                "calendarDate": startdate,
                "weight": 81200.0,
                "bmi": 24.1,
                "bodyFat": 18.4,
                "bodyWater": 55.2,
                "muscleMass": 34100.0,
                "boneMass": 3400.0,
            }
        ]
    }


def _hill_score(startdate: str, enddate: str) -> dict[str, Any]:
    return {
        "hillScoreDTOList": [
            {
                "calendarDate": startdate,
                "overallScore": 58,
                "strengthScore": 50,
                "enduranceScore": 41,
            },
            {
                "calendarDate": enddate,
                "overallScore": 57,
                "strengthScore": 49,
                "enduranceScore": 40,
            },
        ]
    }


def _endurance_score(startdate: str, enddate: str) -> dict[str, Any]:
    # groupMap is keyed by week-start date, not by day.
    return {"groupMap": {startdate: {"groupAverage": 5405, "groupMax": 5500}}}


def _running_tolerance(startdate: str, enddate: str) -> list[dict[str, Any]]:
    return [{"calendarDate": startdate, "tolerance": 44000}]


DEFAULT_PAYLOADS: dict[str, Any] = {
    "get_stats_and_body": STATS,
    "get_sleep_data": SLEEP,
    "get_training_readiness": _readiness,
    "get_hrv_data": _hrv,
    "get_max_metrics": max_metrics,
    "get_activities_by_date": [ACTIVITY],
    "get_activity_splits": RUN_SPLITS,
    "get_activity_hr_in_timezones": HR_ZONES,
    "get_activity_power_in_timezones": POWER_ZONES,
    "get_activity_weather": OUTDOOR_WEATHER,
    "get_activity_exercise_sets": {"exerciseSets": None},
    "get_activity_gear": ACTIVITY_GEAR,
    "get_activity_details": ACTIVITY_DETAILS,
    "get_body_composition": _body_composition,
    "get_hill_score": _hill_score,
    "get_endurance_score": _endurance_score,
    "get_running_tolerance": _running_tolerance,
    "get_training_status": TRAINING_STATUS,
    "get_race_predictions": {
        "time5K": 1464,
        "time10K": 3115,
        "timeHalfMarathon": 7252,
        "timeMarathon": 16982,
    },
    "get_cycling_ftp": {
        "functionalThresholdPower": 158,
        "calendarDate": "2021-05-17T07:01:11",
    },
    "get_fitnessage_data": {"chronologicalAge": 39, "fitnessAge": 36.53},
    "get_lactate_threshold": {
        "speed_and_heart_rate": {
            "speed": 0.308,
            "heartRate": 176,
            "calendarDate": "2026-07-25T13:30:40",
        },
        "power": {"functionalThresholdPower": 326},
    },
    "get_user_profile": {"id": 76162738},
    "get_gear": GEAR,
    "get_gear_stats": {"totalDistance": 494579.46, "totalActivities": 52},
    "get_heart_rates": HEART_RATES,
    "get_stress_data": STRESS,
    "get_spo2_data": SPO2,
    "get_respiration_data": RESPIRATION,
    # Races: the calendar-service passthrough. [] is "no upcoming races".
    "connectapi": [],
}


def server_error(name: str) -> GarminConnectConnectionError:
    """The exception Garmin.connectapi raises for an HTTP 500 (message shape
    from garminconnect 0.3.6)."""
    return GarminConnectConnectionError(
        f"API call HTTP error: API Error 500 - {name} failed"
    )


class Call(NamedTuple):
    method: str
    args: tuple[Any, ...]
    kwargs: dict[str, Any]


class FakeGarminSource:
    """Implements every GarminSource endpoint.

    `payloads` overrides endpoints by name. A plain value is returned (as a
    copy, so a sync that mutates it cannot leak into the next call); a
    callable is called with the endpoint's arguments, so a payload can vary
    by date or raise for one date only.

    `fail` makes endpoints raise: a set of names raises what garminconnect
    raises for an HTTP 500 (GarminConnectConnectionError), a mapping raises
    the exception given for each name.

    Every call lands in `calls`. Touching any attribute outside the protocol
    lands in `unexpected` and raises AttributeError, so a test can prove sync
    reached for nothing else — a write endpoint included.
    """

    def __init__(
        self,
        payloads: Mapping[str, Any] | None = None,
        fail: Iterable[str] | Mapping[str, BaseException] | None = None,
    ):
        unknown = set(payloads or {}) - set(DEFAULT_PAYLOADS)
        assert not unknown, f"not GarminSource endpoints: {unknown}"
        self.payloads = DEFAULT_PAYLOADS | dict(payloads or {})
        if isinstance(fail, Mapping):
            self.failures = dict(fail)
        else:
            self.failures = {name: server_error(name) for name in fail or ()}
        self.calls: list[Call] = []
        self.unexpected: list[str] = []

    def __getattr__(self, name: str) -> Any:
        # Only reached for attributes the class does not define.
        if not name.startswith("_"):
            self.unexpected.append(name)
        raise AttributeError(name)

    def calls_to(self, method: str) -> list[tuple[Any, ...]]:
        """Positional arguments of every call to one endpoint, in order."""
        return [call.args for call in self.calls if call.method == method]

    def _serve(self, method: str, *args: Any, **kwargs: Any) -> Any:
        self.calls.append(Call(method, args, kwargs))
        if method in self.failures:
            raise self.failures[method]
        payload = self.payloads[method]
        if callable(payload):
            return payload(*args, **kwargs)
        return copy.deepcopy(payload)

    def get_stats_and_body(self, cdate: str, /) -> Any:
        return self._serve("get_stats_and_body", cdate)

    def get_sleep_data(self, cdate: str, /) -> Any:
        return self._serve("get_sleep_data", cdate)

    def get_training_readiness(self, cdate: str, /) -> Any:
        return self._serve("get_training_readiness", cdate)

    def get_hrv_data(self, cdate: str, /) -> Any:
        return self._serve("get_hrv_data", cdate)

    def get_max_metrics(self, cdate: str, /) -> Any:
        return self._serve("get_max_metrics", cdate)

    def get_activities_by_date(self, startdate: str, enddate: str, /) -> Any:
        return self._serve("get_activities_by_date", startdate, enddate)

    def get_activity_splits(self, activity_id: str, /) -> Any:
        return self._serve("get_activity_splits", activity_id)

    def get_activity_hr_in_timezones(self, activity_id: str, /) -> Any:
        return self._serve("get_activity_hr_in_timezones", activity_id)

    def get_activity_power_in_timezones(self, activity_id: str, /) -> Any:
        return self._serve("get_activity_power_in_timezones", activity_id)

    def get_activity_weather(self, activity_id: str, /) -> Any:
        return self._serve("get_activity_weather", activity_id)

    def get_activity_exercise_sets(self, activity_id: str, /) -> Any:
        return self._serve("get_activity_exercise_sets", activity_id)

    def get_activity_gear(self, activity_id: str, /) -> Any:
        return self._serve("get_activity_gear", activity_id)

    def get_activity_details(
        self, activity_id: str, maxchart: int, maxpoly: int, /
    ) -> Any:
        return self._serve("get_activity_details", activity_id, maxchart, maxpoly)

    def get_body_composition(self, startdate: str, enddate: str, /) -> Any:
        return self._serve("get_body_composition", startdate, enddate)

    def get_hill_score(self, startdate: str, enddate: str, /) -> Any:
        return self._serve("get_hill_score", startdate, enddate)

    def get_endurance_score(self, startdate: str, enddate: str, /) -> Any:
        return self._serve("get_endurance_score", startdate, enddate)

    def get_running_tolerance(self, startdate: str, enddate: str, /) -> Any:
        return self._serve("get_running_tolerance", startdate, enddate)

    def get_training_status(self, cdate: str, /) -> Any:
        return self._serve("get_training_status", cdate)

    def get_race_predictions(self) -> Any:
        return self._serve("get_race_predictions")

    def get_cycling_ftp(self) -> Any:
        return self._serve("get_cycling_ftp")

    def get_fitnessage_data(self, cdate: str, /) -> Any:
        return self._serve("get_fitnessage_data", cdate)

    def get_lactate_threshold(self, *, latest: bool) -> Any:
        return self._serve("get_lactate_threshold", latest=latest)

    def get_user_profile(self) -> Any:
        return self._serve("get_user_profile")

    def get_gear(self, user_profile_number: str, /) -> Any:
        return self._serve("get_gear", user_profile_number)

    def get_gear_stats(self, gear_uuid: str, /) -> Any:
        return self._serve("get_gear_stats", gear_uuid)

    def get_heart_rates(self, cdate: str, /) -> Any:
        return self._serve("get_heart_rates", cdate)

    def get_stress_data(self, cdate: str, /) -> Any:
        return self._serve("get_stress_data", cdate)

    def get_spo2_data(self, cdate: str, /) -> Any:
        return self._serve("get_spo2_data", cdate)

    def get_respiration_data(self, cdate: str, /) -> Any:
        return self._serve("get_respiration_data", cdate)

    def connectapi(self, path: str, /) -> Any:
        return self._serve("connectapi", path)
