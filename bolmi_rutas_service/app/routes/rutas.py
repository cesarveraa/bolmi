from __future__ import annotations

from datetime import date
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.rate_limit import rate_limit
from app.core.security import (
    AuthSubject,
    Principal,
    get_current_principal,
    get_read_principal,
    require_roles,
)
from app.models.models import Ruta
from app.schemas.rutas import RutaCreate, RutaDetail, RutaListItem, RutaUpdate

router = APIRouter(
    prefix="/rutas",
    tags=["Rutas"],
    # HU-013: la auth se aplica por endpoint. Lectura: get_read_principal
    # (acepta tokens de pasajero). Escritura: require_roles (sindicato).
    dependencies=[Depends(rate_limit)],
)

# Roles allowed to modify data
_can_write = require_roles(["ADMIN_SINDICATO", "PRESIDENTE"])


@router.get("", response_model=List[RutaListItem])
def list_rutas(
    skip: int = 0,
    limit: int = 100,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    _subject: AuthSubject = Depends(get_read_principal),
):
    q = db.query(Ruta)
    if not include_inactive:
        q = q.filter(Ruta.estado == "ACTIVO")
    return q.order_by(Ruta.id.desc()).offset(skip).limit(limit).all()


@router.get("/{ruta_id}", response_model=RutaDetail)
def get_ruta(
    ruta_id: int,
    db: Session = Depends(get_db),
    _subject: AuthSubject = Depends(get_read_principal),
):
    ruta = db.query(Ruta).filter(Ruta.id == ruta_id).first()
    if not ruta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ruta not found")
    return ruta


@router.post("", response_model=RutaDetail, status_code=status.HTTP_201_CREATED, dependencies=[Depends(_can_write)])
def create_ruta(
    payload: RutaCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    ruta = Ruta(
        nombre=payload.nombre,
        distancia=payload.distancia,
        macrodistrito=payload.macrodistrito,
        distrito=payload.distrito,
        inicio_direccion=payload.inicio_direccion,
        final_direccion=payload.final_direccion,
        fecha_registro=payload.fecha_registro or date.today(),
        estado=payload.estado or "ACTIVO",
        # HU-013: horarios aproximados (opcionales)
        hora_inicio_aprox=payload.hora_inicio_aprox,
        hora_fin_aprox=payload.hora_fin_aprox,
        frecuencia_minutos=payload.frecuencia_minutos,
        dias_operacion=payload.dias_operacion,
        horario_descripcion=payload.horario_descripcion,
    )
    db.add(ruta)
    db.commit()
    db.refresh(ruta)
    return ruta


@router.put("/{ruta_id}", response_model=RutaDetail, dependencies=[Depends(_can_write)])
def update_ruta(
    ruta_id: int,
    payload: RutaUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    ruta = db.query(Ruta).filter(Ruta.id == ruta_id).first()
    if not ruta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ruta not found")

    data = payload.dict(exclude_unset=True)
    for k, v in data.items():
        setattr(ruta, k, v)

    db.commit()
    db.refresh(ruta)
    return ruta


@router.delete("/{ruta_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(_can_write)])
def delete_ruta(
    ruta_id: int,
    hard: bool = False,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    ruta = db.query(Ruta).filter(Ruta.id == ruta_id).first()
    if not ruta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ruta not found")

    if hard:
        db.delete(ruta)
    else:
        ruta.estado = "INACTIVO"
    db.commit()
    return None
