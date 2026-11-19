"""App-native goals: spec, lifecycle, window resolution, and progress.

A goal is a metric plus a target plus a window — exactly what chart_spec
already resolves. Progress flows through chart_spec.execute(), never a bespoke
query, so it inherits the user_id scoping instead of adding a second SQL path.
Goals are never written to Garmin.

This module is the only writer of the goals table; plans.py moves a plan's
goal through the *_with_plan functions inside its own transaction.
Lifecycle: a user creates ('user', 'active'); the coach proposes ('coach',
'proposed'); the user activates a standalone proposal, or accepts/discards it
with its pending plan (plans.py) — never on its own. DELETE archives. Each
transition checks and writes in one db.transaction.
"""

from dataclasses import dataclass
from datetime import date as date_type
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from garmin_dashboard import chart_spec, db, windows
from garmin_dashboard.db import ConnectionLike

Comparison = Literal["at_least", "at_most"]
Period = Literal["day", "week", "month", "custom"]
Source = Literal["user", "coach"]
GoalState = Literal["proposed", "active"]
# Defined here, not in plans.py, because a Goal record carries its plan's state.
PlanState = Literal["proposed", "active", "completed", "abandoned"]


class NotFound(LookupError):
    """No such row for this user. Cross-user, archived and never-existed all
    raise the same message, so another user's ids are not probeable."""


class InvalidTransition(Exception):
    """The requested lifecycle move is not allowed from the current state."""


