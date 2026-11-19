"""Training plans: spec validation, lifecycle, week windows, and progress.

A plan is a goal plus a horizon plus week-by-week measurable targets.
Progress is computed at read time via goals.compute_progress with a
period='custom' GoalSpec per week window — the goals mechanism reused
verbatim, so user_id scoping is inherited through chart_spec.execute(),
never reimplemented. Plans are never written to Garmin.

This module is the only writer of plans and plan_targets. Lifecycle:
'proposed' (coach; revisable, discardable) → 'active' (accept, which
activates the linked goal in the same transaction) → 'completed' |
'abandoned'. Each transition is one function and one transaction.
"""

from dataclasses import dataclass
from datetime import date as date_type
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from garmin_dashboard import chart_spec, db
from garmin_dashboard import goals as goals_mod
from garmin_dashboard.db import ConnectionLike
from garmin_dashboard.goals import InvalidTransition, NotFound

MAX_WEEKS = 26
MAX_TARGETS_PER_WEEK = 6


class TargetSpec(BaseModel):
    """One weekly measurable target. No user_id/plan_id: scoping and linkage
    are applied by the caller, never by a model."""

    model_config = ConfigDict(extra="ignore")

    metric: str
    comparison: goals_mod.Comparison
    target: float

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


class WeekSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    week: int = Field(ge=1, le=MAX_WEEKS)
    targets: list[TargetSpec] = Field(min_length=1, max_length=MAX_TARGETS_PER_WEEK)


class PlanSpec(BaseModel):
    """A validated description of one plan. Weeks may be sparse (a missing
    week is a rest week); plan length is the highest week index."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=80)
    rationale: str | None = Field(default=None, max_length=2000)
    start_date: str
    weeks: list[WeekSpec] = Field(min_length=1)

    @field_validator("start_date")
    @classmethod
    def monday_iso(cls, value: str) -> str:
        try:
            parsed = date_type.fromisoformat(value)
        except ValueError:
            raise ValueError(f"{value!r} is not a YYYY-MM-DD date") from None
        if parsed.weekday() != 0:
            raise ValueError(
                f"start_date must be a Monday (weeks run Mon-Sun); {value} is not"
            )
        # Normalise: fromisoformat also accepts "20260803" and week dates.
        return parsed.isoformat()

    @model_validator(mode="after")
    def weeks_unique_and_targets_distinct(self) -> PlanSpec:
        seen_weeks: set[int] = set()
        for week in self.weeks:
            if week.week in seen_weeks:
                raise ValueError(f"week {week.week} is listed more than once")
            seen_weeks.add(week.week)
            seen_targets: set[tuple[str, str]] = set()
            for target in week.targets:
                key = (target.metric, target.comparison)
                if key in seen_targets:
                    raise ValueError(
                        f"duplicate target {target.metric}/{target.comparison}"
                        f" in week {week.week}"
                    )
                seen_targets.add(key)
        return self

    @property
    def num_weeks(self) -> int:
        return max(w.week for w in self.weeks)

    @property
    def end_date(self) -> str:
        start = date_type.fromisoformat(self.start_date)
        return (start + timedelta(days=self.num_weeks * 7 - 1)).isoformat()


def week_window(start_date: str, week: int) -> tuple[str, str]:
    """Week N's Mon-Sun window, 1-based from the plan's Monday start."""
    start = date_type.fromisoformat(start_date) + timedelta(days=(week - 1) * 7)
    return start.isoformat(), (start + timedelta(days=6)).isoformat()


def current_week(
    start_date: str, end_date: str, today: date_type | None = None
) -> int | None:
    """1-based week index for today, or None outside the plan's horizon."""
    effective_today = today or datetime.now().astimezone().date()
    start = date_type.fromisoformat(start_date)
    end = date_type.fromisoformat(end_date)
    if effective_today < start or effective_today > end:
        return None
    return (effective_today - start).days // 7 + 1


def num_weeks(start_date: str, end_date: str) -> int:
    """Plan length from its stored bounds — the inverse of PlanSpec.end_date."""
    start = date_type.fromisoformat(start_date)
    end = date_type.fromisoformat(end_date)
    return ((end - start).days + 1) // 7


def target_progress(
    conn: ConnectionLike,
    user_id: int,
    target: TargetSpec,
    window: tuple[str, str],
    today: date_type | None = None,
) -> goals_mod.GoalProgress:
    """One target's actual over one week window."""
    return goals_mod.compute_progress(
        conn,
        user_id,
        goals_mod.GoalSpec(
            metric=target.metric,
            target=target.target,
            comparison=target.comparison,
            period="custom",
            start_date=window[0],
            end_date=window[1],
        ),
        today,
    )


