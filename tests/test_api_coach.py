"""Coach API routes: settings (key write-only), chat, explain, guards."""

import json
from datetime import timedelta

import pytest

from garmin_dashboard import coach, llm
from garmin_dashboard.api import deps
from garmin_dashboard.user_data import UserData
from tests.clock import NOW, TODAY
from tests.llm_fakes import ScriptedLLM, text, tool_call

pytestmark = pytest.mark.usefixtures("pinned_today")


def _login(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    return conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]


def _use_llm(app, fake):
    """Route every LLM the app builds to `fake`; returns the configs it was
    built from. The Coach itself runs for real."""
    configs = []

    def factory(config):
        configs.append(config)
        return fake

    app.dependency_overrides[deps.llm_factory] = lambda: factory
    return configs


def _configure(client):
    client.put(
        "/api/coach/settings",
        json={"provider": "local", "api_url": "http://x/v1", "model": "m"},
    )


def test_settings_routes_require_session(client):
    assert client.get("/api/coach/settings").status_code == 401
    assert client.put("/api/coach/settings", json={}).status_code == 401
    assert client.post("/api/coach/settings/test", json={}).status_code == 401


def test_settings_unconfigured(client, conn):
    _login(client, conn)
    body = client.get("/api/coach/settings").json()
    assert body == {
        "provider": None,
        "api_url": None,
        "model": None,
        "configured": False,
        "locked": False,
        "thinking": None,
    }


def test_put_settings_thinking_round_trips_and_resets(client, conn):
    # PUT with thinking:disabled must show up on GET; PUT again without it
    # must clear it back to null — the byte-identical-by-default guarantee.
    _login(client, conn)
    response = client.put(
        "/api/coach/settings",
        json={
            "provider": "openai_compatible",
            "api_url": "https://x",
            "model": "m",
            "thinking": "disabled",
        },
    )
    assert response.json()["thinking"] == "disabled"
    body = client.get("/api/coach/settings").json()
    assert body["thinking"] == "disabled"

    client.put(
        "/api/coach/settings",
        json={"provider": "openai_compatible", "api_url": "https://x", "model": "m"},
    )
    body = client.get("/api/coach/settings").json()
    assert body["thinking"] is None


def test_put_settings_rejects_invalid_thinking_value(client, conn):
    # Only "disabled" is a valid value; anything else must 422, not silently
    # forward an unknown request-body field to the model provider.
    _login(client, conn)
    response = client.put(
        "/api/coach/settings",
        json={
            "provider": "openai_compatible",
            "api_url": "https://x",
            "model": "m",
            "thinking": "sometimes",
        },
    )
    assert response.status_code == 422


def test_connection_forwards_thinking_flag(app, client, conn):
    # Test connection must exercise the real request shape (including the
    # thinking flag) so a rejecting endpoint's error surfaces before saving.
    _login(client, conn)
    configs = _use_llm(app, ScriptedLLM(text("OK")))
    client.post(
        "/api/coach/settings/test",
        json={
            "provider": "openai_compatible",
            "api_url": "https://x",
            "model": "m",
            "thinking": "disabled",
        },
    )
    assert configs[0].thinking == "disabled"


def test_put_settings_never_echoes_key(client, conn):
    _login(client, conn)
    response = client.put(
        "/api/coach/settings",
        json={
            "provider": "anthropic",
            "api_url": "https://api.anthropic.com",
            "model": "claude-opus-5",
            "api_key": "sk-secret",
        },
    )
    assert response.status_code == 200
    assert "sk-secret" not in response.text
    body = client.get("/api/coach/settings").json()
    assert body["configured"] is True
    assert "sk-secret" not in json.dumps(body)


def test_put_without_key_keeps_stored_key(client, conn):
    uid = _login(client, conn)
    client.put(
        "/api/coach/settings",
        json={
            "provider": "anthropic",
            "api_url": "https://a",
            "model": "m",
            "api_key": "sk-1",
        },
    )
    client.put(
        "/api/coach/settings",
        json={"provider": "anthropic", "api_url": "https://b", "model": "m"},
    )
    stored = coach.stored_coach_settings(UserData(conn, uid, NOW))
    assert stored["api_key"] == "sk-1"
    assert stored["api_url"] == "https://b"


def test_settings_rejects_unknown_provider(client, conn):
    _login(client, conn)
    response = client.put(
        "/api/coach/settings",
        json={"provider": "skynet", "api_url": "https://x", "model": "m"},
    )
    assert response.status_code == 422


