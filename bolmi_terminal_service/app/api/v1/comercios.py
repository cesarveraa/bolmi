from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import ComercioCatalogoItem, ComercioInterno
from app.schemas.common import PageMeta
from app.schemas.comercio import (
    ComercioCatalogoItemCreate,
    ComercioCatalogoItemListResponse,
    ComercioCatalogoItemOut,
    ComercioCatalogoItemUpdate,
    ComercioCreate,
    ComercioListResponse,
    ComercioOut,
    ComercioUpdate,
)

router = APIRouter(prefix="/api/v1/comercios", tags=["Comercios"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


@router.get("", response_model=ComercioListResponse)
def list_comercios(
    terminal_id: int | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)

    stmt = select(ComercioInterno)
    count_stmt = select(func.count()).select_from(ComercioInterno)
    scoped_terminal_id = terminal_id or principal.terminal_id
    if scoped_terminal_id is not None:
        stmt = stmt.where(ComercioInterno.terminal_id == scoped_terminal_id)
        count_stmt = count_stmt.where(ComercioInterno.terminal_id == scoped_terminal_id)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(ComercioInterno.nombre.ilike(like))
        count_stmt = count_stmt.where(ComercioInterno.nombre.ilike(like))

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(ComercioInterno.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return ComercioListResponse(items=items, meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post("", response_model=ComercioOut, status_code=status.HTTP_201_CREATED)
def create_comercio(
    payload: ComercioCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    if principal.terminal_id is not None and payload.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Comercio fuera del alcance del terminal autenticado")
    comercio = ComercioInterno(**payload.model_dump())
    db.add(comercio)
    db.commit()
    db.refresh(comercio)
    return comercio


@router.get("/{comercio_id}", response_model=ComercioOut)
def get_comercio(
    comercio_id: int,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    comercio = db.execute(select(ComercioInterno).where(ComercioInterno.id == comercio_id)).scalar_one_or_none()
    if not comercio:
        raise HTTPException(status_code=404, detail="Comercio no encontrado")
    if principal.terminal_id is not None and comercio.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Comercio fuera del alcance del terminal autenticado")
    return comercio


@router.patch("/{comercio_id}", response_model=ComercioOut)
def update_comercio(
    comercio_id: int,
    payload: ComercioUpdate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    comercio = db.execute(select(ComercioInterno).where(ComercioInterno.id == comercio_id)).scalar_one_or_none()
    if not comercio:
        raise HTTPException(status_code=404, detail="Comercio no encontrado")
    if principal.terminal_id is not None and comercio.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Comercio fuera del alcance del terminal autenticado")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(comercio, key, value)
    db.commit()
    db.refresh(comercio)
    return comercio


@router.delete("/{comercio_id}", response_model=ComercioOut)
def delete_comercio(
    comercio_id: int,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    comercio = db.execute(select(ComercioInterno).where(ComercioInterno.id == comercio_id)).scalar_one_or_none()
    if not comercio:
        raise HTTPException(status_code=404, detail="Comercio no encontrado")
    if principal.terminal_id is not None and comercio.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Comercio fuera del alcance del terminal autenticado")
    comercio.estado = "INACTIVO"
    db.commit()
    db.refresh(comercio)
    return comercio


@router.get("/{comercio_id}/catalogo", response_model=ComercioCatalogoItemListResponse)
def list_catalogo_comercio(
    comercio_id: int,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    comercio = db.execute(select(ComercioInterno).where(ComercioInterno.id == comercio_id)).scalar_one_or_none()
    if not comercio:
        raise HTTPException(status_code=404, detail="Comercio no encontrado")
    if principal.terminal_id is not None and comercio.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Comercio fuera del alcance del terminal autenticado")

    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    stmt = select(ComercioCatalogoItem).where(ComercioCatalogoItem.comercio_interno_id == comercio_id)
    count_stmt = select(func.count()).select_from(ComercioCatalogoItem).where(ComercioCatalogoItem.comercio_interno_id == comercio_id)
    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(ComercioCatalogoItem.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return ComercioCatalogoItemListResponse(items=items, meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post("/{comercio_id}/catalogo", response_model=ComercioCatalogoItemOut, status_code=status.HTTP_201_CREATED)
def create_catalogo_comercio(
    comercio_id: int,
    payload: ComercioCatalogoItemCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    comercio = db.execute(select(ComercioInterno).where(ComercioInterno.id == comercio_id)).scalar_one_or_none()
    if not comercio:
        raise HTTPException(status_code=404, detail="Comercio no encontrado")
    if principal.terminal_id is not None and comercio.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Comercio fuera del alcance del terminal autenticado")
    item = ComercioCatalogoItem(
        **payload.model_dump(exclude={"comercio_interno_id"}),
        comercio_interno_id=comercio_id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.patch("/catalogo/{item_id}", response_model=ComercioCatalogoItemOut)
def update_catalogo_comercio(
    item_id: int,
    payload: ComercioCatalogoItemUpdate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    item = db.execute(select(ComercioCatalogoItem).where(ComercioCatalogoItem.id == item_id)).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Item de catalogo no encontrado")
    comercio = db.execute(select(ComercioInterno).where(ComercioInterno.id == item.comercio_interno_id)).scalar_one()
    if principal.terminal_id is not None and comercio.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Catalogo fuera del alcance del terminal autenticado")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return item


@router.delete("/catalogo/{item_id}", response_model=ComercioCatalogoItemOut)
def delete_catalogo_comercio(
    item_id: int,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    item = db.execute(select(ComercioCatalogoItem).where(ComercioCatalogoItem.id == item_id)).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Item de catalogo no encontrado")
    comercio = db.execute(select(ComercioInterno).where(ComercioInterno.id == item.comercio_interno_id)).scalar_one()
    if principal.terminal_id is not None and comercio.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Catalogo fuera del alcance del terminal autenticado")
    item.estado = "INACTIVO"
    db.commit()
    db.refresh(item)
    return item
