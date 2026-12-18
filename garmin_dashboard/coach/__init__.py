"""AI Coach: settings and the bounded model loops (chat, explain, suggest,
build chart). The snapshot lives in coach.snapshot, the tools in coach.tools.

The coach never imports garmin_client or garmin_dashboard.sync — it reads
SQLite only, and its only writes are proposals and memories. Enforced by test.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from garmin_dashboard import chart_spec, llm
from garmin_dashboard import plans as plans_mod
from garmin_dashboard import profile as profile_mod
from garmin_dashboard.coach import snapshot, tools
from garmin_dashboard.coach.snapshot import activity_lines, fmt, now_line
from garmin_dashboard.config import Settings
from garmin_dashboard.user_data import UserData


def stored_coach_settings(data: UserData) -> dict | None:
    value = data.setting("coach")
    return value if isinstance(value, dict) else None


def save_coach_settings(
    data: UserData,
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

    def merge(existing) -> dict:
        stored_key = existing.get("api_key") if isinstance(existing, dict) else None
        return {
            "provider": provider,
            "api_url": api_url,
            "model": model,
            "api_key": api_key or stored_key,
            "thinking": thinking,
        }

    data.update_setting("coach", merge)


def load_coach_config(data: UserData, settings: Settings) -> llm.LLMConfig | None:
    stored = None if settings.coach_settings_locked else stored_coach_settings(data)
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
            api_key=resolve_api_key(stored["api_url"], stored.get("api_key"), settings),
            thinking=stored.get("thinking") or None,
        )
    if settings.llm_provider and settings.llm_api_url and settings.llm_model:
        return llm.LLMConfig(
            provider=settings.llm_provider,
            api_url=settings.llm_api_url,
            model=settings.llm_model,
            api_key=settings.llm_api_key or None,
            thinking=settings.llm_thinking,
        )
    return None


def resolve_api_key(
    api_url: str, api_key: str | None, settings: Settings
) -> str | None:
    """The key a user config calls api_url with. A key-less config pointing
    at the instance's own endpoint inherits the instance key; it is never
    sent to any other endpoint."""
    if api_key:
        return api_key
    if _same_endpoint(api_url, settings.llm_api_url):
        return settings.llm_api_key or None
    return None


def _same_endpoint(a: str, b: str | None) -> bool:
    return b is not None and a.rstrip("/") == b.rstrip("/")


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
- Each user message starts with its local send time in square brackets
  (weekday, date, 24-hour time, UTC{offset}). The newest one is the current
  time: use it for "today", "this week" and other relative dates; today's
  daily totals are still accumulating. Never put timestamps in your replies.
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


@dataclass(frozen=True)
class ChatTurn:
    """One stored chat message. sent_at is aware."""

    role: Literal["user", "assistant"]
    content: str
    sent_at: datetime


def _chat_messages(history: list[ChatTurn], message: str, now: datetime) -> list[dict]:
    """Model messages for a chat turn. Each user message carries its local
    send time, so the model can tell Monday's "tomorrow" from today's; the
    newest stamp is the current time. The stamp lives here, not in the system
    prompt, so the cached prefix stays stable between minutes."""
    tz = now.tzinfo

    def stamp(sent_at: datetime, content: str) -> str:
        return f"[{sent_at.astimezone(tz):%A %Y-%m-%d %H:%M}] {content}"

    messages = [
        {
            "role": t.role,
            "content": stamp(t.sent_at, t.content) if t.role == "user" else t.content,
        }
        for t in history
    ]
    messages.append({"role": "user", "content": stamp(now, message)})
    return messages


@dataclass
class ChatResult:
    reply: str
    proposed_goal_id: int | None
    proposed_plan_id: int | None = None
    remembered: int = 0


def run_chat(
    data: UserData,
    client: llm.LLM,
    history: list[ChatTurn],
    message: str,
    page_context: str | None = None,
) -> ChatResult:
    system = _CHAT_SYSTEM.format(
        profile=profile_mod.prompt_block(data.conn, data.user_id),
        snapshot=snapshot.build_snapshot(data),
        offset=f"{data.now:%:z}",
    )
    if page_context:
        system += f"\n\nThe user is currently looking at: {page_context}"
    ctx = tools.ToolContext(data)
    try:
        reply = _tool_loop(
            ctx, client, system, _chat_messages(history, message, data.now)
        )
    except llm.LLMError:
        # Tool-calling failure degrades to snapshot-only — graceful
        # degradation by design rather than by apology.
        reply = client.chat(system, _chat_messages(history, message, data.now))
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
    ctx: tools.ToolContext, client: llm.LLM, system: str, messages: list[dict]
) -> llm.LLMReply:
    for _ in range(MAX_TOOL_ITERATIONS):
        reply = client.chat(system, messages, tools=tools.TOOLS)
        if not reply.tool_calls:
            return reply
        messages.append(
            {"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls}
        )
        for call in reply.tool_calls:
            result = tools.dispatch_tool(ctx, call)
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": result}
            )
    messages.append(
        {
            "role": "user",
            "content": "Tool budget exhausted — answer now with what you have.",
        }
    )
    return client.chat(system, messages)


def run_explain(
    data: UserData,
    client: llm.LLM,
    spec: chart_spec.ChartSpec,
) -> str:
    series_list = chart_spec.execute(data.conn, data.user_id, spec, data.today)
    lines = [
        f"Chart: {spec.metric}, range {spec.range}, {spec.granularity} buckets.",
        now_line(data.now),
    ]
    for series in series_list:
        points = ", ".join(
            f"{p.date}={round(p.value, 2)}"
            for p in series.points
            if p.value is not None
        )
        lines.append(f"{series.label} ({series.unit}): {points or 'no data'}")
    reply = client.chat(
        _EXPLAIN_SYSTEM, [{"role": "user", "content": "\n".join(lines)}]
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
    data: UserData,
    client: llm.LLM,
    plan: plans_mod.Plan,
    week: int,
) -> str:
    """One-shot prose suggestion for one plan week. No tools, nothing stored:
    suggestions are ephemeral by design (the user asked for weekly targets,
    not a prescribed calendar)."""
    status = plans_mod.week_status(data.conn, data.user_id, plan, week, data.today)
    lines = [
        f"Training plan: {plan.name} — week {week} ({status.start} to {status.end}).",
        now_line(data.now),
    ]
    lines.append(profile_mod.prompt_block(data.conn, data.user_id))
    if plan.rationale:
        lines.append(f"Plan rationale: {plan.rationale}")
    if status.targets:
        lines.append("This week's targets and progress so far:")
        for t in status.targets:
            lines.append(
                f"- {t.metric} {t.comparison} {t.target}:"
                f" current {fmt(t.progress.current_value)}"
            )
    else:
        lines.append("This week has no targets (rest week).")
    lines.extend(activity_lines(data))
    lines.append("Suggest sessions for the remainder of this week.")
    reply = client.chat(
        _SUGGEST_SYSTEM, [{"role": "user", "content": "\n".join(lines)}]
    )
    if reply.stop == "refusal":
        return "The model declined to suggest workouts."
    return reply.text


MAX_BUILD_ATTEMPTS = 3

_BUILD_SYSTEM = """You build ONE chart specification for a personal Garmin
fitness dashboard from the user's plain-language request. Call the
build_chart tool exactly once with the best-matching specification.

