import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from garmin_dashboard import auth

router = APIRouter(prefix="/api", tags=["gear"])


class GearItem(BaseModel):
    gear_uuid: str
    display_name: str | None
    gear_type: str | None
    status: str | None
    date_begin: str | None
    date_end: str | None
    total_distance: float | None
    total_activities: int | None
    maximum_meters: float | None
    needs_replacement: bool


class GearResponse(BaseModel):
    gear: list[GearItem]


@router.get("/gear", response_model=GearResponse)
def list_gear(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> GearResponse:
    rows = request.app.state.conn.execute(
        "SELECT gear_uuid, display_name, gear_type, status, date_begin, date_end,"
        " total_distance, total_activities, maximum_meters FROM gear"
        " WHERE user_id = ? ORDER BY status, total_distance DESC",
        (int(user["id"]),),
    ).fetchall()
    items = []
    for row in rows:
        maximum = row["maximum_meters"] or 0
        distance = row["total_distance"] or 0
        items.append(
            GearItem(
                **dict(row),
                # Garmin leaves maximumMeters at 0 when no threshold is set,
                # which must not read as "replace now".
                needs_replacement=bool(maximum > 0 and distance >= maximum),
            )
        )
    return GearResponse(gear=items)
