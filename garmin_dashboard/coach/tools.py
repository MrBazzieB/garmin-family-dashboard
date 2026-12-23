"""Coach tools: parameter schemas derived from the specs, the handlers, and
dispatch. Handlers are scoped by the session-derived ToolContext, never by a
user id the model supplies; their only writes are goals/plans proposals and
memories."""

import json
from dataclasses import asdict, dataclass

from pydantic import Field, ValidationError

from garmin_dashboard import chart_spec, intraday, journal, llm, records
from garmin_dashboard import goals as goals_mod
from garmin_dashboard import plans as plans_mod
from garmin_dashboard import profile as profile_mod
from garmin_dashboard.user_data import UserData

INVALID_JSON = "Error: tool arguments were not valid JSON. Retry with valid JSON."


def tool_error(exc: Exception) -> str:
    """A validation failure as a tool result the model can read and retry
    against: every pydantic message, prefixed with its field path."""
    if isinstance(exc, ValidationError):
        parts = []
        for error in exc.errors():
            loc = ".".join(str(p) for p in error["loc"])
            parts.append(f"{loc}: {error['msg']}" if loc else error["msg"])
        return "Error: " + "; ".join(parts)
    return f"Error: {exc}"


@dataclass
class ToolContext:
    data: UserData
    proposed_goal_id: int | None = None
    proposed_plan_id: int | None = None
    remembered: int = 0


class _PlanProposal(plans_mod.PlanSpec):
    goal: goals_mod.GoalSpec = Field(
        description="The single goal this plan works toward."
    )


class _PlanRevision(_PlanProposal):
    plan_id: int = Field(description="The pending plan being replaced.")


_LIST_ACTIVITIES_MAX = 50