Metrics available (name — label, unit):
{catalogue}

Rules:
- metric (and compare_to) must be metric names from the list above.
- range: {ranges}, or custom (custom requires start and end, YYYY-MM-DD,
  resolved against the current date below).
- granularity: "week" for ranges of 90 days or more, "day" otherwise, unless
  the user asks for something else.
- compare_to overlays a second metric on the same chart.
- title: a short human-readable chart title.
If the request cannot be satisfied with these metrics, do NOT call the tool;
reply in one plain sentence saying what you understood and why it can't be
built.

{now}"""


def _build_tool() -> llm.ToolSpec:
    # The ChartSpec schema plus a title, which the dashboard card needs but
    # the spec does not carry.
    parameters = llm.tool_parameters(chart_spec.ChartSpec)
    parameters["properties"] = {
        "title": {"type": "string", "description": "A short chart title."}
    } | parameters["properties"]
    parameters["required"] = ["title", *parameters["required"]]
    return llm.ToolSpec(
        "build_chart",
        "Emit the chart specification for the user's request.",
        parameters,
    )


BUILD_TOOL = _build_tool()


@dataclass
class BuildResult:
    ok: bool
    title: str | None = None
    spec: chart_spec.ChartSpec | None = None
    message: str | None = None


def run_build_chart(client: llm.LLM, prompt: str, now: datetime) -> BuildResult:
    """Bounded build loop: validation errors are fed back as tool results the
    model can retry against (the M12 pattern); a refusal, a prose-only answer,
    or exhausted attempts returns an honest failure — never a guessed chart.
    Takes no conn/user_id: building a spec needs no user data. The caller
    executes the spec with the session user."""
    catalogue = "\n".join(
        f"- {name} — {metric.label}, {metric.unit or 'unitless'}"
        for name, metric in sorted(chart_spec.METRICS.items())
    )
    system = _BUILD_SYSTEM.format(
        catalogue=catalogue,
        ranges=", ".join(chart_spec.RANGE_DAYS),
        now=now_line(now),
    )
    messages: list[dict] = [{"role": "user", "content": prompt}]
    for _ in range(MAX_BUILD_ATTEMPTS):
        reply = client.chat(system, messages, tools=[BUILD_TOOL])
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
            error = tools.INVALID_JSON
        else:
            args = dict(call.arguments)
            title = args.pop("title", None)
            try:
                # ChartSpec ignores unknown keys (extra="ignore") and validates
                # everything else; this is the same object the metrics API takes.
                spec = chart_spec.ChartSpec(**args)
            except (TypeError, ValueError) as exc:  # fmt: skip
                error = tools.tool_error(exc)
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
