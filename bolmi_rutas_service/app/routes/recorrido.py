from __future__ import annotations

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
from app.models.models import Esquinas, RecorridoPlaneado, Ruta
from app.schemas.rutas import RecorridoPlaneadoCreate, RecorridoPlaneadoOut, RecorridoPlaneadoUpdate

router = APIRouter(
    prefix="/rutas/{ruta_id}/recorrido",
    tags=["Recorrido Planeado"],
    # HU-013: la auth se aplica por endpoint. Lectura: get_read_principal
    # (acepta tokens de pasajero). Escritura: require_roles (sindicato).
    dependencies=[Depends(rate_limit)],
)

_can_write = require_roles(["ADMIN_SINDICATO", "PRESIDENTE"])


def _get_ruta_or_404(db: Session, ruta_id: int) -> Ruta:
    ruta = db.query(Ruta).filter(Ruta.id == ruta_id).first()
    if not ruta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ruta not found")
    return ruta


@router.get("", response_model=List[RecorridoPlaneadoOut])
def list_recorrido(
    ruta_id: int,
    db: Session = Depends(get_db),
    _subject: AuthSubject = Depends(get_read_principal),
):
    _get_ruta_or_404(db, ruta_id)
    return (
        db.query(RecorridoPlaneado)
        .filter(RecorridoPlaneado.ruta_id == ruta_id)
        .order_by(RecorridoPlaneado.orden.asc())
        .all()
    )


@router.post("", response_model=RecorridoPlaneadoOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(_can_write)])
def create_recorrido_item(
    ruta_id: int,
    payload: RecorridoPlaneadoCreate,
    db: Session = Depends(get_db),
    _principal: Principal = Depends(get_current_principal),
):
    _get_ruta_or_404(db, ruta_id)
    esquina = db.query(Esquinas).filter(Esquinas.id == payload.esquinas_id).first()
    if not esquina:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esquina does not exist")

    item = RecorridoPlaneado(
        ruta_id=ruta_id,
        esquinas_id=payload.esquinas_id,
        orden=payload.orden,
        direccion=payload.direccion,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.put("/{recorrido_id}", response_model=RecorridoPlaneadoOut, dependencies=[Depends(_can_write)])
def update_recorrido_item(
    ruta_id: int,
    recorrido_id: int,
    payload: RecorridoPlaneadoUpdate,
    db: Session = Depends(get_db),
    _principal: Principal = Depends(get_current_principal),
):
    _get_ruta_or_404(db, ruta_id)
    item = (
        db.query(RecorridoPlaneado)
        .filter(RecorridoPlaneado.id == recorrido_id, RecorridoPlaneado.ruta_id == ruta_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recorrido item not found")

    data = payload.dict(exclude_unset=True)
    if "esquinas_id" in data:
        esquina = db.query(Esquinas).filter(Esquinas.id == data["esquinas_id"]).first()
        if not esquina:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esquina does not exist")

    for k, v in data.items():
        setattr(item, k, v)

    db.commit()
    db.refresh(item)
    return item


@router.delete("/{recorrido_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(_can_write)])
def delete_recorrido_item(
    ruta_id: int,
    recorrido_id: int,
    db: Session = Depends(get_db),
    _principal: Principal = Depends(get_current_principal),
):
    _get_ruta_or_404(db, ruta_id)
    item = (
        db.query(RecorridoPlaneado)
        .filter(RecorridoPlaneado.id == recorrido_id, RecorridoPlaneado.ruta_id == ruta_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recorrido item not found")

    db.delete(item)
    db.commit()
    return None