class GoalSpec(BaseModel):
    """A validated description of one goal.

    Deliberately has no user_id, source, or state: scoping and provenance are
    applied by the API layer from the session, never by the caller or a model.
    The M12 coach emits exactly this shape.
    """

    model_config = ConfigDict(extra="ignore")

    metric: str = Field(description="A metric name from the catalogue.")
    target: float = Field(description="Greater than 0.")
    comparison: Comparison
    period: Period = "week"
    start_date: str | None = Field(
        default=None, description="YYYY-MM-DD; with end_date, only for 'custom'."
    )
    end_date: str | None = Field(default=None, description="YYYY-MM-DD.")

    @field_validator("metric")
    @classmethod
    def known_metric(cls, value: str) -> str:
        if value not in chart_spec.METRICS:
            raise ValueError(
                f"Unknown metric {value!r}."
                f" Valid metrics: {', '.join(sorted(chart_spec.METRICS))}"
            )
        return value

    @field_validator("target")
    @classmethod
    def positive_target(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("target must be greater than 0")
        return value

    @field_validator("start_date", "end_date")
    @classmethod
    def iso_date(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            parsed = date_type.fromisoformat(value)
        except ValueError:
            raise ValueError(f"{value!r} is not a YYYY-MM-DD date") from None
        # Normalise: fromisoformat also accepts "20260722" and week dates, which
        # would compare wrongly against the DB's YYYY-MM-DD text dates.
        return parsed.isoformat()

    @model_validator(mode="after")
    def custom_period_needs_bounds(self) -> GoalSpec:
        if self.period == "custom" and not (self.start_date and self.end_date):
            raise ValueError(
                "period='custom' requires both start_date and end_date (YYYY-MM-DD)"
            )
        return self


class GoalProgress(BaseModel):
    window_start: str
    window_end: str
    current_value: float | None
    progress_pct: float | None
    achieved: bool


def window(spec: GoalSpec, today: date_type) -> windows.Window:
    """Calendar windows, resolved at read time: 'this week' is always the
    current week."""
    if spec.period == "custom":
        return spec.start_date, spec.end_date  # type: ignore[return-value]
    return windows.calendar_period(spec.period, today)


def compute_progress(
    conn: ConnectionLike,
    user_id: int,
    spec: GoalSpec,
    today: date_type,
) -> GoalProgress:
    """Progress = the metric's own aggregation over the goal window, compared
    against the target. The data query is chart_spec.execute(), so user_id
    scoping is inherited, not reimplemented."""
    window_start, window_end = window(spec, today)
    series = chart_spec.execute(
        conn,
        user_id,
        chart_spec.ChartSpec(
            metric=spec.metric,
            range="custom",
            start=window_start,
            end=window_end,
            granularity="day",  # goals always aggregate over day buckets
        ),
        today,
    )
    values = [p.value for p in series[0].points if p.value is not None]
    if not values:
        # No data is "no data yet", not 0% — a zero would read as a fact, and
        # for at_most it would read as vacuously achieved.
        return GoalProgress(
            window_start=window_start,
            window_end=window_end,
            current_value=None,
            progress_pct=None,
            achieved=False,
        )
    current = chart_spec.aggregate(spec.metric, values)
    achieved = (
        current >= spec.target
        if spec.comparison == "at_least"
        else current <= spec.target
    )
    return GoalProgress(
        window_start=window_start,
        window_end=window_end,
        current_value=round(current, 2),
        progress_pct=round(current / spec.target * 100, 1),
        achieved=achieved,
    )


@dataclass(frozen=True)
class Goal:
    id: int
    metric: str
    target: float
    comparison: str
    period: str
    start_date: str | None
    end_date: str | None
    source: str
    state: str
    created_at: str
    plan_id: int | None
    plan_state: PlanState | None

    @property
    def spec(self) -> GoalSpec:
        return GoalSpec(**self._spec_fields())

    def _spec_fields(self) -> dict:
        return {
            "metric": self.metric,
            "target": self.target,
            "comparison": self.comparison,
            "period": self.period,
            "start_date": self.start_date,
            "end_date": self.end_date,
        }

    @property
    def awaits_plan(self) -> bool:
        """Proposed together with a still-pending plan: it is accepted or
        discarded with that plan, never on its own."""
        return self.plan_state == "proposed"


_SELECT = (
    "SELECT g.id, g.metric, g.target, g.comparison, g.period, g.start_date,"
    " g.end_date, g.source, g.state, g.created_at,"
    " p.id AS plan_id, p.state AS plan_state"
    " FROM goals g LEFT JOIN plans p ON p.goal_id = g.id AND p.user_id = g.user_id"
)


def _goal(row) -> Goal:
    return Goal(**dict(row))


def get(
    conn: ConnectionLike, user_id: int, goal_id: int, include_archived: bool = False
) -> Goal:
    sql = _SELECT + " WHERE g.id = ? AND g.user_id = ?"
    if not include_archived:
        sql += " AND g.archived_at IS NULL"
    row = conn.execute(sql, (goal_id, user_id)).fetchone()
    if row is None:
        raise NotFound("Goal not found")
    return _goal(row)


def list_goals(conn: ConnectionLike, user_id: int) -> list[Goal]:
    """Live (unarchived) goals: active first, then proposals, newest first."""
    rows = conn.execute(
        _SELECT + " WHERE g.user_id = ? AND g.archived_at IS NULL"
        " ORDER BY g.state = 'proposed', g.created_at DESC, g.id DESC",
        (user_id,),
    ).fetchall()
    return [_goal(row) for row in rows]


def _insert(
    conn: ConnectionLike, user_id: int, spec: GoalSpec, source: str, state: str
) -> int:
    row = conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period,"
        " start_date, end_date, source, state)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
        (
            user_id,
            spec.metric,
            spec.target,
            spec.comparison,
            spec.period,
            spec.start_date,
            spec.end_date,
            source,
            state,
        ),
    ).fetchone()
    return int(row["id"])


def create(conn: ConnectionLike, user_id: int, spec: GoalSpec) -> Goal:
    """A user's own goal: active immediately."""
    return get(conn, user_id, _insert(conn, user_id, spec, "user", "active"))


def propose(conn: ConnectionLike, user_id: int, spec: GoalSpec) -> int:
    """A coach proposal: inert until the user accepts it."""
    return _insert(conn, user_id, spec, "coach", "proposed")


def update(
    conn: ConnectionLike,
    user_id: int,
    goal_id: int,
    changes: dict,
    activate: bool = False,
) -> Goal:
    """Merge `changes` over the stored goal and re-validate the whole, so a
    partial update can't leave an invalid row (raises ValidationError).
    `activate` is the Accept of a standalone proposal. Read and write share
    one transaction, so a concurrent update or archive can't be lost."""
    with db.transaction(conn):
        goal = get(conn, user_id, goal_id)
        if activate and goal.awaits_plan:
            raise InvalidTransition(
                "Goal belongs to a pending plan; accept or discard the plan instead"
            )
        spec = GoalSpec(**(goal._spec_fields() | changes))
        state = "active" if activate else goal.state
        conn.execute(
            "UPDATE goals SET metric = ?, target = ?, comparison = ?, period = ?,"
            " start_date = ?, end_date = ?, state = ? WHERE id = ? AND user_id = ?",
            (
                spec.metric,
                spec.target,
                spec.comparison,
                spec.period,
                spec.start_date,
                spec.end_date,
                state,
                goal_id,
                user_id,
            ),
        )
        return get(conn, user_id, goal_id)


def archive(conn: ConnectionLike, user_id: int, goal_id: int) -> None:
    """Archive, never hard-delete: a completed goal's history survives."""
    with db.transaction(conn):
        goal = get(conn, user_id, goal_id)
        if goal.awaits_plan:
            raise InvalidTransition(
                "Goal belongs to a pending plan; discard the plan instead"
            )
        conn.execute(
            "UPDATE goals SET archived_at = datetime('now')"
            " WHERE id = ? AND user_id = ?",
            (goal_id, user_id),
        )


def activate_with_plan(conn: ConnectionLike, user_id: int, goal_id: int) -> None:
    """The goal half of plans.accept, run inside its transaction."""
    conn.execute(
        "UPDATE goals SET state = 'active'"
        " WHERE id = ? AND user_id = ? AND state = 'proposed'",
        (goal_id, user_id),
    )


def discard_with_plan(conn: ConnectionLike, user_id: int, goal_id: int) -> None:
    """The goal half of plans.discard, run inside its transaction. Only a
    still-proposed goal goes; the DELETE cascades to its plan (FK)."""
    conn.execute(
        "DELETE FROM goals WHERE id = ? AND user_id = ? AND state = 'proposed'",
        (goal_id, user_id),
    )


def progress(
    conn: ConnectionLike, user_id: int, goal: Goal, today: date_type
) -> GoalProgress | None:
    """None while proposed: a proposal is inert, so a misread from the coach
    can't colour the dashboard."""
    if goal.state != "active":
        return None
    return compute_progress(conn, user_id, goal.spec, today)
