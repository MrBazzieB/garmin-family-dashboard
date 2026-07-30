import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from garmin_dashboard import auth, coach, llm

router = APIRouter(prefix="/api/coach", tags=["coach"])

Provider = Literal["anthropic", "openai_compatible", "local"]


class CoachSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Provider
    api_url: str
    model: str
    api_key: str | None = None  # omitted/empty keeps the stored key


class CoachSettingsOut(BaseModel):
    provider: str | None
    api_url: str | None
    model: str | None
    configured: bool


def _settings_out(config: llm.LLMConfig | None) -> CoachSettingsOut:
    # The key is write-only over HTTP: this model has no api_key field at all,
    # so no serialization path can ever leak it.
    if config is None:
        return CoachSettingsOut(provider=None, api_url=None, model=None, configured=False)
    return CoachSettingsOut(
        provider=config.provider, api_url=config.api_url, model=config.model,
        configured=True,
    )


@router.get("/settings", response_model=CoachSettingsOut)
def get_settings(
    request: Request, user: Annotated[sqlite3.Row, Depends(auth.current_user)]
) -> CoachSettingsOut:
    config = coach.load_coach_config(
        request.app.state.conn, int(user["id"]), request.app.state.settings
    )
    return _settings_out(config)


@router.put("/settings", response_model=CoachSettingsOut)
def put_settings(
    payload: CoachSettingsIn,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> CoachSettingsOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    coach.save_coach_settings(
        conn, user_id, payload.provider, payload.api_url, payload.model, payload.api_key
    )
    return _settings_out(
        coach.load_coach_config(conn, user_id, request.app.state.settings)
    )


class TestResult(BaseModel):
    ok: bool
    error: str | None = None


@router.post("/settings/test", response_model=TestResult)
def test_connection(
    payload: CoachSettingsIn,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> TestResult:
    api_key = payload.api_key
    if not api_key:
        stored = coach.stored_coach_settings(request.app.state.conn, int(user["id"]))
        api_key = (stored or {}).get("api_key")
    config = llm.LLMConfig(
        provider=payload.provider, api_url=payload.api_url,
        model=payload.model, api_key=api_key or None,
    )
    try:
        llm.chat(
            config,
            "You are a connection test.",
            [{"role": "user", "content": "Reply with OK"}],
            max_tokens=16,
        )
    except llm.LLMError as exc:
        return TestResult(ok=False, error=str(exc))
    return TestResult(ok=True)