def test_test_connection_ok_and_error(app, client, conn):
    _login(client, conn)
    _use_llm(app, ScriptedLLM(text("OK"), llm.LLMError("401: bad key")))
    payload = {"provider": "local", "api_url": "http://x/v1", "model": "m"}
    response = client.post("/api/coach/settings/test", json=payload)
    assert response.json() == {"ok": True, "error": None}
    response = client.post("/api/coach/settings/test", json=payload)
    assert response.json() == {"ok": False, "error": "401: bad key"}


def test_test_connection_uses_stored_key_when_omitted(app, client, conn):
    _login(client, conn)
    client.put(
        "/api/coach/settings",
        json={
            "provider": "anthropic",
            "api_url": "https://a",
            "model": "m",
            "api_key": "sk-stored",
        },
    )
    configs = _use_llm(app, ScriptedLLM(text("OK")))
    client.post(
        "/api/coach/settings/test",
        json={"provider": "anthropic", "api_url": "https://a", "model": "m"},
    )
    assert configs[0].api_key == "sk-stored"


def _instance_defaults(app):
    app.state.settings = app.state.settings.model_copy(
        update={
            "llm_provider": "openai_compatible",
            "llm_api_url": "https://api.deepseek.com",
            "llm_model": "deepseek-flash",
            "llm_api_key": "sk-instance",
        }
    )


def test_test_connection_resolves_the_key_exactly_as_chat_does(app, client, conn):
    """After a key-less save against the instance endpoint, chat inherits the
    instance key; testing that same config must too, or it fails a config
    that works."""
    _login(client, conn)
    _instance_defaults(app)
    payload = {
        "provider": "openai_compatible",
        "api_url": "https://api.deepseek.com/",
        "model": "deepseek-pro",
    }
    client.put("/api/coach/settings", json=payload)
    configs = _use_llm(app, ScriptedLLM(text("OK"), text("hi")))

    client.post("/api/coach/settings/test", json=payload)
    client.post("/api/coach/chat", json={"message": "x"})
    assert [c.api_key for c in configs] == ["sk-instance", "sk-instance"]


def test_test_connection_never_sends_the_instance_key_elsewhere(app, client, conn):
    _login(client, conn)
    _instance_defaults(app)
    configs = _use_llm(app, ScriptedLLM(text("OK")))
    client.post(
        "/api/coach/settings/test",
        json={"provider": "local", "api_url": "http://my-laptop:8081/v1", "model": "m"},
    )
    assert configs[0].api_key is None


def test_test_connection_does_not_save(app, client, conn):
    uid = _login(client, conn)
    _use_llm(app, ScriptedLLM(text("OK")))
    client.post(
        "/api/coach/settings/test",
        json={
            "provider": "anthropic",
            "api_url": "https://a",
            "model": "m",
            "api_key": "sk-test",
        },
    )
    assert coach.stored_coach_settings(UserData(conn, uid, NOW)) is None


def test_chat_routes_require_session(client):
    assert client.post("/api/coach/chat", json={"message": "x"}).status_code == 401
    assert client.get("/api/coach/chat").status_code == 401
    assert (
        client.post("/api/coach/explain", json={"metric": "steps"}).status_code == 401
    )


def test_unconfigured_coach_answers_503(client, conn):
    _login(client, conn)
    assert client.post("/api/coach/chat", json={"message": "x"}).status_code == 503
    assert (
        client.post("/api/coach/explain", json={"metric": "steps"}).status_code == 503
    )


def test_stored_settings_with_unknown_provider_answer_503(client, conn):
    """Settings saved before the provider list changed, or edited by hand,
    reach the real provider switch: a deliberate 503, never a crash."""
    uid = _login(client, conn)
    UserData(conn, uid, NOW).update_setting(
        "coach", lambda _: {"provider": "bogus", "api_url": "http://x", "model": "m"}
    )
    for path, body in (
        ("/api/coach/chat", {"message": "x"}),
        ("/api/coach/explain", {"metric": "steps"}),
    ):
        response = client.post(path, json=body)
        assert response.status_code == 503
        assert response.json()["detail"].startswith("coach misconfigured")


