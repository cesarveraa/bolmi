from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, get_current_principal, require_roles
from app.models.models import Rol
from app.schemas.roles import RoleCreate, RoleOut, RoleUpdate

router = APIRouter(prefix="/roles", tags=["roles"])

READ_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]
WRITE_ROLES = ["PRESIDENTE"]


@router.get("", response_model=List[RoleOut])
def list_roles(
    estado: Optional[str] = None,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    if principal.role not in READ_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")

    q = db.query(Rol)
    if estado:
        q = q.filter(Rol.estado == estado)
    return q.order_by(Rol.id.asc()).all()


@router.get("/{role_id}", response_model=RoleOut)
def get_role(
    role_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    if principal.role not in READ_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")

    r = db.query(Rol).filter(Rol.id == role_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Rol no encontrado")
    return r


@router.post("", response_model=RoleOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles(WRITE_ROLES))])
def create_role(payload: RoleCreate, db: Session = Depends(get_db)):
    r = Rol(rol=payload.rol, descripcion=payload.descripcion, estado=payload.estado or "ACTIVO")
    db.add(r)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail="Rol ya existe") from e

    db.refresh(r)
    return r


@router.put("/{role_id}", response_model=RoleOut, dependencies=[Depends(require_roles(WRITE_ROLES))])
def update_role(role_id: int, payload: RoleUpdate, db: Session = Depends(get_db)):
    r = db.query(Rol).filter(Rol.id == role_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Rol no encontrado")

    if payload.rol is not None:
        r.rol = payload.rol
    if payload.descripcion is not None:
        r.descripcion = payload.descripcion
    if payload.estado is not None:
        r.estado = payload.estado

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail="Conflicto al actualizar rol") from e

    db.refresh(r)
    return r


@router.delete("/{role_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_roles(WRITE_ROLES))])
def delete_role(role_id: int, hard: bool = False, db: Session = Depends(get_db)):
    r = db.query(Rol).filter(Rol.id == role_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Rol no encontrado")

    if hard:
        db.delete(r)
    else:
        r.estado = "INACTIVO"

    db.commit()
    return None
