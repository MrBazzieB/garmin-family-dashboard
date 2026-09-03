"""Athlete profile and coach memories: the durable "who is this user" layer
the coach reads on every advice turn (M16).

Three parts, three writers: ai_text (generation, or the user editing it),
user_notes (the user only), coach_memories (the coach's `remember` tool, or
the user deleting one). This module reads SQLite only and never imports
garmin_client or garmin_dashboard.sync — enforced by the import-graph test.
"""

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import date as date_type
from datetime import datetime, timedelta

from garmin_dashboard import llm
from garmin_dashboard.db import ConnectionLike

AI_TEXT_MAX = 6000
NOTES_MAX = 3000
MEMORY_MAX_LEN = 240
MEMORY_MAX_COUNT = 60
DIGEST_DAYS = 180
DIGEST_MAX_CHARS = 6000
GENERATE_TIMEOUT_SECONDS = 300  # slow local models: ~6 tok/s × ~800 tokens ≈ 130 s
GENERATE_MAX_TOKENS = (
    8192  # reasoning models (DeepSeek, o-series) spend part of the budget thinking
)


# ---------------------------------------------------------------------------
# storage
# ---------------------------------------------------------------------------


def get_profile(conn: ConnectionLike, user_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM athlete_profile WHERE user_id = ?", (user_id,)
    ).fetchone()


def save_profile(
    conn: ConnectionLike,
    user_id: int,
    *,
    ai_text: str | None = None,
    user_notes: str | None = None,
) -> None:
    """Upsert only the fields given; None leaves a field alone, '' clears it.
    Editing ai_text does not touch ai_generated_at — that stamp records when
    the AI wrote it, not when it was last touched."""
    conn.execute(
        "INSERT OR IGNORE INTO athlete_profile (user_id) VALUES (?)", (user_id,)
    )
    if ai_text is not None:
        conn.execute(
            "UPDATE athlete_profile SET ai_text = ?, updated_at = datetime('now')"
            " WHERE user_id = ?",
            (ai_text[:AI_TEXT_MAX], user_id),
        )
    if user_notes is not None:
        conn.execute(
            "UPDATE athlete_profile SET user_notes = ?, updated_at = datetime('now')"
            " WHERE user_id = ?",
            (user_notes[:NOTES_MAX], user_id),
        )


def has_data(conn: ConnectionLike, user_id: int) -> bool:
    """True when there is anything to build a profile from."""
    row = conn.execute(
        "SELECT EXISTS(SELECT 1 FROM activities WHERE user_id = ?)"
        " OR EXISTS(SELECT 1 FROM daily_summary WHERE user_id = ?) AS present",
        (user_id, user_id),
    ).fetchone()
    return bool(row["present"])


# ---------------------------------------------------------------------------
# memories
# ---------------------------------------------------------------------------


def list_memories(conn: ConnectionLike, user_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT id, content, created_at FROM coach_memories WHERE user_id = ?"
        " ORDER BY id",
        (user_id,),
    ).fetchall()


def add_memory(conn: ConnectionLike, user_id: int, content: str) -> str:
    """Tool-result string, never an exception: the model reads it and reacts.
    A full list is reported (so the model can tell the user) rather than
    silently dropping old memories."""
    if not isinstance(content, str):
        return "Error: content must be a string."
    # collapse newlines/tabs/runs of spaces to one space each — a raw newline
    # in a memory can forge a "## Athlete profile" heading in the prompt.
    text = " ".join(content.split())
    if not text:
        return "Error: memory content is empty."
    if len(text) > MEMORY_MAX_LEN:
        return (
            f"Error: memory is too long ({len(text)} chars; max {MEMORY_MAX_LEN})."
            " Shorten it to one sentence."
        )
    existing = list_memories(conn, user_id)
    if any(m["content"].strip().lower() == text.lower() for m in existing):
        return "Already remembered."
    if len(existing) >= MEMORY_MAX_COUNT:
        return (
            f"Error: memory is full ({MEMORY_MAX_COUNT}). Ask the user to delete"
            " old memories on their Profile page."
        )
    conn.execute(
        "INSERT INTO coach_memories (user_id, content) VALUES (?, ?)", (user_id, text)
    )
    return "Remembered."


def delete_memory(conn: ConnectionLike, user_id: int, memory_id: int) -> bool:
    cursor = conn.execute(
        "DELETE FROM coach_memories WHERE id = ? AND user_id = ?", (memory_id, user_id)
    )
    return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# prompt block
