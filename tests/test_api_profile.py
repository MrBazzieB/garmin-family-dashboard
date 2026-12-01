"""/api/coach/profile routes: read/edit need no LLM; generate needs a
configured coach; memories delete scoped; 404 bodies byte-identical."""

from datetime import timedelta

import pytest

from garmin_dashboard import llm, profile
from garmin_dashboard.api import deps
from tests.clock import TODAY
from tests.llm_fakes import ScriptedLLM, text

pytestmark = pytest.mark.usefixtures("pinned_today")


def _login(client, conn, username="me"):
    client.post(
        "/api/setup/account", json={"username": username, "password": "pw123456"}
    )
    return conn.execute(
        "SELECT id FROM users WHERE username = ?", (username,)
    ).fetchone()["id"]


def _use_llm(app, fake):
    """Route every LLM the app builds to `fake`; generation runs for real."""
    app.dependency_overrides[deps.llm_factory] = lambda: lambda config: fake


def _configure(client):
    client.put(
        "/api/coach/settings",
        json={"provider": "local", "api_url": "http://x/v1", "model": "m"},
    )


def _seed_activity(conn, uid):
    conn.execute(
        "INSERT INTO activities (user_id, activity_id, date, activity_type, name,"
        " duration_seconds, distance_m) VALUES (?, 'a1', ?,"
        " 'running', 'Easy run', 1800, 5000)",
        (uid, (TODAY - timedelta(days=3)).isoformat()),
    )


def test_profile_routes_require_session(client):
    assert client.get("/api/coach/profile").status_code == 401
    assert client.put("/api/coach/profile", json={"user_notes": "x"}).status_code == 401
    assert client.post("/api/coach/profile/generate").status_code == 401
    assert client.delete("/api/coach/profile/memories/1").status_code == 401


def test_get_profile_default_shape(client, conn):
    _login(client, conn)
    body = client.get("/api/coach/profile").json()
    assert body == {
        "ai_text": None,
        "ai_generated_at": None,
        "ai_model": None,
        "user_notes": None,
        "memories": [],
        "has_data": False,
    }


def test_get_profile_works_without_a_configured_coach(client, conn):
    """Reading/editing is the user's own data; only generate needs an LLM."""
    uid = _login(client, conn)
    profile.save_profile(conn, uid, user_notes="mine")
    assert client.get("/api/coach/profile").json()["user_notes"] == "mine"
    response = client.put("/api/coach/profile", json={"user_notes": "edited"})
    assert response.status_code == 200
    assert response.json()["user_notes"] == "edited"


def test_put_saves_each_field_independently(client, conn):
    _login(client, conn)
    client.put("/api/coach/profile", json={"ai_text": "## T\nruns"})
    body = client.put("/api/coach/profile", json={"user_notes": "notes"}).json()
    assert body["ai_text"] == "## T\nruns"
    assert body["user_notes"] == "notes"


def test_put_rejects_empty_body_unknown_keys_and_oversize(client, conn):
    _login(client, conn)
    assert client.put("/api/coach/profile", json={}).status_code == 422
    assert client.put("/api/coach/profile", json={"nope": 1}).status_code == 422
    assert (
        client.put(
            "/api/coach/profile", json={"ai_text": "a" * (profile.AI_TEXT_MAX + 1)}
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/coach/profile", json={"user_notes": "n" * (profile.NOTES_MAX + 1)}
        ).status_code
        == 422
    )


def test_generate_503_when_unconfigured(client, conn):
    uid = _login(client, conn)
    _seed_activity(conn, uid)
    response = client.post("/api/coach/profile/generate")
    assert response.status_code == 503


def test_generate_409_without_data(app, client, conn):
    _login(client, conn)
    _configure(client)
    _use_llm(app, ScriptedLLM(text("never")))
    response = client.post("/api/coach/profile/generate")
    assert response.status_code == 409
    assert "no synced data" in response.json()["detail"]


def test_generate_502_when_provider_down(app, client, conn):
    uid = _login(client, conn)
    _configure(client)
    _seed_activity(conn, uid)
    _use_llm(app, ScriptedLLM(llm.LLMError("connection failed", retryable=True)))
    response = client.post("/api/coach/profile/generate")
    assert response.status_code == 502
    assert "connection failed" in response.json()["detail"]
    assert client.get("/api/coach/profile").json()["ai_text"] is None


def test_generate_success_returns_profile(app, client, conn):
    uid = _login(client, conn)
    _configure(client)
    _seed_activity(conn, uid)
    _use_llm(app, ScriptedLLM(text("## Training pattern\nRuns.")))
    body = client.post("/api/coach/profile/generate").json()
    assert body["ok"] is True
    assert body["profile"]["ai_text"] == "## Training pattern\nRuns."
    assert body["profile"]["ai_model"] == "local/m"
    assert body["profile"]["ai_generated_at"] is not None
    assert body["profile"]["has_data"] is True


def test_generate_refusal_is_200_ok_false(app, client, conn):
    """A refusal is an expected outcome, not a transport error: the previous
    profile must survive untouched so the UI can show the model's own words."""
    uid = _login(client, conn)
    _configure(client)
    _seed_activity(conn, uid)
    profile.save_profile(conn, uid, ai_text="previous")
    _use_llm(app, ScriptedLLM(text("", "refusal")))
    response = client.post("/api/coach/profile/generate")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert "declined" in body["message"]
    assert body["profile"] is None
    assert client.get("/api/coach/profile").json()["ai_text"] == "previous"


def test_memories_listed_and_deleted(client, conn):
    uid = _login(client, conn)
    profile.add_memory(conn, uid, "Knee sore.")
    body = client.get("/api/coach/profile").json()
    assert [m["content"] for m in body["memories"]] == ["Knee sore."]
    memory_id = body["memories"][0]["id"]
    assert client.delete(f"/api/coach/profile/memories/{memory_id}").json() == {
        "ok": True
    }
    assert client.get("/api/coach/profile").json()["memories"] == []


def test_foreign_memory_404s_byte_identically(client, conn):
    """Existence of another user's memory must not be observable: a foreign id
    and a never-existed id return the exact same status and body."""
    uid = _login(client, conn)
    profile.add_memory(conn, uid, "mine")
    my_id = profile.list_memories(conn, uid)[0]["id"]
    client.post("/api/auth/logout")
    _login(client, conn, "other")
    foreign = client.delete(f"/api/coach/profile/memories/{my_id}")
    missing = client.delete("/api/coach/profile/memories/999999")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content
    # and the row survived
    assert [m["content"] for m in profile.list_memories(conn, uid)] == ["mine"]


def test_profile_is_per_user_over_the_api(client, conn):
    """The DB-level per-user scoping test exists already; this checks the same
    guarantee holds through the actual HTTP routes the frontend calls."""
    uid = _login(client, conn)
    profile.save_profile(conn, uid, ai_text="A-TEXT", user_notes="A-NOTES")
    profile.add_memory(conn, uid, "A-MEMORY")
    client.post("/api/auth/logout")
    _login(client, conn, "other")
    body = client.get("/api/coach/profile").json()
    assert body["ai_text"] is None
    assert body["user_notes"] is None
    assert body["memories"] == []
