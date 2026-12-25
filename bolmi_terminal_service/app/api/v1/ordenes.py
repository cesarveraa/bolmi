from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import (
    BarrierAuthorization,
    Boleto,
    CajaSesion,
    ComercioVenta,
    DesglosePago,
    OrdenCobro,
    OrdenCobroItem,
    ParkingStay,
)
from app.schemas.common import PageMeta
from app.schemas.ordenes import (
    ChargeOrderCreate,
    ChargeOrderListResponse,
    ChargeOrderOut,
    ChargeOrderReconcileRequest,
    ChargeOrderStatusChange,
)

router = APIRouter(prefix="/api/v1/charge-orders", tags=["Charge Orders"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
FIXED_FEE_TYPES = {"FIXED_FEE", "TERMINAL_FEE", "BATHROOM_FEE", "TOLL_FEE"}


def _to_decimal(value: Decimal | float | int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _build_payment_order_payload(order: OrdenCobro) -> str:
    items = [
        {
            "item_type": item.item_type,
            "description": item.description,
            "quantity": item.quantity,
            "unit_amount_bs": float(item.unit_amount_bs),
            "total_amount_bs": float(item.total_amount_bs),
        }
        for item in order.items
    ]
    payload = {
        "type": "PAYMENT_ORDER",
        "schema_version": "bolmi_payment_order_v1",
        "order_id": str(order.id),
        "order_type": order.tipo,
        "receiver_type": order.receiver_type,
        "terminal_id": order.terminal_id,
        "taquilla_id": order.taquilla_id,
        "caja_sesion_id": order.caja_sesion_id,
        "total_amount_bs": float(order.total_amount_bs),
        "currency": order.currency,
        "buyer_mode": "READ_ONLY_CONFIRMATION",
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "expires_at": order.expires_at.isoformat() if order.expires_at else None,
        "items": items,
    }
    return json.dumps(payload, separators=(",", ":"))


@router.post("", response_model=ChargeOrderOut, status_code=201)
def create_charge_order(
    payload: ChargeOrderCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    resolved_terminal_id = payload.terminal_id or principal.terminal_id
    if resolved_terminal_id is None:
        raise HTTPException(status_code=400, detail="terminal_id es obligatorio para crear una orden")

    if payload.terminal_id and principal.terminal_id and payload.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Orden fuera del alcance del terminal autenticado")

    if not payload.items:
        raise HTTPException(status_code=400, detail="La orden debe tener al menos un item")

    if payload.caja_sesion_id is not None:
        cash_session = (
            db.execute(select(CajaSesion).where(CajaSesion.id == payload.caja_sesion_id))
            .scalar_one_or_none()
        )
        if not cash_session:
            raise HTTPException(status_code=404, detail="Caja sesion no encontrada")
        if cash_session.status != "OPEN":
            raise HTTPException(status_code=409, detail="La caja sesion no esta abierta")
    else:
        cash_session = None

    computed_total = sum(_to_decimal(item.total_amount_bs) for item in payload.items)
    if computed_total != _to_decimal(payload.total_amount_bs):
        raise HTTPException(status_code=400, detail="El total no coincide con la suma de items")

    order = OrdenCobro(
        external_ref=payload.external_ref,
        tipo=payload.tipo,
        receiver_type=payload.receiver_type,
        buyer_reference=payload.buyer_reference,
        terminal_id=resolved_terminal_id,
        taquilla_id=payload.taquilla_id or principal.taquilla_id,
        empresa_transporte_id=payload.empresa_transporte_id,
        comercio_interno_id=payload.comercio_interno_id,
        parking_stay_id=payload.parking_stay_id,
        caja_sesion_id=payload.caja_sesion_id or (cash_session.id if cash_session else None),
        seller_user_id=principal.user_id,
        usuario_terminal_id=principal.usuario_terminal_id,
        total_amount_bs=payload.total_amount_bs,
        currency=payload.currency,
        status="READY_FOR_PAYMENT",
        pricing_snapshot_json=payload.pricing_snapshot_json,
        split_snapshot_json=payload.split_snapshot_json,
        ble_payload_hint_json=None,
        expires_at=payload.expires_at,
    )
    db.add(order)
    db.flush()

    for item in payload.items:
        db.add(
            OrdenCobroItem(
                orden_cobro_id=order.id,
                item_type=item.item_type,
                description=item.description,
                quantity=item.quantity,
                unit_amount_bs=item.unit_amount_bs,
                total_amount_bs=item.total_amount_bs,
                metadata_json=item.metadata_json,
            ),
        )

    db.flush()
    order.ble_payload_hint_json = payload.ble_payload_hint_json or _build_payment_order_payload(order)
    db.commit()
    db.refresh(order)
    return ChargeOrderOut.model_validate(order)


@router.get("", response_model=ChargeOrderListResponse)
def list_charge_orders(
    terminal_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)

    stmt = select(OrdenCobro)
    count_stmt = select(func.count()).select_from(OrdenCobro)
    scoped_terminal_id = terminal_id or principal.terminal_id
    if scoped_terminal_id is not None:
        stmt = stmt.where(OrdenCobro.terminal_id == scoped_terminal_id)
        count_stmt = count_stmt.where(OrdenCobro.terminal_id == scoped_terminal_id)
    if status:
        stmt = stmt.where(OrdenCobro.status == status)
        count_stmt = count_stmt.where(OrdenCobro.status == status)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(OrdenCobro.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return ChargeOrderListResponse(items=[ChargeOrderOut.model_validate(item) for item in items], meta=PageMeta(page=page, page_size=page_size, total=total))


@router.get("/{order_id}", response_model=ChargeOrderOut)
def get_charge_order(
    order_id: int,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    order = db.execute(select(OrdenCobro).where(OrdenCobro.id == order_id)).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    if principal.terminal_id is not None and order.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Orden fuera del alcance del terminal autenticado")
    return ChargeOrderOut.model_validate(order)


@router.post("/{order_id}/status", response_model=ChargeOrderOut)
def change_charge_order_status(
    order_id: int,
    payload: ChargeOrderStatusChange,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    order = db.execute(select(OrdenCobro).where(OrdenCobro.id == order_id)).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    if _principal.terminal_id is not None and order.terminal_id != _principal.terminal_id:
        raise HTTPException(status_code=403, detail="Orden fuera del alcance del terminal autenticado")

    order.status = payload.status
    order.status_reason = payload.reason
    order.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(order)
    return ChargeOrderOut.model_validate(order)


@router.post("/{order_id}/reconcile", response_model=ChargeOrderOut)
def reconcile_charge_order(
    order_id: int,
    payload: ChargeOrderReconcileRequest,
    _principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    order = db.execute(select(OrdenCobro).where(OrdenCobro.id == order_id)).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    if _principal.terminal_id is not None and order.terminal_id != _principal.terminal_id:
        raise HTTPException(status_code=403, detail="Orden fuera del alcance del terminal autenticado")
    if order.reconciled_at is not None:
        raise HTTPException(status_code=409, detail="La orden ya fue reconciliada")
    if payload.payment_tx_id and order.payment_tx_id and order.payment_tx_id != payload.payment_tx_id:
        raise HTTPException(status_code=409, detail="La orden ya tiene otro tx_id asociado")

    order.status = payload.final_status
    order.status_reason = payload.reconciliation_note
    order.payment_token_id = payload.payment_token_id
    order.payment_tx_id = payload.payment_tx_id
    order.reconciled_at = datetime.utcnow()

    if payload.breakdown_items:
        for item in payload.breakdown_items:
            db.add(
                DesglosePago(
                    orden_cobro_id=order.id,
                    recipient_type=item.recipient_type,
                    recipient_reference=item.recipient_reference,
                    amount_bs=item.amount_bs,
                    currency=item.currency,
                    status=item.status,
                    settlement_mode=item.settlement_mode,
                    destination_account_ref=item.destination_account_ref,
                    liquidation_status=item.liquidation_status or "PENDING",
                    metadata_json=item.metadata_json,
                ),
            )
    elif order.tipo in FIXED_FEE_TYPES:
        db.add(
            DesglosePago(
                orden_cobro_id=order.id,
                recipient_type="TERMINAL",
                recipient_reference=str(order.terminal_id) if order.terminal_id is not None else None,
                amount_bs=order.total_amount_bs,
                currency=order.currency,
                status="RECONCILED",
                settlement_mode="DIRECT",
                liquidation_status="PENDING",
                metadata_json=json.dumps({"source": "auto_fixed_fee"}),
            ),
        )
    elif order.split_snapshot_json:
        try:
            split_payload = json.loads(order.split_snapshot_json)
        except Exception:
            split_payload = {}
        for item in split_payload.get("items", []):
            amount_bs = item.get("amount_bs")
            if amount_bs in (None, 0, "0", "0.0", "0.00"):
                continue
            db.add(
                DesglosePago(
                    orden_cobro_id=order.id,
                    recipient_type=str(item.get("recipient_type") or "UNSPECIFIED"),
                    recipient_reference=item.get("recipient_reference"),
                    amount_bs=amount_bs,
                    currency=order.currency,
                    status=str(item.get("status") or "RECONCILED"),
                    settlement_mode=item.get("settlement_mode"),
                    destination_account_ref=item.get("destination_account_ref"),
                    liquidation_status=str(item.get("liquidation_status") or "PENDING"),
                    metadata_json=json.dumps({"source": "auto_ticket_sale_split"}),
                ),
            )

    if order.tipo == "TICKET_SALE" and payload.emit_ticket:
        db.add(
            Boleto(
                orden_cobro_id=order.id,
                terminal_id=order.terminal_id,
                empresa_transporte_id=order.empresa_transporte_id,
                ticket_number=payload.ticket_number or f"TKT-{order.id}",
                passenger_name=payload.passenger_name,
                trip_reference=payload.trip_reference,
                total_amount_bs=order.total_amount_bs,
                currency=order.currency,
                status="ISSUED",
            ),
        )

    if order.tipo == "PARKING_EXIT" and order.parking_stay_id is not None:
        stay = db.execute(select(ParkingStay).where(ParkingStay.id == order.parking_stay_id)).scalar_one_or_none()
        if stay:
            stay.status = "PAID" if payload.final_status == "PAID" else "PAYMENT_REJECTED"
            stay.payment_validation_status = "VALIDATED" if payload.final_status == "PAID" else "REJECTED"
            stay.barrier_status = "AUTHORIZED" if payload.final_status == "PAID" else "HOLD"
            if payload.final_status == "PAID":
                db.add(
                    BarrierAuthorization(
                        parking_stay_id=stay.id,
                        decision="OPEN_GRANTED",
                        reason="Pago validado via reconcile",
                    ),
                )

    if order.tipo == "INTERNAL_COMMERCE" and order.comercio_interno_id is not None:
        sale = db.execute(select(ComercioVenta).where(ComercioVenta.orden_cobro_id == order.id)).scalar_one_or_none()
        if sale:
            sale.status = "PAID" if payload.final_status == "PAID" else "PAYMENT_REJECTED"
            if payload.final_status == "PAID":
                sale.reconciled_at = datetime.utcnow()

    db.commit()
    db.refresh(order)
    return ChargeOrderOut.model_validate(order)
