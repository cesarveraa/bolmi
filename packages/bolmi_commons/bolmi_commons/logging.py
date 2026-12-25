"""Structured logging setup shared across all Bolmi FastAPI services.

Usage
-----
    from bolmi_commons.logging import setup_logging

    setup_logging(
        service_name="bolmi_rutas_service",
        environment=settings.ENVIRONMENT,
        log_level=settings.LOG_LEVEL,
    )

In production/staging the handler emits JSON that Cloud Logging auto-parses.
In development it emits plain-text lines.

The ``_OtelContextFilter`` injects ``trace_id`` / ``span_id`` from the active
OpenTelemetry span into every ``LogRecord`` so they appear in both formatters.
"""
from __future__ import annotations

import json
import logging
import time
class _OtelContextFilter(logging.Filter):
    """Inject OTel trace_id and span_id into each LogRecord.

    A no-op if opentelemetry is not installed or there is no active span.
    """

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        try:
            from opentelemetry import trace

            span = trace.get_current_span()
            ctx = span.get_span_context()
            if ctx and ctx.is_valid:
                record.trace_id = format(ctx.trace_id, "032x")
                record.span_id = format(ctx.span_id, "016x")
                record.trace_sampled = ctx.trace_flags.sampled
            else:
                record.trace_id = "0" * 32
                record.span_id = "0" * 16
                record.trace_sampled = False
        except Exception:  # pragma: no cover
            record.trace_id = "0" * 32
            record.span_id = "0" * 16
            record.trace_sampled = False
        return True


class _JsonFormatter(logging.Formatter):
    """Emit each log record as a single JSON line.

    Field names follow the Cloud Logging structured-log spec so GCP auto-maps
    ``severity``, ``message``, and trace context without a parser rule.
    """

    def __init__(self, service_name: str, project_id: str = "") -> None:
        super().__init__()
        self._service = service_name
        self._project_id = project_id

    def format(self, record: logging.LogRecord) -> str:
        record.getMessage()  # Ensure exc_text is populated
        payload: dict = {
            "severity": record.levelname,
            "message": record.getMessage(),
            "service": self._service,
            "logger": record.name,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "trace_id": getattr(record, "trace_id", "0" * 32),
            "span_id": getattr(record, "span_id", "0" * 16),
        }
        # Cloud Logging structured trace fields
        trace_id: str = payload["trace_id"]
        if self._project_id and trace_id != "0" * 32:
            payload["logging.googleapis.com/trace"] = (
                f"projects/{self._project_id}/traces/{trace_id}"
            )
        if payload["span_id"] != "0" * 16:
            payload["logging.googleapis.com/spanId"] = payload["span_id"]
            payload["logging.googleapis.com/traceSampled"] = getattr(
                record, "trace_sampled", False
            )
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


_PLAIN_FMT = "%(asctime)s %(levelname)s [%(trace_id)s] %(name)s %(message)s"
_PLAIN_DATE_FMT = "%Y-%m-%dT%H:%M:%S"

_setup_done: bool = False


def setup_logging(
    service_name: str,
    environment: str,
    log_level: str = "INFO",
    project_id: str = "",
) -> None:
    """Configure root logger for a Bolmi service.

    Call once at startup (idempotent — subsequent calls are no-ops).

    Parameters
    ----------
    service_name:
        Human-readable name, e.g. ``"bolmi_rutas_service"``.
    environment:
        Value of the ``ENVIRONMENT`` setting (``"development"`` | ``"staging"`` | ``"production"``).
    log_level:
        String level name (default ``"INFO"``).
    project_id:
        GCP project ID — when set, populates ``logging.googleapis.com/trace`` with
        the full qualified trace path.  Optional; omit for local dev.
    """
    global _setup_done
    if _setup_done:
        return

    level = getattr(logging, log_level.upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(level)

    otel_filter = _OtelContextFilter()

    if environment.lower() in ("production", "staging"):
        formatter: logging.Formatter = _JsonFormatter(
            service_name=service_name, project_id=project_id
        )
    else:
        formatter = logging.Formatter(fmt=_PLAIN_FMT, datefmt=_PLAIN_DATE_FMT)

    if root.handlers:
        for handler in root.handlers:
            handler.setFormatter(formatter)
            if not any(isinstance(f, _OtelContextFilter) for f in handler.filters):
                handler.addFilter(otel_filter)
    else:
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        handler.addFilter(otel_filter)
        root.addHandler(handler)

    # Install PII redactor — must happen after handlers are configured
    try:
        from bolmi_commons.log_redactor import install_pii_redactor

        install_pii_redactor()
    except Exception as exc:  # pragma: no cover
        logging.getLogger(__name__).warning(
            "pii_redactor_install_failed error=%s", exc
        )

    _setup_done = True
    logging.getLogger(__name__).info(
        "logging_configured service=%s environment=%s level=%s",
        service_name,
        environment,
        log_level,
    )


def reset_logging() -> None:
    """Reset the idempotency guard.  For use in tests only."""
    global _setup_done
    _setup_done = False
