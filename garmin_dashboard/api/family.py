"""Family routes. The rules about who may see what are family.py's; these only
translate. Its NotFound answers 404 for "not in your family", "not shared" and
"doesn't exist" alike."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from garmin_dashboard import auth, chart_spec, family
from garmin_dashboard.api.deps import CurrentUserData, Now
from garmin_dashboard.api.sync import refresh_if_stale
from garmin_dashboard.sync import progress
from garmin_dashboard.user_data import UserData

router = APIRouter(prefix="/api/family", tags=["family"])


class ChallengeMetric(BaseModel):
    name: str
    label: str
    unit: str


class FamilyResponse(BaseModel):
    in_family: bool
    # Someone's data is being fetched right now, so these numbers may change.
    refreshing: bool
    # What the session user shares.
    sharing: list[family.Category]
    members: list[family.Member]
    challenges: list[family.Challenge]
    feed: list[family.FeedItem]
    challenge_metrics: list[ChallengeMetric]


class SharingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: list[family.Category]


class InviteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # False: a link that only lets someone create an account on this server.
    to_family: bool


class InviteOut(BaseModel):
    code: str


class InviteInfo(BaseModel):
    invited_by: str
    to_family: bool


class CodeIn(BaseModel):
    code: str = Field(max_length=100)


class SwitchIn(BaseModel):
    on: bool


def _family(request: Request, data: UserData) -> FamilyResponse:
    in_family = family.family_of(data.conn, data.user_id) is not None
    members = family.board(data) if in_family else []
    db_path = request.app.state.settings.db_path
    return FamilyResponse(
        in_family=in_family,
        sharing=family.shared_categories(data.conn, data.user_id),
        members=members,
        refreshing=any(progress.running(db_path, m.user_id) for m in members),
        challenges=family.challenges(data) if in_family else [],
        feed=family.feed(data) if in_family else [],
        challenge_metrics=[
            ChallengeMetric(
                name=name,
                label=chart_spec.METRICS[name].label,
                unit=chart_spec.METRICS[name].unit,
            )
            for name in family.CHALLENGE_METRICS
        ],
    )


@router.get("", response_model=FamilyResponse)
def read_family(request: Request, data: CurrentUserData) -> FamilyResponse:
    return _family(request, data)


@router.post("/refresh", response_model=FamilyResponse, status_code=202)
def refresh_family(request: Request, data: CurrentUserData, now: Now) -> FamilyResponse:
    """Looking at the board brings everyone on it up to date, or a tablet on
    the wall would show the morning's numbers all day."""
    for member in family.member_ids(data):
        user = auth.get_user(data.conn, member)
        refresh_if_stale(request.app, user, now)
    return _family(request, data)


@router.put("/sharing", response_model=FamilyResponse)
def set_sharing(
    request: Request, payload: SharingIn, data: CurrentUserData
) -> FamilyResponse:
    family.set_sharing(data, payload.categories)
    return _family(request, data)


@router.post("/invite", response_model=InviteOut)
def create_invite(payload: InviteIn, data: CurrentUserData) -> InviteOut:
    return InviteOut(code=family.create_invite(data, payload.to_family))


@router.post("/invite/lookup", response_model=InviteInfo)
def look_up_invite(payload: CodeIn, request: Request) -> InviteInfo:
    """Public: the invited person may not have an account yet. The code is the
    credential, so it travels in the body, out of access logs."""
    invite = family.find_invite(request.app.state.conn, payload.code)
    return InviteInfo(
        invited_by=invite.invited_by, to_family=invite.family_id is not None
    )


@router.post("/join", response_model=FamilyResponse)
def join(
    request: Request,
    payload: CodeIn,
    data: CurrentUserData,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> FamilyResponse:
    family.join(data.conn, int(user["id"]), payload.code)
    return _family(request, data)


@router.post("/leave", response_model=FamilyResponse)
def leave(request: Request, data: CurrentUserData) -> FamilyResponse:
    family.leave(data.conn, data.user_id)
    return _family(request, data)


@router.put("/cheers/{owner_id}/{activity_id}", response_model=FamilyResponse)
def cheer(
    request: Request,
    owner_id: int,
    activity_id: str,
    payload: SwitchIn,
    data: CurrentUserData,
) -> FamilyResponse:
    family.cheer(data, owner_id, activity_id, payload.on)
    return _family(request, data)


@router.post("/challenges", response_model=FamilyResponse)
def create_challenge(
    request: Request, spec: family.ChallengeSpec, data: CurrentUserData
) -> FamilyResponse:
    family.create_challenge(data, spec)
    return _family(request, data)


@router.put("/challenges/{challenge_id}/entry", response_model=FamilyResponse)
def enter_challenge(
    request: Request, challenge_id: int, payload: SwitchIn, data: CurrentUserData
) -> FamilyResponse:
    family.join_challenge(data, challenge_id, payload.on)
    return _family(request, data)


@router.delete("/challenges/{challenge_id}", response_model=FamilyResponse)
def delete_challenge(
    request: Request, challenge_id: int, data: CurrentUserData
) -> FamilyResponse:
    family.delete_challenge(data, challenge_id)
    return _family(request, data)
