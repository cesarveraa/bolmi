"""OIDC-based S2S caller-side helpers for Cloud Run service-to-service calls.

On GCP Cloud Run each service instance can ask the metadata server for an
OIDC identity token that proves "I am service account X calling audience Y".
The token is signed by Google and verifiable without a shared secret.

When NOT running on GCP (local dev, CI) the metadata server is unreachable and
``get_oidc_token`` returns ``None``; callers gracefully fall back to the API-key
header depending on ``INTERNAL_AUTH_MODE``.

Usage
-----
    from bolmi_commons.auth.internal_client import make_s2s_headers

    headers = make_s2s_headers(
        audience="https://bolmi-identify-xyz.run.app",
        apikey=settings.internal_api_key,
        extra={"enrollment-token": token},
    )
    requests.post(url, json=payload, headers=headers, timeout=10)
"""
from __future__ import annotations

import logging
import os
import time
import urllib.error
import urllib.request
from typing import Optional

_logger = logging.getLogger(__name__)

# audience → (token_str, expires_at_monotonic)
_token_cache: dict[str, tuple[str, float]] = {}

_METADATA_URL = (
    "http://metadata.google.internal/computeMetadata/v1/"
    "instance/service-accounts/default/identity"
)


def get_oidc_token(audience: str, timeout: float = 5.0) -> Optional[str]:
    """Fetch (or return cached) a GCP OIDC identity token for *audience*.

    Returns ``None`` when the metadata server is unreachable (local dev / CI).
    Tokens are cached for 55 minutes; GCP issues them with a 1-hour lifetime.
    """
    now = time.monotonic()
    cached = _token_cache.get(audience)
    if cached:
        token, expires_at = cached
        if now < expires_at:
            return token

    url = f"{_METADATA_URL}?audience={audience}"
    req = urllib.request.Request(url, headers={"Metadata-Flavor": "Google"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            token = resp.read().decode().strip()
        _token_cache[audience] = (token, now + 3300.0)  # cache ~55 min
        _logger.debug("oidc_token_acquired audience=%s", audience)
        return token
    except (urllib.error.URLError, OSError) as exc:
        _logger.debug(
            "oidc_token_fetch_skipped audience=%s reason=%s"
            " (expected outside GCP)",
            audience,
            exc,
        )
        return None
    except Exception as exc:  # pragma: no cover
        _logger.warning("oidc_token_fetch_error audience=%s error=%s", audience, exc)
        return None


def make_s2s_headers(
    audience: str,
    apikey: Optional[str] = None,
    extra: Optional[dict] = None,
) -> dict:
    """Build HTTP headers for an outbound S2S request.

    Behaviour depends on ``INTERNAL_AUTH_MODE`` env var:

    * ``"oidc-only"`` — sets ``Authorization: Bearer <oidc_token>`` only.
    * ``"apikey-only"`` — sets ``X-Bolmi-Internal-Key: <apikey>`` only.
    * ``"both"`` (default) — sets both headers so the callee can accept either.

    If ``get_oidc_token`` fails (off GCP) the Bearer header is simply omitted;
    in ``"both"`` mode the API key header still provides authentication.

    Parameters
    ----------
    audience:
        The Cloud Run service URL of the callee (used as OIDC token audience).
    apikey:
        The shared API key value (``BOLMI_INTERNAL_API_KEY``).  Required for
        ``"apikey-only"`` and ``"both"`` modes.
    extra:
        Additional headers to merge in (e.g. ``{"enrollment-token": "..."}``).
    """
    mode = os.environ.get("INTERNAL_AUTH_MODE", "both").lower()
    headers: dict[str, str] = {"Content-Type": "application/json"}

    if mode in ("oidc-only", "both"):
        token = get_oidc_token(audience)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        elif mode == "oidc-only":
            _logger.warning(
                "make_s2s_headers: oidc-only mode but no token available"
                " (metadata server unreachable?)"
            )

    if mode in ("apikey-only", "both") and apikey:
        headers["X-Bolmi-Internal-Key"] = apikey

    if extra:
        headers.update(extra)

    return headers
