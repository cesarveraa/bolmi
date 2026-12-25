from __future__ import annotations

import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.api.v1.sindicatos import router as sindicatos_router

def create_app() -> FastAPI:
    settings = get_settings()

    try:
        from bolmi_commons.logging import setup_logging
        from bolmi_commons.telemetry import setup_telemetry
        from app.core.db import engine

        setup_logging("bolmi_sindicato_service", settings.ENVIRONMENT, settings.LOG_LEVEL)
        setup_telemetry(
            service_name="bolmi_sindicato_service",
            environment=settings.ENVIRONMENT,
            sqlalchemy_engine=engine,
        )
    except Exception as exc:
        logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
        logging.getLogger("bolmi_sindicato").warning("observability_setup_failed error=%s", exc)

    docs_url = "/docs"
    redoc_url = "/redoc"
    if settings.ENVIRONMENT.lower() in {"staging", "production"} and settings.DISABLE_DOCS_IN_PROD:
        docs_url = None
        redoc_url = None

    app = FastAPI(
        title="Bolmi Sindicato Service (Private)",
        version="2.0.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
    )

    if settings.BACKEND_CORS_ORIGINS:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.BACKEND_CORS_ORIGINS,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.include_router(sindicatos_router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/")
    def root():
        return {"service": "sindicato", "status": "running"}

    return app


app = create_app()
