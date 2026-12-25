from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, get_current_principal
from app.models.models import Rol, Sindicato, Usuario, UsuarioSindicato
from app.schemas.memberships import MembershipCreate, MembershipOut, MembershipUpdate

router = APIRouter(tags=["memberships"])

ADMIN_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]


def _membership_out(db: Session, m: UsuarioSindicato) -> MembershipOut:
    rol = db.query(Rol).filter(Rol.id == m.rol_id).first()
    sind = db.query(Sindicato).filter(Sindicato.id == m.sindicato_id).first()
    return MembershipOut(
        id=m.id,
        tipo=m.tipo,
        rol_id=m.rol_id,
        role=(rol.rol if rol else ""),
        sindicato_id=m.sindicato_id,
        sindicato_nombre=(sind.nombre if sind else ""),
        usuario_id=m.usuario_id,
    )


def _assert_admin(principal: Principal):
    if principal.role not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")


@router.get("/users/{user_id}/memberships", response_model=List[MembershipOut])
def list_user_memberships(
    user_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    # self or admin
    if principal.user_id != user_id:
        _assert_admin(principal)

    # If admin, restrict to principal sindicato
    q = db.query(UsuarioSindicato).filter(UsuarioSindicato.usuario_id == user_id)
    if principal.role in ADMIN_ROLES:
        q = q.filter(UsuarioSindicato.sindicato_id == principal.sindicato_id)

    memberships = q.all()
    return [_membership_out(db, m) for m in memberships]


@router.post("/users/{user_id}/memberships", response_model=MembershipOut, status_code=status.HTTP_201_CREATED)
def create_membership(
    user_id: int,
    payload: MembershipCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    _assert_admin(principal)

    u = db.query(Usuario).filter(Usuario.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    sindicato_id = payload.sindicato_id or principal.sindicato_id
    if sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=400, detail="Solo puedes asignar dentro de tu sindicato")

    rol = db.query(Rol).filter(Rol.id == payload.rol_id).first()
    if not rol or (rol.estado and rol.estado != "ACTIVO"):
        raise HTTPException(status_code=400, detail="Rol inválido")

    sind = db.query(Sindicato).filter(Sindicato.id == sindicato_id).first()
    if not sind:
        raise HTTPException(status_code=400, detail="Sindicato no encontrado")

    m = UsuarioSindicato(
        tipo=(payload.tipo or "ADMIN"),
        rol_id=payload.rol_id,
        sindicato_id=sindicato_id,
        usuario_id=u.id,
    )
    db.add(m)
    db.commit()
    db.refresh(m)

    return _membership_out(db, m)


@router.put("/memberships/{membership_id}", response_model=MembershipOut)
def update_membership(
    membership_id: int,
    payload: MembershipUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    _assert_admin(principal)

    m = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == membership_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Membership no encontrada")

    if m.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    if payload.rol_id is not None:
        rol = db.query(Rol).filter(Rol.id == payload.rol_id).first()
        if not rol or (rol.estado and rol.estado != "ACTIVO"):
            raise HTTPException(status_code=400, detail="Rol inválido")
        m.rol_id = payload.rol_id

    if payload.tipo is not None:
        m.tipo = payload.tipo

    db.commit()
    db.refresh(m)

    return _membership_out(db, m)


@router.delete("/memberships/{membership_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_membership(
    membership_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    _assert_admin(principal)

    m = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == membership_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Membership no encontrada")

    if m.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    db.delete(m)
    db.commit()
    return None
