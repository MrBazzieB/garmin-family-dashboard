"""AI Coach: settings, snapshot, tools, and the bounded tool loop.

This module owns everything user- and data-shaped. It never imports
garmin_client or garmin_dashboard.sync — the coach reads SQLite only,
and its single write is a proposed goal. Enforced by test.
"""

import json
from dataclasses import dataclass

from pydantic import ValidationError

from garmin_dashboard import chart_spec, intraday, llm
from garmin_dashboard import goals as goals_mod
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


@dataclass
class ToolContext:
    conn: ConnectionLike
    user_id: int
    proposed_goal_id: int | None = None


_RANGE_ENUM = ["7d", "30d", "90d", "1y"]

TOOLS: list[llm.ToolSpec] = [
    llm.ToolSpec(
        "get_metric_series",
        "Time series for one health/fitness metric. Use for trends over days"
        " or weeks. Valid metrics include: " + ", ".join(sorted(chart_spec.METRICS)),
        {
            "type": "object",
            "properties": {
                "metric": {"type": "string"},
                "range": {"type": "string", "enum": _RANGE_ENUM},
                "start": {"type": "string", "description": "YYYY-MM-DD (with end)"},
                "end": {"type": "string"},
                "granularity": {"type": "string", "enum": ["day", "week"]},
            },
            "required": ["metric"],
        },
    ),
    llm.ToolSpec(
        "get_summary_stats",
        "Min/avg/max/sum/count for one metric over a preset range.",
        {
            "type": "object",
            "properties": {
                "metric": {"type": "string"},
                "range": {"type": "string", "enum": _RANGE_ENUM},
            },
            "required": ["metric"],
        },
    ),
    llm.ToolSpec(
        "list_activities",
        "Recent recorded activities, newest first.",
        {
            "type": "object",
            "properties": {
                "limit": {"type": "integer"},
                "activity_type": {"type": "string"},
            },
        },
    ),
    llm.ToolSpec(
        "get_intraday_day",
        "Minute-level series (heart_rate, stress, body_battery, spo2,"
        " respiration) for one recent day. Only ~the last week is retained.",
        {
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "YYYY-MM-DD"},
                "series": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["date"],
        },
    ),
    llm.ToolSpec(
        "propose_goal",
        "Propose ONE goal for the user. It is saved as a pending proposal the"
        " user must accept on the dashboard before it becomes active. Do not"
        " re-propose goals listed as pending.",
        {
            "type": "object",
            "properties": {
                "metric": {"type": "string"},
                "target": {"type": "number"},
                "comparison": {"type": "string", "enum": ["at_least", "at_most"]},
                "period": {"type": "string", "enum": ["day", "week", "month"]},
            },
            "required": ["metric", "target", "comparison"],
        },
    ),
]


def _tool_get_metric_series(ctx: ToolContext, args: dict) -> str:
    spec_args = {"metric": args.get("metric")}
    if args.get("start") and args.get("end"):
        spec_args |= {"range": "custom", "start": args["start"], "end": args["end"]}
    elif args.get("range"):
        spec_args["range"] = args["range"]
    if args.get("granularity"):
        spec_args["granularity"] = args["granularity"]
    spec = chart_spec.ChartSpec(**spec_args)
    series = chart_spec.execute(ctx.conn, ctx.user_id, spec)
    return json.dumps(
        {
            "metric": series[0].metric,
            "unit": series[0].unit,
            "points": [{"date": p.date, "value": p.value} for p in series[0].points],
        }
    )


def _tool_get_summary_stats(ctx: ToolContext, args: dict) -> str:
    spec = chart_spec.ChartSpec(
        metric=args.get("metric"), range=args.get("range") or "30d"
    )
    series = chart_spec.execute(ctx.conn, ctx.user_id, spec)
    values = [p.value for p in series[0].points if p.value is not None]
    if not values:
        return json.dumps({"count": 0, "note": "no data in range"})
    return json.dumps(
        {
            "unit": series[0].unit,
            "count": len(values),
            "min": round(min(values), 2),
            "max": round(max(values), 2),
            "avg": round(sum(values) / len(values), 2),
            "sum": round(sum(values), 2),
        }
    )


def _tool_list_activities(ctx: ToolContext, args: dict) -> str:
    limit = min(int(args.get("limit") or 10), 50)
    sql = (
        "SELECT activity_id, date, activity_type, name, duration_seconds,"
        " distance_m, calories, avg_hr FROM activities WHERE user_id = ?"
    )
    params: list = [ctx.user_id]
    if args.get("activity_type"):
        sql += " AND activity_type = ?"
        params.append(args["activity_type"])
    sql += " ORDER BY date DESC, start_time_local DESC LIMIT ?"
    params.append(limit)
    rows = ctx.conn.execute(sql, params).fetchall()
    return json.dumps({"activities": [dict(r) for r in rows]})


def _tool_get_intraday_day(ctx: ToolContext, args: dict) -> str:
    spec_args = {"date": args.get("date")}
    if args.get("series"):
        spec_args["series"] = args["series"]
    spec = intraday.IntradaySpec(**spec_args)
    series = intraday.execute(ctx.conn, ctx.user_id, spec)
    out = []
    for s in series:
        points = [
            {"offset_seconds": p.offset_seconds, "value": p.value}
            for p in s.points
            if p.value is not None
        ]
        out.append({"series": s.series, "unit": s.unit, "points": points})
    if all(not s["points"] for s in out):
        return json.dumps({"note": "no intraday data for that date"
                           " (only about the last week is retained)"})
    return json.dumps({"series": out})


def _tool_propose_goal(ctx: ToolContext, args: dict) -> str:
    spec = goals_mod.GoalSpec(
        metric=args.get("metric"),
        target=args.get("target"),
        comparison=args.get("comparison"),
        period=args.get("period") or "week",
    )
    row = ctx.conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period,"
        " source, state) VALUES (?, ?, ?, ?, ?, 'coach', 'proposed')"
        " RETURNING id",
        (ctx.user_id, spec.metric, spec.target, spec.comparison, spec.period),
    ).fetchone()
    ctx.proposed_goal_id = row["id"]
    return (
        "Goal proposed. Tell the user it is pending on their dashboard's goals"
        " card and only becomes active once they accept it."
    )


_TOOL_FUNCS = {
    "get_metric_series": _tool_get_metric_series,
    "get_summary_stats": _tool_get_summary_stats,
    "list_activities": _tool_list_activities,
    "get_intraday_day": _tool_get_intraday_day,
    "propose_goal": _tool_propose_goal,
}


def dispatch_tool(ctx: ToolContext, call: llm.ToolCall) -> str:
    """Execute one tool call. user_id always comes from the session-derived
    context, never from model arguments. Errors return as strings the model
    can read and retry against — never exceptions."""
    func = _TOOL_FUNCS.get(call.name)
    if func is None:
        return f"Error: unknown tool {call.name!r}. Available: {', '.join(_TOOL_FUNCS)}"
    if call.arguments is None:
        return "Error: tool arguments were not valid JSON. Retry with valid JSON."
    try:
        return func(ctx, call.arguments)
    except ValidationError as exc:
        messages = "; ".join(e["msg"] for e in exc.errors())
        return f"Error: {messages}"
    except (TypeError, ValueError) as exc:
        return f"Error: {exc}"
