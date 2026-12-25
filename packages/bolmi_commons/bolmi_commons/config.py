"""Shared settings base class for all Bolmi backend services.

Every service creates its own ``Settings(CommonSettings)`` subclass that
adds service-specific fields.  The base class covers the fields that exist
in every service (database, JWT verification, CORS, logging).

Usage
-----
    # app/core/config.py  (in each service)
    from functools import lru_cache
    from pathlib import Path

    from bolmi_commons.config import CommonSettings, parse_cors_origins

    class Settings(CommonSettings):
        # service-specific extras
        ENCRYPTION_KEY: Optional[str] = None

        model_config = SettingsConfigDict(
            env_file=str(Path(__file__).resolve().parents[2] / ".env"),
            extra="ignore",
        )

    @lru_cache
    def get_settings() -> Settings:
        return Settings()
"""
from __future__ import annotations

import json
from typing import List, Optional, Union

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def parse_cors_origins(value: Union[str, List, None]) -> List[str]:
    """Normalize CORS origins from an env var value.

    Accepts:
    * ``None`` / empty string → ``[]``
    * ``"*"`` → ``["*"]``
    * JSON-encoded list string → parsed list
    * Comma-separated string → split list
    * Already a list → returned as-is (items stripped and deduplicated)
    """
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip().rstrip("/") for item in value if str(item).strip()]
    if isinstance(value, str):
        v = value.strip()
        if not v:
            return []
        if v == "*":
            return ["*"]
        if v.startswith("["):
            try:
                parsed = json.loads(v)
                if isinstance(parsed, list):
                    return [str(item).strip().rstrip("/") for item in parsed if str(item).strip()]
            except json.JSONDecodeError:
                pass
        return [item.strip().rstrip("/") for item in v.split(",") if item.strip()]
    return []


class CommonSettings(BaseSettings):
    """Base settings shared by every Bolmi backend service.

    Subclass this in each service's ``app/core/config.py`` and add the
    service-specific fields.  Override ``model_config`` to point to the
    correct ``.env`` file and set ``case_sensitive`` as needed.
    """

    # Runtime environment
    ENVIRONMENT: str = Field(default="development")
    PORT: int = Field(default=8080)

    # Database
    DATABASE_URL: str = Field(
        default="postgresql+psycopg2://postgres:postgres@localhost:5432/bolmi"
    )
    DB_SSLMODE: str = Field(default="disable")

    # JWT verification — every service verifies tokens issued by identify.
    # RS256 is the production algorithm; HS256 is kept only as a temporary
    # legacy fallback while old tokens are rotated out.
    JWT_PUBLIC_KEY_PEM: Optional[str] = Field(default=None)
    JWT_SECRET_KEY: Optional[str] = Field(default=None)
    JWT_ALGORITHM: str = Field(default="RS256")
    ALLOW_LEGACY_HS256: bool = Field(default=False)

    # Auth behavior
    AUTH_STRICT_DB_CHECK: bool = Field(default=False)
    DISABLE_DOCS_IN_PROD: bool = Field(default=True)

    # Observability
    LOG_LEVEL: str = Field(default="INFO")

    # Internal S2S authentication mode.
    # "both"        — accept OIDC Bearer token OR X-Bolmi-Internal-Key (transition period)
    # "oidc-only"   — require OIDC Bearer token; reject API-key-only requests
    # "apikey-only" — require X-Bolmi-Internal-Key; ignore Bearer
    INTERNAL_AUTH_MODE: str = Field(default="both")

    # Comma-separated service-account emails allowed to call internal endpoints.
    # Empty string = skip email allowlist check (any valid Google OIDC token accepted).
    INTERNAL_ALLOWED_SERVICE_ACCOUNTS: str = Field(default="")

    # PII field encryption — Fernet key (URL-safe base64-encoded 32 bytes).
    # Required in production; absent → plain-text fallback for dev/CI.
    ENCRYPTION_KEY: Optional[str] = Field(default=None)

    # CORS — accepts JSON list string, comma-separated string, or list
    BACKEND_CORS_ORIGINS: List[str] = Field(default_factory=list)

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, v: object) -> List[str]:
        return parse_cors_origins(v)  # type: ignore[arg-type]

    # Default model_config: subclasses should override env_file.
    model_config = SettingsConfigDict(extra="ignore")
