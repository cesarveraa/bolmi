from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import Terminal
from app.schemas.common import PageMeta
from app.schemas.terminal import TerminalCreate, TerminalListResponse, TerminalOut, TerminalUpdate

router = APIRouter(prefix="/api/v1/terminales", tags=["Terminales"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


@router.get("", response_model=TerminalListResponse)
def list_terminales(
    search: str | None = None,
    page: int = 1,
    page_size: int = 50,
    _principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)

    stmt = select(Terminal)
    count_stmt = select(func.count()).select_from(Terminal)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(Terminal.nombre.ilike(like))
        count_stmt = count_stmt.where(Terminal.nombre.ilike(like))

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(Terminal.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return TerminalListResponse(items=items, meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post("", response_model=TerminalOut, status_code=status.HTTP_201_CREATED)
def create_terminal(
    payload: TerminalCreate,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    terminal = Terminal(**payload.model_dump())
    db.add(terminal)
    db.commit()
    db.refresh(terminal)
    return terminal


@router.get("/{terminal_id}", response_model=TerminalOut)
def get_terminal(
    terminal_id: int,
    _principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    terminal = db.execute(select(Terminal).where(Terminal.id == terminal_id)).scalar_one_or_none()
    if not terminal:
        raise HTTPException(status_code=404, detail="Terminal no encontrada")
    return terminal


@router.patch("/{terminal_id}", response_model=TerminalOut)
def update_terminal(
    terminal_id: int,
    payload: TerminalUpdate,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    terminal = db.execute(select(Terminal).where(Terminal.id == terminal_id)).scalar_one_or_none()
    if not terminal:
        raise HTTPException(status_code=404, detail="Terminal no encontrada")

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(terminal, key, value)

    db.commit()
    db.refresh(terminal)
    return terminal


@router.delete("/{terminal_id}", response_model=TerminalOut)
def delete_terminal(
    terminal_id: int,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    terminal = db.execute(select(Terminal).where(Terminal.id == terminal_id)).scalar_one_or_none()
    if not terminal:
        raise HTTPException(status_code=404, detail="Terminal no encontrada")

    terminal.estado = "INACTIVO"
    db.commit()
    db.refresh(terminal)
    return terminal
