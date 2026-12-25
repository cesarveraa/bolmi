from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import Boleto, OrdenCobro
from app.schemas.common import PageMeta
from app.schemas.historial import TicketHistoryResponse
from app.schemas.ordenes import ChargeOrderListResponse, ChargeOrderOut

router = APIRouter(prefix="/api/v1/history", tags=["History"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


@router.get("/orders", response_model=ChargeOrderListResponse)
def list_order_history(
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    stmt = select(OrdenCobro)
    count_stmt = select(func.count()).select_from(OrdenCobro)
    if principal.terminal_id is not None:
        stmt = stmt.where(OrdenCobro.terminal_id == principal.terminal_id)
        count_stmt = count_stmt.where(OrdenCobro.terminal_id == principal.terminal_id)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(OrdenCobro.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return ChargeOrderListResponse(items=[ChargeOrderOut.model_validate(item) for item in items], meta=PageMeta(page=page, page_size=page_size, total=total))


@router.get("/tickets", response_model=TicketHistoryResponse)
def list_ticket_history(
    order_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    stmt = select(Boleto)
    count_stmt = select(func.count()).select_from(Boleto)
    if principal.terminal_id is not None:
        stmt = stmt.where(Boleto.terminal_id == principal.terminal_id)
        count_stmt = count_stmt.where(Boleto.terminal_id == principal.terminal_id)
    if order_id is not None:
        stmt = stmt.where(Boleto.orden_cobro_id == order_id)
        count_stmt = count_stmt.where(Boleto.orden_cobro_id == order_id)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(Boleto.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return TicketHistoryResponse(items=items, meta=PageMeta(page=page, page_size=page_size, total=total))
