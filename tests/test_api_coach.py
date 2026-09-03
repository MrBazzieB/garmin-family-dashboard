"""Coach API routes: settings (key write-only), chat, explain, guards."""

import json

from garmin_dashboard import coach, llm


def _login(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    return conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]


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


def test_connection_forwards_thinking_flag(client, conn, monkeypatch):
    # Test connection must exercise the real request shape (including the
    # thinking flag) so a rejecting endpoint's error surfaces before saving.
    _login(client, conn)
    seen = {}

    def fake_chat(config, *a, **k):
        seen["thinking"] = config.thinking
        return llm.LLMReply(text="OK", stop="end")

    monkeypatch.setattr(llm, "chat", fake_chat)
    client.post(
        "/api/coach/settings/test",
        json={
            "provider": "openai_compatible",
            "api_url": "https://x",
            "model": "m",
            "thinking": "disabled",
        },
    )
    assert seen["thinking"] == "disabled"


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
    stored = coach.stored_coach_settings(conn, uid)
    assert stored["api_key"] == "sk-1"
    assert stored["api_url"] == "https://b"


def test_settings_rejects_unknown_provider(client, conn):
    _login(client, conn)
    response = client.put(
        "/api/coach/settings",
        json={"provider": "skynet", "api_url": "https://x", "model": "m"},
    )
    assert response.status_code == 422


def test_test_connection_ok_and_error(client, conn, monkeypatch):
    _login(client, conn)

    monkeypatch.setattr(
        llm, "chat", lambda *a, **k: llm.LLMReply(text="OK", stop="end")
    )
    response = client.post(
        "/api/coach/settings/test",
        json={"provider": "local", "api_url": "http://x/v1", "model": "m"},
    )
    assert response.json() == {"ok": True, "error": None}

    def boom(*a, **k):
        raise llm.LLMError("401: bad key")

    monkeypatch.setattr(llm, "chat", boom)
    response = client.post(
        "/api/coach/settings/test",
        json={"provider": "local", "api_url": "http://x/v1", "model": "m"},
    )
    assert response.json() == {"ok": False, "error": "401: bad key"}


def test_test_connection_uses_stored_key_when_omitted(client, conn, monkeypatch):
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
    seen = {}

    def fake_chat(config, *a, **k):
        seen["key"] = config.api_key
        return llm.LLMReply(text="OK", stop="end")

    monkeypatch.setattr(llm, "chat", fake_chat)
    client.post(
        "/api/coach/settings/test",
        json={"provider": "anthropic", "api_url": "https://a", "model": "m"},
    )
    assert seen["key"] == "sk-stored"


def test_test_connection_does_not_save(client, conn, monkeypatch):
    uid = _login(client, conn)
    monkeypatch.setattr(
        llm, "chat", lambda *a, **k: llm.LLMReply(text="OK", stop="end")
    )
    client.post(
        "/api/coach/settings/test",
        json={
            "provider": "anthropic",
            "api_url": "https://a",
            "model": "m",
            "api_key": "sk-test",
        },
    )
    assert coach.stored_coach_settings(conn, uid) is None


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


def test_chat_persists_history_and_returns_reply(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)
    monkeypatch.setattr(
        coach, "run_chat", lambda *a, **k: coach.ChatResult("hi there", None)
    )
    response = client.post("/api/coach/chat", json={"message": "hello"})
    assert response.json() == {
        "reply": "hi there",
        "proposed_goal_id": None,
        "proposed_plan_id": None,
        "remembered": 0,
    }
    history = client.get("/api/coach/chat").json()["messages"]
    assert [(m["role"], m["content"]) for m in history] == [
        ("user", "hello"),
        ("assistant", "hi there"),
    ]


def test_chat_passes_history_to_run_chat(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)
    seen = {}

    def fake_run(conn_, uid, config, history, message, page_context=None):
        seen["history"] = history
        return coach.ChatResult("r", None)

    monkeypatch.setattr(coach, "run_chat", fake_run)
    client.post("/api/coach/chat", json={"message": "first"})
    client.post("/api/coach/chat", json={"message": "second"})
    assert seen["history"] == [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "r"},
    ]


def test_chat_history_is_per_user(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)
    monkeypatch.setattr(
        coach, "run_chat", lambda *a, **k: coach.ChatResult("mine", None)
    )
    client.post("/api/coach/chat", json={"message": "secret question"})
    client.post("/api/auth/logout")
    client.post(
        "/api/setup/account", json={"username": "other", "password": "pw123456"}
    )
    _configure(client)
    assert client.get("/api/coach/chat").json()["messages"] == []


def test_chat_provider_down_is_502(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)

    def boom(*a, **k):
        raise llm.LLMError("connection failed", retryable=True)

    monkeypatch.setattr(coach, "run_chat", boom)
    response = client.post("/api/coach/chat", json={"message": "x"})
    assert response.status_code == 502
    assert "connection failed" in response.json()["detail"]
    # the failed user turn is not left stranded in history
    assert client.get("/api/coach/chat").json()["messages"] == []