TOOLS: list[llm.ToolSpec] = [
    llm.ToolSpec(
        "get_metric_series",
        "Time series for one health/fitness metric. Use for trends over days"
        " or weeks. Valid metrics include: " + ", ".join(sorted(chart_spec.METRICS)),
        llm.tool_parameters(
            chart_spec.ChartSpec,
            only=["metric", "range", "start", "end", "granularity"],
        ),
    ),
    llm.ToolSpec(
        "get_summary_stats",
        "Count/min/max/avg of one metric's daily values over a range, plus the"
        " metric's own roll-up: 'aggregation' names it (sum, avg or max — the"
        " same one goals use) and that key carries the value.",
        llm.tool_parameters(chart_spec.ChartSpec, only=["metric", "range"]),
    ),
    llm.ToolSpec(
        "list_activities",
        "Recent recorded activities, newest first.",
        {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": _LIST_ACTIVITIES_MAX,
                },
                "activity_type": {"type": "string"},
            },
        },
    ),
    llm.ToolSpec(
        "get_intraday_day",
        "Minute-level series for one recent day. Only ~the last week is retained.",
        llm.tool_parameters(intraday.IntradaySpec),
    ),
    llm.ToolSpec(
        "get_personal_records",
        "The user's personal bests: fastest runs by distance, longest and"
        " hilliest activities, best daily readings, and what each one beat."
        " Durations are in seconds, distances and climbs in metres.",
        {"type": "object", "properties": {}},
    ),
    llm.ToolSpec(
        "get_journal_impact",
        "How the user's journal tags (alcohol, late meal, ...) relate to the"
        " next morning's HRV, resting heart rate, sleep and readiness, against"
        " journaled days without the tag. A verdict of 'unclear' means the"
        " difference could be chance: never present it as an effect.",
        {"type": "object", "properties": {}},
    ),
    llm.ToolSpec(
        "propose_goal",
        "Propose ONE goal for the user. It is saved as a pending proposal the"
        " user must accept on the dashboard before it becomes active. Do not"
        " re-propose goals listed as pending.",
        llm.tool_parameters(goals_mod.GoalSpec),
    ),
    llm.ToolSpec(
        "propose_plan",
        "Propose ONE training plan linked to ONE new goal: a horizon of weekly"
        " measurable targets tracked against the user's synced data. Saved as"
        " a pending proposal the user must accept. Do not re-propose plans"
        " listed as pending — revise them with revise_plan instead.",
        llm.tool_parameters(_PlanProposal),
    ),
    llm.ToolSpec(
        "revise_plan",
        "Replace a PENDING (proposed) plan with a revised version — same shape"
        " as propose_plan plus plan_id. Use when the user asks for changes to"
        " a pending proposal. Active plans cannot be revised.",
        llm.tool_parameters(_PlanRevision),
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
                    "description": "One short factual sentence, at most"
                    f" {profile_mod.MEMORY_MAX_LEN} characters.",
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
    series = chart_spec.execute(ctx.data.conn, ctx.data.user_id, spec, ctx.data.today)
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
    series = chart_spec.execute(ctx.data.conn, ctx.data.user_id, spec, ctx.data.today)
    values = [p.value for p in series[0].points if p.value is not None]
    if not values:
        return json.dumps({"count": 0, "note": "no data in range"})
    aggregation = chart_spec.METRICS[spec.metric].aggregation
    stats = {
        "unit": series[0].unit,
        "count": len(values),
        "min": min(values),
        "max": max(values),
        "avg": sum(values) / len(values),
        aggregation: chart_spec.aggregate(spec.metric, values),
    }
    return json.dumps(
        {"aggregation": aggregation}
        | {k: round(v, 2) if isinstance(v, float) else v for k, v in stats.items()}
    )


def _tool_list_activities(ctx: ToolContext, args: dict) -> str:
    acts = ctx.data.recent_activities(
        limit=min(int(args.get("limit") or 10), _LIST_ACTIVITIES_MAX),
        activity_type=args.get("activity_type") or None,
    )
    return json.dumps({"activities": [asdict(a) for a in acts]})


def _tool_get_intraday_day(ctx: ToolContext, args: dict) -> str:
    spec_args = {"date": args.get("date")}
    if args.get("series"):
        spec_args["series"] = args["series"]
    spec = intraday.IntradaySpec(**spec_args)
    series = intraday.execute(ctx.data.conn, ctx.data.user_id, spec)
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


def _tool_get_personal_records(ctx: ToolContext, args: dict) -> str:
    return json.dumps(
        {"records": [asdict(r) for r in records.personal_records(ctx.data)]}
    )


def _tool_get_journal_impact(ctx: ToolContext, args: dict) -> str:
    found = [asdict(i) for i in journal.impact(ctx.data) if i.effects]
    if not found:
        return json.dumps({"note": "not enough journal entries to compare yet"})
    return json.dumps({"tags": found})


def _without_nulls(value):
    """Models often send explicit nulls for omitted optionals; let the spec's
    defaults apply instead."""
    if isinstance(value, dict):
        return {k: _without_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_without_nulls(v) for v in value]
    return value


def _tool_propose_goal(ctx: ToolContext, args: dict) -> str:
    spec = goals_mod.GoalSpec(**_without_nulls(args))
    ctx.proposed_goal_id = goals_mod.propose(ctx.data.conn, ctx.data.user_id, spec)
    return (
        "Goal proposed. Tell the user it is pending on their dashboard's goals"
        " card and only becomes active once they accept it."
    )


def _tool_propose_plan(ctx: ToolContext, args: dict) -> str:
    proposal = _PlanProposal(**_without_nulls(args))
    goal_id, plan_id = plans_mod.propose(
        ctx.data.conn, ctx.data.user_id, proposal.goal, proposal
    )
    ctx.proposed_goal_id = goal_id
    ctx.proposed_plan_id = plan_id
    return (
        "Plan proposed and pending user acceptance on their dashboard —"
        " nothing is active yet. If the user wants changes, call revise_plan"
        f" with plan_id {plan_id} and the full revised plan."
    )


def _tool_revise_plan(ctx: ToolContext, args: dict) -> str:
    revision = _PlanRevision(**_without_nulls(args))
    try:
        plan = plans_mod.revise(
            ctx.data.conn,
            ctx.data.user_id,
            revision.plan_id,
            revision.goal,
            revision,
        )
    except plans_mod.NotFound:
        return f"Error: no pending plan with id {revision.plan_id} for this user."
    except plans_mod.InvalidTransition as exc:
        return (
            f"Error: {exc} — explain to the user that active plans change"
            " only via a new proposal, and offer to propose one."
        )
    ctx.proposed_plan_id = plan.id
    ctx.proposed_goal_id = plan.goal_id
    return "Plan revised. It is still pending user acceptance on the dashboard."


def _tool_remember(ctx: ToolContext, args: dict) -> str:
    result = profile_mod.add_memory(
        ctx.data.conn, ctx.data.user_id, args.get("content")
    )
    if result == "Remembered.":
        ctx.remembered += 1
    return result


_TOOL_FUNCS = {
    "get_metric_series": _tool_get_metric_series,
    "get_summary_stats": _tool_get_summary_stats,
    "list_activities": _tool_list_activities,
    "get_intraday_day": _tool_get_intraday_day,
    "get_personal_records": _tool_get_personal_records,
    "get_journal_impact": _tool_get_journal_impact,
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
        return INVALID_JSON
    try:
        return func(ctx, call.arguments)
    except (TypeError, ValueError) as exc:  # fmt: skip
        return tool_error(exc)
