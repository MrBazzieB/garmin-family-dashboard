"""coach.py unit tests: settings precedence, snapshot, tools, tool loop."""

from garmin_dashboard import coach


def _user(conn, name="u1"):
    conn.execute("INSERT INTO users (username, password_hash) VALUES (?, 'x')", (name,))
    return conn.execute("SELECT id FROM users WHERE username = ?", (name,)).fetchone()[
        "id"
    ]


def test_unconfigured_returns_none(conn, settings):
    uid = _user(conn)
    assert coach.load_coach_config(conn, uid, settings) is None


def test_yaml_seed_used_when_user_has_no_settings(conn, settings):
    uid = _user(conn)
    seeded = settings.model_copy(
        update={
            "llm_provider": "local",
            "llm_api_url": "http://seed:8081/v1",
            "llm_model": "gemma",
        }
    )
    config = coach.load_coach_config(conn, uid, seeded)
    assert config.provider == "local"
    assert config.api_url == "http://seed:8081/v1"
    assert config.api_key is None


def test_saved_settings_beat_yaml_seed(conn, settings):
    uid = _user(conn)
    seeded = settings.model_copy(
        update={
            "llm_provider": "local",
            "llm_api_url": "http://seed/v1",
            "llm_model": "seed",
        }
    )
    coach.save_coach_settings(
        conn, uid, "anthropic", "https://api.anthropic.com", "claude-opus-5", "sk-1"
    )
    config = coach.load_coach_config(conn, uid, seeded)
    assert (config.provider, config.api_key) == ("anthropic", "sk-1")


def test_empty_api_key_on_save_preserves_stored_key(conn, settings):
    uid = _user(conn)
    coach.save_coach_settings(conn, uid, "anthropic", "https://a", "m", "sk-1")
    coach.save_coach_settings(conn, uid, "anthropic", "https://b", "m2", None)
    config = coach.load_coach_config(conn, uid, settings)
    assert config.api_key == "sk-1"
    assert config.api_url == "https://b"


def test_settings_are_per_user(conn, settings):
    a, b = _user(conn, "a"), _user(conn, "b")
    coach.save_coach_settings(conn, a, "anthropic", "https://a", "m", "sk-a")
    assert coach.load_coach_config(conn, b, settings) is None


def test_thinking_flag_round_trips_and_resets_to_none(conn, settings):
    # The DeepSeek thinking toggle must persist per user, and re-saving
    # without it must clear it back to the default (no flag sent).
    uid = _user(conn)
    coach.save_coach_settings(
        conn, uid, "openai_compatible", "https://x", "m", "sk-1", thinking="disabled"
    )
    assert coach.load_coach_config(conn, uid, settings).thinking == "disabled"
    coach.save_coach_settings(conn, uid, "openai_compatible", "https://x", "m", None)
    assert coach.load_coach_config(conn, uid, settings).thinking is None


def test_yaml_seed_never_sets_thinking(conn, settings):
    # The YAML-seed path has no thinking field at all — it must always be None.
    uid = _user(conn)
    seeded = settings.model_copy(
        update={
            "llm_provider": "local",
            "llm_api_url": "http://seed:8081/v1",
            "llm_model": "gemma",
        }
    )
    config = coach.load_coach_config(conn, uid, seeded)
    assert config.thinking is None


from datetime import datetime, timedelta


def _day(offset: int) -> str:
    return (datetime.now().astimezone().date() - timedelta(days=offset)).isoformat()


def test_snapshot_empty_user_says_no_data(conn, settings):
    uid = _user(conn)
    text = coach.build_snapshot(conn, uid)
    assert "no data" in text.lower()


def test_snapshot_includes_latest_metrics_and_goals(conn, settings):
    uid = _user(conn)
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps, resting_hr,"
        " body_battery_current) VALUES (?, ?, 12345, 51, 68)",
        (uid, _day(0)),
    )
    conn.execute(
        "INSERT INTO sleep (user_id, date, total_seconds) VALUES (?, ?, 27000)",
        (uid, _day(0)),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type,"
        " name, duration_seconds, distance_m, avg_hr)"
        " VALUES (?, 'a1', ?, 'running', 'Morning Run', 1800, 5000, 150)",
        (uid, _day(1)),
    )
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period)"
        " VALUES (?, 'steps', 70000, 'at_least', 'week')",
        (uid,),
    )
    text = coach.build_snapshot(conn, uid)
    assert "12345" in text or "12,345" in text
    assert "Morning Run" in text
    assert "steps" in text
    assert "7.5" in text  # sleep hours


def test_snapshot_is_scoped_to_the_user(conn, settings):
    a, b = _user(conn, "a"), _user(conn, "b")
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 99999)",
        (b, _day(0)),
    )
    assert "99999" not in coach.build_snapshot(conn, a)


def test_snapshot_no_daily_summary_still_shows_activity_and_goal(conn, settings):
    """A user with activities + goals but no daily_summary rows must see that
    data in the snapshot — the early-return bug would hide it."""
    uid = _user(conn, "partial")
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type,"
        " name, duration_seconds, distance_m, avg_hr)"
        " VALUES (?, 'b1', ?, 'cycling', 'Evening Ride', 3600, 30000, 140)",
        (uid, _day(1)),
    )
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period)"
        " VALUES (?, 'steps', 50000, 'at_least', 'week')",
        (uid,),
    )
    text = coach.build_snapshot(conn, uid)
    assert "no data" in text.lower()  # daily_summary absent
    assert "Evening Ride" in text
    assert "steps" in text


