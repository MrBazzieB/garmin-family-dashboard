"""Training plans: spec validation, week windows, and computed progress.

A plan is a goal plus a horizon plus week-by-week measurable targets.
Progress is computed at read time via goals.compute_progress with a
period='custom' GoalSpec per week window — the goals mechanism reused
verbatim, so user_id scoping is inherited through chart_spec.execute(),
never reimplemented. Plans are never written to Garmin.
"""

from datetime import date as date_type
from datetime import datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from garmin_dashboard import chart_spec
from garmin_dashboard import goals as goals_mod
from garmin_dashboard.db import ConnectionLike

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


def target_progress(
    conn: ConnectionLike,
    user_id: int,
    target,
    window: tuple[str, str],
) -> goals_mod.GoalProgress:
    """One target's actual over one week window. `target` needs .metric /
    .comparison / .target attributes (TargetSpec) or mapping access
    (sqlite3.Row) — normalise to the spec here."""
    if not isinstance(target, TargetSpec):
        target = TargetSpec(
            metric=target["metric"],
            comparison=target["comparison"],
            target=target["target"],
        )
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
    )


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


def create_proposal(
    conn: ConnectionLike,
    user_id: int,
    goal_spec: goals_mod.GoalSpec,
    plan_spec: PlanSpec,
) -> tuple[int, int]:
    """Insert the proposed goal + plan + targets in one transaction: a failed
    half must not leave an orphaned proposal. Connections are autocommit, so
    the transaction is explicit."""
    conn.execute("BEGIN")
    try:
        goal_row = conn.execute(
            "INSERT INTO goals (user_id, metric, target, comparison, period,"
            " start_date, end_date, source, state)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'coach', 'proposed') RETURNING id",
            (
                user_id,
                goal_spec.metric,
                goal_spec.target,
                goal_spec.comparison,
                goal_spec.period,
                goal_spec.start_date,
                goal_spec.end_date,
            ),
        ).fetchone()
        plan_row = conn.execute(
            "INSERT INTO plans (user_id, goal_id, name, rationale, start_date,"
            " end_date) VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
            (
                user_id,
                goal_row["id"],
                plan_spec.name,
                plan_spec.rationale,
                plan_spec.start_date,
                plan_spec.end_date,
            ),
        ).fetchone()
        _insert_targets(conn, user_id, plan_row["id"], plan_spec)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return goal_row["id"], plan_row["id"]


def replace_proposal(
    conn: ConnectionLike,
    user_id: int,
    plan_id: int,
    goal_id: int,
    goal_spec: goals_mod.GoalSpec,
    plan_spec: PlanSpec,
) -> None:
    """Full-replace a *proposed* plan (the caller enforces state): metadata,
    linked goal, and targets swap together or not at all."""
    conn.execute("BEGIN")
    try:
        conn.execute(
            "UPDATE goals SET metric = ?, target = ?, comparison = ?, period = ?,"
            " start_date = ?, end_date = ? WHERE id = ? AND user_id = ?",
            (
                goal_spec.metric,
                goal_spec.target,
                goal_spec.comparison,
                goal_spec.period,
                goal_spec.start_date,
                goal_spec.end_date,
                goal_id,
                user_id,
            ),
        )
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
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
