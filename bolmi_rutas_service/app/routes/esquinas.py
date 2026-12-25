from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.rate_limit import rate_limit
from app.core.security import Principal, get_current_principal, require_roles
from app.models.models import Esquinas
from app.schemas.rutas import EsquinaCreate, EsquinaOut, EsquinaUpdate

router = APIRouter(
    prefix="/esquinas",
    tags=["Esquinas"],
    dependencies=[Depends(rate_limit), Depends(get_current_principal)],
)

_can_write = require_roles(["ADMIN_SINDICATO", "PRESIDENTE"])


@router.get("", response_model=List[EsquinaOut])
def list_esquinas(
    skip: int = 0,
    limit: int = 200,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    _principal: Principal = Depends(get_current_principal),
):
    q = db.query(Esquinas)
    if not include_inactive:
        q = q.filter(Esquinas.estado == "ACTIVO")
    return q.order_by(Esquinas.id.desc()).offset(skip).limit(limit).all()


@router.get("/{esquina_id}", response_model=EsquinaOut)
def get_esquina(
    esquina_id: int,
    db: Session = Depends(get_db),
    _principal: Principal = Depends(get_current_principal),
):
    esquina = db.query(Esquinas).filter(Esquinas.id == esquina_id).first()
    if not esquina:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Esquina not found")
    return esquina


@router.post("", response_model=EsquinaOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(_can_write)])
def create_esquina(
    payload: EsquinaCreate,
    db: Session = Depends(get_db),
    _principal: Principal = Depends(get_current_principal),
):
    esquina = Esquinas(**payload.dict())
    db.add(esquina)
    db.commit()
    db.refresh(esquina)
    return esquina


@router.put("/{esquina_id}", response_model=EsquinaOut, dependencies=[Depends(_can_write)])
def update_esquina(
    esquina_id: int,
    payload: EsquinaUpdate,
    db: Session = Depends(get_db),
    _principal: Principal = Depends(get_current_principal),
):
    esquina = db.query(Esquinas).filter(Esquinas.id == esquina_id).first()
    if not esquina:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Esquina not found")

    data = payload.dict(exclude_unset=True)
    for k, v in data.items():
        setattr(esquina, k, v)

    db.commit()
    db.refresh(esquina)
    return esquina


@router.delete("/{esquina_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(_can_write)])
def delete_esquina(
    esquina_id: int,
    hard: bool = False,
    db: Session = Depends(get_db),
    _principal: Principal = Depends(get_current_principal),
):
    esquina = db.query(Esquinas).filter(Esquinas.id == esquina_id).first()
    if not esquina:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Esquina not found")

    if hard:
        db.delete(esquina)
    else:
        esquina.estado = "INACTIVO"

    db.commit()
    return None