def test_snapshot_proposed_goals_separated_from_active(conn, settings):
    """Active goals appear under 'Active goals'; proposed ones appear only
    under 'Pending coach proposals' and NOT in the active section."""
    uid = _user(conn, "pg")
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 8000)",
        (uid, _day(0)),
    )
    # Active goal (default state='active')
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period)"
        " VALUES (?, 'steps', 60000, 'at_least', 'week')",
        (uid,),
    )
    # Proposed goal from coach
    conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period,"
        " source, state) VALUES (?, 'resting_hr', 55, 'at_most', 'week',"
        " 'coach', 'proposed')",
        (uid,),
    )
    text = coach.build_snapshot(conn, uid)
    # Active section lists the active goal
    assert "steps" in text
    # Pending section lists the proposed goal
    assert "Pending coach proposals" in text
    assert "resting_hr" in text
    # The proposed goal must NOT appear in the Active goals section
    active_section = text.split("Pending coach proposals")[0]
    assert "resting_hr" not in active_section


from garmin_dashboard import llm


def _call(name, args):
    return llm.ToolCall(id="t1", name=name, arguments=args)


def _ctx(conn, uid):
    return coach.ToolContext(conn=conn, user_id=uid)


def test_get_metric_series_returns_scoped_points(conn):
    a, b = _user(conn, "a"), _user(conn, "b")
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 111)",
        (a, _day(1)),
    )
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 222)",
        (b, _day(1)),
    )
    out = coach.dispatch_tool(
        _ctx(conn, a), _call("get_metric_series", {"metric": "steps", "range": "7d"})
    )
    assert "111" in out and "222" not in out


def test_unknown_metric_returns_catalogue_error(conn):
    uid = _user(conn)
    out = coach.dispatch_tool(
        _ctx(conn, uid), _call("get_metric_series", {"metric": "nope"})
    )
    assert out.startswith("Error:")
    assert "steps" in out  # catalogue listing helps the model retry


def test_malformed_arguments_return_error(conn):
    uid = _user(conn)
    out = coach.dispatch_tool(
        _ctx(conn, uid), llm.ToolCall(id="x", name="get_metric_series", arguments=None)
    )
    assert out.startswith("Error:")


def test_unknown_tool_returns_error(conn):
    uid = _user(conn)
    out = coach.dispatch_tool(_ctx(conn, uid), _call("drop_tables", {}))
    assert out.startswith("Error:")


def test_get_summary_stats(conn):
    uid = _user(conn)
    for i, steps in enumerate([1000, 2000, 3000]):
        conn.execute(
            "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, ?)",
            (uid, _day(i + 1), steps),
        )
    out = coach.dispatch_tool(
        _ctx(conn, uid), _call("get_summary_stats", {"metric": "steps"})
    )
    import json as j

    stats = j.loads(out)
    assert stats["min"] == 1000 and stats["max"] == 3000 and stats["count"] == 3


def test_list_activities_caps_limit(conn):
    uid = _user(conn)
    for i in range(60):
        conn.execute(
            "INSERT INTO activities (user_id, activity_id, date) VALUES (?, ?, ?)",
            (uid, f"a{i}", _day(0)),
        )
    import json as j

    out = j.loads(
        coach.dispatch_tool(_ctx(conn, uid), _call("list_activities", {"limit": 999}))
    )
    assert len(out["activities"]) == 50


def test_propose_goal_writes_coach_proposed_only(conn):
    uid = _user(conn)
    ctx = _ctx(conn, uid)
    out = coach.dispatch_tool(
        ctx,
        _call(
            "propose_goal",
            {
                "metric": "steps",
                "target": 70000,
                "comparison": "at_least",
                "period": "week",
            },
        ),
    )
    row = conn.execute("SELECT * FROM goals WHERE user_id = ?", (uid,)).fetchone()
    assert (row["source"], row["state"]) == ("coach", "proposed")
    assert ctx.proposed_goal_id == row["id"]
    assert "accept" in out.lower()


def test_propose_goal_invalid_writes_nothing(conn):
    uid = _user(conn)
    ctx = _ctx(conn, uid)
    out = coach.dispatch_tool(
        ctx,
        _call(
            "propose_goal", {"metric": "nope", "target": 1, "comparison": "at_least"}
        ),
    )
    assert out.startswith("Error:")
    assert conn.execute("SELECT COUNT(*) c FROM goals").fetchone()["c"] == 0
    assert ctx.proposed_goal_id is None


def test_list_activities_scoped_to_user(conn):
    a, b = _user(conn, "act_a"), _user(conn, "act_b")
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, name) VALUES (?, ?, ?, ?)",
        (a, "act-a1", _day(1), "A Morning Run"),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, name) VALUES (?, ?, ?, ?)",
        (b, "act-b1", _day(1), "B Evening Ride"),
    )
    import json as j

    out = j.loads(coach.dispatch_tool(_ctx(conn, a), _call("list_activities", {})))
    ids = [r["activity_id"] for r in out["activities"]]
    names = [r["name"] for r in out["activities"]]
    assert "act-a1" in ids and "A Morning Run" in names
    assert "act-b1" not in ids and "B Evening Ride" not in names


def test_get_intraday_day_unknown_series_is_error(conn):
    uid = _user(conn)
    out = coach.dispatch_tool(
        _ctx(conn, uid),
        _call("get_intraday_day", {"date": _day(0), "series": ["nope"]}),
    )
    assert out.startswith("Error:")


# ---------------------------------------------------------------------------
# Task 8: run_chat, run_explain
# ---------------------------------------------------------------------------


