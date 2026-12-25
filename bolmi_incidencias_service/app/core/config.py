from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from bolmi_commons.config import CommonSettings


SERVICE_ENV_FILE = str(Path(__file__).resolve().parents[2] / ".env")


class Settings(CommonSettings):
    model_config = SettingsConfigDict(env_file=SERVICE_ENV_FILE, case_sensitive=True, extra="ignore")

    RATE_LIMIT_ENABLED: bool = Field(default=True)
    RATE_LIMIT_REQUESTS: int = Field(default=120, description="Requests allowed per window")
    RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, description="Window size in seconds")


@lru_cache
def get_settings() -> Settings:
    return Settings()
