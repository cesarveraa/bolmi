"""Shared security utilities for all Bolmi services.

This module provides the JWT decode pipeline and claim extraction helpers
that were previously duplicated (with diverging implementations) across
the 11 backend services.  Every service that verifies RS256 tokens now
calls the *same* code path, so a security fix propagates instantly.

Public API
----------
decode_jwt_token          Full JWT decode with optional HS256 legacy fallback.
normalize_public_key_pem  Normalize a PEM-encoded RSA public key.
_first_int / _first_str   Safe claim extraction helpers (kept with leading
                          underscore to signal they are low-level utilities).
bearer_scheme             Shared HTTPBearer instance (auto_error=False).
verify_password           bcrypt verification.
get_password_hash         bcrypt hash.
pwd_context               Underlying CryptContext (for advanced use).
"""
from __future__ import annotations

import logging
from typing import Optional, Sequence

from fastapi import HTTPException, status
from fastapi.security import HTTPBearer
from jose import JWTError, jwk, jwt
from jose.exceptions import JWKError
from passlib.context import CryptContext

_logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Shared bearer scheme (all services except identify use this)
# ---------------------------------------------------------------------------

bearer_scheme = HTTPBearer(auto_error=False)

# ---------------------------------------------------------------------------
# Password hashing (bcrypt)
# ---------------------------------------------------------------------------

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


# ---------------------------------------------------------------------------
# PEM key normalization
# ---------------------------------------------------------------------------

_PUBLIC_KEY_BEGIN = "-----BEGIN PUBLIC KEY-----"
_PUBLIC_KEY_END = "-----END PUBLIC KEY-----"
_RSA_PUBLIC_KEY_BEGIN = "-----BEGIN RSA PUBLIC KEY-----"
_RSA_PUBLIC_KEY_END = "-----END RSA PUBLIC KEY-----"


def _strip_wrapping_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1].strip()
    return value


def normalize_public_key_pem(raw_value: str) -> str:
    """Normalize an RSA public key PEM string.

    Handles common serialisation artefacts: escaped newlines (``\\n``),
    surrounding quotes, Windows line endings, and leading/trailing
    whitespace.  Returns the canonical PEM block with hard newlines.
    """
    value = _strip_wrapping_quotes(raw_value)
    value = value.replace("\\r\\n", "\n").replace("\\n", "\n")
    value = value.replace("\r\n", "\n").replace("\r", "\n").strip()

    marker_pairs = (
        (_PUBLIC_KEY_BEGIN, _PUBLIC_KEY_END),
        (_RSA_PUBLIC_KEY_BEGIN, _RSA_PUBLIC_KEY_END),
    )

    for begin_marker, end_marker in marker_pairs:
        if begin_marker not in value or end_marker not in value:
            continue

        start = value.index(begin_marker) + len(begin_marker)
        end = value.index(end_marker)
        if end <= start:
            break

        body = "".join(value[start:end].split())
        return f"{begin_marker}\n{body}\n{end_marker}"

    return value


# ---------------------------------------------------------------------------
# JWT decode
# ---------------------------------------------------------------------------


def decode_jwt_token(
    token: str,
    *,
    jwt_public_key_pem: Optional[str] = None,
    jwt_secret_key: Optional[str] = None,
    allow_legacy_hs256: bool = False,
    logger: Optional[logging.Logger] = None,
) -> dict:
    """Decode and verify a JWT token.

    Tries RS256 (public key) first.  If *allow_legacy_hs256* is True and
    *jwt_secret_key* is set, falls back to HS256 after RS256 fails — this
    covers the transition period while the legacy algorithm is being retired.

    Raises ``HTTPException(401)`` on verification failure and
    ``HTTPException(500)`` if no verifier key is configured or if the
    configured key is malformed.

    Parameters
    ----------
    token:
        Raw JWT string (without the ``Bearer `` prefix).
    jwt_public_key_pem:
        RS256 public key PEM string.  Normalized automatically via
        :func:`normalize_public_key_pem`.
    jwt_secret_key:
        HS256 secret key (only used when *allow_legacy_hs256* is ``True``).
    allow_legacy_hs256:
        Enable the HS256 fallback.  Should be ``False`` in production once
        all tokens have been rotated to RS256.
    logger:
        Optional logger for debug/warning messages.  Falls back to the
        module-level ``bolmi_commons.security`` logger.
    """
    log = logger or _logger
    verifiers: list[tuple[str, str]] = []
    verifier_config_error = False

    if jwt_public_key_pem:
        verifiers.append(("RS256", normalize_public_key_pem(jwt_public_key_pem)))

    if allow_legacy_hs256 and jwt_secret_key:
        verifiers.append(("HS256", jwt_secret_key))

    if not verifiers:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="JWT verifier not configured",
        )

    for algorithm, verifier in verifiers:
        try:
            jwk.construct(verifier, algorithm)
        except (JWKError, ValueError) as exc:
            log.error(
                "jwt_verifier_invalid algorithm=%s error=%s", algorithm, exc
            )
            verifier_config_error = True
            continue

        try:
            return jwt.decode(token, verifier, algorithms=[algorithm])
        except JWTError:
            continue

    if verifier_config_error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="JWT verifier invalid/malformed",
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid token",
    )


# ---------------------------------------------------------------------------
# Claim extraction helpers
# ---------------------------------------------------------------------------


def _first_present(payload: dict, keys: Sequence[str]):
    """Return the first non-None value found in *payload* for the given *keys*."""
    for key in keys:
        if key in payload and payload.get(key) is not None:
            return payload.get(key)
    return None


def _first_int(payload: dict, keys: Sequence[str]) -> Optional[int]:
    """Return the first claim that can be cast to ``int``, or ``None``."""
    for key in keys:
        value = payload.get(key)
        if value is None:
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def _first_str(payload: dict, keys: Sequence[str]) -> Optional[str]:
    """Return the first non-empty string claim, or ``None``."""
    for key in keys:
        value = payload.get(key)
        if value is None:
            continue
        try:
            normalized = str(value).strip()
            if normalized:
                return normalized
        except (TypeError, ValueError):
            continue
    return None
