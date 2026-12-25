"""Tests for bolmi_commons.logging structured-logging module."""
from __future__ import annotations

import json
import logging

import pytest


@pytest.fixture(autouse=True)
def _reset_logging_state():
    """Reset the idempotency guard between tests."""
    from bolmi_commons.logging import reset_logging

    reset_logging()
    # Reset root logger state so each test starts clean
    root = logging.getLogger()
    root.handlers.clear()
    root.filters.clear()
    yield
    reset_logging()
    root.handlers.clear()
    root.filters.clear()


def test_import():
    from bolmi_commons.logging import setup_logging  # noqa: F401


def test_setup_logging_dev_does_not_raise():
    from bolmi_commons.logging import setup_logging

    setup_logging("test_service", "development", "DEBUG")
    # Second call must be idempotent
    setup_logging("test_service", "development", "DEBUG")


def test_setup_logging_prod_does_not_raise():
    from bolmi_commons.logging import setup_logging

    setup_logging("test_service", "production", "INFO")


def test_dev_handler_plain_format(caplog):
    from bolmi_commons.logging import setup_logging

    setup_logging("svc", "development", "DEBUG")
    with caplog.at_level(logging.INFO, logger="svc"):
        logging.getLogger("svc").info("hello world")
    assert any("hello world" in r.message for r in caplog.records)


def test_json_formatter_emits_valid_json():
    from bolmi_commons.logging import _JsonFormatter

    formatter = _JsonFormatter(service_name="test")
    record = logging.LogRecord(
        name="test", level=logging.INFO,
        pathname="", lineno=0, msg="test message", args=(), exc_info=None,
    )
    output = formatter.format(record)
    payload = json.loads(output)
    assert payload["message"] == "test message"
    assert payload["severity"] == "INFO"
    assert payload["service"] == "test"
    assert "trace_id" in payload
    assert "span_id" in payload


def test_otel_context_filter_no_otel_installed(monkeypatch):
    """Filter must not crash when opentelemetry is absent."""
    from bolmi_commons.logging import _OtelContextFilter
    import sys

    # Temporarily hide opentelemetry
    monkeypatch.setitem(sys.modules, "opentelemetry", None)
    f = _OtelContextFilter()
    record = logging.LogRecord(
        name="t", level=logging.INFO,
        pathname="", lineno=0, msg="x", args=(), exc_info=None,
    )
    result = f.filter(record)
    assert result is True
    assert record.trace_id == "0" * 32
    assert record.span_id == "0" * 16
