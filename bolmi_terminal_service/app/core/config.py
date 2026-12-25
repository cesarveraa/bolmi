from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from bolmi_commons.config import CommonSettings


SERVICE_ENV_FILE = str(Path(__file__).resolve().parents[2] / ".env")
DEFAULT_CORS_ORIGINS = (
    "https://terminal.example.com",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
)


class Settings(CommonSettings):
    model_config = SettingsConfigDict(env_file=SERVICE_ENV_FILE, extra="ignore")

    AUTO_CREATE_SCHEMA: bool = Field(default=True)

    @property
    def effective_cors_origins(self) -> List[str]:
        merged: List[str] = []
        for origin in [*DEFAULT_CORS_ORIGINS, *self.BACKEND_CORS_ORIGINS]:
            normalized = str(origin).strip().rstrip("/")
            if normalized and normalized not in merged:
                merged.append(normalized)
        return merged


@lru_cache
def get_settings() -> Settings:
    return Settings()