def test_instance_default_with_unknown_provider_answers_503(app, client, conn):
    """Settings validate llm_provider at load; a default that bypassed that
    still fails as a 503 at the provider switch."""
    _login(client, conn)
    app.state.settings = app.state.settings.model_copy(
        update={"llm_provider": "bogus", "llm_api_url": "http://x", "llm_model": "m"}
    )
    response = client.post("/api/coach/chat", json={"message": "x"})
    assert response.status_code == 503
    assert response.json()["detail"].startswith("coach misconfigured")


def test_chat_persists_history_and_returns_reply(app, client, conn):
    _login(client, conn)
    _configure(client)
    configs = _use_llm(app, ScriptedLLM(text("hi there")))
    response = client.post("/api/coach/chat", json={"message": "hello"})
    assert response.json() == {
        "reply": "hi there",
        "proposed_goal_id": None,
        "proposed_plan_id": None,
        "remembered": 0,
    }
    assert configs[0].api_url == "http://x/v1"  # the user's saved settings
    history = client.get("/api/coach/chat").json()["messages"]
    assert [(m["role"], m["content"]) for m in history] == [
        ("user", "hello"),
        ("assistant", "hi there"),
    ]


def test_chat_stamps_the_new_message_with_the_request_clock(app, client, conn):
    _login(client, conn)
    _configure(client)
    fake = ScriptedLLM(text("hi"))
    _use_llm(app, fake)
    client.post("/api/coach/chat", json={"message": "hello"})
    assert fake.calls[0].last == {
        "role": "user",
        "content": "[Wednesday 2026-08-12 09:30] hello",
    }
    assert "UTC+02:00" in fake.calls[0].system


def test_chat_sends_history_then_the_new_message(app, client, conn):
    _login(client, conn)
    _configure(client)
    fake = ScriptedLLM(text("r"), text("r"))
    _use_llm(app, fake)
    client.post("/api/coach/chat", json={"message": "first"})
    client.post("/api/coach/chat", json={"message": "second"})
    assert fake.calls[1].messages == [
        {"role": "user", "content": "[Wednesday 2026-08-12 09:30] first"},
        {"role": "assistant", "content": "r"},
        {"role": "user", "content": "[Wednesday 2026-08-12 09:30] second"},
    ]
    stored = conn.execute(
        "SELECT content, created_at FROM chat_messages WHERE role = 'user'"
        " ORDER BY id LIMIT 1"
    ).fetchone()
    assert (stored["content"], stored["created_at"]) == ("first", "2026-08-12 07:30:00")


def test_chat_stamps_stored_history_with_its_local_send_time(app, client, conn):
    user_id = _login(client, conn)
    _configure(client)
    fake = ScriptedLLM(text("r"))
    _use_llm(app, fake)
    conn.execute(
        "INSERT INTO chat_messages (user_id, role, content, created_at)"
        " VALUES (?, 'user', 'I am running tomorrow', '2026-08-10 16:00:00')",
        (user_id,),
    )
    client.post("/api/coach/chat", json={"message": "did I?"})
    assert fake.calls[0].messages == [
        {"role": "user", "content": "[Monday 2026-08-10 18:00] I am running tomorrow"},
        {"role": "user", "content": "[Wednesday 2026-08-12 09:30] did I?"},
    ]


def test_chat_history_is_per_user(app, client, conn):
    _login(client, conn)
    _configure(client)
    _use_llm(app, ScriptedLLM(text("mine"), repeat_last=True))
    client.post("/api/coach/chat", json={"message": "secret question"})
    client.post("/api/auth/logout")
    client.post(
        "/api/setup/account", json={"username": "other", "password": "pw123456"}
    )
    _configure(client)
    assert client.get("/api/coach/chat").json()["messages"] == []


def test_chat_provider_down_is_502(app, client, conn):
    _login(client, conn)
    _configure(client)
    # Fails in the tool loop and again in the snapshot-only fallback.
    _use_llm(
        app,
        ScriptedLLM(
            llm.LLMError("connection failed", retryable=True), repeat_last=True
        ),
    )
    response = client.post("/api/coach/chat", json={"message": "x"})
    assert response.status_code == 502
    assert "connection failed" in response.json()["detail"]
    # the failed user turn is not left stranded in history
    assert client.get("/api/coach/chat").json()["messages"] == []


def test_clear_chat(app, client, conn):
    _login(client, conn)
    _configure(client)
    _use_llm(app, ScriptedLLM(text("r")))
    client.post("/api/coach/chat", json={"message": "x"})
    assert client.delete("/api/coach/chat").json() == {"ok": True}
    assert client.get("/api/coach/chat").json()["messages"] == []


