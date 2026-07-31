"""Per-user main-dashboard layout, stored in user_settings.raw_json
["dashboard_layout"] (the coach-settings pattern — no migration). A broken
stored layout degrades to the default; it must never brick the dashboard."""

import json
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from garmin_dashboard import auth, chart_spec

router = APIRouter(prefix="/api/dashboard-layout", tags=["layout"])

MAX_CARDS = 40


class BuiltinCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["builtin"]
    id: str = Field(max_length=40, pattern=r"^[a-z0-9_]+$")


class CustomCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["custom"]
    title: str = Field(min_length=1, max_length=120)
    spec: chart_spec.ChartSpec


Card = BuiltinCard | CustomCard


class Layout(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cards: list[Card] | None = Field(default=None, max_length=MAX_CARDS)


def _stored_layout(conn, user_id: int) -> Layout:
    row = conn.execute(
        "SELECT raw_json FROM user_settings WHERE user_id = ?", (user_id,)
    ).fetchone()
    if row is None or not row["raw_json"]:
        return Layout(cards=None)
    try:
        payload = json.loads(row["raw_json"])
        stored = payload.get("dashboard_layout")
        if stored is None:
            return Layout(cards=None)
        if not isinstance(stored, dict):
            return Layout(cards=None)
        return Layout(**stored)
    except (ValueError, ValidationError):  # fmt: skip
        # Unreadable or invalid stored layout: the dashboard must still
        # render, so degrade to the default. The next PUT overwrites it.
        return Layout(cards=None)


@router.get("", response_model=Layout)
def get_layout(
    request: Request, user: Annotated[sqlite3.Row, Depends(auth.current_user)]
) -> Layout:
    return _stored_layout(request.app.state.conn, int(user["id"]))


@router.put("", response_model=Layout)
def put_layout(
    layout: Layout,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> Layout:
    conn = request.app.state.conn
    user_id = int(user["id"])
    row = conn.execute(
        "SELECT raw_json FROM user_settings WHERE user_id = ?", (user_id,)
    ).fetchone()
    payload: dict = {}
    if row and row["raw_json"]:
        try:
            loaded = json.loads(row["raw_json"])
            if isinstance(loaded, dict):
                payload = loaded
        except ValueError:
            payload = {}
    payload["dashboard_layout"] = layout.model_dump(exclude_none=True)
    conn.execute(
        "INSERT INTO user_settings (user_id, raw_json, synced_at)"
        " VALUES (?, ?, datetime('now'))"
        " ON CONFLICT(user_id) DO UPDATE SET raw_json = excluded.raw_json,"
        " synced_at = excluded.synced_at",
        (user_id, json.dumps(payload)),
    )
    return layout
