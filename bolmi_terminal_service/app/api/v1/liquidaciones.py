from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import DesglosePago, OrdenCobro
from app.schemas.common import PageMeta
from app.schemas.liquidaciones import (
    LiquidationStatusUpdate,
    PaymentBreakdownListResponse,
    PaymentBreakdownOut,
)

router = APIRouter(prefix="/api/v1/liquidaciones", tags=["Liquidaciones"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


@router.get("/desgloses", response_model=PaymentBreakdownListResponse)
def list_breakdowns(
    order_id: int | None = None,
    recipient_type: str | None = None,
    liquidation_status: str | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    stmt = select(DesglosePago)
    count_stmt = select(func.count()).select_from(DesglosePago)

    if principal.terminal_id is not None:
        stmt = stmt.join(OrdenCobro, OrdenCobro.id == DesglosePago.orden_cobro_id).where(
            OrdenCobro.terminal_id == principal.terminal_id,
        )
        count_stmt = count_stmt.join(OrdenCobro, OrdenCobro.id == DesglosePago.orden_cobro_id).where(
            OrdenCobro.terminal_id == principal.terminal_id,
        )
    if order_id is not None:
        stmt = stmt.where(DesglosePago.orden_cobro_id == order_id)
        count_stmt = count_stmt.where(DesglosePago.orden_cobro_id == order_id)
    if recipient_type:
        stmt = stmt.where(DesglosePago.recipient_type == recipient_type)
        count_stmt = count_stmt.where(DesglosePago.recipient_type == recipient_type)
    if liquidation_status:
        stmt = stmt.where(DesglosePago.liquidation_status == liquidation_status)
        count_stmt = count_stmt.where(DesglosePago.liquidation_status == liquidation_status)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(DesglosePago.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return PaymentBreakdownListResponse(
        items=[PaymentBreakdownOut.model_validate(item) for item in items],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@router.post("/desgloses/{breakdown_id}/status", response_model=PaymentBreakdownOut)
def update_breakdown_status(
    breakdown_id: int,
    payload: LiquidationStatusUpdate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    breakdown = (
        db.execute(select(DesglosePago).where(DesglosePago.id == breakdown_id)).scalar_one_or_none()
    )
    if not breakdown:
        raise HTTPException(status_code=404, detail="Desglose no encontrado")

    order = db.execute(
        select(OrdenCobro).where(OrdenCobro.id == breakdown.orden_cobro_id),
    ).scalar_one()
    if principal.terminal_id is not None and order.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Desglose fuera del alcance del terminal autenticado")

    breakdown.liquidation_status = payload.liquidation_status
    breakdown.liquidation_reference = payload.liquidation_reference
    if payload.destination_account_ref is not None:
        breakdown.destination_account_ref = payload.destination_account_ref
    if payload.liquidation_status.upper() in {"SETTLED", "PAID_OUT", "COMPLETED"}:
        breakdown.settled_at = datetime.utcnow()
    db.commit()
    db.refresh(breakdown)
    return PaymentBreakdownOut.model_validate(breakdown)
