"""HU-014 — Reportes y sugerencias del pasajero.

`POST  /api/v1/reportes-sugerencias`        crea un reporte (pasajero).
`GET   /api/v1/reportes-sugerencias/me`     historial del pasajero.
`GET   /api/v1/reportes-sugerencias`        listado para staff (admin).
`PATCH /api/v1/reportes-sugerencias/{id}`   cambia el estado (admin).

El pasajero se identifica SIEMPRE desde el JWT (claim `sub`), nunca desde
el cuerpo del request.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, validator
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import (
    Principal,
    get_current_principal,
    get_token_user_id,
    require_roles,
)
from app.models.models import ReporteSugerencia, Ruta

router = APIRouter(prefix="/reportes-sugerencias", tags=["reportes-sugerencias"])

ADMIN_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]

REPORTE_TIPOS = {"QUEJA", "SUGERENCIA", "INCIDENTE", "OTRO"}
REPORTE_ESTADOS = {"NUEVO", "EN_REVISION", "RESUELTO"}
DESCRIPCION_MIN = 5


class ReporteCreate(BaseModel):
    tipo: str
    descripcion: str = Field(..., min_length=DESCRIPCION_MIN, max_length=1000)
    ruta_id: Optional[int] = None
    vehiculo_id: Optional[int] = None
    viaje_id: Optional[int] = None
    fecha_evento: Optional[date] = None
    latitud: Optional[float] = None
    longitud: Optional[float] = None

    @validator("tipo")
    def _tipo_ok(cls, v):
        v = (v or "").strip().upper()
        if v not in REPORTE_TIPOS:
            raise ValueError("tipo debe ser QUEJA, SUGERENCIA, INCIDENTE u OTRO")
        return v

    @validator("descripcion")
    def _desc_ok(cls, v):
        v = (v or "").strip()
        if len(v) < DESCRIPCION_MIN:
            raise ValueError(f"descripcion debe tener al menos {DESCRIPCION_MIN} caracteres")
        return v


class ReporteEstadoUpdate(BaseModel):
    estado: str

    @validator("estado")
    def _estado_ok(cls, v):
        v = (v or "").strip().upper()
        if v not in REPORTE_ESTADOS:
            raise ValueError("estado debe ser NUEVO, EN_REVISION o RESUELTO")
        return v


class ReporteOut(BaseModel):
    id: int
    usuario_id: int
    tipo: str
    descripcion: str
    ruta_id: Optional[int] = None
    ruta_nombre: Optional[str] = None
    vehiculo_id: Optional[int] = None
    viaje_id: Optional[int] = None
    fecha_evento: Optional[date] = None
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    estado: str
    creado_en: datetime
    actualizado_en: Optional[datetime] = None

    class Config:
        from_attributes = True


def _to_out(rep: ReporteSugerencia, ruta_nombre: Optional[str] = None) -> ReporteOut:
    base = ReporteOut.model_validate(rep).dict()
    base["ruta_nombre"] = ruta_nombre
    return ReporteOut(**base)


@router.post(
    "",
    response_model=ReporteOut,
    status_code=status.HTTP_201_CREATED,
)
def crear_reporte(
    payload: ReporteCreate,
    db: Session = Depends(get_db),
    usuario_id: int = Depends(get_token_user_id),
):
    """Crea un reporte/sugerencia. El pasajero se toma del JWT."""
    if (payload.latitud is None) != (payload.longitud is None):
        raise HTTPException(
            status_code=400, detail="latitud y longitud deben enviarse juntas"
        )

    # Validación suave de ruta_id (si se envía, debe existir).
    if payload.ruta_id is not None:
        ruta = db.query(Ruta).filter(Ruta.id == payload.ruta_id).first()
        if not ruta:
            raise HTTPException(status_code=400, detail="ruta_id no existe")

    rep = ReporteSugerencia(
        usuario_id=usuario_id,
        tipo=payload.tipo,
        descripcion=payload.descripcion.strip(),
        ruta_id=payload.ruta_id,
        vehiculo_id=payload.vehiculo_id,
        viaje_id=payload.viaje_id,
        fecha_evento=payload.fecha_evento,
        latitud=payload.latitud,
        longitud=payload.longitud,
        estado="NUEVO",
        creado_en=datetime.utcnow(),
    )
    db.add(rep)
    db.commit()
    db.refresh(rep)

    ruta_nombre = None
    if rep.ruta_id:
        r = db.query(Ruta).filter(Ruta.id == rep.ruta_id).first()
        ruta_nombre = r.nombre if r else None
    return _to_out(rep, ruta_nombre)


@router.get("/me", response_model=List[ReporteOut])
def mis_reportes(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    usuario_id: int = Depends(get_token_user_id),
):
    """Historial de reportes del pasajero autenticado."""
    rows = (
        db.query(ReporteSugerencia, Ruta.nombre)
        .outerjoin(Ruta, Ruta.id == ReporteSugerencia.ruta_id)
        .filter(ReporteSugerencia.usuario_id == usuario_id)
        .order_by(desc(ReporteSugerencia.creado_en))
        .limit(limit)
        .all()
    )
    return [_to_out(rep, ruta_nombre) for (rep, ruta_nombre) in rows]


@router.get(
    "",
    response_model=List[ReporteOut],
    dependencies=[Depends(require_roles(ADMIN_ROLES))],
)
def listar_reportes(
    tipo: Optional[str] = None,
    estado: Optional[str] = None,
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    _principal: Principal = Depends(get_current_principal),
):
    """Listado de reportes para el staff (admin / presidente)."""
    try:
        q = db.query(ReporteSugerencia, Ruta.nombre).outerjoin(
            Ruta, Ruta.id == ReporteSugerencia.ruta_id
        )
    except Exception:
        return []

    if tipo:
        q = q.filter(ReporteSugerencia.tipo == tipo.strip().upper())
    if estado:
        q = q.filter(ReporteSugerencia.estado == estado.strip().upper())

    try:
        rows = q.order_by(desc(ReporteSugerencia.creado_en)).limit(limit).all()
    except Exception:
        return []
    return [_to_out(rep, ruta_nombre) for (rep, ruta_nombre) in rows]


@router.patch(
    "/{reporte_id:int}",
    response_model=ReporteOut,
    dependencies=[Depends(require_roles(ADMIN_ROLES))],
)
def actualizar_estado(
    reporte_id: int,
    payload: ReporteEstadoUpdate,
    db: Session = Depends(get_db),
    _principal: Principal = Depends(get_current_principal),
):
    """Cambia el estado de un reporte (NUEVO / EN_REVISION / RESUELTO)."""
    rep = db.query(ReporteSugerencia).filter(ReporteSugerencia.id == reporte_id).first()
    if not rep:
        raise HTTPException(status_code=404, detail="Reporte no encontrado")

    rep.estado = payload.estado
    rep.actualizado_en = datetime.utcnow()
    db.commit()
    db.refresh(rep)

    ruta_nombre = None
    if rep.ruta_id:
        r = db.query(Ruta).filter(Ruta.id == rep.ruta_id).first()
        ruta_nombre = r.nombre if r else None
    return _to_out(rep, ruta_nombre)
