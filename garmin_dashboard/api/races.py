from dataclasses import asdict

from fastapi import APIRouter
from pydantic import BaseModel

from garmin_dashboard.api.deps import CurrentUserData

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
def list_races(data: CurrentUserData) -> RacesResponse:
    return RacesResponse(races=[RaceEvent(**asdict(r)) for r in data.upcoming_races()])
