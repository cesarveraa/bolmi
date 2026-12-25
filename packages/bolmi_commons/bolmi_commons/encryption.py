"""Fernet symmetric-encryption TypeDecorator for SQLAlchemy VARCHAR columns.

Reads ENCRYPTION_KEY from the environment at call time.  In production
(Cloud Run) the key is mounted as a Secret Manager env var.  In local dev:

    export ENCRYPTION_KEY=$(python -c \
        "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")

If ENCRYPTION_KEY is absent the value is stored and returned as plain text
so the service starts and tests pass without key configuration.  This
behaviour is intentional for development/CI; production deployments must
always set the var.

Encrypted storage size is ~120-160 chars for short strings — use VARCHAR(255)
for comfortable headroom.
"""
from __future__ import annotations

import os

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import String
from sqlalchemy.types import TypeDecorator


def _fernet() -> Fernet | None:
    key = os.environ.get("ENCRYPTION_KEY")
    if not key:
        return None
    try:
        return Fernet(key.encode())
    except Exception:
        return None


class FernetEncryptedType(TypeDecorator):
    """VARCHAR column with transparent Fernet AES-128-CBC encryption.

    On write  → encrypt plaintext → store URL-safe base64 token.
    On read   → decrypt token → return plaintext.
    Fallback  → if decryption fails (pre-encryption row) return raw value.
    No key    → pass-through (plain text stored/returned).
    """

    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        f = _fernet()
        if f:
            return f.encrypt(value.encode()).decode()
        return value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        f = _fernet()
        if f:
            try:
                return f.decrypt(value.encode()).decode()
            except (InvalidToken, Exception):
                return value  # plain-text fallback for pre-encryption rows
        return value
