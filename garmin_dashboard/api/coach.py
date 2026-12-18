import sqlite3
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from garmin_dashboard import auth, chart_spec, coach, llm
from garmin_dashboard.api import deps
from garmin_dashboard.api.deps import CoachLLM, CurrentUserData

router = APIRouter(prefix="/api/coach", tags=["coach"])


class CoachSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: llm.Provider
    api_url: str = Field(min_length=1)
    model: str = Field(min_length=1)
    api_key: str | None = None  # omitted/empty keeps the stored key
    thinking: Literal["disabled"] | None = None

    @field_validator("api_url", "model")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class CoachSettingsOut(BaseModel):
    provider: str | None
    api_url: str | None
    model: str | None
    configured: bool
    # Managed by the admin for everyone: the settings form is read-only.
    locked: bool
    thinking: str | None = None


def _require_unlocked(request: Request) -> None:
    if request.app.state.settings.coach_settings_locked:
        raise HTTPException(
            status_code=403, detail="Coach settings are managed by the admin"
        )


def _settings_out(
    config: llm.LLMConfig | None, locked: bool = False
) -> CoachSettingsOut:
    # The key is write-only over HTTP: this model has no api_key field at all,
    # so no serialization path can ever leak it.
    if config is None:
        return CoachSettingsOut(
            provider=None,
            api_url=None,
            model=None,
            configured=False,
            locked=locked,
            thinking=None,
        )
    return CoachSettingsOut(
        provider=config.provider,
        api_url=config.api_url,
        model=config.model,
        configured=True,
        locked=locked,
        thinking=config.thinking,
    )


@router.get("/settings", response_model=CoachSettingsOut)
def get_settings(request: Request, data: CurrentUserData) -> CoachSettingsOut:
    settings = request.app.state.settings
    return _settings_out(
        coach.load_coach_config(data, settings), settings.coach_settings_locked
    )


@router.put("/settings", response_model=CoachSettingsOut)
def put_settings(
    payload: CoachSettingsIn,
    request: Request,
    data: CurrentUserData,
) -> CoachSettingsOut:
    _require_unlocked(request)
    coach.save_coach_settings(
        data,
        payload.provider,
        payload.api_url,
        payload.model,
        payload.api_key,
        thinking=payload.thinking,
    )
    return _settings_out(coach.load_coach_config(data, request.app.state.settings))


class TestResult(BaseModel):
    ok: bool
    error: str | None = None


@router.post("/settings/test", response_model=TestResult)
def test_connection(
    payload: CoachSettingsIn,
    request: Request,
    data: CurrentUserData,
    factory: Annotated[deps.LLMFactory, Depends(deps.llm_factory)],
) -> TestResult:
    _require_unlocked(request)
    api_key = payload.api_key
    if not api_key:
        stored = coach.stored_coach_settings(data)
        api_key = (stored or {}).get("api_key")
    config = llm.LLMConfig(
        provider=payload.provider,
        api_url=payload.api_url,
        model=payload.model,
        api_key=coach.resolve_api_key(
            payload.api_url, api_key, request.app.state.settings
        ),
        thinking=payload.thinking,
    )
    try:
        factory(config).chat(
            "You are a connection test.",
            [{"role": "user", "content": "Reply with OK"}],
            max_tokens=16,
        )
    except llm.LLMError as exc:
        return TestResult(ok=False, error=str(exc))
    return TestResult(ok=True)


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str
    page_context: str | None = Field(default=None, max_length=500)


class ChatOut(BaseModel):
    reply: str
    proposed_goal_id: int | None
    proposed_plan_id: int | None
    remembered: int = 0


class ChatHistoryItem(BaseModel):
    role: str
    content: str
    created_at: str


class ChatHistory(BaseModel):
    messages: list[ChatHistoryItem]


class ExplainOut(BaseModel):
    explanation: str


@router.post("/chat", response_model=ChatOut)
def chat(
    payload: ChatIn,
    data: CurrentUserData,
    client: CoachLLM,
) -> ChatOut:
    conn, user_id = data.conn, data.user_id
    rows = conn.execute(
        "SELECT role, content, created_at FROM chat_messages WHERE user_id = ?"
        " ORDER BY id DESC LIMIT 20",
        (user_id,),
    ).fetchall()
    # created_at is UTC text in SQLite's datetime('now') format.
    history = [
        coach.ChatTurn(
            r["role"],
            r["content"],
            datetime.fromisoformat(r["created_at"]).replace(tzinfo=UTC),
        )
        for r in reversed(rows)
    ]
    try:
        result = coach.run_chat(
            data,
            client,
            history,
            payload.message,
            page_context=payload.page_context,
        )
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    conn.execute(
        "INSERT INTO chat_messages (user_id, role, content, created_at)"
        " VALUES (?, 'user', ?, ?)",
        (
            user_id,
            payload.message,
            data.now.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    conn.execute(
        "INSERT INTO chat_messages (user_id, role, content) VALUES (?, 'assistant', ?)",
        (user_id, result.reply),
    )
    return ChatOut(
        reply=result.reply,
        proposed_goal_id=result.proposed_goal_id,
        proposed_plan_id=result.proposed_plan_id,
        remembered=result.remembered,
    )


@router.get("/chat", response_model=ChatHistory)
def chat_history(
    request: Request, user: Annotated[sqlite3.Row, Depends(auth.current_user)]
) -> ChatHistory:
    rows = request.app.state.conn.execute(
        "SELECT role, content, created_at FROM chat_messages WHERE user_id = ?"
        " ORDER BY id DESC LIMIT 50",
        (int(user["id"]),),
    ).fetchall()
    return ChatHistory(messages=[ChatHistoryItem(**dict(r)) for r in reversed(rows)])


@router.delete("/chat")
def clear_chat(
    request: Request, user: Annotated[sqlite3.Row, Depends(auth.current_user)]
) -> dict[str, bool]:
    request.app.state.conn.execute(
        "DELETE FROM chat_messages WHERE user_id = ?", (int(user["id"]),)
    )
    return {"ok": True}


class BuildChartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=2000)


class BuildChartOut(BaseModel):
    ok: bool
    title: str | None = None
    spec: chart_spec.ChartSpec | None = None
    series: list[chart_spec.Series] | None = None
    message: str | None = None


@router.post("/build-chart", response_model=BuildChartOut)
def build_chart(
    payload: BuildChartIn,
    data: CurrentUserData,
    client: CoachLLM,
) -> BuildChartOut:
    try:
        result = coach.run_build_chart(client, payload.prompt, data.now)
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    if not result.ok:
        # An honest "couldn't build that" is an expected outcome, not a
        # transport error: 200 with ok=false, never a guessed chart.
        return BuildChartOut(ok=False, message=result.message)
    series = chart_spec.execute(data.conn, data.user_id, result.spec, data.today)
    return BuildChartOut(ok=True, title=result.title, spec=result.spec, series=series)


@router.post("/explain", response_model=ExplainOut)
def explain(
    spec: chart_spec.ChartSpec,
    data: CurrentUserData,
    client: CoachLLM,
) -> ExplainOut:
    try:
        text = coach.run_explain(data, client, spec)
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return ExplainOut(explanation=text)
