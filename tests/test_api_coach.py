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
    }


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
    assert response.json() == {"reply": "hi there", "proposed_goal_id": None}
    history = client.get("/api/coach/chat").json()["messages"]
    assert [(m["role"], m["content"]) for m in history] == [
        ("user", "hello"),
        ("assistant", "hi there"),
    ]


def test_chat_passes_history_to_run_chat(client, conn, monkeypatch):
    _login(client, conn)
    _configure(client)
    seen = {}

    def fake_run(conn_, uid, config, history, message):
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
