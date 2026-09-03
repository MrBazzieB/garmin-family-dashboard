import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from garmin_dashboard import auth, chart_spec, coach, llm

router = APIRouter(prefix="/api/coach", tags=["coach"])

Provider = Literal["anthropic", "openai_compatible", "local"]


class CoachSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Provider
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
    thinking: str | None = None


def _settings_out(config: llm.LLMConfig | None) -> CoachSettingsOut:
    # The key is write-only over HTTP: this model has no api_key field at all,
    # so no serialization path can ever leak it.
    if config is None:
        return CoachSettingsOut(
            provider=None, api_url=None, model=None, configured=False, thinking=None
        )
    return CoachSettingsOut(
        provider=config.provider,
        api_url=config.api_url,
        model=config.model,
        configured=True,
        thinking=config.thinking,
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
        conn,
        user_id,
        payload.provider,
        payload.api_url,
        payload.model,
        payload.api_key,
        thinking=payload.thinking,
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
        provider=payload.provider,
        api_url=payload.api_url,
        model=payload.model,
        api_key=api_key or None,
        thinking=payload.thinking,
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


def _require_config(request: Request, user_id: int) -> llm.LLMConfig:
    config = coach.load_coach_config(
        request.app.state.conn, user_id, request.app.state.settings
    )
    if config is None:
        raise HTTPException(status_code=503, detail="coach not configured")
    return config


@router.post("/chat", response_model=ChatOut)
def chat(
    payload: ChatIn,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> ChatOut:
    conn = request.app.state.conn
    user_id = int(user["id"])
    config = _require_config(request, user_id)
    rows = conn.execute(
        "SELECT role, content FROM chat_messages WHERE user_id = ?"
        " ORDER BY id DESC LIMIT 20",
        (user_id,),
    ).fetchall()
    history = [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]
    try:
        result = coach.run_chat(
            conn,
            user_id,
            config,
            history,
            payload.message,
            page_context=payload.page_context,
        )
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    conn.execute(
        "INSERT INTO chat_messages (user_id, role, content) VALUES (?, 'user', ?)",
        (user_id, payload.message),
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
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> BuildChartOut:
    user_id = int(user["id"])
    config = _require_config(request, user_id)
    try:
        result = coach.run_build_chart(config, payload.prompt)
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    if not result.ok:
        # An honest "couldn't build that" is an expected outcome, not a
        # transport error: 200 with ok=false, never a guessed chart.
        return BuildChartOut(ok=False, message=result.message)
    series = chart_spec.execute(request.app.state.conn, user_id, result.spec)
    return BuildChartOut(ok=True, title=result.title, spec=result.spec, series=series)


@router.post("/explain", response_model=ExplainOut)
def explain(
    spec: chart_spec.ChartSpec,
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
) -> ExplainOut:
    user_id = int(user["id"])
    config = _require_config(request, user_id)
    try:
        text = coach.run_explain(request.app.state.conn, user_id, config, spec)
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return ExplainOut(explanation=text)
