"""Athlete profile + coach memories routes (M16). Reading and editing the
profile is the user's own data and needs no LLM; only generate requires a
configured coach. 404 bodies for foreign and never-existed memory ids are
byte-identical so existence is not leaked."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from garmin_dashboard import auth, coach, llm, profile

router = APIRouter(prefix="/api/coach/profile", tags=["profile"])


class MemoryOut(BaseModel):
    id: int
    content: str
    created_at: str


class ProfileOut(BaseModel):
    ai_text: str | None
    ai_generated_at: str | None
    ai_model: str | None
    user_notes: str | None
    memories: list[MemoryOut]
    has_data: bool


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ai_text: str | None = Field(default=None, max_length=profile.AI_TEXT_MAX)
    user_notes: str | None = Field(default=None, max_length=profile.NOTES_MAX)

    @model_validator(mode="after")
    def at_least_one_field(self) -> ProfileIn:
        if self.ai_text is None and self.user_notes is None:
            raise ValueError("provide ai_text or user_notes")
        return self


class GenerateOut(BaseModel):
    ok: bool
    profile: ProfileOut | None = None
    message: str | None = None


def _profile_out(conn, user_id: int) -> ProfileOut:
    row = profile.get_profile(conn, user_id)
    return ProfileOut(
        ai_text=row["ai_text"] if row else None,
        ai_generated_at=row["ai_generated_at"] if row else None,
        ai_model=row["ai_model"] if row else None,
        user_notes=row["user_notes"] if row else None,
        memories=[MemoryOut(**dict(m)) for m in profile.list_memories(conn, user_id)],
        has_data=profile.has_data(conn, user_id),
    )


@router.get("", response_model=ProfileOut)
def read_profile(
    request: Request, user: Annotated[sqlite3.Row, Depends(auth.current_user)]
) -> ProfileOut:
    return _profile_out(request.app.state.conn, int(user["id"]))


@router.put("", response_model=ProfileOut)
def put_profile(
    payload: ProfileIn,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> ProfileOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    profile.save_profile(
        conn, user_id, ai_text=payload.ai_text, user_notes=payload.user_notes
    )
    return _profile_out(conn, user_id)


@router.post("/generate", response_model=GenerateOut)
def generate_profile(
    request: Request, user: Annotated[sqlite3.Row, Depends(auth.current_user)]
) -> GenerateOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    config = coach.load_coach_config(conn, user_id, request.app.state.settings)
    if config is None:
        raise HTTPException(status_code=503, detail="coach not configured")
    try:
        result = profile.generate(conn, user_id, config)
    except profile.NoDataError:
        raise HTTPException(status_code=409, detail="no synced data yet") from None
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    if not result.ok:
        # An honest "couldn't write it" is an expected outcome, not a
        # transport error: 200 with ok=false, the previous profile stays.
        return GenerateOut(ok=False, message=result.message)
    return GenerateOut(ok=True, profile=_profile_out(conn, user_id))


@router.delete("/memories/{memory_id}")
def delete_memory(
    memory_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> dict[str, bool]:
    if not profile.delete_memory(request.app.state.conn, int(user["id"]), memory_id):
        raise HTTPException(status_code=404, detail="memory not found")
    return {"ok": True}
