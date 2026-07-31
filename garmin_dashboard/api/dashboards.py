"""Saved dashboards CRUD. A dashboard is an ordered list of chart specs; the
LLM builder (api/coach.py) only ever *returns* a chart — saving is always an
explicit authenticated PUT here. This module imports no LLM code."""

import json
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from garmin_dashboard import auth, chart_spec

router = APIRouter(prefix="/api/dashboards", tags=["dashboards"])

MAX_CHARTS = 24


class DashboardChart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    spec: chart_spec.ChartSpec


class DashboardIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=80)
    charts: list[DashboardChart] = Field(default_factory=list, max_length=MAX_CHARTS)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class DashboardOut(BaseModel):
    id: int
    name: str
    charts: list[DashboardChart]
    created_at: str
    updated_at: str


class DashboardListItem(BaseModel):
    id: int
    name: str
    chart_count: int
    created_at: str
    updated_at: str


class DashboardsResponse(BaseModel):
    dashboards: list[DashboardListItem]


def _charts_from_row(row: sqlite3.Row) -> list[DashboardChart]:
    # Stored JSON is re-validated on every read. The API can't write an
    # invalid row, but the DB file is user-visible on disk — a hand-edited
    # row fails loudly here rather than rendering something wrong.
    return [DashboardChart(**c) for c in json.loads(row["charts_json"])]


def _to_out(row: sqlite3.Row) -> DashboardOut:
    return DashboardOut(
        id=row["id"],
        name=row["name"],
        charts=_charts_from_row(row),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _fetch_owned(conn, user_id: int, dashboard_id: int) -> sqlite3.Row:
    """404 for cross-user and never-existed alike — byte-identical, so another
    user's dashboard ids are not probeable (the goals/activities pattern)."""
    row = conn.execute(
        "SELECT * FROM dashboards WHERE id = ? AND user_id = ?",
        (dashboard_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Dashboard not found")
    return row


@router.get("", response_model=DashboardsResponse)
def list_dashboards(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> DashboardsResponse:
    rows = request.app.state.conn.execute(
        "SELECT id, name, charts_json, created_at, updated_at FROM dashboards"
        " WHERE user_id = ? ORDER BY created_at DESC, id DESC",
        (int(user["id"]),),
    ).fetchall()
    return DashboardsResponse(
        dashboards=[
            DashboardListItem(
                id=row["id"],
                name=row["name"],
                chart_count=len(json.loads(row["charts_json"])),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]
    )


@router.post("", response_model=DashboardOut)
def create_dashboard(
    payload: DashboardIn,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> DashboardOut:
    charts_json = json.dumps([c.model_dump(exclude_none=True) for c in payload.charts])
    row = request.app.state.conn.execute(
        "INSERT INTO dashboards (user_id, name, charts_json) VALUES (?, ?, ?)"
        " RETURNING *",
        (int(user["id"]), payload.name, charts_json),
    ).fetchone()
    return _to_out(row)


@router.get("/{dashboard_id}", response_model=DashboardOut)
def get_dashboard(
    dashboard_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> DashboardOut:
    row = _fetch_owned(request.app.state.conn, int(user["id"]), dashboard_id)
    return _to_out(row)


@router.put("/{dashboard_id}", response_model=DashboardOut)
def replace_dashboard(
    dashboard_id: int,
    payload: DashboardIn,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> DashboardOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    _fetch_owned(conn, user_id, dashboard_id)
    charts_json = json.dumps([c.model_dump(exclude_none=True) for c in payload.charts])
    row = conn.execute(
        "UPDATE dashboards SET name = ?, charts_json = ?,"
        " updated_at = datetime('now')"
        " WHERE id = ? AND user_id = ? RETURNING *",
        (payload.name, charts_json, dashboard_id, user_id),
    ).fetchone()
    return _to_out(row)


@router.delete("/{dashboard_id}")
def delete_dashboard(
    dashboard_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> dict[str, bool]:
    conn = request.app.state.conn
    user_id = int(user["id"])
    _fetch_owned(conn, user_id, dashboard_id)
    # Hard delete: a dashboard is only a layout, unlike goals whose history
    # has value and therefore archive.
    conn.execute(
        "DELETE FROM dashboards WHERE id = ? AND user_id = ?",
        (dashboard_id, user_id),
    )
    return {"ok": True}
