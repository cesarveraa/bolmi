"""FastAPI dependency for verifying inbound S2S requests.

Drop-in replacement for per-service ``verify_internal_api_key`` functions.
Reads ``INTERNAL_AUTH_MODE`` from the environment:

* ``"both"`` (default): accept a valid OIDC Bearer token **or** a matching
  ``X-Bolmi-Internal-Key`` header.  Use during the transition period.
* ``"oidc-only"``: require a valid OIDC Bearer token; ignore API key header.
* ``"apikey-only"``: require ``X-Bolmi-Internal-Key``; ignore Bearer.

OIDC verification
-----------------
Verifies Google-signed OIDC tokens issued by the GCP metadata server:
1. Downloads Google's JWKS from ``https://www.googleapis.com/oauth2/v3/certs``
   (cached for 1 hour — Google rotates keys ~weekly).
2. Selects the JWK whose ``kid`` matches the token header.
3. Decodes/verifies the token with ``python-jose``.
4. Checks issuer is ``accounts.google.com`` or ``https://accounts.google.com``.
5. If ``SERVICE_URL`` is set: verifies the ``aud`` claim matches this service.
6. If ``INTERNAL_ALLOWED_SERVICE_ACCOUNTS`` is set (comma-separated list of
   service-account emails): verifies the caller's ``email`` claim is in the list.

Usage
-----
    from bolmi_commons.auth.internal_server import make_internal_auth_dependency

    _verify_internal = make_internal_auth_dependency()

    @router.post("/internal/endpoint")
    def my_endpoint(authorized: bool = Depends(_verify_internal)):
        ...
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import time
import urllib.request
from typing import Optional

from fastapi import Header, HTTPException

_logger = logging.getLogger(__name__)

_GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
_jwks_data: Optional[dict] = None
_jwks_fetched_at: float = 0.0
_JWKS_TTL = 3600.0  # seconds


def _get_google_jwks() -> dict:
    global _jwks_data, _jwks_fetched_at
    now = time.monotonic()
    if _jwks_data and (now - _jwks_fetched_at) < _JWKS_TTL:
        return _jwks_data
    with urllib.request.urlopen(_GOOGLE_CERTS_URL, timeout=10) as resp:
        _jwks_data = json.loads(resp.read())
    _jwks_fetched_at = now
    _logger.debug("google_jwks_refreshed")
    return _jwks_data  # type: ignore[return-value]


def _verify_google_oidc(
    token: str,
    audience: Optional[str],
) -> dict:
    """Decode and verify a Google OIDC token; raise ValueError on failure."""
    try:
        from jose import jwt as jose_jwt
    except ImportError as exc:  # pragma: no cover
        raise ValueError("python-jose not installed") from exc

    # Select the JWK matching the token's kid
    header = jose_jwt.get_unverified_header(token)
    kid = header.get("kid")
    jwks = _get_google_jwks()
    all_keys = jwks.get("keys", [])
    matching = [k for k in all_keys if k.get("kid") == kid] if kid else all_keys

    if not matching:
        raise ValueError(f"No JWK found for kid={kid!r}")

    decode_opts: dict = {}
    if not audience:
        decode_opts["options"] = {"verify_aud": False}

    last_exc: Optional[Exception] = None
    for key_data in matching:
        try:
            claims = jose_jwt.decode(
                token,
                key_data,
                algorithms=["RS256"],
                audience=audience,
                **decode_opts,
            )
            iss = claims.get("iss", "")
            if iss not in ("accounts.google.com", "https://accounts.google.com"):
                raise ValueError(f"Unexpected issuer: {iss!r}")
            return claims
        except Exception as exc:
            last_exc = exc

    raise ValueError(f"OIDC token invalid: {last_exc}") from last_exc


def _get_expected_apikey() -> Optional[str]:
    return os.environ.get("BOLMI_INTERNAL_API_KEY") or os.environ.get("INTERNAL_API_KEY")


def _get_allowed_service_accounts() -> list[str]:
    raw = os.environ.get("INTERNAL_ALLOWED_SERVICE_ACCOUNTS", "")
    return [sa.strip() for sa in raw.split(",") if sa.strip()]


def make_internal_auth_dependency(
    expected_apikey: Optional[str] = None,
):
    """Return a FastAPI dependency that authenticates inbound S2S requests.

    The dependency reads ``INTERNAL_AUTH_MODE`` and ``SERVICE_URL`` at
    *call time* so they can be changed via env vars without restarting.

    Parameters
    ----------
    expected_apikey:
        The expected value of the ``X-Bolmi-Internal-Key`` header.
        When ``None`` (default) the value is read from the
        ``BOLMI_INTERNAL_API_KEY`` or ``INTERNAL_API_KEY`` environment
        variables at call time.  Pass ``settings.internal_api_key`` here
        to keep using the service's settings object rather than env vars.

    Returns ``True`` on success; raises ``HTTPException(401/403)`` on failure.

    Status codes:
    * 401 — no credentials supplied at all
    * 403 — credentials supplied but wrong / rejected
    """

    async def _verify(
        authorization: Optional[str] = Header(None),
        x_bolmi_internal_key: Optional[str] = Header(None),
    ) -> bool:
        mode = os.environ.get("INTERNAL_AUTH_MODE", "both").lower()
        service_url = os.environ.get("SERVICE_URL", "").strip() or None

        oidc_ok = False
        apikey_ok = False
        any_cred_attempted = bool(authorization or x_bolmi_internal_key)

        # ── OIDC check ────────────────────────────────────────────────────────
        if mode in ("oidc-only", "both") and authorization:
            if authorization.startswith("Bearer "):
                bearer = authorization[7:]
                try:
                    claims = _verify_google_oidc(bearer, audience=service_url)
                    allowed = _get_allowed_service_accounts()
                    if allowed:
                        caller_email = claims.get("email", "")
                        if caller_email in allowed:
                            oidc_ok = True
                        else:
                            _logger.warning(
                                "oidc_caller_not_allowed email=%s", caller_email
                            )
                    else:
                        oidc_ok = True

                    if oidc_ok:
                        _logger.debug(
                            "oidc_auth_ok sub=%s email=%s",
                            claims.get("sub"),
                            claims.get("email"),
                        )
                except Exception as exc:
                    _logger.warning("oidc_token_invalid error=%s", exc)

        # ── API key check ──────────────────────────────────────────────────────
        if mode in ("apikey-only", "both") and x_bolmi_internal_key:
            effective_key = expected_apikey or _get_expected_apikey()
            if effective_key:
                try:
                    apikey_ok = secrets.compare_digest(
                        x_bolmi_internal_key.encode("utf-8"),
                        effective_key.encode("utf-8"),
                    )
                except Exception:  # pragma: no cover
                    pass

        # ── Outcome ────────────────────────────────────────────────────────────
        if mode == "oidc-only" and not oidc_ok:
            status = 403 if any_cred_attempted else 401
            _logger.warning("s2s_auth_denied mode=oidc-only status=%d", status)
            raise HTTPException(
                status_code=status,
                detail="Valid OIDC Bearer token required",
            )
        if mode == "apikey-only" and not apikey_ok:
            status = 403 if any_cred_attempted else 401
            _logger.warning("s2s_auth_denied mode=apikey-only status=%d", status)
            raise HTTPException(
                status_code=status,
                detail="Valid X-Bolmi-Internal-Key header required",
            )
        if mode == "both" and not (oidc_ok or apikey_ok):
            status = 403 if any_cred_attempted else 401
            _logger.warning("s2s_auth_denied mode=both status=%d", status)
            raise HTTPException(
                status_code=status,
                detail="S2S authentication required (OIDC or API key)",
            )

        return True

    return _verify
