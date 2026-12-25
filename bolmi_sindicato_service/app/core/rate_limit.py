from __future__ import annotations

from fastapi import Depends, Request

from bolmi_commons.rate_limit import RateLimit, SlidingWindowRateLimiter

from app.core.config import get_settings

settings = get_settings()
limiter = SlidingWindowRateLimiter()


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(rule: RateLimit):
    def _dep(request: Request):
        if not settings.RATE_LIMIT_ENABLED:
            return
        key = f"{_client_ip(request)}:{request.url.path}"
        limiter.hit(key, rule.limit, rule.window_seconds)

    return Depends(_dep)
