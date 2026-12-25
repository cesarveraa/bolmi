# app/main.py
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.routes import auth as auth_routes
from app.routes import health as health_routes


def create_app() -> FastAPI:
    logger = logging.getLogger("bolmi_identity")

    try:
        from bolmi_commons.logging import setup_logging
        from bolmi_commons.telemetry import setup_telemetry
        from app.core.db import engine

        setup_logging("bolmi_identify_service", settings.environment, settings.log_level)
        setup_telemetry(
            service_name="bolmi_identify_service",
            environment=settings.environment,
            sqlalchemy_engine=engine,
        )
    except Exception as exc:  # pragma: no cover - defensive boot
        logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
        logger.warning("observability_setup_failed error=%s", exc)

    docs_url = "/docs"
    redoc_url = "/redoc"
    if settings.environment.lower() in {"staging", "production"} and settings.disable_docs_in_prod:
        docs_url = None
        redoc_url = None

    app = FastAPI(
        title="Bolmi Identity Service",
        version="1.0.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
        description="""
Servicio de identidad y autenticacion para la plataforma Bolmi.

Gestiona:
- Registro de conductores.
- Login y emision de tokens JWT.
- Endpoint para obtener el usuario autenticado (`/auth/me`).

Este servicio esta pensado para desplegarse como microservicio
independiente y ser consumido por las apps moviles y el dashboard.
""",
    )

    if settings.backend_cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[str(origin) for origin in settings.backend_cors_origins],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.include_router(health_routes.router)
    app.include_router(auth_routes.router)

    @app.exception_handler(SQLAlchemyError)
    async def sqlalchemy_exception_handler(request: Request, exc: SQLAlchemyError):
        logger.exception(
            "SQLAlchemyError handling %s %s",
            request.method,
            request.url.path,
            exc_info=exc,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Error de base de datos"},
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception):
        logger.exception(
            "Unhandled exception handling %s %s",
            request.method,
            request.url.path,
            exc_info=exc,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Error interno del servidor"},
        )

    return app


app = create_app()
