"""Athlete profile + coach memories routes (M16). Reading and editing the
profile is the user's own data and needs no LLM; only generate requires a
configured coach. 404 bodies for foreign and never-existed memory ids are
byte-identical so existence is not leaked.

Generation runs in the background: one model call can outlast CloudFront's
60 s origin timeout, so the request only starts it and the profile reports
`generating` and the last `generate_error` until the page sees the result.
Job state is in memory (app.state.profile_jobs): a restart ends the job and
forgets it, so nothing is ever stuck."""

import logging
import sqlite3
import threading
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from garmin_dashboard import auth, llm, profile
from garmin_dashboard.api.deps import CoachConfig, CoachLLM, CurrentUserData

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/coach/profile", tags=["profile"])

UNEXPECTED_FAILURE = "Building the profile failed unexpectedly. Try again."


@dataclass
class Job:
    running: bool = False
    error: str | None = None


# Guards check-and-start across request threads; one lock is plenty for a
# household's worth of users.
_JOBS_LOCK = threading.Lock()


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
    # A background build is in progress; the page polls until it is false.
    generating: bool
    # Why the last build stored nothing (refusal, truncation, provider down).
    generate_error: str | None


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ai_text: str | None = Field(default=None, max_length=profile.AI_TEXT_MAX)
    user_notes: str | None = Field(default=None, max_length=profile.NOTES_MAX)

    @model_validator(mode="after")
    def at_least_one_field(self) -> ProfileIn:
        if self.ai_text is None and self.user_notes is None:
            raise ValueError("provide ai_text or user_notes")
        return self


def _profile_out(app: Any, user_id: int) -> ProfileOut:
    conn = app.state.conn
    row = profile.get_profile(conn, user_id)
    job = app.state.profile_jobs.get(user_id) or Job()
    return ProfileOut(
        ai_text=row["ai_text"] if row else None,
        ai_generated_at=row["ai_generated_at"] if row else None,
        ai_model=row["ai_model"] if row else None,
        user_notes=row["user_notes"] if row else None,
        memories=[MemoryOut(**dict(m)) for m in profile.list_memories(conn, user_id)],
        has_data=profile.has_data(conn, user_id),
        generating=job.running,
        generate_error=job.error,
    )


@router.get("", response_model=ProfileOut)
def read_profile(
    request: Request, user: Annotated[sqlite3.Row, Depends(auth.current_user)]
) -> ProfileOut:
    return _profile_out(request.app, int(user["id"]))


@router.put("", response_model=ProfileOut)
def put_profile(
    payload: ProfileIn,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> ProfileOut:
    user_id = int(user["id"])
    profile.save_profile(
        request.app.state.conn,
        user_id,
        ai_text=payload.ai_text,
        user_notes=payload.user_notes,
    )
    return _profile_out(request.app, user_id)


@router.post("/generate", response_model=ProfileOut, status_code=202)
def generate_profile(
    request: Request,
    background: BackgroundTasks,
    data: CurrentUserData,
    config: CoachConfig,
    client: CoachLLM,
) -> ProfileOut:
    """Start a build; 503 unconfigured and 409 without data are still
    answered here, before anything runs."""
    if not profile.has_data(data.conn, data.user_id):
        raise HTTPException(status_code=409, detail="no synced data yet")
    jobs = request.app.state.profile_jobs
    with _JOBS_LOCK:
        job = jobs.get(data.user_id)
        start = not (job and job.running)
        if start:
            jobs[data.user_id] = Job(running=True)
    if start:
        background.add_task(
            _run_generation,
            request.app,
            data.user_id,
            client,
            f"{config.provider}/{config.model}",
            data.today,
        )
    return _profile_out(request.app, data.user_id)


def _run_generation(
    app: Any, user_id: int, client: llm.LLM, ai_model: str, today: date
) -> None:
    error: str | None = None
    try:
        result = profile.generate(app.state.conn, user_id, client, ai_model, today)
        if not result.ok:
            error = result.message
    except profile.NoDataError:
        error = "no synced data yet"
    except llm.LLMError as exc:
        error = str(exc)
    except Exception:
        logger.exception("profile generation failed for user %s", user_id)
        error = UNEXPECTED_FAILURE
    with _JOBS_LOCK:
        app.state.profile_jobs[user_id] = Job(running=False, error=error)


@router.delete("/memories/{memory_id}")
def delete_memory(
    memory_id: int,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> dict[str, bool]:
    if not profile.delete_memory(request.app.state.conn, int(user["id"]), memory_id):
        raise HTTPException(status_code=404, detail="memory not found")
    return {"ok": True}
