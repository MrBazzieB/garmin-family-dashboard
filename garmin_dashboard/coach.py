"""AI Coach: settings, snapshot, tools, and the bounded tool loop.

This module owns everything user- and data-shaped. It never imports
garmin_client or garmin_dashboard.sync — the coach reads SQLite only,
and its single write is a proposed goal. Enforced by test.
"""

import json

from garmin_dashboard import goals as goals_mod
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


def _fmt(value, unit: str = "") -> str:
    if value is None:
        return "no data"
    if isinstance(value, float):
        value = round(value, 1)
    return f"{value}{unit}"


def build_snapshot(conn: ConnectionLike, user_id: int) -> str:
    """Compact standing snapshot injected into the system prompt, so even a
    zero-tool-call answer is useful. Read-only, scoped, never invents data."""
    lines: list[str] = ["## User data snapshot"]

    latest = conn.execute(
        "SELECT * FROM daily_summary WHERE user_id = ? ORDER BY date DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    sleep_row = conn.execute(
        "SELECT date, total_seconds, sleep_score FROM sleep WHERE user_id = ?"
        " ORDER BY date DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    perf = conn.execute(
        "SELECT readiness_score, readiness_level, hrv_last_night_avg, hrv_status,"
        " endurance_score, date FROM performance_daily WHERE user_id = ?"
        " ORDER BY date DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    vo2 = conn.execute(
        "SELECT value, measured_on FROM performance_snapshot"
        " WHERE user_id = ? AND kind = 'vo2_max' ORDER BY date DESC LIMIT 1",
        (user_id,),
    ).fetchone()

    if latest is None:
        lines.append("Latest daily summary: no data")
    else:
        lines.append(f"Latest daily summary ({latest['date']}):")
        lines.append(f"- steps: {_fmt(latest['steps'])}")
        lines.append(f"- resting HR: {_fmt(latest['resting_hr'], ' bpm')}")
        lines.append(f"- body battery: {_fmt(latest['body_battery_current'], '%')}")
        if sleep_row and sleep_row["total_seconds"]:
            hours = round(sleep_row["total_seconds"] / 3600, 1)
            lines.append(f"- last sleep ({sleep_row['date']}): {hours} h")
        else:
            lines.append("- sleep: no data")
        if perf:
            lines.append(
                f"- training readiness: {_fmt(perf['readiness_score'])}"
                f" ({perf['readiness_level'] or 'n/a'})"
            )
            lines.append(
                f"- HRV last night: {_fmt(perf['hrv_last_night_avg'], ' ms')}"
                f" ({perf['hrv_status'] or 'n/a'})"
            )
            lines.append(f"- endurance score: {_fmt(perf['endurance_score'])}")
        if vo2:
            lines.append(f"- VO2 max: {vo2['value']} (measured {vo2['measured_on']})")

    week = conn.execute(
        "SELECT AVG(steps) AS steps, COUNT(*) AS days FROM daily_summary"
        " WHERE user_id = ? AND date >= date('now', '-7 day')",
        (user_id,),
    ).fetchone()
    sleep_week = conn.execute(
        "SELECT AVG(total_seconds) / 3600.0 AS hours FROM sleep"
        " WHERE user_id = ? AND date >= date('now', '-7 day')",
        (user_id,),
    ).fetchone()
    lines.append("Last 7 days:")
    lines.append(f"- avg steps: {_fmt(week['steps'])}")
    lines.append(f"- avg sleep: {_fmt(sleep_week['hours'], ' h')}")

    acts = conn.execute(
        "SELECT date, activity_type, name, duration_seconds, distance_m, avg_hr"
        " FROM activities WHERE user_id = ?"
        " ORDER BY date DESC, start_time_local DESC LIMIT 10",
        (user_id,),
    ).fetchall()
    lines.append("Recent activities:" if acts else "Recent activities: none")
    for act in acts:
        minutes = round((act["duration_seconds"] or 0) / 60)
        km = round((act["distance_m"] or 0) / 1000, 1)
        lines.append(
            f"- {act['date']} {act['activity_type'] or '?'}"
            f' "{act["name"] or ""}" {minutes} min, {km} km,'
            f" avg HR {_fmt(act['avg_hr'])}"
        )

    goal_rows = conn.execute(
        "SELECT * FROM goals WHERE user_id = ? AND archived_at IS NULL",
        (user_id,),
    ).fetchall()
    active = [g for g in goal_rows if g["state"] == "active"]
    proposed = [g for g in goal_rows if g["state"] == "proposed"]
    lines.append("Active goals:" if active else "Active goals: none")
    for g in active:
        progress = goals_mod.compute_progress(
            conn,
            user_id,
            goals_mod.GoalSpec(
                metric=g["metric"],
                target=g["target"],
                comparison=g["comparison"],
                period=g["period"],
                start_date=g["start_date"],
                end_date=g["end_date"],
            ),
        )
        lines.append(
            f"- {g['metric']} {g['comparison']} {g['target']} per {g['period']}:"
            f" current {_fmt(progress.current_value)}"
        )
    if proposed:
        lines.append(
            "Pending coach proposals (do NOT re-propose): "
            + ", ".join(
                f"{g['metric']} {g['comparison']} {g['target']}" for g in proposed
            )
        )
    return "\n".join(lines)
