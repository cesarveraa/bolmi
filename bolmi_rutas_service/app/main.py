from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routes.health import router as health_router
from app.routes.rutas import router as rutas_router
from app.routes.esquinas import router as esquinas_router
from app.routes.recorrido import router as recorrido_router


def create_app() -> FastAPI:
    settings = get_settings()

    try:
        from bolmi_commons.logging import setup_logging
        from bolmi_commons.telemetry import setup_telemetry
        from app.core.db import engine

        setup_logging("bolmi_rutas_service", settings.ENVIRONMENT, settings.LOG_LEVEL)
        setup_telemetry(
            service_name="bolmi_rutas_service",
            environment=settings.ENVIRONMENT,
            sqlalchemy_engine=engine,
        )
    except Exception as exc:
        logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
        logging.getLogger("bolmi_rutas").warning("observability_setup_failed error=%s", exc)

    docs_url = "/docs"
    redoc_url = "/redoc"
    openapi_url = "/openapi.json"
    if settings.ENVIRONMENT.lower() in {"staging", "production"} and settings.DISABLE_DOCS_IN_PROD:
        docs_url = None
        redoc_url = None
        openapi_url = None

    app = FastAPI(
        title="Bolmi Rutas Service",
        version="1.0.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
    )

    # CORS
    if settings.BACKEND_CORS_ORIGINS:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[str(o) for o in settings.BACKEND_CORS_ORIGINS],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # Routers
    app.include_router(health_router)
    app.include_router(rutas_router, prefix="/api/v1")
    app.include_router(esquinas_router, prefix="/api/v1")
    app.include_router(recorrido_router, prefix="/api/v1")

    return app


app = create_app()
