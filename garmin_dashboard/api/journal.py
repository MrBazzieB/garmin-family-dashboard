from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from garmin_dashboard import journal, windows
from garmin_dashboard.api.deps import CurrentUserData

router = APIRouter(prefix="/api/journal", tags=["journal"])


class JournalResponse(BaseModel):
    # Newest first; days without an entry are absent.
    entries: list[journal.Entry]
    tag_choices: list[str]


class ImpactResponse(BaseModel):
    min_days: int
    tags: list[journal.TagImpact]


@router.get("", response_model=JournalResponse)
def read_journal(
    data: CurrentUserData, days: Annotated[int, Query(ge=1, le=1095)] = 30
) -> JournalResponse:
    start, end = windows.rolling(days, data.today)
    return JournalResponse(
        entries=journal.entries(data, start, end), tag_choices=journal.tag_choices(data)
    )


@router.get("/impact", response_model=ImpactResponse)
def read_impact(data: CurrentUserData) -> ImpactResponse:
    return ImpactResponse(min_days=journal.MIN_DAYS, tags=journal.impact(data))


@router.patch("/{day}", response_model=journal.Entry)
def save_entry(
    day: str, changes: journal.EntryIn, data: CurrentUserData
) -> journal.Entry:
    valid = journal.valid_day(day, data.today)
    if valid is None:
        raise HTTPException(
            status_code=422, detail="A journal day must be a date up to today"
        )
    return journal.save(data, valid, changes)
