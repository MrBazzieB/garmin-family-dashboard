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


def test_add_memory_collapses_internal_whitespace(conn):
    """A raw newline in a memory can forge a second "## Athlete profile"
    heading in the prompt block; whitespace must be collapsed to one line."""
    uid = _user(conn)
    assert (
        profile.add_memory(conn, uid, "Line one.\n## Athlete profile\tInjected")
        == "Remembered."
    )
    rows = profile.list_memories(conn, uid)
    assert [r["content"] for r in rows] == ["Line one. ## Athlete profile Injected"]
    block = profile.prompt_block(conn, uid)
    # the injected text still contains the substring, but must not land on its
    # own line and forge a second heading
    heading_lines = [
        line for line in block.splitlines() if line == "## Athlete profile"
    ]
    assert len(heading_lines) == 1
    memory_lines = [
        line
        for line in block.splitlines()
        if line.startswith("- ") and "Injected" in line
    ]
    assert memory_lines == [
        f"- {rows[0]['created_at'][:10]}: Line one. ## Athlete profile Injected"
    ]


def test_add_memory_rejects_non_string(conn):
    """The remember tool's schema declares a string; without this check a
    coerced list/dict could smuggle multi-line content past the whitespace
    collapse below."""
    uid = _user(conn)
    assert profile.add_memory(conn, uid, ["a", "b"]).startswith("Error:")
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


# ---------------------------------------------------------------------------
# digest
# ---------------------------------------------------------------------------


def _seed_six_months(conn, uid):
    """A recognisable half-year: 3 runs, 1 ride, dailies, sleep, perf, weight,
    a prediction, a future race, an active goal."""
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, start_time_local,"
        " activity_type, name, duration_seconds, distance_m, avg_hr, avg_speed_mps)"
        " VALUES (?, 'r1', ?, ? || 'T06:30:00', 'running', 'Easy run', 1800, 5000,"
        " 145, 2.78)",
        (uid, _day(3), _day(3)),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, start_time_local,"
        " activity_type, name, duration_seconds, distance_m, avg_hr, avg_speed_mps)"
        " VALUES (?, 'r2', ?, ? || 'T18:10:00', 'running', 'Two Oceans Half', 6300,"
        " 21100, 160, 3.35)",
        (uid, _day(40), _day(40)),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, start_time_local,"
        " activity_type, name, duration_seconds, distance_m, avg_hr, avg_speed_mps)"
        " VALUES (?, 'r3', ?, ? || 'T06:45:00', 'running', 'Tempo', 2400, 8000, 155,"
        " 3.33)",
        (uid, _day(70), _day(70)),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, start_time_local,"
        " activity_type, name, duration_seconds, distance_m, avg_hr, avg_speed_mps)"
        " VALUES (?, 'c1', ?, ? || 'T09:00:00', 'cycling', 'Sunday ride', 5400,"
        " 40000, 130, 7.4)",
        (uid, _day(10), _day(10)),
    )
    for offset, rhr, steps in ((1, 50, 9000), (2, 52, 11000), (100, 55, 7000)):
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps, resting_hr)"
            " VALUES (?, ?, ?, ?)",
            (uid, _day(offset), steps, rhr),
        )
        conn.execute(
            "INSERT INTO sleep (user_id, date, total_seconds) VALUES (?, ?, 25200)",
            (uid, _day(offset)),
        )
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, readiness_score,"
        " hrv_last_night_avg, endurance_score, vo2_max) VALUES (?, ?, 71, 48, 6100, 44.6)",
        (uid, _day(1)),
    )
    conn.execute(
        "INSERT INTO performance_daily (user_id, date, vo2_max) VALUES (?, ?, 42.9)",
        (uid, _day(150)),
    )
    conn.execute(
        "INSERT INTO body_comp (user_id, date, weight_g) VALUES (?, ?, 80500)",
        (uid, _day(160)),
    )
    conn.execute(
        "INSERT INTO body_comp (user_id, date, weight_g) VALUES (?, ?, 78200)",
        (uid, _day(2)),
    )
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, raw_json)"
        " VALUES (?, ?, 'race_predictions', ?)",
        (uid, _day(1), '{"time5K": 1500, "time10K": 3150, "timeHalfMarathon": 7000}'),
    )
    conn.execute(
        "INSERT INTO race_events (user_id, event_id, name, date, location,"
        " target_value, target_unit) VALUES (?, 1, 'City Marathon', ?, 'Cape Town',"
        " 42.2, 'kilometer')",
        (uid, _day(-30)),
    )
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period)"
        " VALUES (?, 'steps', 70000, 'at_least', 'week')",
        (uid,),
    )


