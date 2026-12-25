"""
bolmi-commons — Shared utilities for all Bolmi backend services.

Modules
-------
security     JWT decode, PEM normalization, password hashing, claim helpers
config       CommonSettings base class and CORS origin parser
db           Engine / session factories (make_engine, make_session_factory, get_db_factory)
encryption   FernetEncryptedType SQLAlchemy TypeDecorator for PII columns (ci, telefono)
telemetry    OpenTelemetry setup (setup_telemetry, annotate_span_with_tx)
log_redactor PII-redacting logging filter (PiiRedactingFilter, install_pii_redactor)
logging      Structured logging setup (setup_logging) — JSON in prod, plain in dev
rate_limit   In-memory rate limiters (SlidingWindowRateLimiter, RateLimitMiddleware)
auth.internal_client  OIDC token fetch for S2S callers (make_s2s_headers)
auth.internal_server  FastAPI dependency for S2S callees (make_internal_auth_dependency)
"""

__version__ = "0.1.0"
