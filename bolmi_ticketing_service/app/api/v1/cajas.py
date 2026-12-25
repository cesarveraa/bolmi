from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import CajaSesion
from app.schemas.caja import (
    CashSessionCloseRequest,
    CashSessionListResponse,
    CashSessionOpenRequest,
    CashSessionOut,
)
from app.schemas.common import PageMeta

router = APIRouter(prefix="/api/v1/cash-sessions", tags=["Cash Sessions"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


@router.get("", response_model=CashSessionListResponse)
def list_cash_sessions(
    status_filter: str | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)

    stmt = select(CajaSesion)
    count_stmt = select(func.count()).select_from(CajaSesion)
    if principal.terminal_id is not None:
        stmt = stmt.where(CajaSesion.terminal_id == principal.terminal_id)
        count_stmt = count_stmt.where(CajaSesion.terminal_id == principal.terminal_id)
    if status_filter:
        stmt = stmt.where(CajaSesion.status == status_filter)
        count_stmt = count_stmt.where(CajaSesion.status == status_filter)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(CajaSesion.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return CashSessionListResponse(
        items=[CashSessionOut.model_validate(item) for item in items],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@router.post("/open", response_model=CashSessionOut, status_code=status.HTTP_201_CREATED)
def open_cash_session(
    payload: CashSessionOpenRequest,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    scoped_terminal_id = payload.terminal_id or principal.terminal_id
    scoped_taquilla_id = payload.taquilla_id or principal.taquilla_id
    if scoped_terminal_id is None:
        raise HTTPException(status_code=400, detail="terminal_id es obligatorio para abrir caja")
    existing_open = (
        db.execute(
            select(CajaSesion).where(
                CajaSesion.terminal_id == scoped_terminal_id,
                CajaSesion.taquilla_id == scoped_taquilla_id,
                CajaSesion.status == "OPEN",
            )
        )
        .scalar_one_or_none()
    )
    if existing_open:
        return CashSessionOut.model_validate(existing_open)

    session = CajaSesion(
        terminal_id=scoped_terminal_id,
        taquilla_id=scoped_taquilla_id,
        opened_by_user_id=principal.user_id,
        usuario_terminal_id=principal.usuario_terminal_id,
        opening_amount_bs=payload.opening_amount_bs,
        currency=payload.currency,
        status="OPEN",
        notes=payload.notes,
        opened_at=datetime.utcnow(),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return CashSessionOut.model_validate(session)


@router.post("/{cash_session_id}/close", response_model=CashSessionOut)
def close_cash_session(
    cash_session_id: int,
    payload: CashSessionCloseRequest,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    session = db.execute(select(CajaSesion).where(CajaSesion.id == cash_session_id)).scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Caja no encontrada")
    if principal.terminal_id is not None and session.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Caja fuera del alcance del terminal autenticado")
    if session.status != "OPEN":
        return CashSessionOut.model_validate(session)

    session.closing_amount_bs = payload.closing_amount_bs
    session.expected_amount_bs = payload.expected_amount_bs
    session.difference_amount_bs = payload.difference_amount_bs
    session.status = "CLOSED"
    session.closed_at = datetime.utcnow()
    session.notes = payload.notes or session.notes
    db.commit()
    db.refresh(session)
    return CashSessionOut.model_validate(session)


@router.get("/{cash_session_id}", response_model=CashSessionOut)
def get_cash_session(
    cash_session_id: int,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    session = db.execute(select(CajaSesion).where(CajaSesion.id == cash_session_id)).scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Caja no encontrada")
    if principal.terminal_id is not None and session.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Caja fuera del alcance del terminal autenticado")
    return CashSessionOut.model_validate(session)
