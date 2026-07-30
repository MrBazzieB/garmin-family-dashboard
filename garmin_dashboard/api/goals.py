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


class GoalsResponse(BaseModel):
    goals: list[GoalOut]


def _to_out(conn, user_id: int, row: sqlite3.Row) -> GoalOut:
    metric = chart_spec.METRICS[row["metric"]]
    # A proposed goal is inert: no progress until the user accepts it, so a
    # misread from the M12 coach can't colour the dashboard.
    if row["state"] == "active":
        progress = goals.compute_progress(
            conn,
            user_id,
            goals.GoalSpec(
                metric=row["metric"],
                target=row["target"],
                comparison=row["comparison"],
                period=row["period"],
                start_date=row["start_date"],
                end_date=row["end_date"],
            ),
        )
    else:
        progress = goals.GoalProgress(
            window_start="",
            window_end="",
            current_value=None,
            progress_pct=None,
            achieved=False,
        )
    return GoalOut(
        id=row["id"],
        metric=row["metric"],
        label=metric.label,
        unit=metric.unit,
        target=row["target"],
        comparison=row["comparison"],
        period=row["period"],
        start_date=row["start_date"],
        end_date=row["end_date"],
        source=row["source"],
        state=row["state"],
        created_at=row["created_at"],
        window_start=progress.window_start or None,
        window_end=progress.window_end or None,
        current_value=progress.current_value,
        progress_pct=progress.progress_pct,
        achieved=progress.achieved,
    )


def _fetch_owned(conn, user_id: int, goal_id: int) -> sqlite3.Row:
    """404 for cross-user, archived, and never-existed alike — byte-identical,
    so another user's goal ids are not probeable."""
    row = conn.execute(
        "SELECT * FROM goals WHERE id = ? AND user_id = ? AND archived_at IS NULL",
        (goal_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Goal not found")
    return row


@router.get("", response_model=GoalsResponse)
def list_goals(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> GoalsResponse:
    conn = request.app.state.conn
    user_id = int(user["id"])
    rows = conn.execute(
        "SELECT * FROM goals WHERE user_id = ? AND archived_at IS NULL"
        " ORDER BY state = 'proposed', created_at DESC, id DESC",
        (user_id,),
    ).fetchall()
    return GoalsResponse(goals=[_to_out(conn, user_id, row) for row in rows])


@router.post("", response_model=GoalOut)
def create_goal(
    spec: goals.GoalSpec,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> GoalOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    row = conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period,"
        " start_date, end_date, source, state)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 'user', 'active') RETURNING *",
        (
            user_id,
            spec.metric,
            spec.target,
            spec.comparison,
            spec.period,
            spec.start_date,
            spec.end_date,
        ),
    ).fetchone()
    return _to_out(conn, user_id, row)


@router.patch("/{goal_id}", response_model=GoalOut)
def update_goal(
    goal_id: int,
    patch: GoalPatch,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> GoalOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    row = _fetch_owned(conn, user_id, goal_id)
    changes = patch.model_dump(exclude_unset=True)
    merged = {
        "metric": row["metric"],
        "target": row["target"],
        "comparison": row["comparison"],
        "period": row["period"],
        "start_date": row["start_date"],
        "end_date": row["end_date"],
    }
    merged.update({k: v for k, v in changes.items() if k != "state"})
    # Re-validate the merged goal so a partial patch can't leave an invalid
    # row (e.g. period=custom with no bounds, or an unknown metric).
    try:
        spec = goals.GoalSpec(**merged)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail=[{"msg": e["msg"]} for e in exc.errors()]
        ) from None
    # An explicit JSON null is a common client habit; treat it the same as
    # omitting the field — keep the existing state rather than writing NULL into
    # the NOT NULL column (which would 500 with sqlite3.IntegrityError).
    state = changes.get("state") or row["state"]
    updated = conn.execute(
        "UPDATE goals SET metric = ?, target = ?, comparison = ?, period = ?,"
        " start_date = ?, end_date = ?, state = ?"
        " WHERE id = ? AND user_id = ? RETURNING *",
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
    ).fetchone()
    return _to_out(conn, user_id, updated)


@router.delete("/{goal_id}")
def archive_goal(
    goal_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> dict[str, bool]:
    conn = request.app.state.conn
    user_id = int(user["id"])
    _fetch_owned(conn, user_id, goal_id)
    # Archive, never hard-delete: a completed goal's history survives.
    conn.execute(
        "UPDATE goals SET archived_at = datetime('now') WHERE id = ? AND user_id = ?",
        (goal_id, user_id),
    )
    return {"ok": True}
