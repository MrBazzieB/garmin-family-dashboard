"""Per-user reads behind the dashboard summary, the Coach snapshot and the
Coach tools — one query per concept, so every caller gets the same answer.

UserData is built once per request (api/deps.py) from the session user and
carries that user's id: no method takes a user_id, so scoping is enforced
here rather than repeated as a WHERE clause in every caller. It also carries
the request's one `now` (deps.now), with `today` derived from it, so every
window it resolves agrees.
Units come from chart_spec.METRICS scales; "latest X" always means the
newest row where X is present, never a newer row where X is null.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from garmin_dashboard import chart_spec, db, windows
from garmin_dashboard.db import ConnectionLike

_RACE_PREDICTION_KEYS = ("time5K", "time10K", "timeHalfMarathon", "timeMarathon")


@dataclass(frozen=True)
class DailySummary:
    date: str
    steps: int | None
    step_goal: int | None
    resting_hr: int | None
    body_battery: int | None


@dataclass(frozen=True)
class Reading:
    """One metric's newest present value, in the metric's display unit."""

    date: str
    value: float


@dataclass(frozen=True)
class Readiness:
    date: str
    score: int
    level: str | None
    feedback: str | None


@dataclass(frozen=True)
class Hrv:
    date: str
    status: str
    last_night_avg: float | None


@dataclass(frozen=True)
class Vo2Max:
    value: float
    measured_on: str | None


@dataclass(frozen=True)
class Activity:
    activity_id: str
    date: str
    start_time_local: str | None
    activity_type: str | None
    name: str | None
    duration_seconds: float | None
    distance_m: float | None
    calories: int | None
    avg_hr: int | None

    @property
    def minutes(self) -> float:
        hours = chart_spec.METRICS["activity_duration_hours"].scale
        return (self.duration_seconds or 0) * hours * 60

    @property
    def km(self) -> float:
        return (self.distance_m or 0) * chart_spec.METRICS["activity_distance_km"].scale


@dataclass(frozen=True)
class Race:
    event_id: int
    name: str
    date: str
    location: str | None
    event_type: str | None
    target_value: float | None
    target_unit: str | None


class UserData:
    def __init__(self, conn: ConnectionLike, user_id: int, now: datetime) -> None:
        self.conn = conn
        self.user_id = user_id
        self.now = now
        self.today = now.date()

    def _one(self, sql: str, *params):
        return self.conn.execute(sql, (self.user_id, *params)).fetchone()

    def _all(self, sql: str, *params) -> list:
        return self.conn.execute(sql, (self.user_id, *params)).fetchall()

    def latest_daily(self) -> DailySummary | None:
        """The newest daily_summary row — one day's numbers together."""
        row = self._one(
            "SELECT date, steps, step_goal, resting_hr,"
            " body_battery_current AS body_battery FROM daily_summary"
            " WHERE user_id = ? ORDER BY date DESC LIMIT 1"
        )
        return DailySummary(**dict(row)) if row else None

    def latest(self, metric: str) -> Reading | None:
        """Newest present value of any chart_spec metric, scaled."""
        m = chart_spec.METRICS[metric]
        row = self._one(
            f"SELECT date, {m.column} AS value FROM {m.table}"
            f" WHERE user_id = ? AND {m.column} IS NOT NULL"
            " ORDER BY date DESC LIMIT 1"
        )
        return Reading(row["date"], row["value"] * m.scale) if row else None

    def latest_readiness(self) -> Readiness | None:
        row = self._one(
            "SELECT date, readiness_score AS score, readiness_level AS level,"
            " readiness_feedback AS feedback FROM performance_daily"
            " WHERE user_id = ? AND readiness_score IS NOT NULL"
            " ORDER BY date DESC LIMIT 1"
        )
        return Readiness(**dict(row)) if row else None

    def latest_hrv(self) -> Hrv | None:
        # hrv_status is written by a separate guarded endpoint and can be
        # present on days where readiness_score was not computed.
        row = self._one(
            "SELECT date, hrv_status AS status, hrv_last_night_avg AS last_night_avg"
            " FROM performance_daily WHERE user_id = ? AND hrv_status IS NOT NULL"
            " ORDER BY date DESC LIMIT 1"
        )
        return Hrv(**dict(row)) if row else None

    def latest_vo2_max(self) -> Vo2Max | None:
        row = self._one(
            "SELECT value, measured_on FROM performance_snapshot"
            " WHERE user_id = ? AND kind = 'vo2_max' AND value IS NOT NULL"
            " ORDER BY date DESC LIMIT 1"
        )
        return Vo2Max(**dict(row)) if row else None

    def race_predictions(self) -> dict[str, int] | None:
        """Garmin's predicted race times in seconds; a malformed stored payload
        reads as no predictions, never an error."""
        row = self._one(
            "SELECT raw_json FROM performance_snapshot WHERE user_id = ?"
            " AND kind = 'race_predictions' ORDER BY date DESC LIMIT 1"
        )
        if not row or not row["raw_json"]:
            return None
        try:
            payload = json.loads(row["raw_json"])
            if not isinstance(payload, dict):
                return None
            return {
                key: int(payload[key])
                for key in _RACE_PREDICTION_KEYS
                if isinstance(payload.get(key), (int, float))
            } or None
        # PEP 758 unparenthesized except tuple (Python 3.14+, which this project
        # requires). Not the Python 2 two-argument form; ruff format enforces it.
        # OverflowError: json.loads accepts the non-standard literal Infinity,
        # which passes the isinstance(float) filter and then blows up in int().
        except ValueError, TypeError, AttributeError, OverflowError:
            return None

    def rolling_avg(
        self, metric: str, days: int, offset: int = 0, min_days: int = 1
    ) -> float | None:
        """Average daily value of `metric` over the `days` local days ending
        `offset` days before today (offset=days is the window before). None
        when fewer than `min_days` of them have a value."""
        m = chart_spec.METRICS[metric]
        start, end = windows.rolling(days, self.today, offset)
        row = self._one(
            f"SELECT AVG(value) AS v, COUNT(*) AS n FROM (SELECT {m.aggregation}({m.column})"
            f" AS value FROM {m.table} WHERE user_id = ? AND date BETWEEN ? AND ?"
            f" AND {m.column} IS NOT NULL GROUP BY date)",
            start,
            end,
        )
        return None if row["n"] < max(1, min_days) else row["v"] * m.scale

    def recent_activities(
        self, limit: int = 10, activity_type: str | None = None
    ) -> list[Activity]:
        """Newest first."""
        sql = (
            "SELECT activity_id, date, start_time_local, activity_type, name,"
            " duration_seconds, distance_m, calories, avg_hr FROM activities"
            " WHERE user_id = ?"
        )
        params: list = []
        if activity_type:
            sql += " AND activity_type = ?"
            params.append(activity_type)
        sql += " ORDER BY date DESC, start_time_local DESC LIMIT ?"
        params.append(limit)
        return [Activity(**dict(row)) for row in self._all(sql, *params)]

    def upcoming_races(self) -> list[Race]:
        """Today onwards, soonest first: a race today still shows; one that
        passed into yesterday between syncs does not."""
        rows = self._all(
            "SELECT event_id, name, date, location, event_type, target_value,"
            " target_unit FROM race_events WHERE user_id = ? AND date >= ?"
            " ORDER BY date",
            self.today.isoformat(),
        )
        return [Race(**dict(row)) for row in rows]

    def _settings_blob(self) -> dict:
        row = self._one("SELECT raw_json FROM user_settings WHERE user_id = ?")
        if row is None or not row["raw_json"]:
            return {}
        try:
            payload = json.loads(row["raw_json"])
        except ValueError:
            return {}
        return payload if isinstance(payload, dict) else {}

    def setting(self, key: str) -> Any:
        """One app setting from user_settings.raw_json; None if absent or the
        blob is unreadable. Callers validate the shape."""
        return self._settings_blob().get(key)

    def update_setting(self, key: str, update: Callable[[Any], Any]) -> None:
        """Read-merge-write one key in one transaction, leaving the other keys
        (coach settings, dashboard layout, ...) untouched."""
        with db.transaction(self.conn):
            payload = self._settings_blob()
            payload[key] = update(payload.get(key))
            self.conn.execute(
                "INSERT INTO user_settings (user_id, raw_json, synced_at)"
                " VALUES (?, ?, datetime('now'))"
                " ON CONFLICT(user_id) DO UPDATE SET raw_json = excluded.raw_json,"
                " synced_at = excluded.synced_at",
                (self.user_id, json.dumps(payload)),
            )
