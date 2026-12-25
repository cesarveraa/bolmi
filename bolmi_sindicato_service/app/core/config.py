from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from bolmi_commons.config import CommonSettings


SERVICE_ENV_FILE = str(Path(__file__).resolve().parents[2] / ".env")


class Settings(CommonSettings):
    model_config = SettingsConfigDict(env_file=SERVICE_ENV_FILE, extra="ignore")

    SUPERADMIN_ROLES: List[str] = Field(default_factory=lambda: ["SUPER_ADMIN", "ADMIN_GLOBAL"])

    RATE_LIMIT_ENABLED: bool = Field(default=True)
    RATE_LIMIT_DEFAULT_PER_MINUTE: int = Field(default=120)
    RATE_LIMIT_WRITE_PER_MINUTE: int = Field(default=30)


@lru_cache
def get_settings() -> Settings:
    return Settings()