def test_explain_validates_spec_before_llm(app, client, conn):
    _login(client, conn)
    _configure(client)
    fake = ScriptedLLM()
    _use_llm(app, fake)
    response = client.post(
        "/api/coach/explain", json={"metric": "'; DROP TABLE users;"}
    )
    assert response.status_code == 422
    assert fake.calls == []


def test_explain_returns_explanation(app, client, conn):
    _login(client, conn)
    _configure(client)
    fake = ScriptedLLM(text("trend looks good"))
    _use_llm(app, fake)
    response = client.post(
        "/api/coach/explain", json={"metric": "steps", "range": "30d"}
    )
    assert response.json() == {"explanation": "trend looks good"}
    assert "Chart: steps, range 30d" in fake.calls[0].last["content"]


def test_build_chart_requires_session_and_config(client, conn):
    assert (
        client.post("/api/coach/build-chart", json={"prompt": "x"}).status_code == 401
    )
    _login(client, conn)
    assert (
        client.post("/api/coach/build-chart", json={"prompt": "x"}).status_code == 503
    )


def test_build_chart_success_returns_scoped_series(app, client, conn):
    mine = _login(client, conn)
    _configure(client)
    # A second user's rows with a distinguishable value: the preview series
    # must contain only the session user's data.
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('other', 'x')")
    other = conn.execute("SELECT id FROM users WHERE username = 'other'").fetchone()[
        "id"
    ]
    day = (TODAY - timedelta(days=1)).isoformat()
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 1111)",
        (mine, day),
    )
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 9999)",
        (other, day),
    )
    _use_llm(
        app,
        ScriptedLLM(
            tool_call(
                "build_chart",
                {"title": "Steps", "metric": "steps", "range": "7d", "chart": "bar"},
            )
        ),
    )
    response = client.post("/api/coach/build-chart", json={"prompt": "steps this week"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["title"] == "Steps"
    assert body["spec"]["metric"] == "steps"
    assert body["spec"]["chart"] == "bar"
    values = [p["value"] for p in body["series"][0]["points"]]
    assert 1111 in values
    assert 9999 not in values


def test_build_chart_honest_failure_is_200(app, client, conn):
    _login(client, conn)
    _configure(client)
    _use_llm(app, ScriptedLLM(text("I can't chart blood type.")))
    body = client.post("/api/coach/build-chart", json={"prompt": "x"}).json()
    assert body["ok"] is False
    assert body["message"] == "I can't chart blood type."
    assert body["series"] is None


def test_build_chart_upstream_failure_is_502(app, client, conn):
    _login(client, conn)
    _configure(client)
    _use_llm(app, ScriptedLLM(llm.LLMError("connection failed")))
    assert (
        client.post("/api/coach/build-chart", json={"prompt": "x"}).status_code == 502
    )


def test_build_chart_rejects_bad_payloads(client, conn):
    _login(client, conn)
    _configure(client)
    assert client.post("/api/coach/build-chart", json={}).status_code == 422
    assert client.post("/api/coach/build-chart", json={"prompt": ""}).status_code == 422
    assert (
        client.post("/api/coach/build-chart", json={"prompt": "x" * 2001}).status_code
        == 422
    )


def test_put_settings_rejects_blank_model(client, conn):
    _login(client, conn)
    assert (
        client.put(
            "/api/coach/settings",
            json={"provider": "local", "api_url": "http://x/v1", "model": ""},
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/coach/settings",
            json={"provider": "local", "api_url": "http://x/v1", "model": "   "},
        ).status_code
        == 422
    )


def test_put_settings_rejects_blank_api_url(client, conn):
    _login(client, conn)
    assert (
        client.put(
            "/api/coach/settings",
            json={"provider": "local", "api_url": "", "model": "gemma"},
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/coach/settings",
            json={"provider": "local", "api_url": "   ", "model": "gemma"},
        ).status_code
        == 422
    )


def test_test_connection_rejects_blank_model(client, conn):
    _login(client, conn)
    assert (
        client.post(
            "/api/coach/settings/test",
            json={"provider": "local", "api_url": "http://x/v1", "model": ""},
        ).status_code
        == 422
    )


def test_test_connection_rejects_blank_api_url(client, conn):
    _login(client, conn)
    assert (
        client.post(
            "/api/coach/settings/test",
            json={"provider": "local", "api_url": "", "model": "gemma"},
        ).status_code
        == 422
    )


def test_chat_accepts_and_forwards_page_context(app, client, conn):
    _login(client, conn)
    _configure(client)
    fake = ScriptedLLM(text("ok"))
    _use_llm(app, fake)
    response = client.post(
        "/api/coach/chat",
        json={"message": "hi", "page_context": "Viewing the day view for 2026-07-29"},
    )
    assert response.status_code == 200
    assert "Viewing the day view for 2026-07-29" in fake.calls[0].system
    # Context is prompt-only: the persisted user turn is the bare message.
    row = conn.execute(
        "SELECT content FROM chat_messages WHERE role = 'user'"
    ).fetchone()
    assert row["content"] == "hi"


def test_page_context_over_500_chars_is_422(client, conn):
    _login(client, conn)
    _configure(client)
    response = client.post(
        "/api/coach/chat", json={"message": "hi", "page_context": "x" * 501}
    )
    assert response.status_code == 422


def test_chat_runs_the_real_tool_loop_and_returns_proposal_ids(app, client, conn):
    """The route drives the Coach's tool loop end to end: the scripted model
    proposes a plan, the tool writes it for the session user, and the ids
    come back in the response."""
    uid = _login(client, conn)
    _configure(client)
    monday = (TODAY + timedelta(days=7 - TODAY.weekday())).isoformat()
    plan_args = {
        "goal": {"metric": "steps", "target": 70000, "comparison": "at_least"},
        "name": "Base block",
        "start_date": monday,
        "weeks": [
            {
                "week": 1,
                "targets": [
                    {"metric": "steps", "comparison": "at_least", "target": 40000}
                ],
            }
        ],
    }
    fake = ScriptedLLM(tool_call("propose_plan", plan_args), text("done"))
    _use_llm(app, fake)
    body = client.post("/api/coach/chat", json={"message": "plan me"}).json()
    plan = conn.execute("SELECT * FROM plans").fetchone()
    assert body == {
        "reply": "done",
        "proposed_goal_id": plan["goal_id"],
        "proposed_plan_id": plan["id"],
        "remembered": 0,
    }
    assert plan["user_id"] == uid and plan["state"] == "proposed"
    assert fake.calls[1].last["role"] == "tool"
    assert "pending" in fake.calls[1].last["content"]


def _lock_to_instance(app):
    app.state.settings = app.state.settings.model_copy(
        update={
            "coach_settings_locked": True,
            "llm_provider": "openai_compatible",
            "llm_api_url": "https://api.deepseek.com",
            "llm_model": "deepseek-flash",
            "llm_api_key": "sk-instance",
        }
    )


def test_locked_settings_show_the_instance_config_and_refuse_changes(app, client, conn):
    _login(client, conn)
    _configure(client)  # saved before the lock: must stop mattering
    _lock_to_instance(app)

    body = client.get("/api/coach/settings").json()
    assert body == {
        "provider": "openai_compatible",
        "api_url": "https://api.deepseek.com",
        "model": "deepseek-flash",
        "configured": True,
        "locked": True,
        "thinking": None,
    }
    payload = {"provider": "local", "api_url": "http://x/v1", "model": "m"}
    for response in (
        client.put("/api/coach/settings", json=payload),
        client.post("/api/coach/settings/test", json=payload),
    ):
        assert response.status_code == 403
        assert response.json()["detail"] == "Coach settings are managed by the admin"


def test_locked_settings_route_every_user_to_the_instance_llm(app, client, conn):
    _login(client, conn)
    _configure(client)
    _lock_to_instance(app)
    configs = _use_llm(app, ScriptedLLM(text("hi")))

    assert client.post("/api/coach/chat", json={"message": "x"}).status_code == 200
    assert (configs[0].model, configs[0].api_key) == ("deepseek-flash", "sk-instance")


def test_chat_returns_remembered_count(app, client, conn):
    """The remember-tool count drives a UI notice ("Saved 1 memory"); it must
    flow from the tool through ChatResult to the response body, and the
    memory must be stored for the session user."""
    uid = _login(client, conn)
    _configure(client)
    _use_llm(
        app,
        ScriptedLLM(
            tool_call("remember", {"content": "Left knee sore since Sunday."}),
            text("noted"),
        ),
    )
    body = client.post("/api/coach/chat", json={"message": "knee sore"}).json()
    assert body["remembered"] == 1
    rows = conn.execute("SELECT user_id, content FROM coach_memories").fetchall()
    assert [tuple(r) for r in rows] == [(uid, "Left knee sore since Sunday.")]