def test_digest_empty_user_is_all_no_data(conn):
    """Every section must degrade to 'no data' rather than crash or vanish —
    the coach prompt (Task 4) always includes this digest, even for a
    brand-new user with nothing synced yet."""
    uid = _user(conn)
    text = profile.build_digest(conn, uid)
    assert "no data" in text.lower()
    assert "Coverage" in text
    # No section may crash on an empty DB; the model must be told what's missing.
    for heading in (
        "Per month",
        "Per sport",
        "Frequency",
        "Monthly averages",
        "Race predictions",
        "Upcoming races",
        "Goals and plans",
        "Longest activities",
    ):
        assert heading in text, heading


def test_digest_sessions_per_week_uses_covered_span(conn):
    """Dividing by the full 180-day lookback instead of the athlete's actual
    history dilutes a real 2 sessions/week down to ~0.3 and the prompt then
    forbids the model from correcting the number it's given."""
    uid = _user(conn)
    for i, offset in enumerate((27, 24, 20, 17, 13, 10, 6, 3)):
        conn.execute(
            "INSERT INTO activities (user_id, activity_id, date, activity_type,"
            " name, duration_seconds, distance_m) VALUES (?, ?, ?, 'running',"
            " 'Run', 1800, 5000)",
            (uid, f"a{i}", _day(offset)),
        )
    text = profile.build_digest(conn, uid)
    assert "Average 2.0 sessions/week." in text


def test_digest_summarises_the_window(conn):
    """Pins the digest's exact rendering — pace/speed conversion, prediction
    formatting, race countdown — so a refactor can't silently change what
    numbers the coach reads and repeats to the athlete."""
    uid = _user(conn)
    _seed_six_months(conn, uid)
    text = profile.build_digest(conn, uid)
    # per sport
    assert "running" in text and "cycling" in text
    assert (
        "Two Oceans Half" in text
    )  # longest activity by name → model infers a past event
    # pace for running comes from avg_speed_mps: 3.35 m/s ≈ 4:59/km
    assert "4:59/km" in text
    # cycling gets speed, not pace: 7.4 m/s = 26.6 km/h
    assert "26.6 km/h" in text
    # monthly averages / trends
    assert "VO2 max: 42.9" in text and "44.6" in text
    assert "80.5" in text and "78.2" in text  # weight kg first vs latest
    # predictions rendered h:mm:ss
    assert "5K 0:25:00" in text
    assert "half marathon 1:56:40" in text
    assert "marathon: no data" in text.lower() or "marathon no data" in text.lower()
    # upcoming race with countdown and target
    assert "City Marathon" in text and "in 30 days" in text and "42.2 km" in text
    # goals
    assert "steps at_least 70000 per week" in text
    # frequency: start-time bands
    assert "morning" in text


def test_digest_ignores_activities_outside_the_window(conn):
    """The digest is a six-month picture; data from outside the window must
    not colour it, or the coach draws conclusions from stale training."""
    uid = _user(conn)
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
        " duration_seconds, distance_m) VALUES (?, 'old', ?, 'running',"
        " 'ANCIENT-RUN', 1800, 5000)",
        (uid, _day(400)),
    )
    assert "ANCIENT-RUN" not in profile.build_digest(conn, uid)


def test_digest_is_scoped_to_the_user(conn):
    """A missing WHERE user_id = ? would leak one household member's training
    history into another's coach prompt — the project's critical privacy
    invariant."""
    a, b = _user(conn, "a"), _user(conn, "b")
    _seed_six_months(conn, a)
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
        " duration_seconds, distance_m) VALUES (?, 'bx', ?, 'running',"
        " 'B-SECRET-RUN', 1800, 99999)",
        (b, _day(1)),
    )
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, resting_hr)"
        " VALUES (?, ?, 77777, 39)",
        (b, _day(1)),
    )
    conn.execute(
        "INSERT INTO race_events (user_id, event_id, name, date) VALUES (?, 9,"
        " 'B-SECRET-RACE', ?)",
        (b, _day(-5)),
    )
    text = profile.build_digest(conn, a)
    assert "B-SECRET" not in text
    assert "77777" not in text and "99999" not in text


