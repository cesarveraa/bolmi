import logging
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_principal, Principal
from app.models.models import ViajeIncidencia
from app.schemas.incidencias import IncidenciaOut


router = APIRouter(tags=["incidencias"])
viaje_router = APIRouter(
    prefix="/viajes/{viaje_id}/incidencias"
)

logger = logging.getLogger("incidencias_routes")


# HU-007: la creación canónica de incidencias vive en viajes-service.
# viajes-service es el único que valida que el viaje exista, pertenezca
# al conductor autenticado y esté ACTIVO, y que deriva ruta_id /
# vehiculo_id / usuario_sindicato_id desde el viaje. El POST que vivía
# aquí ponía sindicato_id donde debía ir usuario_sindicato_id y no
# validaba el viaje — generaba registros corruptos.
# Mantenemos el path declarado y devolvemos 410 Gone para que cualquier
# cliente viejo que aún apunte aquí se entere y reapunte a viajes-service.
@viaje_router.post(
    "",
    status_code=status.HTTP_410_GONE,
    summary="DEPRECADO: usar viajes-service para crear incidencias"
)
def reportar_incidencia_deprecado(
    viaje_id: int = Path(..., description="ID del viaje"),
):
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail=(
            "Endpoint deprecado. Reporta incidencias en "
            "viajes-service: POST /api/v1/viajes/{viaje_id}/incidencias."
        ),
    )


@viaje_router.get(
    "",
    response_model=List[IncidenciaOut],
    summary="Listar incidencias de un viaje"
)
def listar_incidencias(
    viaje_id: int = Path(..., description="ID del viaje"),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db)
):
    try:
        incidencias = db.query(ViajeIncidencia).filter(
            ViajeIncidencia.viaje_id == viaje_id
        ).all()
        return incidencias
    except SQLAlchemyError as e:
        logger.exception("Error listando incidencias")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al listar incidencias"
        ) from e

@router.get(
    "/incidencias",
    response_model=List[IncidenciaOut],
    summary="Listar incidencias globales (ej. zonas de riesgo)"
)
def listar_incidencias_globales(
    limit: int = 50,
    db: Session = Depends(get_db)
):
    try:
        incidencias = db.query(ViajeIncidencia).order_by(
            ViajeIncidencia.reportado_en.desc()
        ).limit(limit).all()
        return incidencias
    except SQLAlchemyError as e:
        logger.exception("Error listando incidencias globales")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al listar incidencias"
        ) from e

router.include_router(viaje_router)