# ---------------------------------------------------------------------------


def prompt_block(conn: ConnectionLike, user_id: int) -> str:
    """What the coach reads about the person. Caps are re-applied here so a
    hand-edited DB row cannot blow up the prompt."""
    row = get_profile(conn, user_id)
    ai_text = ((row["ai_text"] if row else None) or "").strip()[:AI_TEXT_MAX]
    notes = ((row["user_notes"] if row else None) or "").strip()[:NOTES_MAX]
    lines = [
        "## Athlete profile",
        ai_text or "No profile yet. The user can build one on the Profile page.",
        "",
        "## Notes from the user",
        notes or "none",
        "",
        "## Memories (things the user told you earlier)",
    ]
    memories = list_memories(conn, user_id)
    if memories:
        lines.extend(f"- {m['created_at'][:10]}: {m['content']}" for m in memories)
    else:
        lines.append("none yet")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# digest — deterministic Python; the model only summarises
# ---------------------------------------------------------------------------


def _fmt(value, unit: str = "", digits: int = 1) -> str:
    if value is None:
        return "no data"
    if isinstance(value, float):
        value = round(value, digits)
    return f"{value}{unit}"


def _hms(seconds) -> str:
    hours, rem = divmod(int(seconds), 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}"


def _pace_or_speed(activity_type: str | None, avg_speed_mps) -> str | None:
    """min/km for foot sports, km/h for wheel sports, nothing otherwise."""
    if not avg_speed_mps or avg_speed_mps <= 0:
        return None
    kind = (activity_type or "").lower()
    if any(word in kind for word in ("running", "walking", "hiking")):
        minutes, secs = divmod(round(1000 / avg_speed_mps), 60)
        return f"{minutes}:{secs:02d}/km"
    if any(word in kind for word in ("cycling", "biking", "bike")):
        return f"{round(avg_speed_mps * 3.6, 1)} km/h"
    return None


def _start_band(start_time_local: str | None) -> str | None:
    if not start_time_local or len(start_time_local) < 13:
        return None
    try:
        hour = int(start_time_local[11:13])
    except ValueError:
        return None
    if 5 <= hour < 11:
        return "morning"
    if 11 <= hour < 14:
        return "midday"
    if 14 <= hour < 20:
        return "evening"
    return "night"


_PREDICTION_KEYS = (
    ("time5K", "5K"),
    ("time10K", "10K"),
    ("timeHalfMarathon", "half marathon"),
    ("timeMarathon", "marathon"),
)