@dataclass(frozen=True)
class Plan:
    id: int
    goal_id: int
    name: str
    rationale: str | None
    state: str
    start_date: str
    end_date: str
    created_at: str
    goal: goals_mod.Goal

    @property
    def num_weeks(self) -> int:
        return num_weeks(self.start_date, self.end_date)

    def current_week(self, today: date_type | None = None) -> int | None:
        return current_week(self.start_date, self.end_date, today)


@dataclass(frozen=True)
class TargetStatus:
    metric: str
    comparison: str
    target: float
    progress: goals_mod.GoalProgress

    @property
    def met(self) -> bool | None:
        """None = no data yet, never vacuously met or unmet."""
        if self.progress.current_value is None:
            return None
        return self.progress.achieved


@dataclass(frozen=True)
class WeekStatus:
    week: int
    start: str
    end: str
    current: bool
    targets: list[TargetStatus]


_COLUMNS = "id, goal_id, name, rationale, state, start_date, end_date, created_at"


def _plan(conn: ConnectionLike, user_id: int, row) -> Plan:
    goal = goals_mod.get(conn, user_id, row["goal_id"], include_archived=True)
    return Plan(**dict(row), goal=goal)


def get(conn: ConnectionLike, user_id: int, plan_id: int) -> Plan:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM plans WHERE id = ? AND user_id = ?",
        (plan_id, user_id),
    ).fetchone()
    if row is None:
        raise NotFound("Plan not found")
    return _plan(conn, user_id, row)


def list_plans(
    conn: ConnectionLike, user_id: int, state: str | None = None
) -> list[Plan]:
    """Newest first, optionally only one state."""
    sql = f"SELECT {_COLUMNS} FROM plans WHERE user_id = ?"
    params: list = [user_id]
    if state is not None:
        sql += " AND state = ?"
        params.append(state)
    rows = conn.execute(sql + " ORDER BY created_at DESC, id DESC", params).fetchall()
    return [_plan(conn, user_id, row) for row in rows]


def _targets(
    conn: ConnectionLike, user_id: int, plan_id: int, week: int | None = None
) -> list[tuple[int, TargetSpec]]:
    sql = (
        "SELECT week, metric, comparison, target FROM plan_targets"
        " WHERE plan_id = ? AND user_id = ?"
    )
    params: list = [plan_id, user_id]
    if week is not None:
        sql += " AND week = ?"
        params.append(week)
    rows = conn.execute(sql + " ORDER BY week, id", params).fetchall()
    return [
        (
            row["week"],
            TargetSpec(
                metric=row["metric"],
                comparison=row["comparison"],
                target=row["target"],
            ),
        )
        for row in rows
    ]


def _week_status(
    conn: ConnectionLike,
    user_id: int,
    plan: Plan,
    week: int,
    targets: list[TargetSpec],
    today: date_type | None,
) -> WeekStatus:
    window = week_window(plan.start_date, week)
    return WeekStatus(
        week=week,
        start=window[0],
        end=window[1],
        current=week == plan.current_week(today),
        targets=[
            TargetStatus(
                metric=t.metric,
                comparison=t.comparison,
                target=t.target,
                progress=target_progress(conn, user_id, t, window, today),
            )
            for t in targets
        ],
    )


def week_status(
    conn: ConnectionLike,
    user_id: int,
    plan: Plan,
    week: int,
    today: date_type | None = None,
) -> WeekStatus:
    """One week's targets with actuals; no targets = a rest week."""
    targets = [t for _, t in _targets(conn, user_id, plan.id, week)]
    return _week_status(conn, user_id, plan, week, targets, today)


def weeks(
    conn: ConnectionLike, user_id: int, plan: Plan, today: date_type | None = None
) -> list[WeekStatus]:
    """Every week of the horizon, rest weeks included."""
    by_week: dict[int, list[TargetSpec]] = {}
    for week, target in _targets(conn, user_id, plan.id):
        by_week.setdefault(week, []).append(target)
    return [
        _week_status(conn, user_id, plan, week, by_week.get(week, []), today)
        for week in range(1, plan.num_weeks + 1)
    ]


