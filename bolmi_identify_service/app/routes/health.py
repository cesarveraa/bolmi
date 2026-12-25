import logging

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.core.db import engine

router = APIRouter(tags=["health"])
logger = logging.getLogger("health_routes")

REQUIRED_TABLES = (
    "persona",
    "rol",
    "usuario",
    "usuario_sindicato",
    "dispositivo",
    "sesion",
)

OPTIONAL_TABLES = (
    "perfil_pasajero",
    "otp_challenge",
)


def _find_missing_tables(conn, table_names: tuple[str, ...]) -> list[str]:
    missing: list[str] = []
    for table_name in table_names:
        exists = conn.execute(
            text("SELECT to_regclass(:relation_name)"),
            {"relation_name": f"public.{table_name}"},
        ).scalar()
        if exists is None:
            missing.append(table_name)
    return missing


@router.get("/health", summary="Liveness probe")
async def health():
    return {"status": "ok"}


@router.get("/ready", summary="Readiness probe")
async def ready(response: Response):
    """Readiness = DB reachable and auth schema minimally available."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            missing_required = _find_missing_tables(conn, REQUIRED_TABLES)
            missing_optional = _find_missing_tables(conn, OPTIONAL_TABLES)

        if missing_required:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return {
                "status": "not_ready",
                "database": "reachable",
                "missing_required_tables": missing_required,
                "missing_optional_tables": missing_optional,
            }

        response.status_code = status.HTTP_200_OK
        return {
            "status": "ready",
            "database": "reachable",
            "missing_optional_tables": missing_optional,
        }
    except Exception:
        logger.exception("Readiness probe failed")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not_ready", "database": "unreachable"}