def _config():
    return llm.LLMConfig(provider="local", api_url="http://x/v1", model="m")


def test_run_chat_plain_answer(conn, monkeypatch):
    uid = _user(conn)

    def fake_chat(config, system, messages, tools=None, max_tokens=4096):
        assert "snapshot" in system.lower()
        assert messages[-1] == {"role": "user", "content": "how am I doing?"}
        return llm.LLMReply(text="fine", stop="end")

    monkeypatch.setattr(llm, "chat", fake_chat)
    result = coach.run_chat(conn, uid, _config(), [], "how am I doing?")
    assert result.reply == "fine"
    assert result.proposed_goal_id is None


def test_run_chat_tool_roundtrip_and_proposed_goal(conn, monkeypatch):
    uid = _user(conn)
    calls = {"n": 0}

    def fake_chat(config, system, messages, tools=None, max_tokens=4096):
        calls["n"] += 1
        if calls["n"] == 1:
            return llm.LLMReply(
                text="",
                tool_calls=[
                    llm.ToolCall(
                        "t1",
                        "propose_goal",
                        {"metric": "steps", "target": 70000, "comparison": "at_least"},
                    )
                ],
                stop="tool_use",
            )
        # second turn sees the tool result
        assert messages[-1]["role"] == "tool"
        return llm.LLMReply(text="proposed!", stop="end")

    monkeypatch.setattr(llm, "chat", fake_chat)
    result = coach.run_chat(conn, uid, _config(), [], "set me a goal")
    assert result.reply == "proposed!"
    row = conn.execute("SELECT * FROM goals").fetchone()
    assert result.proposed_goal_id == row["id"]
    assert (row["source"], row["state"]) == ("coach", "proposed")


def test_run_chat_loop_is_bounded(conn, monkeypatch):
    uid = _user(conn)
    calls = {"n": 0}

    def fake_chat(config, system, messages, tools=None, max_tokens=4096):
        calls["n"] += 1
        if tools is not None:
            return llm.LLMReply(
                text="",
                stop="tool_use",
                tool_calls=[llm.ToolCall("t", "list_activities", {})],
            )
        return llm.LLMReply(text="forced answer", stop="end")

    monkeypatch.setattr(llm, "chat", fake_chat)
    result = coach.run_chat(conn, uid, _config(), [], "loop forever")
    assert result.reply == "forced answer"
    assert calls["n"] == coach.MAX_TOOL_ITERATIONS + 1


def test_run_chat_refusal_is_honest_and_not_retried(conn, monkeypatch):
    uid = _user(conn)
    calls = {"n": 0}

    def fake_chat(config, system, messages, tools=None, max_tokens=4096):
        calls["n"] += 1
        return llm.LLMReply(text="", stop="refusal")

    monkeypatch.setattr(llm, "chat", fake_chat)
    result = coach.run_chat(conn, uid, _config(), [], "hi")
    assert "declined" in result.reply
    assert calls["n"] == 1


def test_run_chat_degrades_to_snapshot_only(conn, monkeypatch):
    uid = _user(conn)
    calls = []

    def fake_chat(config, system, messages, tools=None, max_tokens=4096):
        calls.append(tools)
        if len(calls) == 1:
            raise llm.LLMError("tool call blew up", retryable=True)
        return llm.LLMReply(text="snapshot answer", stop="end")

    monkeypatch.setattr(llm, "chat", fake_chat)
    result = coach.run_chat(conn, uid, _config(), [], "hi")
    assert result.reply == "snapshot answer"
    assert calls[0] is not None and calls[1] is None


def test_run_chat_propagates_total_failure(conn, monkeypatch):
    uid = _user(conn)

    def fake_chat(config, system, messages, tools=None, max_tokens=4096):
        raise llm.LLMError("down", retryable=True)

    monkeypatch.setattr(llm, "chat", fake_chat)
    import pytest

    with pytest.raises(llm.LLMError):
        coach.run_chat(conn, uid, _config(), [], "hi")


def test_coach_modules_cannot_reach_garmin():
    """The coach reads SQLite only. No coach code path may import the Garmin
    client or the sync package — transitively."""
    import sys

    import garmin_dashboard.api.coach
    import garmin_dashboard.api.dashboards
    import garmin_dashboard.api.plans
    import garmin_dashboard.api.profile
    import garmin_dashboard.coach
    import garmin_dashboard.llm.anthropic
    import garmin_dashboard.llm.openai_compat
    import garmin_dashboard.profile  # noqa: F401

    banned = {"garmin_dashboard.garmin_client", "garmin_dashboard.sync"}
    roots = {
        "garmin_dashboard.coach",
        "garmin_dashboard.llm",
        "garmin_dashboard.api.coach",
        "garmin_dashboard.api.dashboards",
        "garmin_dashboard.api.plans",
        "garmin_dashboard.api.profile",
        "garmin_dashboard.profile",
    }

    def imports_of(module_name):
        import ast
        import pathlib

        module = sys.modules[module_name]
        pkg = getattr(module, "__package__", "") or ""
        tree = ast.parse(pathlib.Path(module.__file__).read_text())
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.level and node.level > 0:
                    # Resolve relative import: drop (level-1) trailing parts of pkg
                    parts = pkg.split(".") if pkg else []
                    parts = (
                        parts[: len(parts) - (node.level - 1)]
                        if node.level > 1
                        else parts
                    )
                    base = ".".join(parts)
                    abs_module = f"{base}.{node.module}" if node.module else base
                    found.add(abs_module)
                    found.update(f"{abs_module}.{a.name}" for a in node.names)
                elif node.module:
                    found.add(node.module)
                    found.update(f"{node.module}.{a.name}" for a in node.names)
        return found

    seen = set()
    frontier = [
        m for m in sys.modules if any(m == r or m.startswith(r + ".") for r in roots)
    ]
    while frontier:
        name = frontier.pop()
        if name in seen or name not in sys.modules:
            continue
        seen.add(name)
        module = sys.modules[name]
        if not getattr(module, "__file__", None) or "garmin_dashboard" not in name:
            continue
        for imported in imports_of(name):
            assert not any(
                imported == b or imported.startswith(b + ".") for b in banned
            ), f"{name} imports {imported}"
            if imported.startswith("garmin_dashboard"):
                frontier.append(imported)

    # Ensure the traversal actually visited each concrete root module
    concrete_roots = {
        "garmin_dashboard.coach",
        "garmin_dashboard.api.coach",
        "garmin_dashboard.api.dashboards",
        "garmin_dashboard.api.plans",
        "garmin_dashboard.api.profile",
        "garmin_dashboard.llm.anthropic",
        "garmin_dashboard.llm.openai_compat",
        "garmin_dashboard.profile",
    }
    for mod in concrete_roots:
        assert mod in seen, f"traversal never visited {mod}"


