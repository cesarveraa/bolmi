from __future__ import annotations

import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.models import ViajeIncidencia
from app.schemas.viajes import ViajeIncidenciaOut

router = APIRouter(tags=["incidencias"])

logger = logging.getLogger("bolmi_viajes.incidencias")


@router.get(
    "/incidencias",
    response_model=List[ViajeIncidenciaOut],
    summary="Listar incidencias globales",
)
def listar_incidencias_globales(
    limit: int = 50,
    db: Session = Depends(get_db),
):
    try:
        incidencias = (
            db.query(ViajeIncidencia)
            .order_by(ViajeIncidencia.reportado_en.desc())
            .limit(limit)
            .all()
        )
        return incidencias
    except SQLAlchemyError as e:
        logger.exception("Error listando incidencias globales")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al listar incidencias",
        ) from e
