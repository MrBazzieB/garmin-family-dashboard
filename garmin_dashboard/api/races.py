import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from garmin_dashboard import auth

router = APIRouter(prefix="/api", tags=["races"])


class RaceEvent(BaseModel):
    event_id: int
    name: str
    date: str
    location: str | None
    event_type: str | None
    target_value: float | None
    target_unit: str | None


class RacesResponse(BaseModel):
    races: list[RaceEvent]


@router.get("/races", response_model=RacesResponse)
def list_races(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> RacesResponse:
    # date('now','localtime'): the project keys everything by local calendar
    # date. A race today must still show; between syncs a race can pass into
    # yesterday and must not.
    rows = request.app.state.conn.execute(
        "SELECT event_id, name, date, location, event_type, target_value,"
        " target_unit FROM race_events"
        " WHERE user_id = ? AND date >= date('now', 'localtime')"
        " ORDER BY date",
        (int(user["id"]),),
    ).fetchall()
    return RacesResponse(races=[RaceEvent(**dict(row)) for row in rows])
