"""Per-user main-dashboard layout, stored in user_settings.raw_json
["dashboard_layout"] (the coach-settings pattern — no migration). A broken
stored layout degrades to the default; it must never brick the dashboard."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from garmin_dashboard import chart_spec
from garmin_dashboard.api.deps import CurrentUserData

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


@router.get("", response_model=Layout)
def get_layout(data: CurrentUserData) -> Layout:
    stored = data.setting("dashboard_layout")
    if not isinstance(stored, dict):
        return Layout(cards=None)
    try:
        return Layout(**stored)
    except ValidationError:
        # Invalid stored layout: the dashboard must still render, so degrade
        # to the default. The next PUT overwrites it.
        return Layout(cards=None)


@router.put("", response_model=Layout)
def put_layout(layout: Layout, data: CurrentUserData) -> Layout:
    stored = layout.model_dump(exclude_none=True)
    data.update_setting("dashboard_layout", lambda _: stored)
    return layout
