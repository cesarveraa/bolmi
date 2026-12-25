from __future__ import annotations

from fastapi import Request

from bolmi_commons.rate_limit import SlidingWindowRateLimiter

from app.core.config import get_settings

settings = get_settings()
_limiter = SlidingWindowRateLimiter()


def rate_limit(request: Request):
    if not settings.RATE_LIMIT_ENABLED:
        return

    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (
        request.client.host if request.client else "unknown"
    )
    key = f"{ip}:{request.url.path}"
    _limiter.hit(key, settings.RATE_LIMIT_REQUESTS, settings.RATE_LIMIT_WINDOW_SECONDS)
