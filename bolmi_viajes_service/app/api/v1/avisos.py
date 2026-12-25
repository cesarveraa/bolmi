"""HU-025 — Avisos operativos del dashboard a conductores.

Endpoints:
- `POST /api/v1/avisos`              crear aviso (admin del sindicato).
- `GET  /api/v1/avisos`              historial del sindicato (admin).
- `GET  /api/v1/avisos/me`           bandeja del conductor autenticado.
- `POST /api/v1/avisos/{id}/leido`   marca un aviso como leído (conductor).

Sin FCM real: la entrega al conductor es por polling de `/avisos/me`.
Todos los endpoints están scoped al sindicato del principal.
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, validator
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, get_current_principal, require_roles
from app.models.models import (
    AvisoOperativo,
    AvisoOperativoLectura,
    Ruta,
    UsuarioSindicato,
    Viaje,
)

router = APIRouter(prefix="/avisos", tags=["avisos"])

READ_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]
ADMIN_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]

SCOPES = {"SINDICATO", "RUTA", "CONDUCTOR"}
PRIORIDADES = {"NORMAL", "ALTA", "URGENTE"}


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class AvisoCreate(BaseModel):
    scope: str
    titulo: str = Field(..., min_length=1, max_length=120)
    mensaje: str = Field(..., min_length=1, max_length=1000)
    prioridad: str = Field(default="NORMAL")
    target_ruta_id: Optional[int] = None
    target_usuario_sindicato_id: Optional[int] = None
    expira_en: Optional[datetime] = None

    @validator("scope")
    def _scope_ok(cls, v):
        v = (v or "").strip().upper()
        if v not in SCOPES:
            raise ValueError("scope debe ser SINDICATO, RUTA o CONDUCTOR")
        return v

    @validator("prioridad")
    def _prioridad_ok(cls, v):
        v = (v or "NORMAL").strip().upper()
        if v not in PRIORIDADES:
            raise ValueError("prioridad debe ser NORMAL, ALTA o URGENTE")
        return v


class AvisoOut(BaseModel):
    id: int
    sindicato_id: int
    autor_usuario_sindicato_id: int
    scope: str
    target_ruta_id: Optional[int] = None
    target_ruta_nombre: Optional[str] = None
    target_usuario_sindicato_id: Optional[int] = None
    titulo: str
    mensaje: str
    prioridad: str
    estado: str
    creado_en: datetime
    expira_en: Optional[datetime] = None
    leido: Optional[bool] = None  # sólo se llena en /avisos/me

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _to_out(aviso: AvisoOperativo, ruta_nombre: Optional[str] = None,
            leido: Optional[bool] = None) -> AvisoOut:
    return AvisoOut(
        id=aviso.id,
        sindicato_id=aviso.sindicato_id,
        autor_usuario_sindicato_id=aviso.autor_usuario_sindicato_id,
        scope=aviso.scope,
        target_ruta_id=aviso.target_ruta_id,
        target_ruta_nombre=ruta_nombre,
        target_usuario_sindicato_id=aviso.target_usuario_sindicato_id,
        titulo=aviso.titulo,
        mensaje=aviso.mensaje,
        prioridad=aviso.prioridad,
        estado=aviso.estado,
        creado_en=aviso.creado_en,
        expira_en=aviso.expira_en,
        leido=leido,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "",
    response_model=AvisoOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(ADMIN_ROLES))],
)
def crear_aviso(
    payload: AvisoCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    """Crea un aviso operativo. Sólo admin/presidente del sindicato."""
    # Validaciones de destinatario según scope.
    if payload.scope == "RUTA":
        if payload.target_ruta_id is None:
            raise HTTPException(status_code=400, detail="target_ruta_id requerido para scope=RUTA")
        ruta = db.query(Ruta).filter(Ruta.id == payload.target_ruta_id).first()
        if not ruta:
            raise HTTPException(status_code=400, detail="target_ruta_id no existe")
    if payload.scope == "CONDUCTOR":
        if payload.target_usuario_sindicato_id is None:
            raise HTTPException(
                status_code=400,
                detail="target_usuario_sindicato_id requerido para scope=CONDUCTOR",
            )
        us = (
            db.query(UsuarioSindicato)
            .filter(UsuarioSindicato.id == payload.target_usuario_sindicato_id)
            .first()
        )
        if not us or us.sindicato_id != principal.sindicato_id:
            raise HTTPException(
                status_code=400,
                detail="target_usuario_sindicato_id no pertenece a tu sindicato",
            )

    aviso = AvisoOperativo(
        sindicato_id=principal.sindicato_id,
        autor_usuario_sindicato_id=principal.usuario_sindicato_id,
        scope=payload.scope,
        target_ruta_id=payload.target_ruta_id if payload.scope == "RUTA" else None,
        target_usuario_sindicato_id=(
            payload.target_usuario_sindicato_id if payload.scope == "CONDUCTOR" else None
        ),
        titulo=payload.titulo.strip(),
        mensaje=payload.mensaje.strip(),
        prioridad=payload.prioridad,
        estado="ACTIVO",
        creado_en=datetime.utcnow(),
        expira_en=payload.expira_en,
    )
    db.add(aviso)
    db.commit()
    db.refresh(aviso)

    ruta_nombre = None
    if aviso.target_ruta_id:
        r = db.query(Ruta).filter(Ruta.id == aviso.target_ruta_id).first()
        ruta_nombre = r.nombre if r else None
    return _to_out(aviso, ruta_nombre)


@router.get(
    "",
    response_model=List[AvisoOut],
    dependencies=[Depends(require_roles(ADMIN_ROLES))],
)
def listar_avisos(
    limit: int = Query(default=100, ge=1, le=300),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    """Historial de avisos del sindicato del principal (admin)."""
    try:
        rows = (
            db.query(AvisoOperativo, Ruta.nombre)
            .outerjoin(Ruta, Ruta.id == AvisoOperativo.target_ruta_id)
            .filter(AvisoOperativo.sindicato_id == principal.sindicato_id)
            .order_by(desc(AvisoOperativo.creado_en))
            .limit(limit)
            .all()
        )
    except Exception:
        # Tabla aún no creada — degradar honestamente.
        return []
    return [_to_out(a, ruta_nombre) for (a, ruta_nombre) in rows]


@router.get(
    "/me",
    response_model=List[AvisoOut],
    dependencies=[Depends(require_roles(READ_ROLES))],
)
def mis_avisos(
    solo_no_leidos: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    """Bandeja del conductor: avisos que le aplican por sindicato, ruta o
    destinatario directo. Pensado para polling desde la ConductorApp."""
    usid = principal.usuario_sindicato_id
    if usid is None:
        return []

    try:
        # Rutas en las que el conductor tiene viajes (para scope=RUTA).
        ruta_ids = [
            r[0]
            for r in db.query(Viaje.ruta_id)
            .filter(Viaje.usuario_sindicato_id == usid)
            .distinct()
            .all()
            if r[0] is not None
        ]

        scope_filter = or_(
            AvisoOperativo.scope == "SINDICATO",
            (AvisoOperativo.scope == "CONDUCTOR")
            & (AvisoOperativo.target_usuario_sindicato_id == usid),
            (AvisoOperativo.scope == "RUTA")
            & (AvisoOperativo.target_ruta_id.in_(ruta_ids) if ruta_ids else False),
        )

        rows = (
            db.query(AvisoOperativo, Ruta.nombre)
            .outerjoin(Ruta, Ruta.id == AvisoOperativo.target_ruta_id)
            .filter(AvisoOperativo.sindicato_id == principal.sindicato_id)
            .filter(AvisoOperativo.estado == "ACTIVO")
            .filter(scope_filter)
            .order_by(desc(AvisoOperativo.creado_en))
            .limit(limit)
            .all()
        )

        leidos = {
            row[0]
            for row in db.query(AvisoOperativoLectura.aviso_id)
            .filter(AvisoOperativoLectura.usuario_sindicato_id == usid)
            .all()
        }
    except Exception:
        return []

    out: List[AvisoOut] = []
    for (a, ruta_nombre) in rows:
        leido = a.id in leidos
        if solo_no_leidos and leido:
            continue
        out.append(_to_out(a, ruta_nombre, leido=leido))
    return out


@router.post(
    "/{aviso_id:int}/leido",
    response_model=AvisoOut,
    dependencies=[Depends(require_roles(READ_ROLES))],
)
def marcar_leido(
    aviso_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    """Marca un aviso como leído por el conductor autenticado (idempotente)."""
    aviso = db.query(AvisoOperativo).filter(AvisoOperativo.id == aviso_id).first()
    if not aviso:
        raise HTTPException(status_code=404, detail="Aviso no encontrado")
    if aviso.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=403, detail="Aviso fuera de tu sindicato")

    usid = principal.usuario_sindicato_id
    existing = (
        db.query(AvisoOperativoLectura)
        .filter(
            AvisoOperativoLectura.aviso_id == aviso_id,
            AvisoOperativoLectura.usuario_sindicato_id == usid,
        )
        .first()
    )
    if not existing:
        db.add(AvisoOperativoLectura(
            aviso_id=aviso_id,
            usuario_sindicato_id=usid,
            leido_en=datetime.utcnow(),
        ))
        db.commit()

    ruta_nombre = None
    if aviso.target_ruta_id:
        r = db.query(Ruta).filter(Ruta.id == aviso.target_ruta_id).first()
        ruta_nombre = r.nombre if r else None
    return _to_out(aviso, ruta_nombre, leido=True)
