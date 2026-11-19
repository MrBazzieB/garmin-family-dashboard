"""Request-scoped dependencies shared by the routers."""

import sqlite3
from typing import Annotated

from fastapi import Depends, Request

from garmin_dashboard import auth
from garmin_dashboard.user_data import UserData


def user_data(
    request: Request, user: Annotated[sqlite3.Row, Depends(auth.current_user)]
) -> UserData:
    return UserData(request.app.state.conn, int(user["id"]))


CurrentUserData = Annotated[UserData, Depends(user_data)]
