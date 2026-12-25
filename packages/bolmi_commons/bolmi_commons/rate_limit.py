"""In-memory rate limiters for Bolmi services.

WARNING: these limiters are per-process.  On Cloud Run with multiple
instances each instance maintains its own counter, so the effective limit
is ``configured_limit × instance_count``.  For production-grade limiting
use Redis (Memorystore) as the backing store.  These implementations
remain useful for development and single-instance deployments.

Exported classes
----------------
SlidingWindowRateLimiter
    Simple sliding-window limiter used as a FastAPI dependency.
    Call ``limiter.hit(key, limit, window_seconds)`` — raises HTTP 429
    on excess.

RateLimitMiddleware
    ASGI middleware for blanket per-IP / per-path rate limiting.
    Distinguishes READ (GET/HEAD/OPTIONS) and WRITE (POST/PUT/…) requests.

RateLimit / RateRule
    Config dataclasses used by the middleware and dependency.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Deque, DefaultDict, Dict, Tuple

from fastapi import HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.status import HTTP_429_TOO_MANY_REQUESTS


# ---------------------------------------------------------------------------
# Config dataclasses
# ---------------------------------------------------------------------------


@dataclass
class RateLimit:
    """Simple rule: *limit* requests per *window_seconds* window."""

    limit: int
    window_seconds: int = 60


@dataclass
class RateRule:
    """Alias for :class:`RateLimit` — kept for back-compat with ``usuarios``."""

    limit: int
    window_seconds: int = 60


# ---------------------------------------------------------------------------
# SlidingWindowRateLimiter
# ---------------------------------------------------------------------------


@dataclass
class SlidingWindowRateLimiter:
    """Sliding-window rate limiter backed by an in-memory deque per key.

    Usage as a FastAPI dependency::

        limiter = SlidingWindowRateLimiter()

        @router.post("/login")
        def login(request: Request):
            limiter.hit(request.client.host, limit=10, window_seconds=60)
            ...
    """

    store: DefaultDict[str, Deque[float]] = field(
        default_factory=lambda: defaultdict(deque)
    )

    def hit(self, key: str, limit: int, window_seconds: int) -> None:
        """Record a hit for *key*; raise HTTP 429 if the limit is exceeded."""
        now = time.time()
        q = self.store[key]

        cutoff = now - window_seconds
        while q and q[0] < cutoff:
            q.popleft()

        if len(q) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Demasiados intentos. Intenta nuevamente en unos segundos.",
            )

        q.append(now)


# ---------------------------------------------------------------------------
# RateLimitMiddleware
# ---------------------------------------------------------------------------


@dataclass
class _Bucket:
    reset_at: float
    count: int


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP / per-path ASGI middleware with separate READ / WRITE limits.

    Paths starting with ``/docs``, ``/openapi``, ``/redoc``, or
    ``/health`` are exempted from limiting.

    Parameters
    ----------
    default_per_minute:
        Limit for GET / HEAD / OPTIONS requests.
    write_per_minute:
        Limit for POST / PUT / PATCH / DELETE requests.
    window_seconds:
        Window size (defaults to 60 s).
    """

    def __init__(
        self,
        app,
        default_per_minute: int = 120,
        write_per_minute: int = 30,
        window_seconds: int = 60,
    ):
        super().__init__(app)
        self.window_seconds = window_seconds
        self.default_per_minute = default_per_minute
        self.write_per_minute = write_per_minute

        self._lock = threading.Lock()
        self._buckets: Dict[Tuple[str, str, str], _Bucket] = {}
        self._last_gc = time.time()
        self._gc_every = max(5, window_seconds)

    def _kind(self, request: Request) -> str:
        return "write" if request.method.upper() in ("POST", "PUT", "PATCH", "DELETE") else "read"

    def _limit_for(self, kind: str) -> int:
        return self.write_per_minute if kind == "write" else self.default_per_minute

    def _maybe_gc(self, now: float) -> None:
        if now - self._last_gc < self._gc_every:
            return
        expired = [k for k, b in self._buckets.items() if b.reset_at <= now]
        for k in expired:
            self._buckets.pop(k, None)
        self._last_gc = now

    _EXEMPT_PREFIXES = ("/docs", "/openapi", "/redoc", "/health")

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if any(path.startswith(p) for p in self._EXEMPT_PREFIXES):
            return await call_next(request)

        now = time.time()
        ip = _client_ip(request)
        kind = self._kind(request)
        limit = self._limit_for(kind)
        key = (ip, path, kind)

        with self._lock:
            self._maybe_gc(now)
            bucket = self._buckets.get(key)
            if bucket is None or bucket.reset_at <= now:
                bucket = _Bucket(reset_at=now + self.window_seconds, count=0)
                self._buckets[key] = bucket

            if bucket.count >= limit:
                retry_after = max(0, int(bucket.reset_at - now))
                return JSONResponse(
                    status_code=HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "detail": "Rate limit exceeded",
                        "limit": limit,
                        "window_seconds": self.window_seconds,
                        "retry_after_seconds": retry_after,
                    },
                    headers={"Retry-After": str(retry_after)},
                )

            bucket.count += 1

        return await call_next(request)
