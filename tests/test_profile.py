"""profile.py: storage, memories, prompt block, digest, generation (M16)."""

from datetime import datetime, timedelta

from garmin_dashboard import llm, profile


def _user(conn, name="u1"):
    conn.execute("INSERT INTO users (username, password_hash) VALUES (?, 'x')", (name,))
    return conn.execute("SELECT id FROM users WHERE username = ?", (name,)).fetchone()[
        "id"
    ]


def _day(offset: int) -> str:
    return (datetime.now().astimezone().date() - timedelta(days=offset)).isoformat()


def _config():
    return llm.LLMConfig(provider="local", api_url="http://x/v1", model="m")


# ---------------------------------------------------------------------------
# storage
# ---------------------------------------------------------------------------


def test_get_profile_is_none_until_saved(conn):
    uid = _user(conn)
    assert profile.get_profile(conn, uid) is None


def test_save_profile_updates_only_given_fields(conn):
    """Notes and AI text have different owners; saving one must never touch
    the other. None means 'leave alone', '' means 'clear'."""
    uid = _user(conn)
    profile.save_profile(conn, uid, user_notes="knee history")
    profile.save_profile(conn, uid, ai_text="## Training pattern\nruns")
    row = profile.get_profile(conn, uid)
    assert row["user_notes"] == "knee history"
    assert row["ai_text"] == "## Training pattern\nruns"
    profile.save_profile(conn, uid, user_notes="")
    row = profile.get_profile(conn, uid)
    assert row["user_notes"] == ""
    assert row["ai_text"] == "## Training pattern\nruns"


def test_save_profile_clips_to_caps(conn):
    uid = _user(conn)
    profile.save_profile(
        conn, uid, ai_text="a" * (profile.AI_TEXT_MAX + 50), user_notes="n" * 5000
    )
    row = profile.get_profile(conn, uid)
    assert len(row["ai_text"]) == profile.AI_TEXT_MAX
    assert len(row["user_notes"]) == profile.NOTES_MAX


def test_editing_ai_text_keeps_generated_stamp(conn):
    """ai_generated_at records when the AI wrote it, not when it was last
    touched — the UI shows 'Generated <date> by <model>'."""
    uid = _user(conn)
    conn.execute(
        "INSERT INTO athlete_profile (user_id, ai_text, ai_generated_at, ai_model)"
        " VALUES (?, 'old', '2026-09-01 10:00:00', 'local/m')",
        (uid,),
    )
    profile.save_profile(conn, uid, ai_text="edited by hand")
    row = profile.get_profile(conn, uid)
    assert row["ai_text"] == "edited by hand"
    assert row["ai_generated_at"] == "2026-09-01 10:00:00"
    assert row["ai_model"] == "local/m"


def test_profile_is_per_user(conn):
    """Every row is per-user; a missing WHERE user_id = ? would leak one
    household member's profile into another's coach prompt — the project's
    critical privacy invariant."""
    a, b = _user(conn, "a"), _user(conn, "b")
    profile.save_profile(conn, a, user_notes="mine")
    assert profile.get_profile(conn, b) is None


def test_has_data_needs_an_activity_or_a_daily_row(conn):
    """Gates the Build-my-profile button and the 409 on generate, so all
    three branches matter: activity-only, daily-only, and neither."""
    a, b, c = _user(conn, "a"), _user(conn, "b"), _user(conn, "c")
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 1)",
        (a, _day(1)),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date) VALUES (?, 'x', ?)",
        (b, _day(1)),
    )
    assert profile.has_data(conn, a) is True
    assert profile.has_data(conn, b) is True
    assert profile.has_data(conn, c) is False


# ---------------------------------------------------------------------------
# memories
# ---------------------------------------------------------------------------


def test_add_memory_writes_one_scoped_row(conn):
    """A missing WHERE user_id = ? in list_memories would leak one household
    member's memories into another's coach prompt — the project's critical
    privacy invariant."""
    a, b = _user(conn, "a"), _user(conn, "b")
    assert (
        profile.add_memory(conn, a, "  Left knee sore since Sunday.  ") == "Remembered."
    )
    rows = profile.list_memories(conn, a)
    assert [r["content"] for r in rows] == ["Left knee sore since Sunday."]
    assert profile.list_memories(conn, b) == []