# ---------------------------------------------------------------------------
# Task 3: run_build_chart
# ---------------------------------------------------------------------------


def _build_call(arguments):
    return llm.ToolCall(id="c1", name="build_chart", arguments=arguments)


def test_build_chart_success_first_try(monkeypatch):
    replies = iter(
        [
            llm.LLMReply(
                text="",
                tool_calls=[
                    _build_call(
                        {
                            "title": "Steps trend",
                            "metric": "steps",
                            "range": "90d",
                            "granularity": "week",
                            "chart": "bar",
                        }
                    )
                ],
            )
        ]
    )
    monkeypatch.setattr(llm, "chat", lambda *a, **k: next(replies))
    result = coach.run_build_chart(_config(), "steps over 3 months")
    assert result.ok is True
    assert result.title == "Steps trend"
    assert result.spec.metric == "steps"
    assert result.spec.range == "90d"
    assert result.spec.granularity == "week"


def test_build_chart_retries_with_validation_feedback(monkeypatch):
    calls = []

    def fake_chat(config, system, messages, tools=None, **kw):
        calls.append([dict(m) for m in messages])
        if len(calls) == 1:
            return llm.LLMReply(
                text="", tool_calls=[_build_call({"title": "t", "metric": "nope"})]
            )
        return llm.LLMReply(
            text="", tool_calls=[_build_call({"title": "t", "metric": "steps"})]
        )

    monkeypatch.setattr(llm, "chat", fake_chat)
    result = coach.run_build_chart(_config(), "chart my nope")
    assert result.ok is True
    assert result.spec.metric == "steps"
    # The validation error was fed back as a tool result the model could read.
    second_call_messages = calls[1]
    tool_turns = [m for m in second_call_messages if m.get("role") == "tool"]
    assert tool_turns and "Valid metrics:" in tool_turns[-1]["content"]


def test_build_chart_exhausted_attempts_is_honest(monkeypatch):
    bad = llm.LLMReply(
        text="", tool_calls=[_build_call({"title": "t", "metric": "nope"})]
    )
    monkeypatch.setattr(llm, "chat", lambda *a, **k: bad)
    result = coach.run_build_chart(_config(), "x")
    assert result.ok is False
    assert result.spec is None
    assert result.message


def test_build_chart_prose_answer_returns_its_text(monkeypatch):
    monkeypatch.setattr(
        llm,
        "chat",
        lambda *a, **k: llm.LLMReply(text="I can't chart blood type."),
    )
    result = coach.run_build_chart(_config(), "chart my blood type")
    assert result.ok is False
    assert result.message == "I can't chart blood type."


def test_build_chart_refusal_is_honest(monkeypatch):
    monkeypatch.setattr(
        llm, "chat", lambda *a, **k: llm.LLMReply(text="", stop="refusal")
    )
    result = coach.run_build_chart(_config(), "x")
    assert result.ok is False
    assert "declined" in result.message


def test_build_chart_malformed_json_retries(monkeypatch):
    replies = iter(
        [
            llm.LLMReply(text="", tool_calls=[_build_call(None)]),
            llm.LLMReply(
                text="", tool_calls=[_build_call({"title": "t", "metric": "steps"})]
            ),
        ]
    )
    monkeypatch.setattr(llm, "chat", lambda *a, **k: next(replies))
    result = coach.run_build_chart(_config(), "steps")
    assert result.ok is True


def test_build_chart_title_falls_back_to_metric_label(monkeypatch):
    monkeypatch.setattr(
        llm,
        "chat",
        lambda *a, **k: llm.LLMReply(
            text="", tool_calls=[_build_call({"metric": "resting_hr"})]
        ),
    )
    result = coach.run_build_chart(_config(), "resting hr")
    assert result.ok is True
    assert result.title == "Resting heart rate"


def test_page_context_reaches_the_system_prompt(conn, monkeypatch):
    seen = {}

    def fake_chat(config, system, messages, tools=None, **kw):
        seen["system"] = system
        return llm.LLMReply(text="ok")

    monkeypatch.setattr(llm, "chat", fake_chat)
    coach.run_chat(
        conn,
        1,
        _config(),
        [],
        "why is my HR high?",
        page_context="Viewing activity 123: trail run, 2026-07-29",
    )
    assert "Viewing activity 123: trail run, 2026-07-29" in seen["system"]


