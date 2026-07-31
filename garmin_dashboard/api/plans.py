"""Plans routes: read/track/accept/discard. Plans are only ever *created* by
the coach's propose_plan tool — there is no POST /api/plans, mirroring the
rule that a request can never write state='proposed'."""

import sqlite3
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from garmin_dashboard import auth, chart_spec, coach, llm, plans

router = APIRouter(prefix="/api/plans", tags=["plans"])


class GoalSummary(BaseModel):
    id: int
    metric: str
    label: str
    unit: str
    target: float
    comparison: str
    period: str
    state: str


class TargetOut(BaseModel):
    metric: str
    label: str
    unit: str
    comparison: str
    target: float
    actual: float | None
    progress_pct: float | None
    met: bool | None  # null = no data yet, never vacuously met/unmet


class WeekOut(BaseModel):
    week: int
    start: str
    end: str
    current: bool
    targets: list[TargetOut]


class PlanListItem(BaseModel):
    id: int
    goal_id: int
    name: str
    state: str
    start_date: str
    end_date: str
    weeks: int
    current_week: int | None
    goal: GoalSummary


class PlanOut(BaseModel):
    id: int
    goal_id: int
    name: str
    rationale: str | None
    state: str
    start_date: str
    end_date: str
    created_at: str
    current_week: int | None
    goal: GoalSummary
    weeks: list[WeekOut]


class PlansResponse(BaseModel):
    plans: list[PlanListItem]


class StateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 'active' is reachable only via /accept; 'proposed' only via the coach.
    state: Literal["completed", "abandoned"]