def test_add_memory_rejects_empty_and_too_long(conn):
    uid = _user(conn)
    assert profile.add_memory(conn, uid, "   ").startswith("Error:")
    assert profile.add_memory(conn, uid, "x" * (profile.MEMORY_MAX_LEN + 1)).startswith(
        "Error:"
    )
    assert profile.list_memories(conn, uid) == []


def test_add_memory_ignores_case_insensitive_duplicate(conn):
    uid = _user(conn)
    profile.add_memory(conn, uid, "Prefers morning runs.")
    assert (
        profile.add_memory(conn, uid, "prefers MORNING runs.") == "Already remembered."
    )
    assert len(profile.list_memories(conn, uid)) == 1


def test_add_memory_refuses_when_full(conn):
    """A full list is reported to the model (which tells the user) rather than
    silently dropping old memories."""
    uid = _user(conn)
    for i in range(profile.MEMORY_MAX_COUNT):
        assert profile.add_memory(conn, uid, f"fact {i}") == "Remembered."
    result = profile.add_memory(conn, uid, "one more")
    assert result.startswith("Error:")
    assert "Profile page" in result
    assert len(profile.list_memories(conn, uid)) == profile.MEMORY_MAX_COUNT


def test_delete_memory_is_scoped(conn):
    """A missing AND user_id = ? would let one household member delete — or
    even just target — another's memory row; the project's critical privacy
    invariant is that every row is per-user."""
    a, b = _user(conn, "a"), _user(conn, "b")
    profile.add_memory(conn, a, "a's fact")
    memory_id = profile.list_memories(conn, a)[0]["id"]
    assert profile.delete_memory(conn, b, memory_id) is False
    assert len(profile.list_memories(conn, a)) == 1
    assert profile.delete_memory(conn, a, memory_id) is True
    assert profile.list_memories(conn, a) == []
    assert profile.delete_memory(conn, a, memory_id) is False


# ---------------------------------------------------------------------------
# prompt block
# ---------------------------------------------------------------------------


def test_prompt_block_fallbacks_when_nothing_stored(conn):
    uid = _user(conn)
    block = profile.prompt_block(conn, uid)
    assert "## Athlete profile" in block
    assert "No profile yet" in block
    assert "## Notes from the user\nnone" in block
    assert "## Memories" in block
    assert "none yet" in block


def test_prompt_block_renders_all_three_parts_with_dates(conn):
    uid = _user(conn)
    profile.save_profile(conn, uid, ai_text="## Training pattern\nRuns 3x/week.")
    profile.save_profile(conn, uid, user_notes="Marathon in April.")
    profile.add_memory(conn, uid, "Left knee sore since Sunday.")
    block = profile.prompt_block(conn, uid)
    assert "Runs 3x/week." in block
    assert "Marathon in April." in block
    # each memory renders as "- YYYY-MM-DD: content" (SQLite datetime('now') is UTC,
    # so pin the shape, not the exact day)
    memory_lines = [
        line
        for line in block.splitlines()
        if line.endswith(": Left knee sore since Sunday.")
    ]
    assert len(memory_lines) == 1
    assert memory_lines[0].startswith("- 20") and memory_lines[0][12] == ":"


def test_prompt_block_is_scoped(conn):
    """The prompt block is what the LLM reads verbatim; a scoping bug here
    would leak another household member's notes/memories straight into the
    coach's context — the project's critical privacy invariant."""
    a, b = _user(conn, "a"), _user(conn, "b")
    profile.save_profile(conn, b, user_notes="B-SECRET")
    profile.add_memory(conn, b, "B-MEMORY")
    block = profile.prompt_block(conn, a)
    assert "B-SECRET" not in block
    assert "B-MEMORY" not in block


def test_prompt_block_clips_oversized_stored_text(conn):
    """A hand-edited DB row must not blow up the chat prompt."""
    uid = _user(conn)
    conn.execute(
        "INSERT INTO athlete_profile (user_id, ai_text, user_notes) VALUES (?, ?, ?)",
        (uid, "a" * 20000, "n" * 20000),
    )
    block = profile.prompt_block(conn, uid)
    assert len(block) < profile.AI_TEXT_MAX + profile.NOTES_MAX + 500