def test_absent_page_context_leaves_prompt_unchanged(conn, monkeypatch):
    systems = []

    def fake_chat(config, system, messages, tools=None, **kw):
        systems.append(system)
        return llm.LLMReply(text="ok")

    monkeypatch.setattr(llm, "chat", fake_chat)
    coach.run_chat(conn, 1, _config(), [], "hi")
    coach.run_chat(conn, 1, _config(), [], "hi", page_context=None)
    assert systems[0] == systems[1]
    assert "currently looking at" not in systems[0]


def test_run_explain_sends_series_no_tools(conn, monkeypatch):
    uid = _user(conn)
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 5555)",
        (uid, _day(1)),
    )
    seen = {}

    def fake_chat(config, system, messages, tools=None, max_tokens=4096):
        seen["tools"] = tools
        seen["user"] = messages[-1]["content"]
        return llm.LLMReply(text="an explanation", stop="end")

    monkeypatch.setattr(llm, "chat", fake_chat)
    from garmin_dashboard import chart_spec

    out = coach.run_explain(
        conn, uid, _config(), chart_spec.ChartSpec(metric="steps", range="7d")
    )
    assert out == "an explanation"
    assert seen["tools"] is None
    assert "5555" in seen["user"]


# ---------------------------------------------------------------------------
# M15: propose_plan / revise_plan tools + snapshot plan sections
# ---------------------------------------------------------------------------


def _next_monday() -> str:
    from datetime import datetime, timedelta

    today = datetime.now().astimezone().date()
    return (today + timedelta(days=(7 - today.weekday()) % 7 or 7)).isoformat()


def _plan_args(**over):
    args = {
        "goal": {
            "metric": "steps",
            "target": 70000,
            "comparison": "at_least",
            "period": "week",
        },
        "name": "5k build-up",
        "rationale": "Base first.",
        "start_date": _next_monday(),
        "weeks": [
            {
                "week": 1,
                "targets": [
                    {"metric": "steps", "comparison": "at_least", "target": 40000}
                ],
            },
            {
                "week": 2,
                "targets": [
                    {"metric": "steps", "comparison": "at_least", "target": 50000}
                ],
            },
        ],
    }
    args.update(over)
    return args


def test_propose_plan_writes_proposed_goal_plan_and_targets(conn):
    uid = _user(conn)
    ctx = _ctx(conn, uid)
    result = coach.dispatch_tool(ctx, _call("propose_plan", _plan_args()))
    assert "pending" in result
    plan = conn.execute("SELECT * FROM plans").fetchone()
    assert plan["state"] == "proposed"
    assert plan["user_id"] == uid
    goal = conn.execute("SELECT * FROM goals").fetchone()
    assert (goal["source"], goal["state"]) == ("coach", "proposed")
    assert plan["goal_id"] == goal["id"]
    assert conn.execute("SELECT COUNT(*) AS n FROM plan_targets").fetchone()["n"] == 2
    assert ctx.proposed_plan_id == plan["id"]
    assert ctx.proposed_goal_id == goal["id"]


def test_propose_plan_invalid_is_retryable_error_and_writes_nothing(conn):
    uid = _user(conn)
    ctx = _ctx(conn, uid)
    bad = _plan_args(start_date="2026-08-04")  # a Tuesday
    result = coach.dispatch_tool(ctx, _call("propose_plan", bad))
    assert result.startswith("Error:")
    assert "Monday" in result
    assert conn.execute("SELECT COUNT(*) AS n FROM plans").fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM goals").fetchone()["n"] == 0


def test_propose_plan_unknown_metric_returns_catalogue(conn):
    uid = _user(conn)
    args = _plan_args(
        weeks=[
            {
                "week": 1,
                "targets": [{"metric": "nope", "comparison": "at_least", "target": 1}],
            }
        ]
    )
    result = coach.dispatch_tool(_ctx(conn, uid), _call("propose_plan", args))
    assert result.startswith("Error:")
    assert "Valid metrics:" in result


def test_revise_plan_replaces_a_proposed_plan(conn):
    uid = _user(conn)
    ctx = _ctx(conn, uid)
    coach.dispatch_tool(ctx, _call("propose_plan", _plan_args()))
    plan_id = ctx.proposed_plan_id
    easier = _plan_args(
        name="Gentler build-up",
        weeks=[
            {
                "week": 1,
                "targets": [
                    {"metric": "steps", "comparison": "at_least", "target": 20000}
                ],
            }
        ],
    )
    easier["plan_id"] = plan_id
    result = coach.dispatch_tool(ctx, _call("revise_plan", easier))
    assert "revised" in result.lower()
    plan = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
    assert plan["name"] == "Gentler build-up"
    assert plan["state"] == "proposed"  # revision never activates
    targets = conn.execute(
        "SELECT * FROM plan_targets WHERE plan_id = ?", (plan_id,)
    ).fetchall()
    assert len(targets) == 1 and targets[0]["target"] == 20000


def test_revise_plan_refuses_active_plans(conn):
    uid = _user(conn)
    ctx = _ctx(conn, uid)
    coach.dispatch_tool(ctx, _call("propose_plan", _plan_args()))
    conn.execute("UPDATE plans SET state = 'active'")
    args = _plan_args()
    args["plan_id"] = ctx.proposed_plan_id
    result = coach.dispatch_tool(ctx, _call("revise_plan", args))
    assert result.startswith("Error:")
    assert "new proposal" in result  # instructs the model to explain amendments


