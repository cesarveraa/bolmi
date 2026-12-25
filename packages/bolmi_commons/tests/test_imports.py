"""Smoke tests — verify bolmi_commons modules import without errors."""


def test_config_import():
    from bolmi_commons.config import CommonSettings  # noqa: F401


def test_db_import():
    from bolmi_commons.db import make_engine, make_session_factory  # noqa: F401


def test_security_import():
    from bolmi_commons.security import decode_jwt_token, bearer_scheme  # noqa: F401


def test_rate_limit_import():
    from bolmi_commons.rate_limit import SlidingWindowRateLimiter  # noqa: F401
