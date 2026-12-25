"""HU-021 + HU-028 — Estadísticas operativas agregadas.

`GET /api/v1/viajes/stats` devuelve KPIs, distribución por hora, por
día, por ruta (top), y por estado, en un solo round-trip. Soporta filtros
por rango de fechas, ruta y conductor (usuario_sindicato_id). Siempre
está scoped al sindicato del principal — sin endpoints "globales" entre
sindicatos.

Diseñado para alimentar el dashboard (HU-021/028) y el análisis
comparativo (HU-029) sin tener que descargar la lista entera de viajes.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, get_current_principal, require_roles
from app.models.models import Ruta, UsuarioSindicato, Viaje


router = APIRouter(prefix="/viajes/stats", tags=["viajes-stats"])

READ_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]
ADMIN_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class HourBucket(BaseModel):
    hora: int
    viajes: int


class RutaBucket(BaseModel):
    ruta_id: int
    ruta_nombre: Optional[str] = None
    viajes: int


class DayBucket(BaseModel):
    fecha: str
    viajes: int
    pagados: int


class EstadoBucket(BaseModel):
    estado: str
    viajes: int


class RangoOut(BaseModel):
    desde: Optional[date] = None
    hasta: Optional[date] = None


class ViajesStatsOut(BaseModel):
    rango: RangoOut
    total_viajes: int
    viajes_pagados: int
    porcentaje_pagado: float
    viajes_activos: int
    viajes_finalizados: int
    rutas_activas: int
    conductores_activos: int
    por_hora: List[HourBucket]
    por_ruta_top: List[RutaBucket]
    por_dia: List[DayBucket]
    por_estado: List[EstadoBucket]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_range(desde: Optional[date], hasta: Optional[date]) -> tuple[date, date]:
    """Si no se pasan fechas, default a los últimos 7 días (incluye hoy)."""
    today = date.today()
    if hasta is None:
        hasta = today
    if desde is None:
        desde = hasta - timedelta(days=6)
    if desde > hasta:
        desde, hasta = hasta, desde
    return desde, hasta


def _is_pagado_expr():
    return case(
        (Viaje.pagado.in_(["SI", "PAGADO"]), 1),
        else_=0,
    )


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.get(
    "",
    response_model=ViajesStatsOut,
    dependencies=[Depends(require_roles(READ_ROLES))],
)
def get_viajes_stats(
    desde: Optional[date] = Query(default=None, description="Fecha mínima (YYYY-MM-DD)"),
    hasta: Optional[date] = Query(default=None, description="Fecha máxima (YYYY-MM-DD)"),
    ruta_id: Optional[int] = Query(default=None),
    conductor_usid: Optional[int] = Query(default=None, description="usuario_sindicato_id"),
    top_rutas: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> ViajesStatsOut:
    desde, hasta = _resolve_range(desde, hasta)

    base = (
        db.query(Viaje)
        .join(UsuarioSindicato, UsuarioSindicato.id == Viaje.usuario_sindicato_id)
        .filter(UsuarioSindicato.sindicato_id == principal.sindicato_id)
        .filter(Viaje.fecha >= desde)
        .filter(Viaje.fecha <= hasta)
    )

    # CONDUCTOR sólo ve sus propios viajes (mismo criterio que el listado /me).
    if principal.role == "CONDUCTOR":
        base = base.filter(Viaje.usuario_sindicato_id == principal.usuario_sindicato_id)
    elif conductor_usid is not None:
        base = base.filter(Viaje.usuario_sindicato_id == conductor_usid)

    if ruta_id is not None:
        base = base.filter(Viaje.ruta_id == ruta_id)

    # KPIs principales
    kpis = base.with_entities(
        func.count(Viaje.id),
        func.coalesce(func.sum(_is_pagado_expr()), 0),
        func.coalesce(
            func.sum(case((Viaje.estado == "ACTIVO", 1), else_=0)),
            0,
        ),
        func.coalesce(
            func.sum(case((Viaje.estado == "FINALIZADO", 1), else_=0)),
            0,
        ),
        func.count(func.distinct(Viaje.ruta_id)),
        func.count(func.distinct(Viaje.usuario_sindicato_id)),
    ).one()

    total, pagados, activos, finalizados, rutas_act, conductores_act = kpis

    porcentaje_pagado = round((pagados / total) * 100.0, 1) if total else 0.0

    # Por hora (0..23) usando hora_inicio
    rows_hour = (
        base.with_entities(
            func.extract("hour", Viaje.hora_inicio).label("hora"),
            func.count(Viaje.id),
        )
        .filter(Viaje.hora_inicio.isnot(None))
        .group_by("hora")
        .all()
    )
    hour_map = {int(h): int(c) for (h, c) in rows_hour if h is not None}
    por_hora = [HourBucket(hora=h, viajes=hour_map.get(h, 0)) for h in range(24)]

    # Por ruta — top N
    rows_ruta = (
        base.with_entities(
            Viaje.ruta_id,
            Ruta.nombre,
            func.count(Viaje.id).label("viajes"),
        )
        .outerjoin(Ruta, Ruta.id == Viaje.ruta_id)
        .group_by(Viaje.ruta_id, Ruta.nombre)
        .order_by(func.count(Viaje.id).desc())
        .limit(top_rutas)
        .all()
    )
    por_ruta_top = [
        RutaBucket(ruta_id=int(rid), ruta_nombre=rname, viajes=int(cnt))
        for (rid, rname, cnt) in rows_ruta
        if rid is not None
    ]

    # Por día
    rows_day = (
        base.with_entities(
            Viaje.fecha,
            func.count(Viaje.id),
            func.coalesce(func.sum(_is_pagado_expr()), 0),
        )
        .filter(Viaje.fecha.isnot(None))
        .group_by(Viaje.fecha)
        .order_by(Viaje.fecha.asc())
        .all()
    )
    por_dia = [
        DayBucket(fecha=str(d), viajes=int(c), pagados=int(p))
        for (d, c, p) in rows_day
    ]

    # Por estado
    rows_estado = (
        base.with_entities(Viaje.estado, func.count(Viaje.id))
        .group_by(Viaje.estado)
        .all()
    )
    por_estado = [
        EstadoBucket(estado=str(e) if e else "DESCONOCIDO", viajes=int(c))
        for (e, c) in rows_estado
    ]

    return ViajesStatsOut(
        rango=RangoOut(desde=desde, hasta=hasta),
        total_viajes=int(total or 0),
        viajes_pagados=int(pagados or 0),
        porcentaje_pagado=porcentaje_pagado,
        viajes_activos=int(activos or 0),
        viajes_finalizados=int(finalizados or 0),
        rutas_activas=int(rutas_act or 0),
        conductores_activos=int(conductores_act or 0),
        por_hora=por_hora,
        por_ruta_top=por_ruta_top,
        por_dia=por_dia,
        por_estado=por_estado,
    )
