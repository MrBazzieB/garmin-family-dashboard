import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from garmin_dashboard import llm


class Settings(BaseModel):
    data_dir: Path = Field(default=Path("data"))
    port: int = 8123
    sync_hour: int = 7
    backfill_days: int = 365
    intraday_retention_days: int = 7
    allow_registration: bool = True
    # Mark the session cookie Secure; set when served over HTTPS (e.g. behind
    # a TLS-terminating proxy), or browsers will send it over plain HTTP too.
    secure_cookies: bool = False

    # Instance-wide LLM seed defaults; a user's saved coach settings win
    # unless coach_settings_locked is set.
    llm_provider: llm.Provider | None = None
    llm_api_url: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    # "disabled" adds DeepSeek's {"thinking": {"type": "disabled"}} to every
    # instance-LLM request; only openai_compatible/local endpoints read it.
    llm_thinking: Literal["disabled"] | None = None
    # When true, every user gets the instance LLM above; per-user coach
    # settings are ignored and can't be changed.
    coach_settings_locked: bool = False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "garmin.db"

    @property
    def tokens_dir(self) -> Path:
        return self.data_dir / "tokens"

    @property
    def session_secret_path(self) -> Path:
        return self.data_dir / "session_secret"


def load_settings(config_path: Path | None = None) -> Settings:
    data: dict = {}
    if config_path is None:
        env_data_dir = os.getenv("GARMIN_DATA_DIR", "data")
        config_path = Path(env_data_dir) / "config.yaml"
    if config_path.exists():
        loaded = yaml.safe_load(config_path.read_text()) or {}
        if not isinstance(loaded, dict):
            raise ValueError(f"{config_path} must contain a YAML mapping")
        data = loaded
    if "GARMIN_DATA_DIR" in os.environ:
        data["data_dir"] = os.environ["GARMIN_DATA_DIR"]
    return Settings(**data)
