from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.db import get_db
from app.core.security import Principal, get_current_principal, require_roles
from app.models.models import Especificaciones, PermisoVehiculo, Permisos, UsuarioSindicato, Vehiculo
from app.schemas.permisos import PermisoOut
from app.schemas.vehiculos import VehiculoCreate, VehiculoOut, VehiculoUpdate

router = APIRouter(prefix="/vehiculos", tags=["vehiculos"])

READ_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]
WRITE_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]


def _vehiculo_scope_query(db: Session, principal: Principal):
    # Vehicles are scoped by sindicato via usuario_sindicato
    q = (
        db.query(Vehiculo)
        .join(UsuarioSindicato, UsuarioSindicato.id == Vehiculo.usuario_sindicato_id)
        .options(joinedload(Vehiculo.especificaciones))
        .filter(UsuarioSindicato.sindicato_id == principal.sindicato_id)
    )
    return q


@router.get("/me", response_model=List[VehiculoOut])
def list_my_vehiculos(
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    if principal.role not in READ_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")

    # CONDUCTOR reads only their own; admins can also use /me (will be empty/own link)
    q = db.query(Vehiculo).options(joinedload(Vehiculo.especificaciones)).filter(Vehiculo.usuario_sindicato_id == principal.usuario_sindicato_id)
    return q.all()


@router.get("", response_model=List[VehiculoOut], dependencies=[Depends(require_roles(WRITE_ROLES))])
def list_vehiculos(
    usuario_sindicato_id: Optional[int] = None,
    estado: Optional[str] = "ACTIVO",
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    q = _vehiculo_scope_query(db, principal)

    if usuario_sindicato_id is not None:
        q = q.filter(Vehiculo.usuario_sindicato_id == usuario_sindicato_id)

    if estado:
        q = q.filter(Vehiculo.estado == estado)

    return q.all()


@router.get("/{vehiculo_id}", response_model=VehiculoOut)
def get_vehiculo(
    vehiculo_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    # CONDUCTOR can read own; admin/pres can read scoped by sindicato
    v = (
        db.query(Vehiculo)
        .options(joinedload(Vehiculo.especificaciones))
        .filter(Vehiculo.id == vehiculo_id)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Vehiculo no encontrado")

    if principal.role in WRITE_ROLES:
        # ensure same sindicato
        link = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == v.usuario_sindicato_id).first()
        if not link or link.sindicato_id != principal.sindicato_id:
            raise HTTPException(status_code=403, detail="Forbidden")
    else:
        # conductor
        if v.usuario_sindicato_id != principal.usuario_sindicato_id:
            raise HTTPException(status_code=403, detail="Forbidden")

    return v


@router.post("", response_model=VehiculoOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles(WRITE_ROLES))])
def create_vehiculo(
    payload: VehiculoCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    # Ensure usuario_sindicato belongs to principal sindicato
    link = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == payload.usuario_sindicato_id).first()
    if not link or link.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=400, detail="usuario_sindicato_id no pertenece al sindicato del usuario")

    espec = Especificaciones(
        marca=payload.especificaciones.marca,
        modelo=payload.especificaciones.modelo,
        tipo_combustible=payload.especificaciones.tipo_combustible,
        anio=payload.especificaciones.anio,
        estado=payload.especificaciones.estado or "ACTIVO",
    )
    db.add(espec)
    db.flush()

    v = Vehiculo(
        matricula=payload.matricula,
        departamento=payload.departamento,
        kilometraje=payload.kilometraje,
        estado=payload.estado or "ACTIVO",
        especificaciones_id=espec.id,
        usuario_sindicato_id=payload.usuario_sindicato_id,
    )
    db.add(v)

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        # likely duplicate matricula
        raise HTTPException(status_code=409, detail="Vehiculo ya existe (matricula duplicada)") from e

    db.refresh(v)
    # reload relationship
    v = db.query(Vehiculo).options(joinedload(Vehiculo.especificaciones)).filter(Vehiculo.id == v.id).first()
    return v


@router.put("/{vehiculo_id}", response_model=VehiculoOut, dependencies=[Depends(require_roles(WRITE_ROLES))])
def update_vehiculo(
    vehiculo_id: int,
    payload: VehiculoUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    v = db.query(Vehiculo).options(joinedload(Vehiculo.especificaciones)).filter(Vehiculo.id == vehiculo_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vehiculo no encontrado")

    # scope check
    link = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == v.usuario_sindicato_id).first()
    if not link or link.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    if payload.matricula is not None:
        v.matricula = payload.matricula
    if payload.departamento is not None:
        v.departamento = payload.departamento
    if payload.kilometraje is not None:
        v.kilometraje = payload.kilometraje
    if payload.estado is not None:
        v.estado = payload.estado

    if payload.especificaciones is not None:
        espec = v.especificaciones
        if payload.especificaciones.marca is not None:
            espec.marca = payload.especificaciones.marca
        if payload.especificaciones.modelo is not None:
            espec.modelo = payload.especificaciones.modelo
        if payload.especificaciones.tipo_combustible is not None:
            espec.tipo_combustible = payload.especificaciones.tipo_combustible
        if payload.especificaciones.anio is not None:
            espec.anio = payload.especificaciones.anio
        if payload.especificaciones.estado is not None:
            espec.estado = payload.especificaciones.estado

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail="Conflicto al actualizar (posible matricula duplicada)") from e

    db.refresh(v)
    v = db.query(Vehiculo).options(joinedload(Vehiculo.especificaciones)).filter(Vehiculo.id == v.id).first()
    return v


@router.delete("/{vehiculo_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_roles(WRITE_ROLES))])
def delete_vehiculo(
    vehiculo_id: int,
    hard: bool = False,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    v = db.query(Vehiculo).filter(Vehiculo.id == vehiculo_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vehiculo no encontrado")

    link = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == v.usuario_sindicato_id).first()
    if not link or link.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    if hard:
        # remove associations first
        db.query(PermisoVehiculo).filter(PermisoVehiculo.vehiculo_id == v.id).delete()
        db.delete(v)
    else:
        v.estado = "INACTIVO"

    db.commit()
    return None


@router.get(
    "/{vehiculo_id}/permisos",
    response_model=List[PermisoOut],
    dependencies=[Depends(require_roles(["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]))],
)
def list_permisos_for_vehiculo(
    vehiculo_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    v = db.query(Vehiculo).filter(Vehiculo.id == vehiculo_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vehiculo no encontrado")

    if principal.role in WRITE_ROLES:
        us = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == v.usuario_sindicato_id).first()
        if not us or us.sindicato_id != principal.sindicato_id:
            raise HTTPException(status_code=403, detail="Vehiculo fuera de tu sindicato")
    else:
        if v.usuario_sindicato_id != principal.usuario_sindicato_id:
            raise HTTPException(status_code=403, detail="No puedes ver permisos de otro conductor")

    perms = (
        db.query(Permisos)
        .join(PermisoVehiculo, PermisoVehiculo.permisos_id == Permisos.id)
        .filter(PermisoVehiculo.vehiculo_id == vehiculo_id)
        .all()
    )
    return perms
