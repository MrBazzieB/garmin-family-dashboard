"""Plans routes: read/track/accept/discard. Plans are only ever *created* by
the coach's propose_plan tool — there is no POST /api/plans, mirroring the
rule that a request can never write state='proposed'."""

import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from garmin_dashboard import auth, chart_spec, coach, goals, llm, plans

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


def _goal_summary(goal: goals.Goal) -> GoalSummary:
    metric = chart_spec.METRICS[goal.metric]
    return GoalSummary(
        id=goal.id,
        metric=goal.metric,
        label=metric.label,
        unit=metric.unit,
        target=goal.target,
        comparison=goal.comparison,
        period=goal.period,
        state=goal.state,
    )


def _week_out(week: plans.WeekStatus) -> WeekOut:
    targets = []
    for t in week.targets:
        metric = chart_spec.METRICS[t.metric]
        targets.append(
            TargetOut(
                metric=t.metric,
                label=metric.label,
                unit=metric.unit,
                comparison=t.comparison,
                target=t.target,
                actual=t.progress.current_value,
                progress_pct=t.progress.progress_pct,
                met=t.met,
            )
        )
    return WeekOut(
        week=week.week,
        start=week.start,
        end=week.end,
        current=week.current,
        targets=targets,
    )


def _to_out(conn, user_id: int, plan: plans.Plan) -> PlanOut:
    return PlanOut(
        id=plan.id,
        goal_id=plan.goal_id,
        name=plan.name,
        rationale=plan.rationale,
        state=plan.state,
        start_date=plan.start_date,
        end_date=plan.end_date,
        created_at=plan.created_at,
        current_week=plan.current_week(),
        goal=_goal_summary(plan.goal),
        weeks=[_week_out(w) for w in plans.weeks(conn, user_id, plan)],
    )


@router.get("", response_model=PlansResponse)
def list_plans(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> PlansResponse:
    return PlansResponse(
        plans=[
            PlanListItem(
                id=plan.id,
                goal_id=plan.goal_id,
                name=plan.name,
                state=plan.state,
                start_date=plan.start_date,
                end_date=plan.end_date,
                weeks=plan.num_weeks,
                current_week=plan.current_week(),
                goal=_goal_summary(plan.goal),
            )
            for plan in plans.list_plans(request.app.state.conn, int(user["id"]))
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
    return _to_out(conn, user_id, plans.get(conn, user_id, plan_id))


@router.post("/{plan_id}/accept", response_model=PlanOut)
def accept_plan(
    plan_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> PlanOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    return _to_out(conn, user_id, plans.accept(conn, user_id, plan_id))


@router.post("/{plan_id}/state", response_model=PlanOut)
def set_state(
    plan_id: int,
    payload: StateIn,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> PlanOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    return _to_out(conn, user_id, plans.finish(conn, user_id, plan_id, payload.state))


@router.delete("/{plan_id}")
def discard_plan(
    plan_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> dict[str, bool]:
    plans.discard(request.app.state.conn, int(user["id"]), plan_id)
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
    plan = plans.get(conn, user_id, plan_id)
    if week < 1 or week > plan.num_weeks:
        raise HTTPException(status_code=422, detail="week out of range for this plan")
    try:
        text = coach.run_suggest_workouts(conn, user_id, config, plan, week)
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return SuggestOut(suggestion=text)