def test_revise_plan_rejects_foreign_and_unknown_ids(conn):
    uid = _user(conn)
    other = _user(conn, "u2")
    other_ctx = _ctx(conn, other)
    coach.dispatch_tool(other_ctx, _call("propose_plan", _plan_args()))
    args = _plan_args()
    args["plan_id"] = other_ctx.proposed_plan_id
    result = coach.dispatch_tool(_ctx(conn, uid), _call("revise_plan", args))
    assert result.startswith("Error:")
    args["plan_id"] = 99999
    assert coach.dispatch_tool(_ctx(conn, uid), _call("revise_plan", args)).startswith(
        "Error:"
    )


def test_snapshot_lists_pending_plan_proposals_and_hides_their_goals(conn, settings):
    uid = _user(conn)
    ctx = _ctx(conn, uid)
    coach.dispatch_tool(ctx, _call("propose_plan", _plan_args()))
    snapshot = coach.build_snapshot(conn, uid)
    assert "Pending plan proposals (do NOT re-propose)" in snapshot
    assert "5k build-up" in snapshot
    # The plan-linked proposed goal is covered by the plan line, not repeated
    # in the standalone goal-proposals line.
    assert "Pending coach proposals" not in snapshot


def test_snapshot_active_plan_shows_week_and_targets(conn, settings):
    from datetime import datetime, timedelta

    uid = _user(conn)
    today = datetime.now().astimezone().date()
    start = (today - timedelta(days=today.weekday())).isoformat()  # this Monday
    end = (today - timedelta(days=today.weekday()) + timedelta(days=13)).isoformat()
    goal_id = conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period, source,"
        " state) VALUES (?, 'steps', 70000, 'at_least', 'week', 'coach', 'active')"
        " RETURNING id",
        (uid,),
    ).fetchone()["id"]
    plan_id = conn.execute(
        "INSERT INTO plans (user_id, goal_id, name, start_date, end_date, state)"
        " VALUES (?, ?, 'Live plan', ?, ?, 'active') RETURNING id",
        (uid, goal_id, start, end),
    ).fetchone()["id"]
    conn.execute(
        "INSERT INTO plan_targets (plan_id, user_id, week, metric, comparison,"
        " target) VALUES (?, ?, 1, 'steps', 'at_least', 40000)",
        (plan_id, uid),
    )
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 12000)",
        (uid, today.isoformat()),
    )
    snapshot = coach.build_snapshot(conn, uid)
    assert "Active plan 'Live plan': week 1 of 2" in snapshot
    assert "steps at_least 40000" in snapshot
    assert "12000" in snapshot


def test_snapshot_is_scoped_for_plans(conn, settings):
    uid = _user(conn)
    other = _user(conn, "u2")
    coach.dispatch_tool(_ctx(conn, other), _call("propose_plan", _plan_args()))
    snapshot = coach.build_snapshot(conn, uid)
    assert "5k build-up" not in snapshot


# ---------------------------------------------------------------------------
# Task 5: run_suggest_workouts
# ---------------------------------------------------------------------------


def test_suggest_workouts_sends_targets_actuals_and_activities(conn, monkeypatch):
    from datetime import datetime, timedelta

    uid = _user(conn)
    today = datetime.now().astimezone().date()
    start = (today - timedelta(days=today.weekday())).isoformat()
    end = (today - timedelta(days=today.weekday()) + timedelta(days=6)).isoformat()
    goal_id = conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period, source,"
        " state) VALUES (?, 'steps', 70000, 'at_least', 'week', 'coach', 'active')"
        " RETURNING id",
        (uid,),
    ).fetchone()["id"]
    plan = conn.execute(
        "INSERT INTO plans (user_id, goal_id, name, rationale, start_date,"
        " end_date, state) VALUES (?, ?, 'Live plan', 'why', ?, ?, 'active')"
        " RETURNING *",
        (uid, goal_id, start, end),
    ).fetchone()
    conn.execute(
        "INSERT INTO plan_targets (plan_id, user_id, week, metric, comparison,"
        " target) VALUES (?, ?, 1, 'steps', 'at_least', 40000)",
        (plan["id"], uid),
    )
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 15000)",
        (uid, today.isoformat()),
    )
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type,"
        " name, duration_seconds, distance_m) VALUES (?, 'a1', ?, 'running',"
        " 'Easy run', 1800, 5000)",
        (uid, today.isoformat()),
    )
    captured = {}

    def fake_chat(config, system, messages, tools=None, max_tokens=4096):
        captured["system"] = system
        captured["user"] = messages[0]["content"]
        return llm.LLMReply(text="- Tuesday: intervals", tool_calls=[], stop="stop")

    monkeypatch.setattr(llm, "chat", fake_chat)
    result = coach.run_suggest_workouts(conn, uid, _config(), plan, week=1)
    assert result == "- Tuesday: intervals"
    assert "Live plan" in captured["user"]
    assert "steps at_least 40000" in captured["user"]
    assert "15000" in captured["user"]  # this week's actual so far
    assert "Easy run" in captured["user"]
    assert "never invent numbers" in captured["system"].lower()


def test_suggest_workouts_refusal_is_honest(conn, monkeypatch):
    uid = _user(conn)
    plan = {
        "id": 1,
        "name": "P",
        "rationale": None,
        "start_date": "2026-08-03",
        "end_date": "2026-08-09",
    }
    monkeypatch.setattr(
        llm,
        "chat",
        lambda *a, **k: llm.LLMReply(text="", tool_calls=[], stop="refusal"),
    )
    result = coach.run_suggest_workouts(conn, uid, _config(), plan, week=1)
    assert "declined" in result


