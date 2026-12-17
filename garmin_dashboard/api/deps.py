"""Request-scoped dependencies shared by the routers."""

import sqlite3
from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from garmin_dashboard import auth, coach, llm, windows
from garmin_dashboard.user_data import UserData


def now() -> datetime:
    """The one clock read per request; tests override it for a fixed instant."""
    return windows.now()


Now = Annotated[datetime, Depends(now)]


def today(now: Now) -> date:
    return now.date()


Today = Annotated[date, Depends(today)]


def user_data(
    request: Request,
    user: Annotated[sqlite3.Row, Depends(auth.current_user)],
    now: Now,
) -> UserData:
    return UserData(request.app.state.conn, int(user["id"]), now)


CurrentUserData = Annotated[UserData, Depends(user_data)]


LLMFactory = Callable[[llm.LLMConfig], llm.LLM]


def llm_factory() -> LLMFactory:
    """How an LLMConfig becomes a client. The test seam: overriding this
    swaps every provider call for a fake while the Coach runs for real."""
    return llm.from_config


def coach_config(request: Request, data: CurrentUserData) -> llm.LLMConfig:
    """The session user's Coach settings; 503 until one is set."""
    config = coach.load_coach_config(data, request.app.state.settings)
    if config is None:
        raise HTTPException(status_code=503, detail="coach not configured")
    return config


CoachConfig = Annotated[llm.LLMConfig, Depends(coach_config)]


def coach_llm(
    config: CoachConfig,
    factory: Annotated[LLMFactory, Depends(llm_factory)],
) -> llm.LLM:
    """The session user's configured Coach model; 503 until one is set, or
    while the stored settings name a provider no adapter serves."""
    try:
        return factory(config)
    except llm.LLMError as exc:
        raise HTTPException(
            status_code=503, detail=f"coach misconfigured: {exc}"
        ) from None


CoachLLM = Annotated[llm.LLM, Depends(coach_llm)]
