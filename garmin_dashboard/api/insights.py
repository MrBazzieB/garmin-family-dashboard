"""Today's briefing, training form, personal bests, metric relationships and
the year in review: read-only views over the session user's synced data."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from garmin_dashboard import fitness, insights, records, relate, year
from garmin_dashboard.api.deps import CurrentUserData

router = APIRouter(prefix="/api/insights", tags=["insights"])


class RecordsResponse(BaseModel):
    records: list[records.Record]
    step_goal_streak: records.Streak
    active_weeks_streak: records.Streak


@router.get("/today", response_model=insights.Today)
def read_today(data: CurrentUserData) -> insights.Today:
    return insights.today(data)


@router.get("/fitness", response_model=fitness.Fitness)
def read_fitness(
    data: CurrentUserData, days: Annotated[int, Query(ge=7, le=1095)] = 180
) -> fitness.Fitness:
    return fitness.compute(data, days)


@router.get("/records", response_model=RecordsResponse)
def read_records(data: CurrentUserData) -> RecordsResponse:
    return RecordsResponse(
        records=records.personal_records(data),
        step_goal_streak=records.step_goal_streak(data),
        active_weeks_streak=records.active_weeks_streak(data),
    )


@router.post("/relate", response_model=relate.Relation)
def read_relation(spec: relate.RelateSpec, data: CurrentUserData) -> relate.Relation:
    return relate.relate(data, spec)


@router.get("/year/{number}", response_model=year.Year)
def read_year(number: int, data: CurrentUserData) -> year.Year:
    if not 1990 <= number <= data.today.year:
        raise HTTPException(status_code=404, detail="No such year")
    return year.review(data, number)