def _race_predictions(conn: ConnectionLike, user_id: int) -> dict[str, int] | None:
    """Same keys and the same guard as api/metrics.py — duplicated on purpose so
    profile.py does not import the API layer."""
    row = conn.execute(
        "SELECT raw_json FROM performance_snapshot WHERE user_id = ?"
        " AND kind = 'race_predictions' ORDER BY date DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    if not row or not row["raw_json"]:
        return None
    try:
        payload = json.loads(row["raw_json"])
        if not isinstance(payload, dict):
            return None
        return {
            key: int(payload[key])
            for key, _label in _PREDICTION_KEYS
            if isinstance(payload.get(key), (int, float))
        } or None
    except (ValueError, TypeError, AttributeError, OverflowError):  # fmt: skip
        return None


def _monthly(conn, user_id, sql_table, column, start, end, digits=1, scale=1.0):
    rows = conn.execute(
        f"SELECT substr(date, 1, 7) AS month, AVG({column}) AS value"
        f" FROM {sql_table} WHERE user_id = ? AND date >= ? AND date <= ?"
        f" AND {column} IS NOT NULL GROUP BY month ORDER BY month",
        (user_id, start, end),
    ).fetchall()
    return {r["month"]: round(r["value"] * scale, digits) for r in rows}


def build_digest(
    conn: ConnectionLike,
    user_id: int,
    days: int = DIGEST_DAYS,
    today: date_type | None = None,
) -> str:
    """Compact, deterministic summary of the last `days` days for the profile
    prompt. Every section degrades to 'no data'. Output ≤ DIGEST_MAX_CHARS."""
    effective_today = today or datetime.now().astimezone().date()
    start = (effective_today - timedelta(days=days - 1)).isoformat()
    end = effective_today.isoformat()
    lines: list[str] = [
        f"# Training digest: {start} to {end} ({days} days)",
        (
            "Everything below is computed from the athlete's synced Garmin data."
            " Past events are NOT synced; only activity names and distances hint"
            " at them."
        ),
    ]

    acts = conn.execute(
        "SELECT date, start_time_local, activity_type, name, duration_seconds,"
        " distance_m, avg_hr, avg_speed_mps, training_load FROM activities"
        " WHERE user_id = ? AND date >= ? AND date <= ? ORDER BY date",
        (user_id, start, end),
    ).fetchall()
    daily_span = conn.execute(
        "SELECT MIN(date) AS first, MAX(date) AS last, COUNT(*) AS n FROM daily_summary"
        " WHERE user_id = ? AND date >= ? AND date <= ?",
        (user_id, start, end),
    ).fetchone()

    # 1. coverage
    lines.append("## Coverage")
    if daily_span["n"]:
        lines.append(
            f"Daily data: {daily_span['n']} days from {daily_span['first']} to"
            f" {daily_span['last']}. Activities: {len(acts)}."
        )
    else:
        lines.append(f"Daily data: no data. Activities: {len(acts)}.")

    # 2. per month
    lines.append("## Per month (activities, hours, km, dominant sport)")
    if acts:
        by_month: dict[str, list] = {}
        for act in acts:
            by_month.setdefault(act["date"][:7], []).append(act)
        for month in sorted(by_month):
            group = by_month[month]
            hours = sum((a["duration_seconds"] or 0) for a in group) / 3600
            km = sum((a["distance_m"] or 0) for a in group) / 1000
            top = Counter((a["activity_type"] or "unknown") for a in group).most_common(
                1
            )
            lines.append(
                f"- {month}: {len(group)} activities, {hours:.1f} h, {km:.1f} km,"
                f" mostly {top[0][0]}"
            )
    else:
        lines.append("no data")

    # 3. per sport
    lines.append("## Per sport (top 6 by count)")
    if acts:
        by_sport: dict[str, list] = {}
        for act in acts:
            by_sport.setdefault(act["activity_type"] or "unknown", []).append(act)
        ranked = sorted(by_sport.items(), key=lambda kv: -len(kv[1]))[:6]
        for sport, group in ranked:
            n = len(group)
            avg_min = sum((a["duration_seconds"] or 0) for a in group) / n / 60
            avg_km = sum((a["distance_m"] or 0) for a in group) / n / 1000
            hrs = [a["avg_hr"] for a in group if a["avg_hr"] is not None]
            avg_hr = round(sum(hrs) / len(hrs)) if hrs else None
            longest = max(group, key=lambda a: a["distance_m"] or 0)
            fastest = max(group, key=lambda a: a["avg_speed_mps"] or 0)
            pace = _pace_or_speed(sport, fastest["avg_speed_mps"])
            loads = [
                a["training_load"] for a in group if a["training_load"] is not None
            ]
            parts = [
                (
                    f"- {sport}: {n} sessions, avg {avg_min:.0f} min, avg"
                    f" {avg_km:.1f} km, avg HR {_fmt(avg_hr)}"
                ),
                (
                    f"longest {longest['date']}"
                    f" {(longest['distance_m'] or 0) / 1000:.1f} km"
                    f" {(longest['duration_seconds'] or 0) / 60:.0f} min"
                ),
            ]
            if pace:
                parts.append(f"fastest {pace} ({fastest['date']})")
            if loads:
                parts.append(f"total training load {sum(loads):.0f}")
            lines.append("; ".join(parts))
    else:
        lines.append("no data")

    # 4. frequency
    lines.append("## Frequency")
    if acts:
        first_activity = acts[0]["date"]
        span_days = (
            date_type.fromisoformat(end) - date_type.fromisoformat(first_activity)
        ).days + 1
        weeks = max(span_days, 7) / 7
        weekday_counts = Counter(
            date_type.fromisoformat(a["date"]).weekday() for a in acts
        )
        names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        weekday_text = ", ".join(
            f"{names[i]} {weekday_counts.get(i, 0)}" for i in range(7)
        )
        bands = Counter(
            b for b in (_start_band(a["start_time_local"]) for a in acts) if b
        )
        band_text = (
            ", ".join(f"{band} {n}" for band, n in bands.most_common())
            if bands
            else "no data"
        )
        lines.append(f"Average {len(acts) / weeks:.1f} sessions/week.")
        lines.append(f"Sessions by weekday: {weekday_text}.")
        lines.append(f"Start time bands: {band_text}.")
    else:
        lines.append("no data")

    # 5. monthly averages and trends
    lines.append("## Monthly averages")
    series = {
        "resting HR (bpm)": _monthly(
            conn, user_id, "daily_summary", "resting_hr", start, end, 0
        ),
        "steps": _monthly(conn, user_id, "daily_summary", "steps", start, end, 0),
        "sleep (h)": _monthly(
            conn, user_id, "sleep", "total_seconds", start, end, 1, 1 / 3600
        ),
        "readiness": _monthly(
            conn, user_id, "performance_daily", "readiness_score", start, end, 0
        ),
        "HRV last night (ms)": _monthly(
            conn, user_id, "performance_daily", "hrv_last_night_avg", start, end, 0
        ),
        "endurance score": _monthly(
            conn, user_id, "performance_daily", "endurance_score", start, end, 0
        ),
    }
    any_series = False
    for label, values in series.items():
        if values:
            any_series = True
            lines.append(
                f"- {label}: " + ", ".join(f"{m} {v:g}" for m, v in values.items())
            )
    if not any_series:
        lines.append("no data")
    vo2_rows = conn.execute(
        "SELECT date, vo2_max FROM performance_daily WHERE user_id = ? AND date >= ?"
        " AND date <= ? AND vo2_max IS NOT NULL ORDER BY date",
        (user_id, start, end),
    ).fetchall()
    if vo2_rows:
        first, last = vo2_rows[0], vo2_rows[-1]
        lines.append(
            f"- VO2 max: {first['vo2_max']} ({first['date']}) → {last['vo2_max']}"
            f" ({last['date']})"
        )
    else:
        lines.append("- VO2 max: no data")
    weight_rows = conn.execute(
        "SELECT date, weight_g FROM body_comp WHERE user_id = ? AND date >= ?"
        " AND date <= ? AND weight_g IS NOT NULL ORDER BY date",
        (user_id, start, end),
    ).fetchall()
    if weight_rows:
        first, last = weight_rows[0], weight_rows[-1]
        lines.append(
            f"- weight: {first['weight_g'] / 1000:.1f} kg ({first['date']}) →"
            f" {last['weight_g'] / 1000:.1f} kg ({last['date']})"
        )
    else:
        lines.append("- weight: no data")

    # 6. race predictions
    predictions = _race_predictions(conn, user_id)
    if predictions:
        lines.append(
            "## Race predictions (Garmin): "
            + ", ".join(
                f"{label} {_hms(predictions[key])}"
                if key in predictions
                else f"{label} no data"
                for key, label in _PREDICTION_KEYS
            )
        )
    else:
        lines.append("## Race predictions: no data")

    # 7. upcoming races
    lines.append("## Upcoming races")
    races = conn.execute(
        "SELECT name, date, location, target_value, target_unit FROM race_events"
        " WHERE user_id = ? AND date >= ? ORDER BY date",
        (user_id, end),
    ).fetchall()
    if races:
        for race in races:
            delta = (date_type.fromisoformat(race["date"]) - effective_today).days
            parts = [f"- {race['name']} on {race['date']} (in {delta} days)"]
            if race["location"]:
                parts.append(race["location"])
            if race["target_value"] is not None:
                unit = race["target_unit"] or ""
                unit = "km" if unit == "kilometer" else unit
                parts.append(f"target {_fmt(race['target_value'])} {unit}".rstrip())
            lines.append(", ".join(parts))
    else:
        lines.append("none scheduled")

    # 8. goals and plans
    lines.append("## Goals and plans")
    goals = conn.execute(
        "SELECT metric, comparison, target, period FROM goals WHERE user_id = ?"
        " AND archived_at IS NULL AND state = 'active' ORDER BY id",
        (user_id,),
    ).fetchall()
    plans = conn.execute(
        "SELECT name, state, start_date, end_date FROM plans WHERE user_id = ?"
        " AND state IN ('active', 'proposed') ORDER BY id",
        (user_id,),
    ).fetchall()
    for g in goals:
        lines.append(
            f"- goal: {g['metric']} {g['comparison']} {g['target']:g} per {g['period']}"
        )
    for p in plans:
        lines.append(
            f"- plan '{p['name']}' ({p['state']}, {p['start_date']} to {p['end_date']})"
        )
    if not goals and not plans:
        lines.append("none")

    # 9. longest activities per sport (names let the model infer past events;
    # per sport, or a runner who also rides would only ever see rides here)
    lines.append("## Longest activities per sport")
    by_sport_all: dict[str, list] = {}
    for act in acts:
        if (act["distance_m"] or 0) > 0:
            by_sport_all.setdefault(act["activity_type"] or "unknown", []).append(act)
    longest_lines: list[str] = []
    for sport, group in sorted(by_sport_all.items(), key=lambda kv: -len(kv[1]))[:3]:
        for a in sorted(group, key=lambda a: -(a["distance_m"] or 0))[:4]:
            longest_lines.append(
                f'- {a["date"]} {sport} "{a["name"] or ""}"'
                f" {(a['distance_m'] or 0) / 1000:.1f} km,"
                f" {(a['duration_seconds'] or 0) / 60:.0f} min"
            )
    if not longest_lines:
        longest_lines = ["no data"]

    text = "\n".join(lines + longest_lines)
    while len(text) > DIGEST_MAX_CHARS and len(longest_lines) > 1:
        longest_lines.pop()
        text = "\n".join(lines + longest_lines)
    return text[:DIGEST_MAX_CHARS]


# ---------------------------------------------------------------------------
# generation — one LLM call, provider-agnostic
# ---------------------------------------------------------------------------


class NoDataError(Exception):
    """Nothing synced yet; there is no data to build a profile from."""


@dataclass
class GenerateResult:
    ok: bool
    text: str | None = None
    message: str | None = None


_PROFILE_SYSTEM = """You write an athlete profile for the AI Coach of a personal
Garmin fitness dashboard: the briefing a new coach reads before a first
session. You receive a deterministic digest of the athlete's last six months
of synced data. Write in the THIRD PERSON ("the athlete"), in Markdown, at
most 500 words, with exactly these sections:

## Training pattern
## Fitness markers and trends
## Strengths and gaps
## Events and inferred goals
## How to coach this athlete
## Open questions

Rules:
- State only what the digest supports. Mark inferences as such ("appears
  to", "suggests").
- Never invent numbers; quote the digest's numbers or omit them.
- Past events are NOT synced: only activity names and distances hint at
  them. Say so when you infer one.
- Open questions: two or three things the data cannot tell you (why they
  train, injuries, schedule, target events), for the athlete to answer in
  their notes or in chat.
- You are not a doctor: no diagnosis; keep observations to training."""


def generate(
    conn: ConnectionLike, user_id: int, config: llm.LLMConfig
) -> GenerateResult:
    """Build the digest, make ONE chat call, store the prose. A refusal or a
    blank reply stores nothing. LLMError propagates (the API maps it to 502).
    Only the three AI columns are written; user_notes and memories are
    untouched by construction."""
    if not has_data(conn, user_id):
        raise NoDataError("no synced data yet")
    digest = build_digest(conn, user_id)
    reply = llm.chat(
        config,
        _PROFILE_SYSTEM,
        [{"role": "user", "content": digest}],
        max_tokens=GENERATE_MAX_TOKENS,
        timeout=GENERATE_TIMEOUT_SECONDS,
    )
    if reply.stop == "refusal":
        return GenerateResult(
            ok=False, message="The model declined to write a profile."
        )
    if reply.stop == "length":
        return GenerateResult(
            ok=False,
            message=(
                "The model ran out of output room before finishing the profile,"
                " so nothing was saved. Try again; if it keeps happening, the"
                " model is spending most of its budget on reasoning."
            ),
        )
    text = (reply.text or "").strip()[:AI_TEXT_MAX]
    if not text:
        return GenerateResult(
            ok=False, message="The model returned an empty profile. Try again."
        )
    conn.execute(
        "INSERT INTO athlete_profile (user_id, ai_text, ai_generated_at, ai_model,"
        " updated_at) VALUES (?, ?, datetime('now'), ?, datetime('now'))"
        " ON CONFLICT(user_id) DO UPDATE SET ai_text = excluded.ai_text,"
        " ai_generated_at = excluded.ai_generated_at, ai_model = excluded.ai_model,"
        " updated_at = excluded.updated_at",
        (user_id, text, f"{config.provider}/{config.model}"),
    )
    return GenerateResult(ok=True, text=text)
