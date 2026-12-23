"""A made-up family, for trying the dashboard without a Garmin account.

DemoGarmin answers every GarminSource endpoint in Garmin's own payload shapes,
so demo data goes through the real sync and every page works on it, "Sync now"
included. Everything about a day is derived from (person, date), so syncing
the same day twice gives the same day.
"""

import math
import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cached_property
from typing import Any

from garmin_dashboard import auth, family, goals, journal, windows
from garmin_dashboard.config import Settings
from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.sync import sync_user
from garmin_dashboard.sync.races import EVENTS_PATH
from garmin_dashboard.user_data import UserData

PASSWORD = "demo-family"
HISTORY_DAYS = 420


@dataclass(frozen=True)
class Workout:
    type_key: str
    name: str
    hour: int
    km: float
    # Metres per second; for a workout with no distance, only sets the length.
    speed: float
    avg_hr: int
    minutes: float = 0
    climb_per_km: float = 6


@dataclass(frozen=True)
class Person:
    username: str
    name: str
    steps: int
    resting_hr: int
    hrv: int
    vo2_max: float
    weight_kg: float
    age: int
    bedtime: float  # hours after midnight; 22.5 is written -1.5
    # Weekday (Monday 0) -> that day's usual workout.
    week: dict[int, Workout]


PEOPLE = (
    Person(
        "alex",
        "Alex",
        steps=10400,
        resting_hr=50,
        hrv=58,
        vo2_max=48.5,
        weight_kg=74,
        age=41,
        bedtime=-1.4,
        week={
            1: Workout("running", "Easy run", 6, 7, 2.8, 138),
            2: Workout("strength_training", "Strength", 18, 0, 0, 112, minutes=40),
            3: Workout("running", "Tempo run", 6, 8, 3.35, 161),
            5: Workout("running", "Parkrun", 8, 5, 3.6, 170),
            6: Workout("trail_running", "Long run", 7, 15, 2.65, 146, climb_per_km=18),
        },
    ),
    Person(
        "sam",
        "Sam",
        steps=8600,
        resting_hr=56,
        hrv=46,
        vo2_max=44.0,
        weight_kg=66,
        age=39,
        bedtime=-0.9,
        week={
            0: Workout("yoga", "Yoga", 19, 0, 0, 88, minutes=45),
            2: Workout("road_biking", "Evening ride", 17, 28, 7.4, 136),
            4: Workout("lap_swimming", "Pool swim", 6, 1.8, 0.72, 128, climb_per_km=0),
            6: Workout("road_biking", "Sunday ride", 7, 62, 7.1, 139, climb_per_km=11),
        },
    ),
    Person(
        "maya",
        "Maya",
        steps=12300,
        resting_hr=61,
        hrv=72,
        vo2_max=46.0,
        weight_kg=52,
        age=15,
        bedtime=-0.2,
        week={
            1: Workout("running", "Athletics practice", 15, 4, 3.1, 158),
            3: Workout("running", "Athletics practice", 15, 5, 3.2, 160),
            5: Workout("hiking", "Hike with the dog", 9, 6, 1.2, 109, climb_per_km=40),
        },
    ),
)


