"""Coach API routes: settings (key write-only), chat, explain, guards."""

import json

from garmin_dashboard import coach, llm


def _login(client, conn):
    client.post("/api/setup/account", json={"username": "me", "password": "pw123456"})
    return conn.execute("SELECT id FROM users WHERE username='me'").fetchone()["id"]


def test_settings_routes_require_session(client):
    assert client.get("/api/coach/settings").status_code == 401
    assert client.put("/api/coach/settings", json={}).status_code == 401
    assert client.post("/api/coach/settings/test", json={}).status_code == 401


def test_settings_unconfigured(client, conn):
    _login(client, conn)
    body = client.get("/api/coach/settings").json()
    assert body == {"provider": None, "api_url": None, "model": None,
                    "configured": False}


def test_put_settings_never_echoes_key(client, conn):
    _login(client, conn)
    response = client.put("/api/coach/settings", json={
        "provider": "anthropic", "api_url": "https://api.anthropic.com",
        "model": "claude-opus-5", "api_key": "sk-secret"})
    assert response.status_code == 200
    assert "sk-secret" not in response.text
    body = client.get("/api/coach/settings").json()
    assert body["configured"] is True
    assert "sk-secret" not in json.dumps(body)


def test_put_without_key_keeps_stored_key(client, conn):
    uid = _login(client, conn)
    client.put("/api/coach/settings", json={
        "provider": "anthropic", "api_url": "https://a", "model": "m",
        "api_key": "sk-1"})
    client.put("/api/coach/settings", json={
        "provider": "anthropic", "api_url": "https://b", "model": "m"})
    stored = coach.stored_coach_settings(conn, uid)
    assert stored["api_key"] == "sk-1"
    assert stored["api_url"] == "https://b"


def test_settings_rejects_unknown_provider(client, conn):
    _login(client, conn)
    response = client.put("/api/coach/settings", json={
        "provider": "skynet", "api_url": "https://x", "model": "m"})
    assert response.status_code == 422


def test_test_connection_ok_and_error(client, conn, monkeypatch):
    _login(client, conn)

    monkeypatch.setattr(llm, "chat",
                        lambda *a, **k: llm.LLMReply(text="OK", stop="end"))
    response = client.post("/api/coach/settings/test", json={
        "provider": "local", "api_url": "http://x/v1", "model": "m"})
    assert response.json() == {"ok": True, "error": None}

    def boom(*a, **k):
        raise llm.LLMError("401: bad key")

    monkeypatch.setattr(llm, "chat", boom)
    response = client.post("/api/coach/settings/test", json={
        "provider": "local", "api_url": "http://x/v1", "model": "m"})
    assert response.json() == {"ok": False, "error": "401: bad key"}


def test_test_connection_uses_stored_key_when_omitted(client, conn, monkeypatch):
    _login(client, conn)
    client.put("/api/coach/settings", json={
        "provider": "anthropic", "api_url": "https://a", "model": "m",
        "api_key": "sk-stored"})
    seen = {}

    def fake_chat(config, *a, **k):
        seen["key"] = config.api_key
        return llm.LLMReply(text="OK", stop="end")

    monkeypatch.setattr(llm, "chat", fake_chat)
    client.post("/api/coach/settings/test", json={
        "provider": "anthropic", "api_url": "https://a", "model": "m"})
    assert seen["key"] == "sk-stored"


def test_test_connection_does_not_save(client, conn, monkeypatch):
    uid = _login(client, conn)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: llm.LLMReply(text="OK", stop="end"))
    client.post("/api/coach/settings/test", json={
        "provider": "anthropic", "api_url": "https://a", "model": "m",
        "api_key": "sk-test"})
    assert coach.stored_coach_settings(conn, uid) is None