# ---------------------------------------------------------------------------
# Task 3: upcoming-races — coach snapshot section
# ---------------------------------------------------------------------------


def test_snapshot_lists_upcoming_races(conn, settings):
    uid = _user(conn)
    conn.execute(
        "INSERT INTO race_events (user_id, event_id, name, date, location,"
        " event_type, target_value, target_unit)"
        " VALUES (?, 1, 'HYROX', '2099-08-15', 'Cape Town', 'other', 8.0, 'kilometer')",
        (uid,),
    )
    text = coach.build_snapshot(conn, uid)
    assert "Upcoming races:" in text
    assert "HYROX on 2099-08-15 (in " in text
    assert "Cape Town" in text
    assert "target 8.0 km" in text


def test_snapshot_races_degrade_to_none_scheduled(conn, settings):
    uid = _user(conn)
    text = coach.build_snapshot(conn, uid)
    assert "Upcoming races: none scheduled" in text


def test_snapshot_races_are_scoped_to_the_user(conn, settings):
    a = _user(conn, "a")
    b = _user(conn, "b")
    conn.execute(
        "INSERT INTO race_events (user_id, event_id, name, date, location,"
        " event_type, target_value, target_unit)"
        " VALUES (?, 1, 'SecretRace', '2099-08-15', NULL, NULL, NULL, NULL)",
        (b,),
    )
    assert "SecretRace" not in coach.build_snapshot(conn, a)


def test_snapshot_races_omit_missing_location_and_target(conn, settings):
    uid = _user(conn)
    conn.execute(
        "INSERT INTO race_events (user_id, event_id, name, date, location,"
        " event_type, target_value, target_unit)"
        " VALUES (?, 1, 'Bare Race', '2099-08-15', NULL, NULL, NULL, NULL)",
        (uid,),
    )
    text = coach.build_snapshot(conn, uid)
    line = next(ln for ln in text.splitlines() if "Bare Race" in ln)
    assert "target" not in line
    assert line.endswith("days)")


def test_snapshot_races_today_and_tomorrow_grammar(conn, settings, monkeypatch):
    """0-day gap must say '(today)' and 1-day gap must say '(tomorrow)', not
    '(in 0 days)' / '(in 1 days)'. The coach's words feed directly into LLM
    context, so grammar matters."""
    from datetime import date, datetime, timedelta

    uid = _user(conn)
    # Real dates: build_snapshot filters races in SQL with date('now'), so a
    # fixed calendar date silently drops both rows once it is in the past.
    today = datetime.now().astimezone().date()
    tomorrow = today + timedelta(days=1)

    # Monkeypatch date_type.today() inside the coach module only.
    class _FakeDate(date):
        @classmethod
        def today(cls):
            return today

    monkeypatch.setattr(coach, "date_type", _FakeDate)

    for i, (d, expected) in enumerate(
        [(today.isoformat(), "(today)"), (tomorrow.isoformat(), "(tomorrow)")]
    ):
        conn.execute(
            "INSERT INTO race_events (user_id, event_id, name, date, location,"
            " event_type, target_value, target_unit)"
            " VALUES (?, ?, 'TestRace', ?, NULL, NULL, NULL, NULL)",
            (uid, 100 + i, d),
        )
    text = coach.build_snapshot(conn, uid)
    assert "(today)" in text
    assert "(tomorrow)" in text
    assert "(in 0 days)" not in text
    assert "(in 1 days)" not in text


# ---------------------------------------------------------------------------
# M16: athlete profile + memories
# ---------------------------------------------------------------------------

from garmin_dashboard import profile as profile_mod


def test_chat_system_prompt_carries_profile_notes_and_memories(conn, monkeypatch):
    """The profile, notes, and memories must reach the model — that's the
    whole point of M16: the coach should know who this person is, not just
    what today's numbers say."""
    uid = _user(conn)
    profile_mod.save_profile(conn, uid, ai_text="## Training pattern\nRuns 3x/week.")
    profile_mod.save_profile(conn, uid, user_notes="Marathon in April.")
    profile_mod.add_memory(conn, uid, "Left knee sore since Sunday.")
    seen = {}

    def fake_chat(config, system, messages, tools=None, **kw):
        seen["system"] = system
        return llm.LLMReply(text="ok")

    monkeypatch.setattr(llm, "chat", fake_chat)
    coach.run_chat(conn, uid, _config(), [], "hi")
    system = seen["system"]
    assert "## Athlete profile" in system
    assert "Runs 3x/week." in system
    assert "Marathon in April." in system
    assert "Left knee sore since Sunday." in system
    # the profile block sits above the data snapshot
    assert system.index("## Athlete profile") < system.index("## User data snapshot")
    # the remember rule is stated
    assert "remember" in system


def test_chat_system_prompt_without_profile_says_so(conn, monkeypatch):
    """A user with no profile yet must not see a blank or missing section —
    the model needs an explicit "no profile" signal so it doesn't invent one."""
    uid = _user(conn)
    seen = {}

    def fake_chat(config, system, messages, tools=None, **kw):
        seen["system"] = system
        return llm.LLMReply(text="ok")

    monkeypatch.setattr(llm, "chat", fake_chat)
    coach.run_chat(conn, uid, _config(), [], "hi")
    assert "No profile yet" in seen["system"]