def test_clear_chat(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)
    monkeypatch.setattr(coach, "run_chat", lambda *a, **k: coach.ChatResult("r", None))
    client.post("/api/coach/chat", json={"message": "x"})
    assert client.delete("/api/coach/chat").json() == {"ok": True}
    assert client.get("/api/coach/chat").json()["messages"] == []


def test_explain_validates_spec_before_llm(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)
    called = {"n": 0}

    def fake_explain(*a, **k):
        called["n"] += 1
        return "x"

    monkeypatch.setattr(coach, "run_explain", fake_explain)
    response = client.post(
        "/api/coach/explain", json={"metric": "'; DROP TABLE users;"}
    )
    assert response.status_code == 422
    assert called["n"] == 0


def test_explain_returns_explanation(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)
    monkeypatch.setattr(coach, "run_explain", lambda *a, **k: "trend looks good")
    response = client.post(
        "/api/coach/explain", json={"metric": "steps", "range": "30d"}
    )
    assert response.json() == {"explanation": "trend looks good"}


def test_build_chart_requires_session_and_config(client, conn):
    assert (
        client.post("/api/coach/build-chart", json={"prompt": "x"}).status_code == 401
    )
    _login(client, conn)
    assert (
        client.post("/api/coach/build-chart", json={"prompt": "x"}).status_code == 503
    )


def test_build_chart_success_returns_scoped_series(client, conn, monkeypatch):
    mine = _login(client, conn)
    _configure(client)
    # A second user's rows with a distinguishable value: the preview series
    # must contain only the session user's data.
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('other', 'x')")
    other = conn.execute("SELECT id FROM users WHERE username = 'other'").fetchone()[
        "id"
    ]
    from datetime import datetime, timedelta

    day = (datetime.now().astimezone().date() - timedelta(days=1)).isoformat()
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 1111)",
        (mine, day),
    )
    conn.execute(
        "INSERT INTO daily_summary (user_id, date, steps) VALUES (?, ?, 9999)",
        (other, day),
    )

    monkeypatch.setattr(
        coach,
        "run_build_chart",
        lambda config, prompt: coach.BuildResult(
            ok=True,
            title="Steps",
            spec=coach.chart_spec.ChartSpec(metric="steps", range="7d", chart="bar"),
        ),
    )
    response = client.post("/api/coach/build-chart", json={"prompt": "steps this week"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["title"] == "Steps"
    assert body["spec"]["metric"] == "steps"
    values = [p["value"] for p in body["series"][0]["points"]]
    assert 1111 in values
    assert 9999 not in values


def test_build_chart_honest_failure_is_200(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)
    monkeypatch.setattr(
        coach,
        "run_build_chart",
        lambda config, prompt: coach.BuildResult(ok=False, message="no such metric"),
    )
    body = client.post("/api/coach/build-chart", json={"prompt": "x"}).json()
    assert body["ok"] is False
    assert body["message"] == "no such metric"
    assert body["series"] is None


def test_build_chart_upstream_failure_is_502(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)

    def boom(config, prompt):
        raise llm.LLMError("connection failed")

    monkeypatch.setattr(coach, "run_build_chart", boom)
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


def test_chat_accepts_and_forwards_page_context(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)
    seen = {}

    def fake_run_chat(conn_, user_id, config, history, message, page_context=None):
        seen["page_context"] = page_context
        return coach.ChatResult(reply="ok", proposed_goal_id=None)

    monkeypatch.setattr(coach, "run_chat", fake_run_chat)
    response = client.post(
        "/api/coach/chat",
        json={"message": "hi", "page_context": "Viewing the day view for 2026-07-29"},
    )
    assert response.status_code == 200
    assert seen["page_context"] == "Viewing the day view for 2026-07-29"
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


def test_chat_returns_proposed_plan_id(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)

    def fake_run_chat(conn_, user_id, config, history, message, page_context=None):
        return coach.ChatResult("done", proposed_goal_id=7, proposed_plan_id=3)

    monkeypatch.setattr(coach, "run_chat", fake_run_chat)
    body = client.post("/api/coach/chat", json={"message": "plan me"}).json()
    assert body["proposed_plan_id"] == 3
    assert body["proposed_goal_id"] == 7


def test_chat_returns_remembered_count(client, conn, monkeypatch):
    """The remember-tool count drives a UI notice ("I'll remember that");
    it must flow from ChatResult through to the response body."""
    _login(client, conn)
    _configure(client)

    def fake_run_chat(conn_, user_id, config, history, message, page_context=None):
        return coach.ChatResult("noted", proposed_goal_id=None, remembered=2)

    monkeypatch.setattr(coach, "run_chat", fake_run_chat)
    body = client.post("/api/coach/chat", json={"message": "knee sore"}).json()
    assert body["remembered"] == 2
