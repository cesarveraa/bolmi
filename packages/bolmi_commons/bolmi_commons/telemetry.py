"""OpenTelemetry setup shared across all Bolmi FastAPI services.

Responsibilities
----------------
1. Configure a global ``TracerProvider`` with a ``Resource`` that names
   the service (visible in Cloud Trace).
2. Choose a span exporter:
   * OTLP gRPC if ``OTEL_EXPORTER_OTLP_ENDPOINT`` is set (Cloud Run +
     Cloud Trace via OpenTelemetry Collector sidecar or GCP Telemetry API).
   * No export otherwise — zero overhead in local dev.
3. Auto-instrument FastAPI and SQLAlchemy so every HTTP request and DB
   query generates spans without touching per-endpoint code.

Call ``setup_telemetry(...)`` once from ``main.py`` — it is idempotent.

Use ``annotate_span_with_tx(tx_id)`` in payment/redemption endpoints to
correlate end-to-end payment BLE traces via ``bolmi.tx_id``.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Optional

_logger = logging.getLogger(__name__)
_initialized = False


def setup_telemetry(
    *,
    service_name: str,
    environment: str,
    sqlalchemy_engine: Any = None,
) -> None:
    """Initialize the global tracer provider and auto-instrumentation.

    Safe to call multiple times — subsequent calls are no-ops.

    Parameters
    ----------
    service_name:
        Human-readable name shown in Cloud Trace (e.g. ``"bolmi_pagos_service"``).
    environment:
        Value of ``ENVIRONMENT`` setting (``"development"`` | ``"production"``).
    sqlalchemy_engine:
        If provided, SQLAlchemy queries on this engine appear as child spans.
    """
    global _initialized
    if _initialized:
        return

    try:
        from opentelemetry import trace
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:  # pragma: no cover - optional dependency group
        _logger.warning(
            "opentelemetry packages not installed; telemetry disabled. "
            "Install bolmi-commons[telemetry] to enable tracing."
        )
        _initialized = True
        return

    resource = Resource.create(
        {
            "service.name": service_name,
            "service.namespace": "bolmi",
            "deployment.environment": environment,
            # GIT_COMMIT_SHA is injected by CI; "unknown" is acceptable fallback.
            "service.version": os.environ.get("GIT_COMMIT_SHA", "unknown"),
        }
    )

    provider = TracerProvider(resource=resource)
    otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()

    if otlp_endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                OTLPSpanExporter,
            )

            exporter = OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True)
            provider.add_span_processor(BatchSpanProcessor(exporter))
            _logger.info(
                "telemetry_otlp_exporter_configured endpoint=%s", otlp_endpoint
            )
        except Exception as exc:  # pragma: no cover
            _logger.warning(
                "telemetry_otlp_exporter_failed endpoint=%s error=%s",
                otlp_endpoint,
                exc,
            )

    trace.set_tracer_provider(provider)

    FastAPIInstrumentor().instrument()

    if sqlalchemy_engine is not None:
        SQLAlchemyInstrumentor().instrument(engine=sqlalchemy_engine)

    _initialized = True
    _logger.info(
        "telemetry_initialized service=%s environment=%s otlp_endpoint=%s",
        service_name,
        environment,
        otlp_endpoint or "none",
    )


def annotate_span_with_tx(tx_id: Optional[str]) -> None:
    """Annotate the active span with ``bolmi.tx_id`` for cross-process correlation.

    Call from a payment/redemption endpoint that receives ``tx_id`` in the
    request body.  Filtering Cloud Trace by ``bolmi.tx_id=<value>`` then
    shows all spans (client → backend → DB) for the same BLE payment.

    A no-op if telemetry is not initialised or there is no active span.
    """
    if not tx_id:
        return

    try:
        from opentelemetry import trace

        span = trace.get_current_span()
        if span is None:
            return
        span.set_attribute("bolmi.tx_id", str(tx_id))
    except Exception:
        # Never let a telemetry failure surface to the caller.
        pass
