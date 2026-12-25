from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import Taquilla
from app.schemas.common import PageMeta
from app.schemas.taquilla import TaquillaCreate, TaquillaListResponse, TaquillaOut, TaquillaUpdate

router = APIRouter(prefix="/api/v1/taquillas", tags=["Taquillas"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


@router.get("", response_model=TaquillaListResponse)
def list_taquillas(
    terminal_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)

    stmt = select(Taquilla)
    count_stmt = select(func.count()).select_from(Taquilla)

    scoped_terminal_id = terminal_id or principal.terminal_id
    if scoped_terminal_id is not None:
        stmt = stmt.where(Taquilla.terminal_id == scoped_terminal_id)
        count_stmt = count_stmt.where(Taquilla.terminal_id == scoped_terminal_id)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(Taquilla.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return TaquillaListResponse(items=items, meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post("", response_model=TaquillaOut, status_code=status.HTTP_201_CREATED)
def create_taquilla(
    payload: TaquillaCreate,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    taquilla = Taquilla(**payload.model_dump())
    db.add(taquilla)
    db.commit()
    db.refresh(taquilla)
    return taquilla


@router.get("/{taquilla_id}", response_model=TaquillaOut)
def get_taquilla(
    taquilla_id: int,
    _principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    taquilla = db.execute(select(Taquilla).where(Taquilla.id == taquilla_id)).scalar_one_or_none()
    if not taquilla:
        raise HTTPException(status_code=404, detail="Taquilla no encontrada")
    return taquilla


@router.patch("/{taquilla_id}", response_model=TaquillaOut)
def update_taquilla(
    taquilla_id: int,
    payload: TaquillaUpdate,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    taquilla = db.execute(select(Taquilla).where(Taquilla.id == taquilla_id)).scalar_one_or_none()
    if not taquilla:
        raise HTTPException(status_code=404, detail="Taquilla no encontrada")

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(taquilla, key, value)

    db.commit()
    db.refresh(taquilla)
    return taquilla


@router.delete("/{taquilla_id}", response_model=TaquillaOut)
def delete_taquilla(
    taquilla_id: int,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    taquilla = db.execute(select(Taquilla).where(Taquilla.id == taquilla_id)).scalar_one_or_none()
    if not taquilla:
        raise HTTPException(status_code=404, detail="Taquilla no encontrada")

    taquilla.estado = "INACTIVO"
    db.commit()
    db.refresh(taquilla)
    return taquilla
