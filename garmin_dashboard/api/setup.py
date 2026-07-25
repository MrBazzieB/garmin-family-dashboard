import sqlite3
from typing import Annotated, Any, Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    Response,
)
from pydantic import BaseModel, Field

from garmin_dashboard import auth, garmin_client, sync
from garmin_dashboard.api.auth import UserResponse, to_user_response

router = APIRouter(prefix="/api/setup", tags=["setup"])

# user_id -> the live Garmin client awaiting an MFA code. In-memory only: the
# client carries the MFA session on the instance, so there is nothing to
# serialize, and the Garmin password is never kept here or anywhere else.
PENDING_LINKS: dict[int, Any] = {}


class SetupStatus(BaseModel):
    needs_setup: bool
    allow_registration: bool


class AccountRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=7, max_length=256)
    display_name: str | None = None


class GarminLinkRequest(BaseModel):
    email: str
    password: str


class MfaRequest(BaseModel):
    code: str = Field(min_length=4, max_length=16)


class LinkStatus(BaseModel):
    status: Literal["linked", "mfa_required"]


@router.get("/status", response_model=SetupStatus)
def status(request: Request) -> SetupStatus:
    settings = request.app.state.settings
    return SetupStatus(
        needs_setup=auth.user_count(request.app.state.conn) == 0,
        allow_registration=settings.allow_registration,
    )


@router.post("/account", response_model=UserResponse)
def create_account(
    payload: AccountRequest, request: Request, response: Response
) -> UserResponse:
    conn = request.app.state.conn
    settings = request.app.state.settings
    is_first_user = auth.user_count(conn) == 0
    if not is_first_user and not settings.allow_registration:
        raise HTTPException(status_code=403, detail="Registration is disabled")
    try:
        user_id = auth.create_user(
            conn, payload.username, payload.password, payload.display_name
        )
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="That username is already taken")
    response.set_cookie(
        auth.SESSION_COOKIE,
        auth.sign_session(request.app.state.session_secret, user_id),
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )
    return to_user_response(auth.get_user(conn, user_id))


@router.post("/garmin", response_model=LinkStatus)
def link_garmin(
    payload: GarminLinkRequest,
    request: Request,
    background: BackgroundTasks,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> LinkStatus:
    settings = request.app.state.settings
    user_id = int(user["id"])
    try:
        result = garmin_client.start_link(
            payload.email, payload.password, settings.tokens_dir, user_id
        )
    except garmin_client.GarminLinkError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if result.status == "mfa_required":
        PENDING_LINKS[user_id] = result.pending_client
        return LinkStatus(status="mfa_required")

    _mark_linked(request, user_id, result.display_name)
    background.add_task(_run_first_sync, request.app, user_id)
    return LinkStatus(status="linked")


@router.post("/garmin/mfa", response_model=LinkStatus)
def submit_mfa(
    payload: MfaRequest,
    request: Request,
    background: BackgroundTasks,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> LinkStatus:
    user_id = int(user["id"])
    pending = PENDING_LINKS.pop(user_id, None)
    if pending is None:
        raise HTTPException(status_code=400, detail="No Garmin link in progress")
    settings = request.app.state.settings
    try:
        result = garmin_client.complete_mfa(
            pending,
            mfa_code=payload.code,
            tokens_dir=settings.tokens_dir,
            user_id=user_id,
        )
    except garmin_client.GarminLinkError as exc:
        # Popped above: the MFA session is spent either way, so a retry must
        # start a fresh link rather than reuse dead state.
        raise HTTPException(status_code=400, detail=str(exc))

    _mark_linked(request, user_id, result.display_name)
    background.add_task(_run_first_sync, request.app, user_id)
    return LinkStatus(status="linked")


def _mark_linked(request: Request, user_id: int, display_name: str | None) -> None:
    PENDING_LINKS.pop(user_id, None)
    request.app.state.conn.execute(
        "UPDATE users SET garmin_linked = 1, garmin_status = 'ok',"
        " display_name = COALESCE(display_name, ?) WHERE id = ?",
        (display_name, user_id),
    )


def _run_first_sync(app: Any, user_id: int) -> None:
    sync.sync_user(app.state.conn, app.state.settings, user_id)
