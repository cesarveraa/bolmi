"""HU-007 — Registro de actividad del conductor.

El inicio/fin de turno equivale al ciclo del viaje (POST /viajes/start y
/viajes/{id}/finish). Este router registra los EVENTOS de actividad
durante el viaje: incidente, parada prolongada, cambio de ruta
autorizado, etc.

`POST /api/v1/viajes/{viaje_id}/actividad`  registra un evento.
`GET  /api/v1/viajes/{viaje_id}/actividad`  lista los eventos del viaje.

Las FKs ruta_id / usuario_sindicato_id / vehiculo_id se derivan SIEMPRE
del viaje en el servidor — nunca se confían del cliente (evita el bug
histórico de ruta_id NULL / usuario_sindicato_id incorrecto).
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, validator
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, get_current_principal, require_roles
from app.models.models import UsuarioSindicato, Viaje, ViajeActividad

router = APIRouter(prefix="/viajes", tags=["actividad-conductor"])

READ_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]
WRITE_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]
ADMIN_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]

ACTIVIDAD_TIPOS = {
    "INICIO_TURNO",
    "FIN_TURNO",
    "INCIDENTE",
    "PARADA_PROLONGADA",
    "CAMBIO_RUTA_AUTORIZADO",
    "OTRO",
}


class ActividadCreate(BaseModel):
    tipo: str
    subtipo: Optional[str] = Field(default=None, max_length=40)
    descripcion: Optional[str] = Field(default=None, max_length=500)
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    direccion: Optional[str] = Field(default=None, max_length=200)
    registrado_en: Optional[datetime] = None

    @validator("tipo")
    def _tipo_ok(cls, v):
        v = (v or "").strip().upper()
        if v not in ACTIVIDAD_TIPOS:
            raise ValueError(
                "tipo debe ser uno de: " + ", ".join(sorted(ACTIVIDAD_TIPOS))
            )
        return v

    @validator("subtipo", "descripcion", "direccion", pre=True)
    def _trim(cls, v):
        if v is None:
            return None
        s = str(v).strip()
        return s or None


class ActividadOut(BaseModel):
    id: int
    viaje_id: int
    ruta_id: int
    usuario_sindicato_id: int
    vehiculo_id: Optional[int] = None
    tipo: str
    subtipo: Optional[str] = None
    descripcion: Optional[str] = None
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    direccion: Optional[str] = None
    registrado_en: datetime
    origen: Optional[str] = None
    estado: Optional[str] = None

    class Config:
        from_attributes = True


def _get_viaje_scoped(db: Session, viaje_id: int, principal: Principal) -> Viaje:
    """Devuelve el viaje si pertenece al sindicato del principal (admin) o
    al propio conductor. Reproduce la regla de viajes.py."""
    v = db.query(Viaje).filter(Viaje.id == viaje_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    if principal.role in ADMIN_ROLES:
        us = (
            db.query(UsuarioSindicato)
            .filter(UsuarioSindicato.id == v.usuario_sindicato_id)
            .first()
        )
        if not us or us.sindicato_id != principal.sindicato_id:
            raise HTTPException(status_code=403, detail="Viaje fuera de tu sindicato")
        return v

    if v.usuario_sindicato_id != principal.usuario_sindicato_id:
        raise HTTPException(
            status_code=403, detail="No puedes acceder a viajes de otro conductor"
        )
    return v


@router.post(
    "/{viaje_id:int}/actividad",
    response_model=ActividadOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(WRITE_ROLES))],
)
def registrar_actividad(
    viaje_id: int,
    payload: ActividadCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    """Registra un evento de actividad ligado al viaje. ruta_id,
    usuario_sindicato_id y vehiculo_id se toman del viaje."""
    viaje = _get_viaje_scoped(db, viaje_id, principal)

    if (payload.latitud is None) != (payload.longitud is None):
        raise HTTPException(
            status_code=400, detail="latitud y longitud deben enviarse juntas"
        )

    actividad = ViajeActividad(
        viaje_id=viaje.id,
        ruta_id=viaje.ruta_id,
        usuario_sindicato_id=viaje.usuario_sindicato_id,
        vehiculo_id=viaje.vehiculo_id,
        tipo=payload.tipo,
        subtipo=payload.subtipo,
        descripcion=payload.descripcion,
        latitud=payload.latitud,
        longitud=payload.longitud,
        direccion=payload.direccion,
        registrado_en=payload.registrado_en or datetime.utcnow(),
        origen="APP_CONDUCTOR" if principal.role == "CONDUCTOR" else "BACKOFFICE",
        estado="REGISTRADO",
    )
    db.add(actividad)
    db.commit()
    db.refresh(actividad)
    return actividad


@router.get(
    "/{viaje_id:int}/actividad",
    response_model=List[ActividadOut],
    dependencies=[Depends(require_roles(READ_ROLES))],
)
def listar_actividad(
    viaje_id: int,
    tipo: Optional[str] = None,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    """Lista los eventos de actividad de un viaje (más recientes primero)."""
    viaje = _get_viaje_scoped(db, viaje_id, principal)

    q = db.query(ViajeActividad).filter(ViajeActividad.viaje_id == viaje.id)
    if tipo:
        q = q.filter(ViajeActividad.tipo == tipo.strip().upper())

    return q.order_by(
        desc(ViajeActividad.registrado_en), desc(ViajeActividad.id)
    ).all()
