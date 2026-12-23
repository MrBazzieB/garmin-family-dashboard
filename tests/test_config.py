from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from garmin_dashboard.config import Settings, load_settings


def test_defaults_when_no_config_file(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_DATA_DIR", str(tmp_path / "data"))
    settings = load_settings(config_path=tmp_path / "missing.yaml")
    assert settings.port == 8123
    assert settings.sync_hour == 7
    assert settings.backfill_days == 365
    # The server may be reachable by strangers; letting them in is a choice.
    assert settings.allow_registration == "invite"
    assert settings.secure_cookies is False


def test_yaml_values_override_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_DATA_DIR", str(tmp_path / "data"))
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump({"port": 9001, "sync_hour": 5}))
    settings = load_settings(config_path=config_path)
    assert settings.port == 9001
    assert settings.sync_hour == 5
    assert settings.backfill_days == 365


def test_derived_paths_live_under_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GARMIN_DATA_DIR", str(tmp_path / "data"))
    settings = load_settings(config_path=tmp_path / "missing.yaml")
    assert settings.db_path == Path(tmp_path / "data" / "garmin.db")
    assert settings.tokens_dir == Path(tmp_path / "data" / "tokens")
    assert settings.session_secret_path == Path(tmp_path / "data" / "session_secret")


def test_intraday_retention_defaults_to_seven_days(tmp_path, monkeypatch):
    # 7, not the design doc's original 90 — user decision 2026-07-30: two-person
    # household, nobody looks at minute-level detail older than a week, and the
    # smaller window keeps backfill cost and DB size down.
    monkeypatch.setenv("GARMIN_DATA_DIR", str(tmp_path / "data"))
    settings = load_settings(config_path=tmp_path / "missing.yaml")
    assert settings.intraday_retention_days == 7


def test_llm_seed_fields_default_none():
    s = Settings()
    assert s.llm_provider is None
    assert s.llm_api_url is None
    assert s.llm_model is None
    assert s.llm_api_key is None


def test_llm_seed_fields_load_from_yaml(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("llm_provider: local\nllm_api_url: http://localhost:8081/v1\n")
    s = load_settings(p)
    assert s.llm_provider == "local"
    assert s.llm_api_url == "http://localhost:8081/v1"


def test_llm_thinking_defaults_off_and_rejects_unknown_values(tmp_path):
    """Only "disabled" exists; a typo must fail at startup rather than be
    sent to the provider as an unknown request field."""
    assert Settings().llm_thinking is None
    p = tmp_path / "config.yaml"
    p.write_text("llm_thinking: disabled\n")
    assert load_settings(p).llm_thinking == "disabled"
    p.write_text("llm_thinking: off\n")
    with pytest.raises(ValidationError, match="llm_thinking"):
        load_settings(p)


def test_unknown_llm_provider_fails_at_load(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("llm_provider: bogus\n")
    with pytest.raises(ValidationError, match="llm_provider"):
        load_settings(p)
