import os
from fastapi import FastAPI
from contextlib import asynccontextmanager
import logging

from app.core.config import settings
from app.api.endpoints.enroll import router as enroll_router
from app.api.endpoints.renew import router as renew_router
from app.api.endpoints.recovery import router as recovery_router
from app.api.endpoints.internal import router as internal_router

from app.services.ca_service import CAService

# Observability — best-effort; never breaks boot.
_environment = os.environ.get("ENVIRONMENT", "development")
try:
    from bolmi_commons.logging import setup_logging
    from bolmi_commons.telemetry import setup_telemetry
    from app.core.db import engine

    setup_logging("bolmi_cert_service", _environment, os.environ.get("LOG_LEVEL", "INFO"))
    setup_telemetry(
        service_name="bolmi_cert_service",
        environment=_environment,
        sqlalchemy_engine=engine,
    )
except Exception as _exc:
    logging.basicConfig()
    logging.getLogger("bolmi_cert").warning("observability_setup_failed error=%s", _exc)

logger = logging.getLogger("cert_service")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Cargar y validar CA intermedia (key/cert match)
    # Si falla, arroja RuntimeError y FastAPI aborta el arranque.
    CAService.load_ca()
    CAService.load_ca()
    logger.info("CA intermedia cargada y validada exitosamente.")

    yield


app = FastAPI(
    title=settings.app_name, 
    version=settings.version,
    lifespan=lifespan
)

app.include_router(enroll_router, prefix="/cert", tags=["enrollment"])
app.include_router(renew_router, prefix="/cert", tags=["renewal"])
app.include_router(recovery_router, prefix="/cert", tags=["recovery"])
app.include_router(internal_router, prefix="/internal", tags=["internal s2s"])

@app.get("/health")
def health_check():
    return {"status": "ok", "service": "cert_service"}
