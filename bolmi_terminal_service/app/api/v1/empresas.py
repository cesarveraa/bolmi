from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import EmpresaTransporte
from app.schemas.common import PageMeta
from app.schemas.empresa import EmpresaCreate, EmpresaListResponse, EmpresaOut, EmpresaUpdate

router = APIRouter(prefix="/api/v1/empresas", tags=["Empresas"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


@router.get("", response_model=EmpresaListResponse)
def list_empresas(
    search: str | None = None,
    page: int = 1,
    page_size: int = 50,
    _principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)

    stmt = select(EmpresaTransporte)
    count_stmt = select(func.count()).select_from(EmpresaTransporte)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(EmpresaTransporte.nombre.ilike(like))
        count_stmt = count_stmt.where(EmpresaTransporte.nombre.ilike(like))

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(EmpresaTransporte.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return EmpresaListResponse(items=items, meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post("", response_model=EmpresaOut, status_code=status.HTTP_201_CREATED)
def create_empresa(
    payload: EmpresaCreate,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    empresa = EmpresaTransporte(**payload.model_dump())
    db.add(empresa)
    db.commit()
    db.refresh(empresa)
    return empresa


@router.get("/{empresa_id}", response_model=EmpresaOut)
def get_empresa(
    empresa_id: int,
    _principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    empresa = db.execute(select(EmpresaTransporte).where(EmpresaTransporte.id == empresa_id)).scalar_one_or_none()
    if not empresa:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")
    return empresa


@router.patch("/{empresa_id}", response_model=EmpresaOut)
def update_empresa(
    empresa_id: int,
    payload: EmpresaUpdate,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    empresa = db.execute(select(EmpresaTransporte).where(EmpresaTransporte.id == empresa_id)).scalar_one_or_none()
    if not empresa:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(empresa, key, value)

    db.commit()
    db.refresh(empresa)
    return empresa


@router.delete("/{empresa_id}", response_model=EmpresaOut)
def delete_empresa(
    empresa_id: int,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    empresa = db.execute(select(EmpresaTransporte).where(EmpresaTransporte.id == empresa_id)).scalar_one_or_none()
    if not empresa:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")

    empresa.estado = "INACTIVO"
    db.commit()
    db.refresh(empresa)
    return empresa
