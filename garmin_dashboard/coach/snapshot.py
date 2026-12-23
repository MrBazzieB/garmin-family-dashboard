"""The standing data snapshot injected into the Coach's system prompt."""

from datetime import date as date_type
from datetime import datetime

from garmin_dashboard import fitness, insights, journal, windows
from garmin_dashboard import goals as goals_mod
from garmin_dashboard import plans as plans_mod
from garmin_dashboard.user_data import UserData


def now_line(now: datetime) -> str:
    return f"Current local date and time: {now:%A %Y-%m-%d %H:%M} (UTC{now:%:z})."


def fmt(value, unit: str = "") -> str:
    if value is None:
        return "no data"
    if isinstance(value, float):
        value = round(value, 1)
    return f"{value}{unit}"


def activity_lines(data: UserData) -> list[str]:
    acts = data.recent_activities(limit=10)
    lines = ["Recent activities:" if acts else "Recent activities: none"]
    for act in acts:
        lines.append(
            f"- {act.date} {act.activity_type or '?'}"
            f' "{act.name or ""}" {round(act.minutes)} min, {round(act.km, 1)} km,'
            f" avg HR {fmt(act.avg_hr)}"
        )
    return lines


def _countdown(days: int) -> str:
    if days == 0:
        return "(today)"
    if days == 1:
        return "(tomorrow)"
    return f"(in {days} days)"


def _condition_lines(data: UserData) -> list[str]:
    """How this person compares with their own normal, and what they logged.
    Journal tags only: the free-text notes stay in the journal."""
    lines = []
    unusual = [s for s in insights.signals(data) if s.status != "usual"]
    for s in unusual:
        lines.append(
            f"- {s.label.lower()} is {s.status} than usual: {s.value} {s.unit}"
            f" (usual range {s.usual_low} to {s.usual_high}, {s.date})"
        )
    state = fitness.compute(data, 1)
    if state.zone:
        now = state.days[-1]
        lines.append(
            f"- training form: {state.zone} (fitness {now.fitness}, fatigue"
            f" {now.fatigue}, form {state.form_pct}% of fitness)"
        )
    tagged = [
        e for e in journal.entries(data, *windows.rolling(7, data.today)) if e.tags
    ]
    if tagged:
        lines.append(
            "- journal tags, last 7 days: "
            + "; ".join(f"{e.date} {', '.join(e.tags)}" for e in tagged)
        )
    return lines


def build_snapshot(data: UserData) -> str:
    """Compact standing snapshot injected into the system prompt, so even a
    zero-tool-call answer is useful. Read-only, scoped, never invents data."""
    conn, user_id = data.conn, data.user_id
    lines: list[str] = ["## User data snapshot"]

    latest = data.latest_daily()
    if latest is None:
        lines.append("Latest daily summary: no data")
    else:
        lines.append(f"Latest daily summary ({latest.date}):")
        lines.append(f"- steps: {fmt(latest.steps)}")
        lines.append(f"- resting HR: {fmt(latest.resting_hr, ' bpm')}")
        lines.append(f"- body battery: {fmt(latest.body_battery, '%')}")
    sleep = data.latest("sleep_hours")
    if sleep:
        lines.append(f"- last sleep ({sleep.date}): {round(sleep.value, 1)} h")
    else:
        lines.append("- sleep: no data")
    readiness = data.latest_readiness()
    if readiness:
        lines.append(
            f"- training readiness ({readiness.date}): {readiness.score}"
            f" ({readiness.level or 'n/a'})"
        )
    else:
        lines.append("- training readiness: no data")
    hrv = data.latest_hrv()
    if hrv:
        lines.append(
            f"- HRV last night ({hrv.date}): {fmt(hrv.last_night_avg, ' ms')}"
            f" ({hrv.status})"
        )
    else:
        lines.append("- HRV: no data")
    endurance = data.latest("endurance_score")
    lines.append(f"- endurance score: {fmt(endurance.value if endurance else None)}")
    vo2 = data.latest_vo2_max()
    if vo2:
        lines.append(f"- VO2 max: {vo2.value} (measured {vo2.measured_on})")

    lines.extend(_condition_lines(data))

    lines.append("Last 7 days:")
    lines.append(f"- avg steps: {fmt(data.rolling_avg('steps', 7))}")
    lines.append(f"- avg sleep: {fmt(data.rolling_avg('sleep_hours', 7), ' h')}")

    lines.extend(activity_lines(data))

    races = data.upcoming_races()
    if races:
        lines.append("Upcoming races:")
        for race in races:
            days = (date_type.fromisoformat(race.date) - data.today).days
            parts = [f"- {race.name} on {race.date} {_countdown(days)}"]
            if race.location:
                parts.append(race.location)
            if race.target_value is not None:
                unit = race.target_unit or ""
                unit = "km" if unit == "kilometer" else unit
                parts.append(f"target {fmt(race.target_value)} {unit}".rstrip())
            lines.append(", ".join(parts))
    else:
        lines.append("Upcoming races: none scheduled")

    goal_list = goals_mod.list_goals(conn, user_id)
    active = [g for g in goal_list if g.state == "active"]
    # Goals belonging to a pending plan are covered by the plan line below.
    standalone = [g for g in goal_list if g.state == "proposed" and not g.awaits_plan]
    lines.append("Active goals:" if active else "Active goals: none")
    for g in active:
        progress = goals_mod.progress(conn, user_id, g, data.today)
        lines.append(
            f"- {g.metric} {g.comparison} {g.target} per {g.period}:"
            f" current {fmt(progress.current_value)}"
        )
    if standalone:
        lines.append(
            "Pending coach proposals (do NOT re-propose): "
            + ", ".join(f"{g.metric} {g.comparison} {g.target}" for g in standalone)
        )
    proposed_plans = plans_mod.list_plans(conn, user_id, state="proposed")
    if proposed_plans:
        lines.append(
            "Pending plan proposals (do NOT re-propose); revise with"
            " revise_plan if asked: "
            + "; ".join(
                f"'{p.name}' (id {p.id}, {p.start_date} to {p.end_date})"
                for p in reversed(proposed_plans)
            )
        )
    for p in reversed(plans_mod.list_plans(conn, user_id, state="active")):
        week = p.current_week(data.today)
        if week is None:
            lines.append(
                f"Active plan '{p.name}' is outside its date range"
                f" ({p.start_date} to {p.end_date}) — suggest marking it"
                " completed if it has ended."
            )
            continue
        lines.append(f"Active plan '{p.name}': week {week} of {p.num_weeks}.")
        status = plans_mod.week_status(conn, user_id, p, week, data.today)
        if not status.targets:
            lines.append("- this week: rest week, no targets")
        for t in status.targets:
            lines.append(
                f"- this week: {t.metric} {t.comparison} {t.target},"
                f" current {fmt(t.progress.current_value)}"
            )
    return "\n".join(lines)
