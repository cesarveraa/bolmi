from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from bolmi_commons.config import CommonSettings


SERVICE_ENV_FILE = str(Path(__file__).resolve().parents[2] / ".env")


class Settings(CommonSettings):
    model_config = SettingsConfigDict(env_file=SERVICE_ENV_FILE, case_sensitive=True, extra="ignore")

    API_V1_STR: str = Field(default="/api/v1")

    JWT_PRIVATE_KEY_PEM: Optional[str] = Field(default=None)

    PAYMENT_TOKEN_PRIVATE_KEY_PEM: Optional[str] = Field(default=None)
    PAYMENT_TOKEN_PUBLIC_KEY_PEM: Optional[str] = Field(default=None)
    PAYMENT_TOKEN_ISSUER: str = Field(default="bolmi-payments")
    PAYMENT_TOKEN_KEY_ID: str = Field(default="bolmi-payments-key-2026-v1")
    PAYMENT_TOKEN_TTL_SECONDS: int = Field(default=900)
    PAYMENT_TOKEN_MAX_TTL_SECONDS: int = Field(default=3600)

    DEFAULT_WALLET_BOOTSTRAP_CENTS: int = Field(default=5000)
    DEV_CREDIT_ENABLED: bool = Field(default=False)

    @property
    def identity_verification_key(self) -> str:
        key = self.JWT_PUBLIC_KEY_PEM or self.JWT_SECRET_KEY
        if not key:
            raise RuntimeError("JWT_PUBLIC_KEY_PEM or JWT_SECRET_KEY must be configured")
        return key

    @property
    def payment_public_key_pem(self) -> str:
        key = self.PAYMENT_TOKEN_PUBLIC_KEY_PEM or self.JWT_PUBLIC_KEY_PEM or self.JWT_SECRET_KEY
        if not key:
            raise RuntimeError("Payment token public key is not configured")
        return key

    @property
    def payment_private_key_pem(self) -> str:
        key = self.PAYMENT_TOKEN_PRIVATE_KEY_PEM or self.JWT_PRIVATE_KEY_PEM
        if not key:
            raise RuntimeError(
                "PAYMENT_TOKEN_PRIVATE_KEY_PEM or JWT_PRIVATE_KEY_PEM must be configured"
            )
        return key


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    return settings
