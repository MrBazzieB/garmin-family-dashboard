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