def test_digest_is_capped(conn):
    """The digest is an LLM prompt; unbounded size is a cost/context failure,
    so a heavy sync history must still fit inside DIGEST_MAX_CHARS."""
    uid = _user(conn)
    for i in range(400):
        conn.execute(
            "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
            " duration_seconds, distance_m) VALUES (?, ?, ?, ?, ?, 3600, ?)",
            (
                uid,
                f"a{i}",
                _day(i % 170),
                f"sport_{i % 30}",
                "Long name " * 10,
                1000 + i,
            ),
        )
    text = profile.build_digest(conn, uid)
    assert len(text) <= profile.DIGEST_MAX_CHARS


def test_digest_survives_malformed_race_predictions(conn):
    """json.loads accepts the non-standard literal Infinity; int() then raises
    OverflowError — the same trap that once 500'd /api/metrics/summary."""
    uid = _user(conn)
    conn.execute(
        "INSERT INTO performance_snapshot (user_id, date, kind, raw_json)"
        " VALUES (?, ?, 'race_predictions', '{\"time5K\": Infinity}')",
        (uid, _day(1)),
    )
    text = profile.build_digest(conn, uid)
    assert "Race predictions: no data" in text


# ---------------------------------------------------------------------------
# generate
# ---------------------------------------------------------------------------


def test_generate_raises_without_data(conn, monkeypatch):
    """The Build-my-profile button is gated on has_data; generating anyway
    would send the LLM an empty digest and store fabricated prose as if it
    described a real athlete."""
    import pytest

    uid = _user(conn)

    def no_call(*a, **k):
        raise AssertionError("no LLM call expected without data")

    monkeypatch.setattr(llm, "chat", no_call)
    with pytest.raises(profile.NoDataError):
        profile.generate(conn, uid, _config())


def test_generate_sends_digest_and_stores_only_ai_columns(conn, monkeypatch):
    """Storing only the three AI columns is what makes Regenerate safe for
    the user's notes and memories; the digest as the sole user message with
    no tools keeps generation one deterministic, provider-agnostic call.
    The token budget is GENERATE_MAX_TOKENS (8192), not a smaller figure:
    a live diagnostic call to DeepSeek's deepseek-v4-flash (which thinks by
    default) returned finish_reason=length after spending 1263 of a
    2048-token budget on reasoning, leaving too little for the profile
    itself, so the budget must be large enough to survive reasoning models
    spending part of it on thinking. Also: a slow local model writing 500
    words exceeds the 120 s chat default (observed live: 502 after two
    120 s attempts), so generation must pass its own longer per-call
    timeout."""
    uid = _user(conn)
    _seed_six_months(conn, uid)
    profile.save_profile(conn, uid, user_notes="keep me")
    profile.add_memory(conn, uid, "keep me too")
    seen = {}

    def fake_chat(config, system, messages, tools=None, max_tokens=4096, timeout=None):
        seen["system"] = system
        seen["user"] = messages[0]["content"]
        seen["tools"] = tools
        seen["max_tokens"] = max_tokens
        seen["timeout"] = timeout
        return llm.LLMReply(text="## Training pattern\nRuns three times a week.")

    monkeypatch.setattr(llm, "chat", fake_chat)
    result = profile.generate(conn, uid, _config())
    assert result.ok is True
    assert result.text.startswith("## Training pattern")
    # the digest is the user message; no tools; a generous budget for prose
    assert "Two Oceans Half" in seen["user"]
    assert seen["tools"] is None
    assert seen["max_tokens"] == profile.GENERATE_MAX_TOKENS
    assert seen["timeout"] == profile.GENERATE_TIMEOUT_SECONDS
    # prompt rules that must never be softened
    for phrase in ("never invent numbers", "open questions", "third person"):
        assert phrase in seen["system"].lower(), phrase
    row = profile.get_profile(conn, uid)
    assert row["ai_text"] == "## Training pattern\nRuns three times a week."
    assert row["ai_model"] == "local/m"
    assert row["ai_generated_at"] is not None
    assert row["user_notes"] == "keep me"
    assert [m["content"] for m in profile.list_memories(conn, uid)] == ["keep me too"]


def test_generate_replaces_previous_ai_text(conn, monkeypatch):
    """Regenerate must overwrite stale prose rather than append to or merge
    with it — the Profile page always shows the latest generation."""
    uid = _user(conn)
    _seed_six_months(conn, uid)
    profile.save_profile(conn, uid, ai_text="old text")
    monkeypatch.setattr(llm, "chat", lambda *a, **k: llm.LLMReply(text="new text"))
    profile.generate(conn, uid, _config())
    assert profile.get_profile(conn, uid)["ai_text"] == "new text"


