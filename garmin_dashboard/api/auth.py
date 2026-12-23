import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from garmin_dashboard import auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    # Bounded, because the throttle remembers names that don't exist too.
    username: str = Field(max_length=256)
    password: str = Field(max_length=1024)


class UserResponse(BaseModel):
    id: int
    username: str
    display_name: str | None
    garmin_linked: bool
    last_sync_at: str | None
    last_sync_error: str | None


def to_user_response(row: sqlite3.Row) -> UserResponse:
    return UserResponse(
        id=row["id"],
        username=row["username"],
        display_name=row["display_name"],
        garmin_linked=bool(row["garmin_linked"]),
        last_sync_at=row["last_sync_at"],
        last_sync_error=row["last_sync_error"],
    )


@router.post("/login", response_model=UserResponse)
def login(payload: LoginRequest, request: Request, response: Response) -> UserResponse:
    conn = request.app.state.conn
    throttle: auth.LoginThrottle = request.app.state.login_throttle
    auth.begin_attempt(throttle, payload.username)
    user_id = auth.authenticate(conn, payload.username, payload.password)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    throttle.succeeded(payload.username)
    auth.start_session(request, response, user_id)
    return to_user_response(auth.get_user(conn, user_id))


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, bool]:
    # Revoke the session itself, so a cookie re-issued by a /me still in
    # flight is as dead as the one cleared here.
    token = request.cookies.get(auth.SESSION_COOKIE)
    session_id = token and auth.read_session(request.app.state.session_secret, token)
    if session_id:
        auth.delete_session(request.app.state.conn, session_id)
    auth.clear_session_cookie(request, response)
    return {"ok": True}


@router.get("/me", response_model=UserResponse)
def me(
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
    request: Request,
    response: Response,
) -> UserResponse:
    session_id = request.state.session_id
    if not auth.touch_session(request.app.state.conn, session_id):
        raise HTTPException(status_code=401, detail="Session ended")
    auth.set_session_cookie(request, response, session_id)
    return to_user_response(user)