def test_remember_tool_writes_one_scoped_row_and_counts(conn):
    """user_id must always come from the session-derived ToolContext, never
    from model arguments — the project's critical privacy invariant."""
    a, b = _user(conn, "a"), _user(conn, "b")
    ctx = _ctx(conn, a)
    result = coach.dispatch_tool(
        ctx, _call("remember", {"content": "Prefers morning runs."})
    )
    assert result == "Remembered."
    assert ctx.remembered == 1
    rows = conn.execute("SELECT user_id, content FROM coach_memories").fetchall()
    assert [(r["user_id"], r["content"]) for r in rows] == [
        (a, "Prefers morning runs.")
    ]
    assert profile_mod.list_memories(conn, b) == []


def test_remember_tool_bad_args_return_error_strings(conn):
    """Bad tool arguments must return a string the model can read and retry
    against, never raise — and must never touch the counter or the table."""
    uid = _user(conn)
    ctx = _ctx(conn, uid)
    assert coach.dispatch_tool(ctx, _call("remember", {})).startswith("Error:")
    assert coach.dispatch_tool(ctx, _call("remember", {"content": "   "})).startswith(
        "Error:"
    )
    assert coach.dispatch_tool(ctx, _call("remember", None)).startswith("Error:")
    assert ctx.remembered == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM coach_memories").fetchone()["n"] == 0


def test_remember_tool_rejects_non_string_content(conn):
    """The tool schema declares a string; the type check is only real if the
    tool passes model-supplied content through unchanged instead of coercing
    it with str() first."""
    uid = _user(conn)
    ctx = _ctx(conn, uid)
    result = coach.dispatch_tool(ctx, _call("remember", {"content": ["a", "b"]}))
    assert result.startswith("Error:")
    assert ctx.remembered == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM coach_memories").fetchone()["n"] == 0


def test_remember_duplicate_does_not_count(conn):
    """A duplicate memory is reported as already-known and must not double
    count — the UI's "Saved N memories" figure must reflect rows actually
    written, not tool calls made."""
    uid = _user(conn)
    ctx = _ctx(conn, uid)
    coach.dispatch_tool(ctx, _call("remember", {"content": "Fact."}))
    assert (
        coach.dispatch_tool(ctx, _call("remember", {"content": "fact."}))
        == "Already remembered."
    )
    assert ctx.remembered == 1


def test_run_chat_reports_remembered_count(conn, monkeypatch):
    """The UI shows "Saved N memories" and invalidates the profile query from
    this number, so run_chat must surface the counter end to end through a
    real tool-call round trip, not just from dispatch_tool directly."""
    uid = _user(conn)
    calls = {"n": 0}

    def fake_chat(config, system, messages, tools=None, max_tokens=4096):
        calls["n"] += 1
        if calls["n"] == 1:
            return llm.LLMReply(
                text="",
                tool_calls=[
                    llm.ToolCall(
                        "t1", "remember", {"content": "Knee sore since Sunday."}
                    )
                ],
                stop="tool_use",
            )
        assert messages[-1] == {
            "role": "tool",
            "tool_call_id": "t1",
            "content": "Remembered.",
        }
        return llm.LLMReply(text="Noted — I'll go easy on the knee.", stop="end")

    monkeypatch.setattr(llm, "chat", fake_chat)
    result = coach.run_chat(
        conn, uid, _config(), [], "my knee has been sore since Sunday"
    )
    assert result.remembered == 1
    assert result.proposed_goal_id is None
    assert [m["content"] for m in profile_mod.list_memories(conn, uid)] == [
        "Knee sore since Sunday."
    ]


def test_remember_tool_is_advertised(conn):
    """The tool spec must expose exactly one field, content — never a user
    field, so the model has no way to target another account's memories."""
    names = {t.name for t in coach.TOOLS}
    assert "remember" in names
    spec = next(t for t in coach.TOOLS if t.name == "remember")
    assert spec.parameters["required"] == ["content"]
    assert set(spec.parameters["properties"]) == {"content"}  # no user field, ever


def test_suggest_workouts_prompt_carries_profile(conn, monkeypatch):
    """Weekly workout suggestions must also respect the athlete profile and
    memories, not just the plan's numeric targets — a user who "hates
    treadmills" should never get one suggested."""
    from datetime import datetime, timedelta

    uid = _user(conn)
    profile_mod.save_profile(conn, uid, user_notes="Only trains Tue/Thu/Sat.")
    profile_mod.add_memory(conn, uid, "Hates treadmills.")
    today = datetime.now().astimezone().date()
    start = (today - timedelta(days=today.weekday())).isoformat()
    end = (today - timedelta(days=today.weekday()) + timedelta(days=6)).isoformat()
    goal_id = conn.execute(
        "INSERT INTO goals (user_id, metric, target, comparison, period, source,"
        " state) VALUES (?, 'steps', 70000, 'at_least', 'week', 'coach', 'active')"
        " RETURNING id",
        (uid,),
    ).fetchone()["id"]
    plan = conn.execute(
        "INSERT INTO plans (user_id, goal_id, name, rationale, start_date,"
        " end_date, state) VALUES (?, ?, 'P', 'why', ?, ?, 'active') RETURNING *",
        (uid, goal_id, start, end),
    ).fetchone()
    captured = {}

    def fake_chat(config, system, messages, tools=None, max_tokens=4096):
        captured["system"] = system
        captured["user"] = messages[0]["content"]
        return llm.LLMReply(text="- Tue: easy run")

    monkeypatch.setattr(llm, "chat", fake_chat)
    coach.run_suggest_workouts(conn, uid, _config(), plan, week=1)
    assert "Only trains Tue/Thu/Sat." in captured["user"]
    assert "Hates treadmills." in captured["user"]
    assert "athlete profile" in captured["system"].lower()
