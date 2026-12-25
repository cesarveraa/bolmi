from __future__ import annotations

import logging

from fastapi import Depends, FastAPI, Response, status as fa_status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.db import get_db

_health_logger = logging.getLogger("pagos_health")

# Tablas que el rail de pagos asume vivas para considerar el servicio
# "ready". Si alguna falta, /ready devuelve 503 — útil para que Cloud
# Run no enrute tráfico a una instancia con DB a medias (migración en
# curso, replica out-of-sync, etc.).
_REQUIRED_TABLES = (
    "billetera",
    "movimiento_billetera",
    "payment_token",
    "payment_token_redemption",
    "usuario",
    "usuario_sindicato",
)


def _find_missing_tables(bind, table_names: tuple[str, ...]) -> list[str]:
    # Usamos SQLAlchemy `inspect` sobre el bind (engine o connection)
    # para que la lista de tablas se obtenga de forma dialect-agnostic
    # (Postgres en prod, SQLite en tests).
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())
    return [name for name in table_names if name not in existing]


def create_app() -> FastAPI:
    settings = get_settings()

    try:
        from bolmi_commons.logging import setup_logging
        from bolmi_commons.telemetry import setup_telemetry
        from app.core.db import engine

        setup_logging("bolmi_pagos_service", settings.ENVIRONMENT, settings.LOG_LEVEL)
        setup_telemetry(
            service_name="bolmi_pagos_service",
            environment=settings.ENVIRONMENT,
            sqlalchemy_engine=engine,
        )
    except Exception as exc:  # pragma: no cover - defensive boot
        logging.basicConfig(level=logging.INFO)
        _health_logger.warning("observability_setup_failed error=%s", exc)

    app = FastAPI(
        title="Bolmi Pagos Service",
        version="1.0.0",
        openapi_url=f"{settings.API_V1_STR}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    if settings.BACKEND_CORS_ORIGINS:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.BACKEND_CORS_ORIGINS,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.get("/health", summary="Liveness probe")
    def health() -> dict:
        # Liveness: solo confirma que el proceso responde. NO toca DB
        # para evitar que un blip de Cloud SQL tire la instancia (el
        # ChecksFailedThreshold default de Cloud Run mata el contenedor
        # tras 3 fallos, y un /health que pingea DB lo hace frágil).
        return {"status": "ok", "service": "bolmi_pagos_service"}

    @app.get("/ready", summary="Readiness probe")
    def ready(response: Response, db: Session = Depends(get_db)) -> dict:
        # Readiness: SÍ toca DB. Si Cloud SQL está caído o el schema
        # quedó a medias, devolvemos 503 → Cloud Run saca esta
        # instancia del pool hasta que el ping vuelva OK. Tradeoff: una
        # llamada extra por instancia/min, ~5-20ms cada una; aceptable.
        #
        # Usamos `Depends(get_db)` (no la engine global) para respetar
        # `dependency_overrides[get_db]` en tests — sino el endpoint
        # apuntaría a un engine separado del que crea las tablas el
        # conftest, y siempre veríamos missing_required_tables.
        try:
            db.execute(text("SELECT 1"))
            missing = _find_missing_tables(db.get_bind(), _REQUIRED_TABLES)
            if missing:
                response.status_code = fa_status.HTTP_503_SERVICE_UNAVAILABLE
                return {
                    "status": "not_ready",
                    "database": "reachable",
                    "missing_required_tables": missing,
                }
            response.status_code = fa_status.HTTP_200_OK
            return {"status": "ready", "database": "reachable"}
        except Exception:
            _health_logger.exception("Readiness probe failed")
            response.status_code = fa_status.HTTP_503_SERVICE_UNAVAILABLE
            return {"status": "not_ready", "database": "unreachable"}

    app.include_router(api_router, prefix=settings.API_V1_STR)
    return app


app = create_app()
