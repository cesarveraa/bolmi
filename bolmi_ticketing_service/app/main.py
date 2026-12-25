from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.billing import router as billing_router
from app.api.v1.cajas import router as cajas_router
from app.api.v1.comercio import router as comercio_router
from app.api.v1.historial import router as historial_router
from app.api.v1.liquidaciones import router as liquidaciones_router
from app.api.v1.ordenes import router as ordenes_router
from app.api.v1.parqueos import router as parking_router
from app.api.v1.tarifas import router as tarifas_router
from app.api.v1.ticket_sales import router as ticket_sales_router
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()

    try:
        from bolmi_commons.logging import setup_logging
        from bolmi_commons.telemetry import setup_telemetry
        from app.core.db import engine

        setup_logging("bolmi_ticketing_service", settings.ENVIRONMENT, settings.LOG_LEVEL)
        setup_telemetry(
            service_name="bolmi_ticketing_service",
            environment=settings.ENVIRONMENT,
            sqlalchemy_engine=engine,
        )
    except Exception as exc:
        logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
        logging.getLogger("bolmi_ticketing").warning("observability_setup_failed error=%s", exc)

    docs_url = "/docs"
    redoc_url = "/redoc"
    if settings.ENVIRONMENT.lower() in {"staging", "production"} and settings.DISABLE_DOCS_IN_PROD:
        docs_url = None
        redoc_url = None

    app = FastAPI(
        title="Bolmi Ticketing Service (Private)",
        version="0.1.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
    )

    cors_origins = settings.effective_cors_origins
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Accept", "Origin"],
        )

    app.include_router(ordenes_router)
    app.include_router(cajas_router)
    app.include_router(historial_router)
    app.include_router(tarifas_router)
    app.include_router(ticket_sales_router)
    app.include_router(billing_router)
    app.include_router(parking_router)
    app.include_router(comercio_router)
    app.include_router(liquidaciones_router)

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "ticketing"}

    @app.get("/")
    def root():
        return {"service": "ticketing", "status": "running"}

    return app


app = create_app()
