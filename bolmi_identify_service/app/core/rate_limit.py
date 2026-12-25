# app/core/rate_limit.py
from bolmi_commons.rate_limit import SlidingWindowRateLimiter

limiter = SlidingWindowRateLimiter()

__all__ = ["SlidingWindowRateLimiter", "limiter"]
