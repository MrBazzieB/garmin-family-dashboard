"""Request-scoped dependencies shared by the routers."""

import sqlite3
from datetime import date
from typing import Annotated

from fastapi import Depends, Request

from garmin_dashboard import auth, windows
from garmin_dashboard.user_data import UserData


def today() -> date:
    """The one clock read per request; tests override it for a fixed date."""
    return windows.today()


Today = Annotated[date, Depends(today)]


def user_data(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
    today: Today,
) -> UserData:
    return UserData(request.app.state.conn, int(user["id"]), today)


CurrentUserData = Annotated[UserData, Depends(user_data)]
