import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, ValidationError

from garmin_dashboard import auth, chart_spec, goals

router = APIRouter(prefix="/api/goals", tags=["goals"])


class GoalPatch(BaseModel):
    """Partial update. state may only move to 'active' (the Accept action) —
    'proposed' is written exclusively by the M12 coach path, never a request."""

    model_config = ConfigDict(extra="forbid")

    metric: str | None = None
    target: float | None = None
    comparison: goals.Comparison | None = None
    period: goals.Period | None = None
    start_date: str | None = None
    end_date: str | None = None
    state: Literal["active"] | None = None


class GoalOut(BaseModel):
    id: int
    metric: str
    label: str
    unit: str
    target: float
    comparison: str
    period: str
    start_date: str | None
    end_date: str | None
    source: str
    state: str
    created_at: str
    window_start: str | None
    window_end: str | None
    current_value: float | None
    progress_pct: float | None
    achieved: bool
    # The plan this goal belongs to, if any. A goal whose plan is still
    # 'proposed' is accepted or discarded with that plan, never on its own.
    plan_id: int | None = None
    plan_state: str | None = None


class GoalsResponse(BaseModel):
    goals: list[GoalOut]


def _to_out(conn, user_id: int, goal: goals.Goal) -> GoalOut:
    metric = chart_spec.METRICS[goal.metric]
    progress = goals.progress(conn, user_id, goal)
    return GoalOut(
        id=goal.id,
        metric=goal.metric,
        label=metric.label,
        unit=metric.unit,
        target=goal.target,
        comparison=goal.comparison,
        period=goal.period,
        start_date=goal.start_date,
        end_date=goal.end_date,
        source=goal.source,
        state=goal.state,
        created_at=goal.created_at,
        window_start=progress.window_start if progress else None,
        window_end=progress.window_end if progress else None,
        current_value=progress.current_value if progress else None,
        progress_pct=progress.progress_pct if progress else None,
        achieved=progress.achieved if progress else False,
        plan_id=goal.plan_id,
        plan_state=goal.plan_state,
    )


@router.get("", response_model=GoalsResponse)
def list_goals(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> GoalsResponse:
    conn = request.app.state.conn
    user_id = int(user["id"])
    return GoalsResponse(
        goals=[_to_out(conn, user_id, g) for g in goals.list_goals(conn, user_id)]
    )


@router.post("", response_model=GoalOut)
def create_goal(
    spec: goals.GoalSpec,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> GoalOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    return _to_out(conn, user_id, goals.create(conn, user_id, spec))


@router.patch("/{goal_id}", response_model=GoalOut)
def update_goal(
    goal_id: int,
    patch: GoalPatch,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> GoalOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    changes = patch.model_dump(exclude_unset=True)
    # An explicit JSON null state is a common client habit; treat it the same
    # as omitting the field.
    activate = changes.pop("state", None) == "active"
    try:
        goal = goals.update(conn, user_id, goal_id, changes, activate=activate)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail=[{"msg": e["msg"]} for e in exc.errors()]
        ) from None
    return _to_out(conn, user_id, goal)


@router.delete("/{goal_id}")
def archive_goal(
    goal_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> dict[str, bool]:
    goals.archive(request.app.state.conn, int(user["id"]), goal_id)
    return {"ok": True}
