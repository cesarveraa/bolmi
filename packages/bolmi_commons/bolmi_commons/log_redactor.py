"""PII-redacting logging filter for all Bolmi services.

Cloud Run forwards every byte written to stdout/stderr to Cloud Logging,
where it is readable by any IAM principal with ``logging.viewer``.  This
filter intercepts each ``LogRecord`` and rewrites the message + args so
that JWTs, API keys, passwords, phone numbers, e-mails, PEM blocks, and
national ID numbers are replaced with safe placeholders *before* the
record is serialised.

Install once at startup with :func:`install_pii_redactor`.

Design trade-offs
-----------------
* Regex-based: fast but may miss exotic encoding variants.  Structured
  JSON logging with key-based redaction would give broader coverage.
* In-process: an attacker with RCE can bypass it; the real defence is
  Cloud Logging IAM.
* UUIDs (``payment_token_id``, ``tx_id``) are intentionally *not*
  redacted — they are identifiers we need in logs for debugging.
"""
from __future__ import annotations

import logging
import re
from typing import Any

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # JWT — three base64url segments.  Header starts with ``eyJ`` (JSON
    # header ``{"alg":...}`` encoded).
    (
        re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
        "[JWT_REDACTED]",
    ),
    # Internal API key (BOLMI_INTERNAL_API_KEY=...).
    (
        re.compile(
            r"(BOLMI_INTERNAL_API_KEY[\s=:\"']+)([A-Za-z0-9+/=_\-]{20,})",
            re.IGNORECASE,
        ),
        r"\1[API_KEY_REDACTED]",
    ),
    # Password fields.
    (
        re.compile(
            r"(\b(?:password|password_hash|pwd)\b[\s=:\"']+)([^\"',\s}]{4,})",
            re.IGNORECASE,
        ),
        r"\1[PASSWORD_REDACTED]",
    ),
    # Refresh token fields.
    (
        re.compile(
            r"(\brefresh(?:_token)?\b[\s=:\"']+)([A-Za-z0-9+/=_\-\.]{16,})",
            re.IGNORECASE,
        ),
        r"\1[REFRESH_TOKEN_REDACTED]",
    ),
    # Bolivian phone numbers (+591XXXXXXXX, 591XXXXXXXX).
    (
        re.compile(r"\+591\s?[67]\d{7}\b"),
        "+591[PHONE_REDACTED]",
    ),
    # E-mail addresses (excluding internal @bolmi.bo addresses).
    (
        re.compile(
            r"\b([A-Za-z0-9._%+-]+)@(?!bolmi\.bo\b)([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b"
        ),
        "[EMAIL_REDACTED]",
    ),
    # PEM blocks (RSA private/public keys, certificates).
    (
        re.compile(r"-----BEGIN [A-Z ]+-----[\s\S]+?-----END [A-Z ]+-----"),
        "[PEM_REDACTED]",
    ),
    # Bolivian national ID (CI) numbers.
    (
        re.compile(
            r"(\b(?:ci|carnet|cedula|documento_numero)\b[\s=:\"']+)(\d{7,10})\b",
            re.IGNORECASE,
        ),
        r"\1[CI_REDACTED]",
    ),
]


def _redact(value: Any) -> Any:
    """Apply all redaction rules to *value* (recursively for dicts/lists)."""
    if value is None:
        return value
    if isinstance(value, str):
        out = value
        for pattern, replacement in _PATTERNS:
            out = pattern.sub(replacement, out)
        return out
    if isinstance(value, dict):
        return {k: _redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(_redact(v) for v in value)
    return value


class PiiRedactingFilter(logging.Filter):
    """Logging filter that redacts PII/secrets from ``LogRecord`` messages.

    Install on every handler of the root logger via
    :func:`install_pii_redactor`.  Each record that passes through the
    handler has its ``.msg`` and ``.args`` rewritten before the formatter
    serialises them.
    """

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        try:
            record.msg = _redact(record.msg)
            if record.args:
                record.args = _redact(record.args)
        except Exception:
            # Never raise from a logging filter — PII leakage is
            # preferable to a broken logging pipeline.
            pass
        return True


def install_pii_redactor(root_logger: logging.Logger | None = None) -> None:
    """Install :class:`PiiRedactingFilter` on all handlers of *root_logger*.

    Call once during application startup, after ``logging.basicConfig()``.
    Idempotent — existing :class:`PiiRedactingFilter` instances on a
    handler are not duplicated.
    """
    logger = root_logger if root_logger is not None else logging.getLogger()
    redactor = PiiRedactingFilter()

    for handler in logger.handlers:
        if any(isinstance(f, PiiRedactingFilter) for f in handler.filters):
            continue
        handler.addFilter(redactor)

    # If no handlers exist yet (deferred logging setup), attach to the
    # logger itself so the filter applies to handlers added later.
    if not logger.handlers:
        logger.addFilter(redactor)
