from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, get_current_principal, require_roles
from app.models.models import PermisoVehiculo, Permisos, UsuarioSindicato, Vehiculo
from app.schemas.permisos import PermisoCreate, PermisoOut, PermisoUpdate

router = APIRouter(tags=["permisos"])

WRITE_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]
READ_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]


@router.get("/permisos", response_model=List[PermisoOut])
def list_permisos(
    estado: str | None = "ACTIVO",
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    if principal.role not in READ_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")

    q = db.query(Permisos)
    if estado:
        q = q.filter(Permisos.estado == estado)
    return q.order_by(Permisos.id.asc()).all()


@router.post("/permisos", response_model=PermisoOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles(WRITE_ROLES))])
def create_permiso(
    payload: PermisoCreate,
    db: Session = Depends(get_db),
):
    p = Permisos(
        nombre=payload.nombre,
        descripcion=payload.descripcion,
        emision=payload.emision,
        vencimiento=payload.vencimiento,
        estado=payload.estado or "ACTIVO",
    )
    db.add(p)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail="Permiso ya existe") from e

    db.refresh(p)
    return p


@router.put("/permisos/{permiso_id}", response_model=PermisoOut, dependencies=[Depends(require_roles(WRITE_ROLES))])
def update_permiso(
    permiso_id: int,
    payload: PermisoUpdate,
    db: Session = Depends(get_db),
):
    p = db.query(Permisos).filter(Permisos.id == permiso_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Permiso no encontrado")

    for field in ["nombre", "descripcion", "emision", "vencimiento", "estado"]:
        v = getattr(payload, field)
        if v is not None:
            setattr(p, field, v)

    db.commit()
    db.refresh(p)
    return p


@router.delete("/permisos/{permiso_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_roles(WRITE_ROLES))])
def delete_permiso(
    permiso_id: int,
    hard: bool = False,
    db: Session = Depends(get_db),
):
    p = db.query(Permisos).filter(Permisos.id == permiso_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Permiso no encontrado")

    if hard:
        db.query(PermisoVehiculo).filter(PermisoVehiculo.permisos_id == permiso_id).delete()
        db.delete(p)
    else:
        p.estado = "INACTIVO"

    db.commit()
    return None


@router.post("/vehiculos/{vehiculo_id}/permisos/{permiso_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_roles(WRITE_ROLES))])
def attach_permiso_to_vehiculo(
    vehiculo_id: int,
    permiso_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    v = db.query(Vehiculo).filter(Vehiculo.id == vehiculo_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vehiculo no encontrado")

    link = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == v.usuario_sindicato_id).first()
    if not link or link.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    p = db.query(Permisos).filter(Permisos.id == permiso_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Permiso no encontrado")

    exists = (
        db.query(PermisoVehiculo)
        .filter(PermisoVehiculo.vehiculo_id == vehiculo_id, PermisoVehiculo.permisos_id == permiso_id)
        .first()
    )
    if exists:
        return None

    assoc = PermisoVehiculo(vehiculo_id=vehiculo_id, permisos_id=permiso_id)
    db.add(assoc)
    db.commit()
    return None


@router.delete("/vehiculos/{vehiculo_id}/permisos/{permiso_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_roles(WRITE_ROLES))])
def detach_permiso_from_vehiculo(
    vehiculo_id: int,
    permiso_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    v = db.query(Vehiculo).filter(Vehiculo.id == vehiculo_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vehiculo no encontrado")

    link = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == v.usuario_sindicato_id).first()
    if not link or link.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    db.query(PermisoVehiculo).filter(PermisoVehiculo.vehiculo_id == vehiculo_id, PermisoVehiculo.permisos_id == permiso_id).delete()
    db.commit()
    return None
