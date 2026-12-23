import sqlite3
import tempfile
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, field_validator

from garmin_dashboard import account, auth
from garmin_dashboard.api.deps import Today
from garmin_dashboard.db import ConnectionLike

router = APIRouter(prefix="/api/account", tags=["account"])

CurrentUser = Annotated[sqlite3.Row, Depends(auth.current_user)]


class PasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def acceptable(cls, value: str) -> str:
        return auth.check_new_password(value)


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str


class SessionsEnded(BaseModel):
    ended: int


def _confirm_password(request: Request, user: sqlite3.Row, password: str) -> None:
    """A signed-in tablet on the kitchen counter shouldn't be enough to take
    over or delete an account. 403, not 401: the session itself is fine.
    Shares the sign-in throttle, or this would be the way around it."""
    throttle: auth.LoginThrottle = request.app.state.login_throttle
    auth.begin_attempt(throttle, user["username"])
    if not auth.verify_password(password, user["password_hash"]):
        raise HTTPException(status_code=403, detail="That's not your current password")
    throttle.succeeded(user["username"])


@router.post("/password")
def change_password(
    payload: PasswordIn, request: Request, user: CurrentUser
) -> dict[str, bool]:
    _confirm_password(request, user, payload.current_password)
    account.change_password(
        request.app.state.conn,
        int(user["id"]),
        payload.new_password,
        keep_session=request.state.session_id,
    )
    return {"ok": True}


@router.post("/sign-out-others", response_model=SessionsEnded)
def sign_out_others(request: Request, user: CurrentUser) -> SessionsEnded:
    return SessionsEnded(
        ended=account.end_other_sessions(
            request.app.state.conn, int(user["id"]), request.state.session_id
        )
    )


@router.post("/delete")
def delete_account(
    payload: ConfirmIn, request: Request, response: Response, user: CurrentUser
) -> dict[str, bool]:
    _confirm_password(request, user, payload.password)
    account.delete(request.app.state.conn, request.app.state.settings, int(user["id"]))
    auth.clear_session_cookie(request, response)
    return {"ok": True}


@router.get("/export", response_class=StreamingResponse)
def export(request: Request, user: CurrentUser, today: Today) -> StreamingResponse:
    return StreamingResponse(
        _export_chunks(request.app.state.conn, int(user["id"])),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="garmin-{today}.zip"',
        },
    )


def _export_chunks(conn: ConnectionLike, user_id: int) -> Iterator[bytes]:
    # Spills to disk past a few MB: years of rows don't belong in the memory of
    # the small box this runs on.
    with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as archive:
        account.export(conn, user_id, archive)
        archive.seek(0)
        while chunk := archive.read(64 * 1024):
            yield chunk