def test_generate_truncated_reply_stores_nothing(conn, monkeypatch):
    """A reasoning model can burn its whole max_tokens budget on thinking and
    get cut off mid-profile with finish_reason=length — observed live on
    DeepSeek's deepseek-v4-flash. Storing that half-written text would
    silently corrupt the profile the coach reads on every turn, so a
    length stop must be treated as an honest failure that leaves the
    previous profile untouched, not a success."""
    uid = _user(conn)
    _seed_six_months(conn, uid)
    profile.save_profile(conn, uid, ai_text="previous")
    monkeypatch.setattr(
        llm,
        "chat",
        lambda *a, **k: llm.LLMReply(
            text="## Training pattern\nRuns three times a we", stop="length"
        ),
    )
    result = profile.generate(conn, uid, _config())
    assert result.ok is False
    assert "ran out of output room" in result.message
    assert profile.get_profile(conn, uid)["ai_text"] == "previous"


def test_generate_refusal_stores_nothing(conn, monkeypatch):
    """Storing nothing on refusal keeps the previous profile intact instead
    of overwriting it with an empty or apologetic reply the user would see
    as a broken profile."""
    uid = _user(conn)
    _seed_six_months(conn, uid)
    profile.save_profile(conn, uid, ai_text="previous")
    monkeypatch.setattr(
        llm, "chat", lambda *a, **k: llm.LLMReply(text="", stop="refusal")
    )
    result = profile.generate(conn, uid, _config())
    assert result.ok is False
    assert "declined" in result.message
    assert profile.get_profile(conn, uid)["ai_text"] == "previous"


def test_generate_blank_reply_stores_nothing(conn, monkeypatch):
    """A blank reply must not create a row at all — an empty ai_text would
    read as "generated but has nothing to say" instead of "generation
    failed, try again"."""
    uid = _user(conn)
    _seed_six_months(conn, uid)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: llm.LLMReply(text="   "))
    result = profile.generate(conn, uid, _config())
    assert result.ok is False
    assert profile.get_profile(conn, uid) is None


def test_generate_clips_to_cap(conn, monkeypatch):
    """The cap protects the prompt budget: an unbounded reply stored verbatim
    would grow every future coach prompt (prompt_block re-reads ai_text) on
    every household member's chat turn."""
    uid = _user(conn)
    _seed_six_months(conn, uid)
    monkeypatch.setattr(
        llm,
        "chat",
        lambda *a, **k: llm.LLMReply(text="x" * (profile.AI_TEXT_MAX + 1000)),
    )
    result = profile.generate(conn, uid, _config())
    assert len(result.text) == profile.AI_TEXT_MAX
    assert len(profile.get_profile(conn, uid)["ai_text"]) == profile.AI_TEXT_MAX


def test_digest_lists_longest_activities_per_sport(conn):
    """The section exists so the model can spot past events by name (a half
    marathon among the runs). Sorting by distance across all sports hides
    every run behind the rides for anyone who also cycles."""
    uid = _user(conn)
    for i in range(6):
        conn.execute(
            "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
            " duration_seconds, distance_m) VALUES (?, ?, ?, 'cycling', 'Ride', 7200, ?)",
            (uid, f"c{i}", _day(3 + i * 7), 60000 + i * 1000),
        )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
        " duration_seconds, distance_m) VALUES (?, 'r1', ?, 'running',"
        " 'Two Oceans Half Marathon', 6300, 21100)",
        (uid, _day(5)),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
        " duration_seconds, distance_m) VALUES (?, 's1', ?, 'strength_training',"
        " 'Gym', 2700, 0)",
        (uid, _day(6)),
    )
    text = profile.build_digest(conn, uid)
    section = text.split("## Longest activities")[1]
    assert "Two Oceans Half Marathon" in section
    assert section.count("Ride") <= 4  # per-sport cap, not ten rides
    assert "Gym" not in section  # zero-distance sports are skipped


def test_generate_lets_llm_errors_propagate(conn, monkeypatch):
    """The API maps LLMError to 502; profile.py must not swallow it."""
    import pytest

    uid = _user(conn)
    _seed_six_months(conn, uid)

    def boom(*a, **k):
        raise llm.LLMError("connection failed", retryable=True)

    monkeypatch.setattr(llm, "chat", boom)
    with pytest.raises(llm.LLMError):
        profile.generate(conn, uid, _config())
