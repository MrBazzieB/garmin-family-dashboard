"""AI Coach: settings, snapshot, tools, and the bounded tool loop.

This module owns everything user- and data-shaped. It never imports
garmin_client or garmin_dashboard.sync — the coach reads SQLite only,
and its single write is a proposed goal. Enforced by test.
"""

import json

from garmin_dashboard import llm
from garmin_dashboard.config import Settings
from garmin_dashboard.db import ConnectionLike


def stored_coach_settings(conn: ConnectionLike, user_id: int) -> dict | None:
    row = conn.execute(
        "SELECT raw_json FROM user_settings WHERE user_id = ?", (user_id,)
    ).fetchone()
    if row is None or not row["raw_json"]:
        return None
    try:
        payload = json.loads(row["raw_json"])
    except ValueError:
        return None
    value = payload.get("coach") if isinstance(payload, dict) else None
    return value if isinstance(value, dict) else None


def save_coach_settings(
    conn: ConnectionLike,
    user_id: int,
    provider: str,
    api_url: str,
    model: str,
    api_key: str | None,
) -> None:
    """Empty/omitted api_key keeps the stored one: the key is write-only
    over HTTP, so the browser round-trips settings without ever seeing it."""
    existing = stored_coach_settings(conn, user_id) or {}
    if not api_key:
        api_key = existing.get("api_key")
    row = conn.execute(
        "SELECT raw_json FROM user_settings WHERE user_id = ?", (user_id,)
    ).fetchone()
    payload: dict = {}
    if row and row["raw_json"]:
        try:
            loaded = json.loads(row["raw_json"])
            if isinstance(loaded, dict):
                payload = loaded
        except ValueError:
            payload = {}
    payload["coach"] = {
        "provider": provider,
        "api_url": api_url,
        "model": model,
        "api_key": api_key,
    }
    conn.execute(
        "INSERT INTO user_settings (user_id, raw_json, synced_at)"
        " VALUES (?, ?, datetime('now'))"
        " ON CONFLICT(user_id) DO UPDATE SET raw_json = excluded.raw_json,"
        " synced_at = excluded.synced_at",
        (user_id, json.dumps(payload)),
    )


def load_coach_config(
    conn: ConnectionLike, user_id: int, settings: Settings
) -> llm.LLMConfig | None:
    stored = stored_coach_settings(conn, user_id)
    if (
        stored
        and stored.get("provider")
        and stored.get("api_url")
        and stored.get("model")
    ):
        return llm.LLMConfig(
            provider=stored["provider"],
            api_url=stored["api_url"],
            model=stored["model"],
            api_key=stored.get("api_key") or None,
        )
    if settings.llm_provider and settings.llm_api_url and settings.llm_model:
        return llm.LLMConfig(
            provider=settings.llm_provider,
            api_url=settings.llm_api_url,
            model=settings.llm_model,
            api_key=settings.llm_api_key or None,
        )
    return None