def _insert_targets(
    conn: ConnectionLike, user_id: int, plan_id: int, spec: PlanSpec
) -> None:
    for week in spec.weeks:
        for target in week.targets:
            conn.execute(
                "INSERT INTO plan_targets"
                " (plan_id, user_id, week, metric, comparison, target)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    plan_id,
                    user_id,
                    week.week,
                    target.metric,
                    target.comparison,
                    target.target,
                ),
            )


def propose(
    conn: ConnectionLike,
    user_id: int,
    goal_spec: goals_mod.GoalSpec,
    plan_spec: PlanSpec,
) -> tuple[int, int]:
    """Insert the proposed goal + plan + targets in one transaction: a failed
    half must not leave an orphaned proposal. Returns (goal_id, plan_id)."""
    with db.transaction(conn):
        goal_id = goals_mod.propose(conn, user_id, goal_spec)
        plan_row = conn.execute(
            "INSERT INTO plans (user_id, goal_id, name, rationale, start_date,"
            " end_date) VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
            (
                user_id,
                goal_id,
                plan_spec.name,
                plan_spec.rationale,
                plan_spec.start_date,
                plan_spec.end_date,
            ),
        ).fetchone()
        _insert_targets(conn, user_id, plan_row["id"], plan_spec)
    return goal_id, plan_row["id"]


def revise(
    conn: ConnectionLike,
    user_id: int,
    plan_id: int,
    goal_spec: goals_mod.GoalSpec,
    plan_spec: PlanSpec,
) -> Plan:
    """Full-replace a proposed plan: metadata, linked goal, and targets swap
    together or not at all. Active plans change only via a new proposal."""
    plan = get(conn, user_id, plan_id)
    if plan.state != "proposed":
        raise InvalidTransition(
            f"Only proposed plans can be revised; this plan is {plan.state}"
        )
    with db.transaction(conn):
        goals_mod.update(conn, user_id, plan.goal_id, goal_spec.model_dump())
        conn.execute(
            "UPDATE plans SET name = ?, rationale = ?, start_date = ?, end_date = ?"
            " WHERE id = ? AND user_id = ?",
            (
                plan_spec.name,
                plan_spec.rationale,
                plan_spec.start_date,
                plan_spec.end_date,
                plan_id,
                user_id,
            ),
        )
        conn.execute(
            "DELETE FROM plan_targets WHERE plan_id = ? AND user_id = ?",
            (plan_id, user_id),
        )
        _insert_targets(conn, user_id, plan_id, plan_spec)
    return get(conn, user_id, plan_id)


def accept(conn: ConnectionLike, user_id: int, plan_id: int) -> Plan:
    """proposed -> active, and the linked proposed goal activates in the same
    transaction — they were proposed together, they activate together."""
    plan = get(conn, user_id, plan_id)
    if plan.state != "proposed":
        raise InvalidTransition("Plan is not proposed")
    with db.transaction(conn):
        conn.execute(
            "UPDATE plans SET state = 'active' WHERE id = ? AND user_id = ?",
            (plan_id, user_id),
        )
        conn.execute(
            "UPDATE goals SET state = 'active'"
            " WHERE id = ? AND user_id = ? AND state = 'proposed'",
            (plan.goal_id, user_id),
        )
    return get(conn, user_id, plan_id)


def finish(
    conn: ConnectionLike,
    user_id: int,
    plan_id: int,
    state: Literal["completed", "abandoned"],
) -> Plan:
    """active -> completed | abandoned. History stays queryable."""
    plan = get(conn, user_id, plan_id)
    if plan.state != "active":
        raise InvalidTransition("Plan is not active")
    conn.execute(
        "UPDATE plans SET state = ? WHERE id = ? AND user_id = ?",
        (state, plan_id, user_id),
    )
    return get(conn, user_id, plan_id)


def discard(conn: ConnectionLike, user_id: int, plan_id: int) -> None:
    """Discard a proposed plan and its proposed goal — both unwanted. The
    goal DELETE cascades to the plan and its targets (FK). Active plans are
    abandoned, never deleted."""
    plan = get(conn, user_id, plan_id)
    if plan.state != "proposed":
        raise InvalidTransition("Only proposed plans can be discarded")
    with db.transaction(conn):
        conn.execute(
            "DELETE FROM goals WHERE id = ? AND user_id = ? AND state = 'proposed'",
            (plan.goal_id, user_id),
        )
        # Rows from before goals.update refused standalone activation can
        # pair an active goal with a proposed plan: keep the goal, drop the plan.
        conn.execute(
            "DELETE FROM plans WHERE id = ? AND user_id = ?", (plan_id, user_id)
        )
