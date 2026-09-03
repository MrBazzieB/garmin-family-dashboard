"""Athlete profile and coach memories: the durable "who is this user" layer
the coach reads on every advice turn (M16).

Three parts, three writers: ai_text (generation, or the user editing it),
user_notes (the user only), coach_memories (the coach's `remember` tool, or
the user deleting one). This module reads SQLite only and never imports
garmin_client or garmin_dashboard.sync — enforced by the import-graph test.
"""

import sqlite3

from garmin_dashboard.db import ConnectionLike

AI_TEXT_MAX = 6000
NOTES_MAX = 3000
MEMORY_MAX_LEN = 240
MEMORY_MAX_COUNT = 60
DIGEST_DAYS = 180
DIGEST_MAX_CHARS = 6000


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
    text = (content or "").strip()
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
