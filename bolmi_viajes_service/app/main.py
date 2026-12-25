from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.rate_limit import RateLimitMiddleware
from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


def create_app() -> FastAPI:
    settings = get_settings()

    try:
        from bolmi_commons.logging import setup_logging
        from bolmi_commons.telemetry import setup_telemetry
        from app.core.db import engine

        setup_logging("bolmi_viajes_service", settings.ENVIRONMENT, settings.LOG_LEVEL)
        setup_telemetry(
            service_name="bolmi_viajes_service",
            environment=settings.ENVIRONMENT,
            sqlalchemy_engine=engine,
        )
    except Exception as exc:
        logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
        logging.getLogger("bolmi_viajes").warning("observability_setup_failed error=%s", exc)

    docs_url = "/docs"
    redoc_url = "/redoc"
    openapi_url = "/openapi.json"
    if settings.ENVIRONMENT.lower() in {"staging", "production"} and settings.DISABLE_DOCS_IN_PROD:
        docs_url = None
        redoc_url = None
        openapi_url = None

    app = FastAPI(
        title="Bolmi Viajes Service",
        version="2.0.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )

    # CORS
    if settings.BACKEND_CORS_ORIGINS:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.BACKEND_CORS_ORIGINS,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # Rate limiting
    app.add_middleware(
    RateLimitMiddleware,
    default_per_minute=settings.RATE_LIMIT_DEFAULT_PER_MINUTE,
    write_per_minute=settings.RATE_LIMIT_WRITE_PER_MINUTE,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
    )

    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.include_router(api_router)
    return app


app = create_app()
