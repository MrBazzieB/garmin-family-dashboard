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
