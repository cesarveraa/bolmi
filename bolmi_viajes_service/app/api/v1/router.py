from fastapi import APIRouter

from app.api.v1.actividad import router as actividad_router
from app.api.v1.alertas import router as alertas_router
from app.api.v1.avisos import router as avisos_router
from app.api.v1.incidencias import router as incidencias_router
from app.api.v1.reportes import router as reportes_router
from app.api.v1.stats import router as stats_router
from app.api.v1.viajes import router as viajes_router


api_router = APIRouter(prefix="/api/v1")
# stats va antes que viajes para evitar que /viajes/{viaje_id:int} capture
# /viajes/stats. actividad también va antes de viajes por la misma razón
# (su ruta es /viajes/{id}/actividad, sin colisión real, pero por simetría).
api_router.include_router(stats_router)
api_router.include_router(actividad_router)
api_router.include_router(viajes_router)
api_router.include_router(alertas_router)
api_router.include_router(avisos_router)
api_router.include_router(reportes_router)
api_router.include_router(incidencias_router)