class DemoGarmin:
    def __init__(self, person: Person, today: date) -> None:
        self.person = person
        self.today = today

    # --- the model behind the payloads ------------------------------------

    def _rng(self, day: date, what: str) -> random.Random:
        return random.Random(f"{self.person.username}/{day}/{what}")

    def _progress(self, day: date) -> float:
        """0 a history ago, 1 today: everyone gets gradually fitter."""
        return 1 - min((self.today - day).days, HISTORY_DAYS) / HISTORY_DAYS

    def drank(self, day: date) -> bool:
        """Drives both Alex's journal and the night after it."""
        return (
            self.person.username == "alex"
            and day.weekday() in (4, 5)
            and self._rng(day, "wine").random() < 0.55
        )

    def _unwell(self, day: date) -> bool:
        """A few days of a cold, twice in the history."""
        return (
            96 <= (self.today - day).days <= 99 or 300 <= (self.today - day).days <= 303
        )

    def _workout(self, day: date) -> Workout | None:
        workout = self.person.week.get(day.weekday())
        if workout is None or self._unwell(day):
            return None
        return workout if self._rng(day, "skip").random() > 0.14 else None

    def _night(self, day: date) -> dict[str, float]:
        """The night ending on the morning of `day`."""
        rng = self._rng(day, "night")
        before = day - timedelta(days=1)
        rough = 1.0 if self.drank(before) else 0.0
        ill = 1.0 if self._unwell(day) else 0.0
        tired = 0.5 if (w := self._workout(before)) and w.avg_hr > 155 else 0.0
        fitter = self._progress(day)
        weekend = 0.7 if day.weekday() in (5, 6) else 0.0
        bedtime = self.person.bedtime + weekend + rough * 0.7 + rng.gauss(0, 0.35)
        hours = 7.5 + weekend * 0.6 - rough * 0.8 - ill * 0.4 + rng.gauss(0, 0.45)
        return {
            "bedtime": bedtime,
            "hours": max(4.5, hours),
            "hrv": self.person.hrv * (0.93 + 0.09 * fitter)
            - rough * 10
            - ill * 16
            - tired * 5
            + rng.gauss(0, 3),
            "resting_hr": self.person.resting_hr
            + 3
            - 3 * fitter
            + rough * 4
            + ill * 8
            + tired * 1.5
            + rng.gauss(0, 1),
            "respiration": 14 + ill * 1.8 + rough * 0.4 + rng.gauss(0, 0.3),
            "score": min(
                98, max(30, 80 + (hours - 7.4) * 9 - rough * 12 + rng.gauss(0, 4))
            ),
        }

    def _readiness_score(self, day: date) -> int:
        night = self._night(day)
        score = (
            68 + (night["hrv"] - self.person.hrv) * 1.6 + (night["score"] - 80) * 0.5
        )
        return round(min(99, max(8, score)))

    def _day_share(self, day: date) -> float:
        """How much of the day has happened: today's totals are still growing."""
        if day != self.today:
            return 1
        now = windows.now()
        return max(0.05, min(1, (now.hour * 60 + now.minute - 360) / 960))

    @cached_property
    def _activities(self) -> dict[str, tuple[date, Workout]]:
        days = (self.today - timedelta(days=n) for n in range(HISTORY_DAYS))
        base = (1 + [p.username for p in PEOPLE].index(self.person.username)) * 10**9
        return {
            str(base + day.toordinal()): (day, workout)
            for day in days
            if (workout := self._workout(day))
            and (day != self.today or windows.now().hour > workout.hour + 2)
        }

    def _shape(self, activity_id: str) -> dict[str, float]:
        """The numbers one activity's payloads must agree on."""
        day, w = self._activities[activity_id]
        rng = self._rng(day, "shape")
        km = w.km * rng.uniform(0.92, 1.12) if w.name != "Parkrun" else w.km
        speed = w.speed * (0.94 + 0.08 * self._progress(day)) * rng.uniform(0.97, 1.03)
        seconds = km * 1000 / speed if km else w.minutes * 60 * rng.uniform(0.85, 1.15)
        hr = w.avg_hr + rng.gauss(0, 3)
        return {"km": km, "speed": speed, "seconds": seconds, "hr": hr}

    # --- per day ----------------------------------------------------------

    def get_stats_and_body(self, cdate: str, /) -> Any:
        day = date.fromisoformat(cdate)
        rng, night, share = (
            self._rng(day, "day"),
            self._night(day),
            self._day_share(day),
        )
        workout = self._workout(day)
        extra = 1.35 if workout and "run" in workout.type_key else 1
        slow = 0.45 if self._unwell(day) else 1
        steps = (
            self.person.steps * rng.lognormvariate(-0.02, 0.2) * extra * slow * share
        )
        vigorous = 28 if workout and workout.avg_hr > 145 else 0
        high = round(min(100, max(30, 40 + night["score"] * 0.6 + rng.gauss(0, 5))))
        low = round(max(5, 24 + rng.gauss(0, 6)))
        return {
            "totalSteps": round(steps),
            "dailyStepGoal": 10000,
            "totalDistanceMeters": round(steps * 0.76, 1),
            "totalKilocalories": round(1500 + steps * 0.09),
            "highlyActiveSeconds": round((35 + rng.gauss(0, 12)) * 60 * share),
            "floorsAscended": round(max(0, rng.gauss(11, 5)) * share),
            "restingHeartRate": round(night["resting_hr"]),
            "minHeartRate": round(night["resting_hr"]) - 4,
            "maxHeartRate": round(workout.avg_hr + 16) if workout else 118,
            "averageStressLevel": round(max(8, 29 + rng.gauss(0, 6))),
            "bodyBatteryHighestValue": high,
            "bodyBatteryLowestValue": low,
            "bodyBatteryMostRecentValue": round(high - (high - low) * share),
            "moderateIntensityMinutes": round((18 + rng.gauss(0, 8)) * share),
            "vigorousIntensityMinutes": round(vigorous * share),
            "intensityMinutesGoal": 150,
        }

    def get_sleep_data(self, cdate: str, /) -> Any:
        day = date.fromisoformat(cdate)
        night, rng = self._night(day), self._rng(day, "stages")
        asleep = night["hours"] * 3600
        awake = max(300, rng.gauss(1500, 600))
        deep, rem = rng.uniform(0.17, 0.23), rng.uniform(0.19, 0.26)
        midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
        start = midnight + timedelta(hours=night["bedtime"])
        end = start + timedelta(seconds=asleep + awake)
        return {
            "dailySleepDTO": {
                "sleepTimeSeconds": round(asleep),
                "deepSleepSeconds": round(asleep * deep),
                "lightSleepSeconds": round(asleep * (1 - deep - rem)),
                "remSleepSeconds": round(asleep * rem),
                "awakeSleepSeconds": round(awake),
                "sleepStartTimestampLocal": round(start.timestamp() * 1000),
                "sleepEndTimestampLocal": round(end.timestamp() * 1000),
                "sleepScores": {"overall": {"value": round(night["score"])}},
                "sleepNeed": {"baseline": 480, "actual": 480},
                "averageRespirationValue": round(night["respiration"], 1),
            },
            "restingHeartRate": round(night["resting_hr"]),
        }

    def get_training_readiness(self, cdate: str, /) -> Any:
        score = self._readiness_score(date.fromisoformat(cdate))
        level = "HIGH" if score >= 75 else "MODERATE" if score >= 50 else "LOW"
        return [
            {
                "calendarDate": cdate,
                "score": score,
                "level": level,
                "feedbackShort": "WELL_RECOVERED" if score >= 75 else "GOOD_SLEEP",
                "sleepScore": round(self._night(date.fromisoformat(cdate))["score"]),
                "recoveryTime": max(0, 1500 - score * 15),
                "acuteLoad": 380 + score,
            }
        ]

    def get_hrv_data(self, cdate: str, /) -> Any:
        day = date.fromisoformat(cdate)
        last = self._night(day)["hrv"]
        week = sum(self._night(day - timedelta(days=n))["hrv"] for n in range(7)) / 7
        return {
            "hrvSummary": {
                "calendarDate": cdate,
                "weeklyAvg": round(week),
                "lastNightAvg": round(last),
                "lastNight5MinHigh": round(last * 1.45),
                "status": "BALANCED" if last > self.person.hrv * 0.85 else "UNBALANCED",
            }
        }

    def get_max_metrics(self, cdate: str, /) -> Any:
        day = date.fromisoformat(cdate)
        workout = self._workout(day)
        if workout is None or "run" not in workout.type_key:
            return []
        value = self.person.vo2_max - 2.6 * (1 - self._progress(day))
        value = round(value + self._rng(day, "vo2").gauss(0, 0.15), 1)
        return [{"generic": {"calendarDate": cdate, "vo2MaxPreciseValue": value}}]

    # --- activities -------------------------------------------------------

    def get_activities_by_date(self, startdate: str, enddate: str, /) -> Any:
        out = []
        for activity_id, (day, w) in self._activities.items():
            if not startdate <= day.isoformat() <= enddate:
                continue
            s = self._shape(activity_id)
            minutes = s["seconds"] / 60
            item = {
                "activityId": int(activity_id),
                "startTimeLocal": f"{day} {w.hour:02d}:{day.day:02d}:00",
                "activityType": {"typeKey": w.type_key},
                "activityName": w.name,
                "duration": round(s["seconds"], 1),
                "calories": round(minutes * s["hr"] * 0.07),
                "averageHR": round(s["hr"]),
                "maxHR": round(s["hr"] + 15),
                "activityTrainingLoad": round(
                    minutes * math.exp((s["hr"] - 100) / 38) * 0.72, 1
                ),
            }
            if s["km"]:
                item |= {
                    "distance": round(s["km"] * 1000, 1),
                    "averageSpeed": round(s["speed"], 3),
                    "elevationGain": round(s["km"] * w.climb_per_km),
                }
            if "run" in w.type_key:
                # The best stretch gets slower as it gets longer.
                item |= {
                    f"fastestSplit_{metres}": round(
                        metres / (s["speed"] * (1.12 - 0.12 * metres / 1000 / s["km"])),
                        1,
                    )
                    for metres in (1000, 1609, 5000, 10000)
                    if metres / 1000 <= s["km"]
                }
            out.append(item)
        return out

    def get_activity_splits(self, activity_id: str, /) -> Any:
        day, w = self._activities[activity_id]
        s, rng = self._shape(activity_id), self._rng(day, "splits")
        if not s["km"]:
            return {"lapDTOs": []}
        lap_m = 5000 if "biking" in w.type_key else 1000
        laps, left = [], s["km"] * 1000
        while left > 50:
            metres = min(lap_m, left)
            speed = s["speed"] * rng.uniform(0.95, 1.05)
            laps.append(
                {
                    "lapIndex": len(laps) + 1,
                    "distance": round(metres, 1),
                    "duration": round(metres / speed, 1),
                    "movingDuration": round(metres / speed, 1),
                    "elevationGain": round(
                        w.climb_per_km * metres / 1000 * rng.uniform(0.4, 1.6)
                    ),
                    "averageSpeed": round(speed, 3),
                    "averageHR": round(s["hr"] + rng.gauss(0, 4)),
                    "maxHR": round(s["hr"] + 12),
                }
            )
            left -= metres
        return {"lapDTOs": laps}

    def get_activity_hr_in_timezones(self, activity_id: str, /) -> Any:
        s = self._shape(activity_id)
        centre = (s["hr"] - 88) / 18
        weights = [math.exp(-((zone - centre) ** 2) / 1.1) for zone in range(1, 6)]
        return [
            {
                "zoneNumber": zone,
                "secsInZone": round(s["seconds"] * weight / sum(weights), 1),
                "zoneLowBoundary": 78 + 19 * zone,
            }
            for zone, weight in enumerate(weights, start=1)
        ]

    def get_activity_power_in_timezones(self, activity_id: str, /) -> Any:
        return []

    def get_activity_weather(self, activity_id: str, /) -> Any:
        day, w = self._activities[activity_id]
        if w.type_key in ("strength_training", "yoga", "lap_swimming"):
            return {"temp": None}
        rng = self._rng(day, "weather")
        return {
            "temp": round(
                62 + 10 * math.cos(day.timetuple().tm_yday / 58) + rng.gauss(0, 4)
            ),
            "apparentTemp": 62,
            "relativeHumidity": round(rng.uniform(45, 85)),
            "windSpeed": round(rng.uniform(2, 16)),
            "weatherTypeDTO": {
                "desc": rng.choice(["Clear", "Partly Cloudy", "Cloudy"])
            },
        }

    def get_activity_exercise_sets(self, activity_id: str, /) -> Any:
        if self._activities[activity_id][1].type_key != "strength_training":
            return {"exerciseSets": None}
        return {
            "exerciseSets": [
                {
                    "exercises": [{"category": name, "name": name, "probability": 99}],
                    "duration": 42.0,
                    "repetitionCount": reps,
                    "weight": None,
                    "setType": "ACTIVE",
                }
                for name, reps in (
                    ("GOBLET_SQUAT", 12),
                    ("ROMANIAN_DEADLIFT", 10),
                    ("PUSH_UP", 15),
                    ("PLANK", 1),
                )
                for _ in range(3)
            ]
        }

    def get_activity_gear(self, activity_id: str, /) -> Any:
        key = self._activities[activity_id][1].type_key
        return [g for g in self._gear() if g["for"] in key]

    def get_activity_details(
        self, activity_id: str, maxchart: int, maxpoly: int, /
    ) -> Any:
        day, w = self._activities[activity_id]
        s, rng = self._shape(activity_id), self._rng(day, "track")
        keys = ["directTimestamp", "directHeartRate"]
        outdoors = bool(s["km"]) and w.type_key != "lap_swimming"
        if outdoors:
            keys += ["sumDistance", "directSpeed", "directElevation"]
            keys += ["directLatitude", "directLongitude"]
        # A wobbly loop whose circumference is the distance, from home.
        wobble = [(n, rng.uniform(-0.3, 0.3), rng.uniform(0, 6.28)) for n in (2, 3, 5)]
        radius = s["km"] / 6.9 / 111
        start = datetime(day.year, day.month, day.day, w.hour, tzinfo=UTC).timestamp()
        count, samples = 200, []

        def point(angle: float) -> tuple[float, float]:
            r = radius * (1 + sum(a * math.sin(n * angle + p) for n, a, p in wobble))
            return r * math.sin(angle), r * math.cos(angle)

        home = point(0)
        for i in range(count):
            done = i / (count - 1)
            warm = 1 - 0.28 * math.exp(-done * 14)
            hill = math.sin(done * 9.4) + 0.5 * math.sin(done * 23)
            row = [
                round((start + done * s["seconds"]) * 1000),
                round(s["hr"] * warm + 5 * hill + rng.gauss(0, 1.5) + 4 * done),
            ]
            if outdoors:
                north, east = point(done * 2 * math.pi)
                row += [
                    round(done * s["km"] * 1000, 1),
                    round(s["speed"] * (1 - 0.05 * hill) + rng.gauss(0, 0.05), 3),
                    round(60 + w.climb_per_km * 1.5 * (1 + hill), 1),
                    -33.918 + north - home[0],
                    18.423 + (east - home[1]) / math.cos(math.radians(33.9)),
                ]
            samples.append({"metrics": row})
        return {
            "metricDescriptors": [
                {"metricsIndex": i, "key": key} for i, key in enumerate(keys)
            ],
            "activityDetailMetrics": samples,
        }

    # --- ranges and snapshots ---------------------------------------------

    def _mondays(self, startdate: str, enddate: str) -> list[date]:
        first = date.fromisoformat(startdate)
        days = (date.fromisoformat(enddate) - first).days + 1
        dates = (first + timedelta(days=n) for n in range(days))
        return [d for d in dates if d.weekday() == 0]

    def get_body_composition(self, startdate: str, enddate: str, /) -> Any:
        height_m = math.sqrt(self.person.weight_kg / 22.5)
        rows = []
        for day in self._mondays(startdate, enddate):
            kg = self.person.weight_kg + 2.4 * (1 - self._progress(day))
            kg += self._rng(day, "weight").gauss(0, 0.3)
            rows.append(
                {
                    "calendarDate": day.isoformat(),
                    "weight": round(kg * 1000),
                    "bmi": round(kg / height_m**2, 1),
                    "bodyFat": round(18 + kg - self.person.weight_kg, 1),
                }
            )
        return {"dateWeightList": rows}

    def get_hill_score(self, startdate: str, enddate: str, /) -> Any:
        return {
            "hillScoreDTOList": [
                {
                    "calendarDate": day.isoformat(),
                    "overallScore": round(46 + 12 * self._progress(day)),
                    "strengthScore": round(40 + 10 * self._progress(day)),
                    "enduranceScore": round(38 + 14 * self._progress(day)),
                }
                for day in self._mondays(startdate, enddate)
            ]
        }

    def get_endurance_score(self, startdate: str, enddate: str, /) -> Any:
        return {
            "groupMap": {
                day.isoformat(): {
                    "groupAverage": round(
                        5000
                        + 900 * self._progress(day)
                        + self._rng(day, "endurance").gauss(0, 40)
                    )
                }
                for day in self._mondays(startdate, enddate)
            }
        }

    def get_running_tolerance(self, startdate: str, enddate: str, /) -> Any:
        return []

    def get_training_status(self, cdate: str, /) -> Any:
        return None

    def get_race_predictions(self) -> Any:
        five = 1000 * (5 / (self.person.vo2_max * 0.0735 + 0.05))
        return {
            "time5K": round(five),
            "time10K": round(five * 2.085),
            "timeHalfMarathon": round(five * 4.6),
            "timeMarathon": round(five * 9.6),
        }

    def get_cycling_ftp(self) -> Any:
        return None

    def get_fitnessage_data(self, cdate: str, /) -> Any:
        return {
            "chronologicalAge": self.person.age,
            "fitnessAge": self.person.age - 6.4,
        }

    def get_lactate_threshold(self, *, latest: bool) -> Any:
        return None

    def _gear(self) -> list[dict[str, Any]]:
        def item(name: str, kind: str, used_for: str, km: int, limit: int):
            return {
                "uuid": f"{self.person.username}-{used_for}",
                "customMakeModel": name,
                "gearTypeName": kind,
                "gearStatusName": "active",
                "dateBegin": (self.today - timedelta(days=300)).isoformat(),
                "maximumMeters": limit * 1000,
                "for": used_for,
                "km": km,
            }

        if self.person.username == "sam":
            return [item("Trek Domane", "Bike", "biking", 3410, 0)]
        return [item("Brooks Ghost 16", "Shoes", "running", 748, 800)]

    def get_user_profile(self) -> Any:
        return {"id": 1}

    def get_gear(self, user_profile_number: str, /) -> Any:
        return self._gear()

    def get_gear_stats(self, gear_uuid: str, /) -> Any:
        km = next(g["km"] for g in self._gear() if g["uuid"] == gear_uuid)
        return {"totalDistance": km * 1000, "totalActivities": km // 9}

    # --- minute by minute -------------------------------------------------

    def _minutes(self, cdate: str, every: int):
        """(epoch ms, hour of day) through the day, up to now if it's today."""
        day = date.fromisoformat(cdate)
        start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        now = windows.now()
        end = now.hour * 60 + now.minute if day == self.today else 1440
        for minute in range(0, end, every):
            at = start + timedelta(minutes=minute)
            yield round(at.timestamp() * 1000), minute / 60

    def _awake(self, day: date, hour: float) -> bool:
        night = self._night(day)
        return night["bedtime"] + night["hours"] < hour < 22.6

    def get_heart_rates(self, cdate: str, /) -> Any:
        day = date.fromisoformat(cdate)
        rng, workout = self._rng(day, "hr"), self._workout(day)
        rest = self._night(day)["resting_hr"]
        rows = []
        for at, hour in self._minutes(cdate, 2):
            value = rest + 1 + rng.gauss(0, 1.5)
            if self._awake(day, hour):
                value = rest + 21 + 7 * math.sin(hour * 1.7) + rng.gauss(0, 5)
            if workout and workout.hour <= hour < workout.hour + 0.8:
                value = workout.avg_hr + rng.gauss(0, 5)
            rows.append([at, round(value)])
        return {"startTimestampGMT": f"{cdate}T00:00:00.0", "heartRateValues": rows}

    def get_stress_data(self, cdate: str, /) -> Any:
        day = date.fromisoformat(cdate)
        rng, stats = self._rng(day, "stress"), self.get_stats_and_body(cdate)
        high, low = stats["bodyBatteryHighestValue"], stats["bodyBatteryLowestValue"]
        night = self._night(day)
        wake = night["bedtime"] + night["hours"]
        stress, battery = [], []
        for at, hour in self._minutes(cdate, 3):
            awake = self._awake(day, hour)
            level = 34 + 14 * math.sin(hour * 0.9) if awake else 14
            stress.append([at, round(max(2, level + rng.gauss(0, 7)))])
            if hour < wake:
                charge = low + (high - low) * (0.35 + 0.65 * hour / wake)
            else:
                charge = high - (high - low) * (hour - wake) / (24 - wake)
            battery.append([at, "MEASURED", round(charge), 3.0])
        return {
            "startTimestampGMT": f"{cdate}T00:00:00.0",
            "stressValuesArray": stress,
            "bodyBatteryValuesArray": battery,
        }

    def get_spo2_data(self, cdate: str, /) -> Any:
        rng = self._rng(date.fromisoformat(cdate), "spo2")
        return {
            "startTimestampGMT": f"{cdate}T00:00:00.0",
            "spO2HourlyAverages": [
                [at, rng.choice([95, 96, 96, 97, 98])]
                for at, _ in self._minutes(cdate, 60)
            ],
        }

    def get_respiration_data(self, cdate: str, /) -> Any:
        day = date.fromisoformat(cdate)
        rng = self._rng(day, "respiration")
        return {
            "startTimestampGMT": f"{cdate}T00:00:00.0",
            "respirationValuesArray": [
                [
                    at,
                    round(
                        (16 if self._awake(day, hour) else 13.5) + rng.gauss(0, 0.8), 1
                    ),
                ]
                for at, hour in self._minutes(cdate, 4)
            ],
        }

    def connectapi(self, path: str, /) -> Any:
        if path != EVENTS_PATH or self.person.username == "maya":
            return []
        race = {"alex": ("City Half Marathon", 24, 21.1), "sam": ("Coast 100", 61, 100)}
        name, days, km = race[self.person.username]
        return [
            {
                "id": 1,
                "eventName": name,
                "date": (self.today + timedelta(days=days)).isoformat(),
                "location": "Cape Town",
                "eventType": "race",
                "completionTarget": {"value": km, "unit": "kilometer"},
            }
        ]


def source_for(conn: ConnectionLike, user_id: int) -> DemoGarmin:
    username = auth.get_user(conn, user_id)["username"]
    person = next(p for p in PEOPLE if p.username == username)
    return DemoGarmin(person, windows.today())


def seed(conn: ConnectionLike, settings: Settings) -> None:
    """Create the family. Does nothing to a database that already has users."""
    if auth.user_count(conn):
        return
    accounts: list[UserData] = []
    for person in PEOPLE:
        user_id = auth.create_user(conn, person.username, PASSWORD, person.name)
        conn.execute("UPDATE users SET garmin_linked = 1 WHERE id = ?", (user_id,))
        sync_user(conn, settings, user_id, days=HISTORY_DAYS)
        accounts.append(UserData(conn, user_id, windows.now()))
    alex, sam, maya = accounts

    for member in (sam, maya):
        family.join(conn, member.user_id, family.create_invite(alex, to_family=True))
    family.set_sharing(alex, ["movement", "workouts", "sleep", "recovery"])
    family.set_sharing(sam, ["movement", "workouts", "recovery"])
    family.set_sharing(maya, ["movement", "workouts"])
    monday, sunday = windows.calendar_period("week", alex.today)
    first, last = windows.calendar_period("month", alex.today)
    for spec in (
        family.ChallengeSpec(
            name="Most steps this week",
            metric="steps",
            mode="race",
            start_date=monday,
            end_date=sunday,
        ),
        family.ChallengeSpec(
            name="500 km together",
            metric="activity_distance_km",
            mode="together",
            target=500,
            start_date=first,
            end_date=last,
        ),
    ):
        family.create_challenge(alex, spec)
    for challenge in family.challenges(alex):
        family.join_challenge(sam, challenge.id, True)
        family.join_challenge(maya, challenge.id, True)
    for item in family.feed(alex)[:6]:
        for member in (alex, sam):
            if member.user_id != item.owner_id:
                family.cheer(member, item.owner_id, item.activity_id, True)

    goals.create(
        conn,
        alex.user_id,
        goals.GoalSpec(metric="steps", target=70000, comparison="at_least"),
    )
    goals.create(
        conn,
        alex.user_id,
        goals.GoalSpec(
            metric="activity_distance_km",
            target=120,
            comparison="at_least",
            period="month",
        ),
    )
    _keep_journal(alex)


def _keep_journal(data: UserData) -> None:
    source = source_for(data.conn, data.user_id)
    for back in range(1, 90):
        day = data.today - timedelta(days=back)
        rng = random.Random(f"journal/{day}")
        tags = ["alcohol"] if source.drank(day) else []
        tags += [t for t in ("late caffeine", "stretching") if rng.random() < 0.25]
        rough = 1 if "alcohol" in tags else 0
        journal.save(
            data,
            day.isoformat(),
            journal.EntryIn(mood=rng.choice([3, 4, 4, 5]) - rough, tags=tags),
        )
