"""AI Coach: settings, snapshot, tools, and the bounded tool loop.

This module owns everything user- and data-shaped. It never imports
garmin_client or garmin_dashboard.sync — the coach reads SQLite only,
and its single write is a proposed goal. Enforced by test.
"""

import json
from dataclasses import dataclass
from datetime import date as date_type

from pydantic import ValidationError

from garmin_dashboard import chart_spec, intraday, llm
from garmin_dashboard import goals as goals_mod
from garmin_dashboard import plans as plans_mod
from garmin_dashboard import profile as profile_mod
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
    thinking: str | None = None,
) -> None:
    """Empty/omitted api_key keeps the stored one: the key is write-only
    over HTTP, so the browser round-trips settings without ever seeing it.
    Omitted/None thinking means default (no flag sent) — re-saving without
    it clears any previously stored value."""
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
        "thinking": thinking,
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
            thinking=stored.get("thinking") or None,
        )
    if settings.llm_provider and settings.llm_api_url and settings.llm_model:
        return llm.LLMConfig(
            provider=settings.llm_provider,
            api_url=settings.llm_api_url,
            model=settings.llm_model,
            api_key=settings.llm_api_key or None,
            thinking=None,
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

    races = conn.execute(
        "SELECT name, date, location, target_value, target_unit FROM race_events"
        " WHERE user_id = ? AND date >= date('now', 'localtime') ORDER BY date",
        (user_id,),
    ).fetchall()
    if races:
        lines.append("Upcoming races:")
        for race in races:
            days = (date_type.fromisoformat(race["date"]) - date_type.today()).days  # noqa: DTZ011
            if days == 0:
                countdown = "(today)"
            elif days == 1:
                countdown = "(tomorrow)"
            else:
                countdown = f"(in {days} days)"
            parts = [f"- {race['name']} on {race['date']} {countdown}"]
            if race["location"]:
                parts.append(race["location"])
            if race["target_value"] is not None:
                unit = race["target_unit"] or ""
                unit = "km" if unit == "kilometer" else unit
                parts.append(f"target {_fmt(race['target_value'])} {unit}".rstrip())
            lines.append(", ".join(parts))
    else:
        lines.append("Upcoming races: none scheduled")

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
    plan_rows = conn.execute(
        "SELECT * FROM plans WHERE user_id = ? ORDER BY id", (user_id,)
    ).fetchall()
    proposed_plans = [p for p in plan_rows if p["state"] == "proposed"]
    plan_goal_ids = {p["goal_id"] for p in proposed_plans}
    # Goals belonging to a pending plan are covered by the plan line below.
    standalone = [g for g in proposed if g["id"] not in plan_goal_ids]
    if standalone:
        lines.append(
            "Pending coach proposals (do NOT re-propose): "
            + ", ".join(
                f"{g['metric']} {g['comparison']} {g['target']}" for g in standalone
            )
        )
    if proposed_plans:
        lines.append(
            "Pending plan proposals (do NOT re-propose); revise with"
            " revise_plan if asked: "
            + "; ".join(
                f"'{p['name']}' (id {p['id']}, {p['start_date']} to {p['end_date']})"
                for p in proposed_plans
            )
        )
    for p in plan_rows:
        if p["state"] != "active":
            continue
        start = date_type.fromisoformat(p["start_date"])
        end = date_type.fromisoformat(p["end_date"])
        total = ((end - start).days + 1) // 7
        week = plans_mod.current_week(p["start_date"], p["end_date"])
        if week is None:
            lines.append(
                f"Active plan '{p['name']}' is outside its date range"
                f" ({p['start_date']} to {p['end_date']}) — suggest marking it"
                " completed if it has ended."
            )
            continue
        lines.append(f"Active plan '{p['name']}': week {week} of {total}.")
        window = plans_mod.week_window(p["start_date"], week)
        targets = conn.execute(
            "SELECT * FROM plan_targets WHERE plan_id = ? AND user_id = ?"
            " AND week = ? ORDER BY id",
            (p["id"], user_id, week),
        ).fetchall()
        if not targets:
            lines.append("- this week: rest week, no targets")
        for t in targets:
            progress = plans_mod.target_progress(conn, user_id, t, window)
            lines.append(
                f"- this week: {t['metric']} {t['comparison']} {t['target']},"
                f" current {_fmt(progress.current_value)}"
            )
    return "\n".join(lines)


@dataclass
class ToolContext:
    conn: ConnectionLike
    user_id: int
    proposed_goal_id: int | None = None
    proposed_plan_id: int | None = None
    remembered: int = 0


_RANGE_ENUM = ["7d", "30d", "90d", "1y"]

_TARGET_SCHEMA = {
    "type": "object",
    "properties": {
        "metric": {"type": "string"},
        "comparison": {"type": "string", "enum": ["at_least", "at_most"]},
        "target": {"type": "number"},
    },
    "required": ["metric", "comparison", "target"],
}

_PLAN_PROPERTIES = {
    "goal": {
        "type": "object",
        "description": "The single goal this plan works toward.",
        "properties": {
            "metric": {"type": "string"},
            "target": {"type": "number"},
            "comparison": {"type": "string", "enum": ["at_least", "at_most"]},
            "period": {"type": "string", "enum": ["day", "week", "month"]},
        },
        "required": ["metric", "target", "comparison"],
    },
    "name": {"type": "string", "description": "Plan name, 1-80 chars."},
    "rationale": {"type": "string", "description": "One short paragraph of reasoning."},
    "start_date": {"type": "string", "description": "YYYY-MM-DD, MUST be a Monday."},
    "weeks": {
        "type": "array",
        "description": "1-26 weeks; each listed week carries 1-6 measurable"
        " targets. Omit rest weeks entirely.",
        "items": {
            "type": "object",
            "properties": {
                "week": {"type": "integer", "description": "1-based from start_date"},
                "targets": {"type": "array", "items": _TARGET_SCHEMA},
            },
            "required": ["week", "targets"],
        },
    },
}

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
    llm.ToolSpec(
        "propose_plan",
        "Propose ONE training plan linked to ONE new goal: a horizon of weekly"
        " measurable targets tracked against the user's synced data. Saved as"
        " a pending proposal the user must accept. Do not re-propose plans"
        " listed as pending — revise them with revise_plan instead.",
        {
            "type": "object",
            "properties": _PLAN_PROPERTIES,
            "required": ["goal", "name", "start_date", "weeks"],
        },
    ),
    llm.ToolSpec(
        "revise_plan",
        "Replace a PENDING (proposed) plan with a revised version — same shape"
        " as propose_plan plus plan_id. Use when the user asks for changes to"
        " a pending proposal. Active plans cannot be revised.",
        {
            "type": "object",
            "properties": {"plan_id": {"type": "integer"}, **_PLAN_PROPERTIES},
            "required": ["plan_id", "goal", "name", "start_date", "weeks"],
        },
    ),
    llm.ToolSpec(
        "remember",
        "Save ONE durable fact the user just told you about themselves that the"
        " data cannot know — an injury, a constraint, a preference, a life event,"
        " a goal. One short factual sentence. Do not save things already in the"
        " athlete profile, notes, memories, or the data snapshot.",
        {
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "One short factual sentence, at most 240 characters.",
                }
            },
            "required": ["content"],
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
        return json.dumps(
            {
                "note": "no intraday data for that date"
                " (only about the last week is retained)"
            }
        )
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


def _plan_specs(args: dict) -> tuple[goals_mod.GoalSpec, plans_mod.PlanSpec]:
    goal_args = args.get("goal")
    if not isinstance(goal_args, dict):
        raise TypeError("goal must be an object with metric/target/comparison")
    goal_spec = goals_mod.GoalSpec(
        metric=goal_args.get("metric"),
        target=goal_args.get("target"),
        comparison=goal_args.get("comparison"),
        period=goal_args.get("period") or "week",
    )
    plan_spec = plans_mod.PlanSpec(
        name=args.get("name"),
        rationale=args.get("rationale"),
        start_date=args.get("start_date"),
        weeks=args.get("weeks") or [],
    )
    return goal_spec, plan_spec


def _tool_propose_plan(ctx: ToolContext, args: dict) -> str:
    goal_spec, plan_spec = _plan_specs(args)
    goal_id, plan_id = plans_mod.create_proposal(
        ctx.conn, ctx.user_id, goal_spec, plan_spec
    )
    ctx.proposed_goal_id = goal_id
    ctx.proposed_plan_id = plan_id
    return (
        "Plan proposed and pending user acceptance on their dashboard —"
        " nothing is active yet. If the user wants changes, call revise_plan"
        f" with plan_id {plan_id} and the full revised plan."
    )


def _tool_revise_plan(ctx: ToolContext, args: dict) -> str:
    try:
        plan_id = int(args.get("plan_id"))
    except (TypeError, ValueError):  # fmt: skip
        return "Error: plan_id must be an integer."
    row = ctx.conn.execute(
        "SELECT * FROM plans WHERE id = ? AND user_id = ?",
        (plan_id, ctx.user_id),
    ).fetchone()
    if row is None:
        return f"Error: no pending plan with id {plan_id} for this user."
    if row["state"] != "proposed":
        return (
            "Error: only proposed plans can be revised. This plan is"
            f" {row['state']} — explain to the user that active plans change"
            " only via a new proposal, and offer to propose one."
        )
    goal_spec, plan_spec = _plan_specs(args)
    plans_mod.replace_proposal(
        ctx.conn, ctx.user_id, plan_id, row["goal_id"], goal_spec, plan_spec
    )
    ctx.proposed_plan_id = plan_id
    ctx.proposed_goal_id = row["goal_id"]
    return "Plan revised. It is still pending user acceptance on the dashboard."


def _tool_remember(ctx: ToolContext, args: dict) -> str:
    result = profile_mod.add_memory(ctx.conn, ctx.user_id, args.get("content"))
    if result == "Remembered.":
        ctx.remembered += 1
    return result


MAX_TOOL_ITERATIONS = 6

_CHAT_SYSTEM = """You are the AI Coach for a personal Garmin fitness dashboard.
You answer questions about this user's own health and training data, honestly
and concisely. You are not a doctor; keep advice to general training guidance
and suggest a professional for medical concerns.

Rules:
- The athlete profile, the user's notes, and memories below describe who this
  user is. Tailor advice to them.
- When the user tells you something durable about themselves that the data
  cannot know — an injury, a constraint, a preference, a life event, a goal —
  call remember ONCE with one short factual sentence. Do not remember things
  already in the profile, notes, memories, or the data snapshot.
- Use the data snapshot below first. Use tools for anything beyond it.
- If data is missing or not synced, say so plainly. Never invent numbers.
- When the user wants a target to work toward, you may call propose_goal ONCE
  with a sensible, achievable goal, then tell them to accept it on the
  dashboard. Never re-propose a goal listed as pending.
- When the user wants a structured training plan, call propose_plan ONCE with
  weekly measurable targets, then tell them to accept it on the dashboard.
  If they ask for changes to a pending plan, call revise_plan with its id.
  Never re-propose a plan listed as pending; active plans change only via a
  new proposal.

{profile}

{snapshot}"""

_EXPLAIN_SYSTEM = """You explain one chart from a personal Garmin fitness
dashboard. Describe the trend, notable highs/lows, and what it means in plain
language, in a short paragraph or two. Only describe what the data shows —
no speculation, no invented numbers, no medical diagnosis."""


@dataclass
class ChatResult:
    reply: str
    proposed_goal_id: int | None
    proposed_plan_id: int | None = None
    remembered: int = 0


def run_chat(
    conn: ConnectionLike,
    user_id: int,
    config: llm.LLMConfig,
    history: list[dict],
    message: str,
    page_context: str | None = None,
) -> ChatResult:
    system = _CHAT_SYSTEM.format(
        profile=profile_mod.prompt_block(conn, user_id),
        snapshot=build_snapshot(conn, user_id),
    )
    if page_context:
        system += f"\n\nThe user is currently looking at: {page_context}"
    ctx = ToolContext(conn=conn, user_id=user_id)
    messages = list(history) + [{"role": "user", "content": message}]
    try:
        reply = _tool_loop(ctx, config, system, messages)
    except llm.LLMError:
        # Tool-calling failure degrades to snapshot-only — graceful
        # degradation by design rather than by apology.
        reply = llm.chat(
            config, system, list(history) + [{"role": "user", "content": message}]
        )
    if reply.stop == "refusal":
        return ChatResult(
            "The model declined to answer this request.",
            ctx.proposed_goal_id,
            ctx.proposed_plan_id,
            ctx.remembered,
        )
    return ChatResult(
        reply.text, ctx.proposed_goal_id, ctx.proposed_plan_id, ctx.remembered
    )


def _tool_loop(
    ctx: ToolContext, config: llm.LLMConfig, system: str, messages: list[dict]
) -> llm.LLMReply:
    for _ in range(MAX_TOOL_ITERATIONS):
        reply = llm.chat(config, system, messages, tools=TOOLS)
        if not reply.tool_calls:
            return reply
        messages.append(
            {"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls}
        )
        for call in reply.tool_calls:
            result = dispatch_tool(ctx, call)
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": result}
            )
    messages.append(
        {
            "role": "user",
            "content": "Tool budget exhausted — answer now with what you have.",
        }
    )
    return llm.chat(config, system, messages)


def run_explain(
    conn: ConnectionLike,
    user_id: int,
    config: llm.LLMConfig,
    spec: chart_spec.ChartSpec,
) -> str:
    series_list = chart_spec.execute(conn, user_id, spec)
    lines = [f"Chart: {spec.metric}, range {spec.range}, {spec.granularity} buckets."]
    for series in series_list:
        points = ", ".join(
            f"{p.date}={round(p.value, 2)}"
            for p in series.points
            if p.value is not None
        )
        lines.append(f"{series.label} ({series.unit}): {points or 'no data'}")
    reply = llm.chat(
        config,
        _EXPLAIN_SYSTEM,
        [{"role": "user", "content": "\n".join(lines)}],
    )
    if reply.stop == "refusal":
        return "The model declined to explain this chart."
    return reply.text


_SUGGEST_SYSTEM = """You suggest training sessions for one week of a user's
training plan on a personal Garmin fitness dashboard. Based on the week's
targets, progress so far, and recent activities, suggest 2-4 concrete
sessions in Markdown (a short list, each with a one-line why). Respect the
athlete profile, notes, and memories.
Only use the data provided — never invent numbers. You are not a doctor;
keep advice to general training guidance and suggest a professional for
medical concerns."""


def run_suggest_workouts(
    conn: ConnectionLike,
    user_id: int,
    config: llm.LLMConfig,
    plan_row,
    week: int,
) -> str:
    """One-shot prose suggestion for one plan week. No tools, nothing stored:
    suggestions are ephemeral by design (the user asked for weekly targets,
    not a prescribed calendar)."""
    window = plans_mod.week_window(plan_row["start_date"], week)
    lines = [
        f"Training plan: {plan_row['name']} — week {week} ({window[0]} to {window[1]})."
    ]
    lines.append(profile_mod.prompt_block(conn, user_id))
    if plan_row["rationale"]:
        lines.append(f"Plan rationale: {plan_row['rationale']}")
    targets = conn.execute(
        "SELECT * FROM plan_targets WHERE plan_id = ? AND user_id = ? AND week = ?"
        " ORDER BY id",
        (plan_row["id"], user_id, week),
    ).fetchall()
    if targets:
        lines.append("This week's targets and progress so far:")
        for t in targets:
            progress = plans_mod.target_progress(conn, user_id, t, window)
            lines.append(
                f"- {t['metric']} {t['comparison']} {t['target']}:"
                f" current {_fmt(progress.current_value)}"
            )
    else:
        lines.append("This week has no targets (rest week).")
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
    lines.append("Suggest sessions for the remainder of this week.")
    reply = llm.chat(
        config, _SUGGEST_SYSTEM, [{"role": "user", "content": "\n".join(lines)}]
    )
    if reply.stop == "refusal":
        return "The model declined to suggest workouts."
    return reply.text


_TOOL_FUNCS = {
    "get_metric_series": _tool_get_metric_series,
    "get_summary_stats": _tool_get_summary_stats,
    "list_activities": _tool_list_activities,
    "get_intraday_day": _tool_get_intraday_day,
    "propose_goal": _tool_propose_goal,
    "propose_plan": _tool_propose_plan,
    "revise_plan": _tool_revise_plan,
    "remember": _tool_remember,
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


MAX_BUILD_ATTEMPTS = 3

_BUILD_SYSTEM = """You build ONE chart specification for a personal Garmin
fitness dashboard from the user's plain-language request. Call the
build_chart tool exactly once with the best-matching specification.

Metrics available (name — label, unit):
{catalogue}

Rules:
- metric (and compare_to) must be metric names from the list above.
- range: 7d, 30d, 90d, 1y, or custom (custom requires start and end,
  YYYY-MM-DD).
- granularity: "week" for 90d/1y ranges, "day" otherwise, unless the user
  asks for something else.
- compare_to overlays a second metric on the same chart.
- title: a short human-readable chart title.
If the request cannot be satisfied with these metrics, do NOT call the tool;
reply in one plain sentence saying what you understood and why it can't be
built."""

BUILD_TOOL = llm.ToolSpec(
    "build_chart",
    "Emit the chart specification for the user's request.",
    {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "metric": {"type": "string"},
            "compare_to": {"type": "string"},
            "range": {
                "type": "string",
                "enum": ["7d", "30d", "90d", "1y", "custom"],
            },
            "start": {"type": "string", "description": "YYYY-MM-DD (with end)"},
            "end": {"type": "string"},
            "granularity": {"type": "string", "enum": ["day", "week"]},
            "chart": {
                "type": "string",
                "enum": ["line", "bar", "area", "stacked_bar"],
            },
        },
        "required": ["title", "metric"],
    },
)


@dataclass
class BuildResult:
    ok: bool
    title: str | None = None
    spec: chart_spec.ChartSpec | None = None
    message: str | None = None


def run_build_chart(config: llm.LLMConfig, prompt: str) -> BuildResult:
    """Bounded build loop: validation errors are fed back as tool results the
    model can retry against (the M12 pattern); a refusal, a prose-only answer,
    or exhausted attempts returns an honest failure — never a guessed chart.
    Takes no conn/user_id: building a spec needs no user data. The caller
    executes the spec with the session user."""
    catalogue = "\n".join(
        f"- {name} — {metric.label}, {metric.unit or 'unitless'}"
        for name, metric in sorted(chart_spec.METRICS.items())
    )
    system = _BUILD_SYSTEM.format(catalogue=catalogue)
    messages: list[dict] = [{"role": "user", "content": prompt}]
    for _ in range(MAX_BUILD_ATTEMPTS):
        reply = llm.chat(config, system, messages, tools=[BUILD_TOOL])
        if reply.stop == "refusal":
            return BuildResult(
                ok=False, message="The model declined to build this chart."
            )
        if not reply.tool_calls:
            return BuildResult(
                ok=False,
                message=reply.text or "The model did not produce a chart.",
            )
        call = reply.tool_calls[0]
        messages.append(
            {"role": "assistant", "content": reply.text, "tool_calls": [call]}
        )
        if call.arguments is None:
            error = "Error: tool arguments were not valid JSON. Retry with valid JSON."
        else:
            args = dict(call.arguments)
            title = args.pop("title", None)
            try:
                # ChartSpec ignores unknown keys (extra="ignore") and validates
                # everything else; this is the same object the metrics API takes.
                spec = chart_spec.ChartSpec(**args)
            except ValidationError as exc:
                error = "Error: " + "; ".join(e["msg"] for e in exc.errors())
            except TypeError as exc:
                error = f"Error: {exc}"
            else:
                # The schema marks title required, but nothing trusts the model
                # to honour that — fall back to the metric's own label.
                final = str(title).strip() if title else ""
                return BuildResult(
                    ok=True,
                    title=(final or chart_spec.METRICS[spec.metric].label)[:120],
                    spec=spec,
                )
        messages.append({"role": "tool", "tool_call_id": call.id, "content": error})
    return BuildResult(
        ok=False,
        message="I couldn't turn that into a valid chart after several tries."
        " Try naming a metric from the dashboard, e.g. steps or sleep.",
    )
