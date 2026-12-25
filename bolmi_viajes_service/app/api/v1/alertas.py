"""HU-026 — Endpoints de alertas de desvío de ruta.

`GET /api/v1/alertas/desvios` listado scoped por sindicato del principal,
con filtros básicos por estado, ruta, conductor y rango de fechas.

`POST /api/v1/alertas/desvios/{id}/ack` marca una alerta como reconocida.
"""

from __future__ import annotations

from datetime import datetime, date
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, get_current_principal, require_roles
from app.models.models import (
    DesvioAlerta,
    Ruta,
    UsuarioSindicato,
    Vehiculo,
)

router = APIRouter(prefix="/alertas", tags=["alertas"])

READ_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]
ADMIN_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]


class DesvioAlertaOut(BaseModel):
    id: int
    viaje_id: int
    ruta_vivo_id: int
    ruta_id: int
    ruta_nombre: Optional[str] = None
    usuario_sindicato_id: int
    vehiculo_id: Optional[int] = None
    matricula: Optional[str] = None
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    direccion: Optional[str] = None
    distancia_metros: Optional[float] = None
    umbral_metros: Optional[float] = None
    estado: str
    detectado_en: datetime
    reconocido_en: Optional[datetime] = None
    reconocido_por: Optional[int] = None
    nota: Optional[str] = None

    class Config:
        from_attributes = True


class DesvioAlertaAckIn(BaseModel):
    nota: Optional[str] = Field(default=None, max_length=500)
    estado: Optional[str] = Field(
        default="RECONOCIDA",
        description="Nuevo estado: RECONOCIDA o RESUELTA",
    )


def _row_to_out(row: tuple) -> DesvioAlertaOut:
    alerta, ruta_nombre, matricula = row
    base = DesvioAlertaOut.model_validate(alerta).dict()
    base["ruta_nombre"] = ruta_nombre
    base["matricula"] = matricula
    return DesvioAlertaOut(**base)


@router.get(
    "/desvios",
    response_model=List[DesvioAlertaOut],
    dependencies=[Depends(require_roles(READ_ROLES))],
)
def list_desvios(
    estado: Optional[str] = Query(default=None, description="ABIERTA / RECONOCIDA / RESUELTA"),
    viaje_id: Optional[int] = None,
    ruta_id: Optional[int] = None,
    conductor_usid: Optional[int] = Query(default=None, description="usuario_sindicato_id del conductor"),
    desde: Optional[date] = Query(default=None, description="Fecha mínima (YYYY-MM-DD)"),
    hasta: Optional[date] = Query(default=None, description="Fecha máxima (YYYY-MM-DD)"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    """Devuelve las alertas de desvío del sindicato del principal."""
    try:
        q = (
            db.query(DesvioAlerta, Ruta.nombre, Vehiculo.matricula)
            .join(UsuarioSindicato, UsuarioSindicato.id == DesvioAlerta.usuario_sindicato_id)
            .outerjoin(Ruta, Ruta.id == DesvioAlerta.ruta_id)
            .outerjoin(Vehiculo, Vehiculo.id == DesvioAlerta.vehiculo_id)
            .filter(UsuarioSindicato.sindicato_id == principal.sindicato_id)
        )
    except Exception:
        # Tabla aún no creada — degradar honestamente devolviendo lista vacía.
        return []

    if principal.role == "CONDUCTOR":
        q = q.filter(DesvioAlerta.usuario_sindicato_id == principal.usuario_sindicato_id)

    if estado:
        q = q.filter(DesvioAlerta.estado == estado.upper())
    if viaje_id is not None:
        q = q.filter(DesvioAlerta.viaje_id == viaje_id)
    if ruta_id is not None:
        q = q.filter(DesvioAlerta.ruta_id == ruta_id)
    if conductor_usid is not None and principal.role in ADMIN_ROLES:
        q = q.filter(DesvioAlerta.usuario_sindicato_id == conductor_usid)
    if desde:
        q = q.filter(DesvioAlerta.detectado_en >= datetime.combine(desde, datetime.min.time()))
    if hasta:
        q = q.filter(DesvioAlerta.detectado_en <= datetime.combine(hasta, datetime.max.time()))

    try:
        rows = q.order_by(desc(DesvioAlerta.detectado_en)).limit(limit).all()
    except Exception:
        return []

    return [_row_to_out(r) for r in rows]


@router.post(
    "/desvios/{alerta_id:int}/ack",
    response_model=DesvioAlertaOut,
    dependencies=[Depends(require_roles(ADMIN_ROLES))],
)
def acknowledge_desvio(
    alerta_id: int,
    payload: DesvioAlertaAckIn = Body(default=DesvioAlertaAckIn()),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    """Marca una alerta como RECONOCIDA o RESUELTA. Sólo admin del sindicato."""
    alerta = db.query(DesvioAlerta).filter(DesvioAlerta.id == alerta_id).first()
    if not alerta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alerta no encontrada")

    us = (
        db.query(UsuarioSindicato)
        .filter(UsuarioSindicato.id == alerta.usuario_sindicato_id)
        .first()
    )
    if not us or us.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Alerta fuera de tu sindicato")

    nuevo_estado = (payload.estado or "RECONOCIDA").upper()
    if nuevo_estado not in {"RECONOCIDA", "RESUELTA"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="estado debe ser RECONOCIDA o RESUELTA",
        )

    alerta.estado = nuevo_estado
    alerta.reconocido_en = datetime.utcnow()
    alerta.reconocido_por = principal.usuario_sindicato_id
    if payload.nota is not None:
        alerta.nota = payload.nota.strip() or None

    db.commit()
    db.refresh(alerta)

    ruta = db.query(Ruta).filter(Ruta.id == alerta.ruta_id).first() if alerta.ruta_id else None
    vehiculo = (
        db.query(Vehiculo).filter(Vehiculo.id == alerta.vehiculo_id).first()
        if alerta.vehiculo_id
        else None
    )
    return _row_to_out((alerta, ruta.nombre if ruta else None, vehiculo.matricula if vehiculo else None))