def _fetch_owned(conn, user_id: int, plan_id: int) -> sqlite3.Row:
    """404 for cross-user and never-existed alike — byte-identical, so another
    user's plan ids are not probeable (the house pattern)."""
    row = conn.execute(
        "SELECT * FROM plans WHERE id = ? AND user_id = ?", (plan_id, user_id)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return row


def _goal_summary(conn, user_id: int, goal_id: int) -> GoalSummary:
    row = conn.execute(
        "SELECT * FROM goals WHERE id = ? AND user_id = ?", (goal_id, user_id)
    ).fetchone()
    metric = chart_spec.METRICS[row["metric"]]
    return GoalSummary(
        id=row["id"],
        metric=row["metric"],
        label=metric.label,
        unit=metric.unit,
        target=row["target"],
        comparison=row["comparison"],
        period=row["period"],
        state=row["state"],
    )


def _num_weeks(row: sqlite3.Row) -> int:
    start = date.fromisoformat(row["start_date"])
    end = date.fromisoformat(row["end_date"])
    return ((end - start).days + 1) // 7


def _to_out(conn, user_id: int, row: sqlite3.Row) -> PlanOut:
    total = _num_weeks(row)
    current = plans.current_week(row["start_date"], row["end_date"])
    target_rows = conn.execute(
        "SELECT * FROM plan_targets WHERE plan_id = ? AND user_id = ?"
        " ORDER BY week, id",
        (row["id"], user_id),
    ).fetchall()
    by_week: dict[int, list[sqlite3.Row]] = {}
    for t in target_rows:
        by_week.setdefault(t["week"], []).append(t)
    weeks: list[WeekOut] = []
    for week in range(1, total + 1):
        window = plans.week_window(row["start_date"], week)
        targets = []
        for t in by_week.get(week, []):
            metric = chart_spec.METRICS[t["metric"]]
            progress = plans.target_progress(conn, user_id, t, window)
            targets.append(
                TargetOut(
                    metric=t["metric"],
                    label=metric.label,
                    unit=metric.unit,
                    comparison=t["comparison"],
                    target=t["target"],
                    actual=progress.current_value,
                    progress_pct=progress.progress_pct,
                    met=None if progress.current_value is None else progress.achieved,
                )
            )
        weeks.append(
            WeekOut(
                week=week,
                start=window[0],
                end=window[1],
                current=week == current,
                targets=targets,
            )
        )
    return PlanOut(
        id=row["id"],
        goal_id=row["goal_id"],
        name=row["name"],
        rationale=row["rationale"],
        state=row["state"],
        start_date=row["start_date"],
        end_date=row["end_date"],
        created_at=row["created_at"],
        current_week=current,
        goal=_goal_summary(conn, user_id, row["goal_id"]),
        weeks=weeks,
    )


@router.get("", response_model=PlansResponse)
def list_plans(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> PlansResponse:
    conn = request.app.state.conn
    user_id = int(user["id"])
    rows = conn.execute(
        "SELECT * FROM plans WHERE user_id = ? ORDER BY created_at DESC, id DESC",
        (user_id,),
    ).fetchall()
    return PlansResponse(
        plans=[
            PlanListItem(
                id=row["id"],
                goal_id=row["goal_id"],
                name=row["name"],
                state=row["state"],
                start_date=row["start_date"],
                end_date=row["end_date"],
                weeks=_num_weeks(row),
                current_week=plans.current_week(row["start_date"], row["end_date"]),
                goal=_goal_summary(conn, user_id, row["goal_id"]),
            )
            for row in rows
        ]
    )


@router.get("/{plan_id}", response_model=PlanOut)
def get_plan(
    plan_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> PlanOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    return _to_out(conn, user_id, _fetch_owned(conn, user_id, plan_id))


@router.post("/{plan_id}/accept", response_model=PlanOut)
def accept_plan(
    plan_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> PlanOut:
    """proposed -> active, and the linked proposed goal activates in the same
    transaction — they were proposed together, they activate together."""
    conn = request.app.state.conn
    user_id = int(user["id"])
    row = _fetch_owned(conn, user_id, plan_id)
    if row["state"] != "proposed":
        raise HTTPException(status_code=409, detail="Plan is not proposed")
    conn.execute("BEGIN")
    try:
        conn.execute(
            "UPDATE plans SET state = 'active' WHERE id = ? AND user_id = ?",
            (plan_id, user_id),
        )
        conn.execute(
            "UPDATE goals SET state = 'active'"
            " WHERE id = ? AND user_id = ? AND state = 'proposed'",
            (row["goal_id"], user_id),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return _to_out(conn, user_id, _fetch_owned(conn, user_id, plan_id))


@router.post("/{plan_id}/state", response_model=PlanOut)
def set_state(
    plan_id: int,
    payload: StateIn,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> PlanOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    row = _fetch_owned(conn, user_id, plan_id)
    if row["state"] != "active":
        raise HTTPException(status_code=409, detail="Plan is not active")
    conn.execute(
        "UPDATE plans SET state = ? WHERE id = ? AND user_id = ?",
        (payload.state, plan_id, user_id),
    )
    return _to_out(conn, user_id, _fetch_owned(conn, user_id, plan_id))


@router.delete("/{plan_id}")
def discard_plan(
    plan_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> dict[str, bool]:
    """Discard a proposed plan and its proposed goal — both unwanted. The
    goal DELETE cascades to the plan and its targets (FK), so one statement
    removes the whole proposal. Active plans are abandoned, never deleted."""
    conn = request.app.state.conn
    user_id = int(user["id"])
    row = _fetch_owned(conn, user_id, plan_id)
    if row["state"] != "proposed":
        raise HTTPException(
            status_code=409, detail="Only proposed plans can be discarded"
        )
    conn.execute(
        "DELETE FROM goals WHERE id = ? AND user_id = ? AND state = 'proposed'",
        (row["goal_id"], user_id),
    )
    # Belt and braces: if the goal was somehow already active (accepted
    # standalone), remove the plan row directly rather than leaving it.
    conn.execute("DELETE FROM plans WHERE id = ? AND user_id = ?", (plan_id, user_id))
    return {"ok": True}


class SuggestOut(BaseModel):
    suggestion: str


@router.post("/{plan_id}/suggest-workouts", response_model=SuggestOut)
def suggest_workouts(
    plan_id: int,
    week: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> SuggestOut:
    """Ephemeral prose only — nothing is stored, per the design's 'some weeks
    the user does their own thing' model."""
    conn = request.app.state.conn
    user_id = int(user["id"])
    config = coach.load_coach_config(conn, user_id, request.app.state.settings)
    if config is None:
        raise HTTPException(status_code=503, detail="coach not configured")
    row = _fetch_owned(conn, user_id, plan_id)
    if week < 1 or week > _num_weeks(row):
        raise HTTPException(status_code=422, detail="week out of range for this plan")
    try:
        text = coach.run_suggest_workouts(conn, user_id, config, row, week)
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return SuggestOut(suggestion=text)
