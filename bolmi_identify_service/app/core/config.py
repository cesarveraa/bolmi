# app/core/config.py
from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_ENV_FILE = str(Path(__file__).resolve().parents[2] / ".env")


class Settings(BaseSettings):
    environment: str = "development"
    port: int = Field(8080, validation_alias="PORT")

    # ✅ acepta DATABASE_URL como env var
    database_url: str = Field(..., validation_alias="DATABASE_URL")

    db_sslmode: str | None = None

    jwt_private_key_pem: str = Field(..., validation_alias="JWT_PRIVATE_KEY_PEM")
    jwt_public_key_pem: str = Field(..., validation_alias="JWT_PUBLIC_KEY_PEM")
    jwt_algorithm: str = Field("RS256", validation_alias="JWT_ALGORITHM")
    internal_api_key: str = Field(..., validation_alias="BOLMI_INTERNAL_API_KEY")
    access_token_expire_minutes: int = Field(60, validation_alias="ACCESS_TOKEN_EXPIRE_MINUTES")

    refresh_token_expire_days: int = Field(30, validation_alias="REFRESH_TOKEN_EXPIRE_DAYS")
    login_rate_limit_per_minute: int = Field(10, validation_alias="LOGIN_RATE_LIMIT_PER_MINUTE")
    # OTP send: limita SMS por teléfono. 3/min cubre el flujo legítimo
    # (1 envío + 1-2 reintentos por timeout) y corta abuso/coste SMS.
    otp_send_rate_limit_per_minute: int = Field(3, validation_alias="OTP_SEND_RATE_LIMIT_PER_MINUTE")
    # OTP verify: anti brute-force del código de 6 dígitos (1M combinaciones).
    # 5/min por teléfono ≈ 300/hora; a esa tasa, romper el código requiere
    # ~55 horas continuas — basta para que el usuario o el alerting reaccione.
    otp_verify_rate_limit_per_minute: int = Field(5, validation_alias="OTP_VERIFY_RATE_LIMIT_PER_MINUTE")
    # Registro público (cliente/conductor): 10/hora por IP frena scripts
    # de creación masiva sin molestar a redes compartidas legítimas.
    register_rate_limit_per_hour: int = Field(10, validation_alias="REGISTER_RATE_LIMIT_PER_HOUR")
    # Device register: requiere token autenticado y se llama 1-2 veces por
    # dispositivo en su vida — 10/hora por usuario es holgado.
    device_register_rate_limit_per_hour: int = Field(10, validation_alias="DEVICE_REGISTER_RATE_LIMIT_PER_HOUR")
    # PII encryption key — same key as ENCRYPTION_KEY used by bolmi_commons.encryption.
    # Must match the key in usuarios_service to read/write persona.ci and persona.telefono.
    encryption_key: str | None = Field(None, validation_alias="ENCRYPTION_KEY")

    disable_docs_in_prod: bool = Field(True, validation_alias="DISABLE_DOCS_IN_PROD")
    log_level: str = Field("INFO", validation_alias="LOG_LEVEL")

    backend_cors_origins: list[str] = Field(
        default_factory=list, validation_alias="BACKEND_CORS_ORIGINS"
    )

    @field_validator("backend_cors_origins", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: str | list[str] | None) -> list[str]:
        if v is None:
            return []
        if isinstance(v, str):
            v = v.strip()
            if v == "":
                return []
            if v == "*":
                return ["*"]
            if v.startswith("["):
                try:
                    return json.loads(v)
                except json.JSONDecodeError:
                    return []
            return [u.strip() for u in v.split(",") if u.strip()]
        return v

    model_config = SettingsConfigDict(
        env_file=os.environ.get("ENV_FILE", DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()
