import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from garmin_dashboard import auth
from garmin_dashboard.sync import sync_user

router = APIRouter(prefix="/api", tags=["sync"])


class SyncResponse(BaseModel):
    days: int
    activities: int
    error: str | None = None


@router.post("/sync", response_model=SyncResponse)
def manual_sync(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> SyncResponse:
    result = sync_user(
        request.app.state.conn, request.app.state.settings, int(user["id"]), days=7
    )
    return SyncResponse(
        days=result.days, activities=result.activities, error=result.error
    )
