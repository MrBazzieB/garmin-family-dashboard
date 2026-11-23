import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from garmin_dashboard import auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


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
    user_id = auth.authenticate(conn, payload.username, payload.password)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid username or password")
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
    response.delete_cookie(auth.SESSION_COOKIE)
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
    auth.set_session_cookie(response, request.app.state.session_secret, session_id)
    return to_user_response(user)
