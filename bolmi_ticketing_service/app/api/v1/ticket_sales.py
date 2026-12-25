from __future__ import annotations

import json
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import CajaSesion, OrdenCobro, OrdenCobroItem, TarifaPasaje
from app.schemas.ordenes import ChargeOrderOut
from app.schemas.ticket_sales import (
    TicketSaleOrderCreate,
    TicketSaleQuoteItemOut,
    TicketSaleQuoteOut,
    TicketSaleQuoteRequest,
)

router = APIRouter(prefix="/api/v1/ticket-sales", tags=["Ticket Sales"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


def _to_decimal(value: Decimal | float | int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _payment_order_payload(order: OrdenCobro) -> str:
    pricing_snapshot = {}
    if order.pricing_snapshot_json:
        try:
            pricing_snapshot = json.loads(order.pricing_snapshot_json)
        except Exception:
            pricing_snapshot = {}

    return json.dumps(
        {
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
            "metadata": {
                "sale_category": "TICKET_SALE",
                "empresa_transporte_id": order.empresa_transporte_id,
                "passenger_name": pricing_snapshot.get("passenger_name"),
                "trip_reference": pricing_snapshot.get("trip_reference"),
                "pricing_items": pricing_snapshot.get("items", []),
            },
            "items": [
                {
                    "item_type": item.item_type,
                    "description": item.description,
                    "quantity": item.quantity,
                    "unit_amount_bs": float(item.unit_amount_bs),
                    "total_amount_bs": float(item.total_amount_bs),
                }
                for item in order.items
            ],
        },
        separators=(",", ":"),
    )


def _quote(
    db: Session,
    terminal_id: int,
    empresa_transporte_id: int | None,
    items: list,
) -> TicketSaleQuoteOut:
    if not items:
        raise HTTPException(status_code=400, detail="La venta debe incluir al menos una tarifa")

    fare_ids = [item.fare_id for item in items]
    fares = list(
        db.execute(
            select(TarifaPasaje).where(
                TarifaPasaje.id.in_(fare_ids),
                TarifaPasaje.terminal_id == terminal_id,
            ),
        ).scalars().all(),
    )
    fare_map = {fare.id: fare for fare in fares}
    if len(fare_map) != len(set(fare_ids)):
        raise HTTPException(status_code=404, detail="Una o mas tarifas no existen para este terminal")

    total = Decimal("0.00")
    terminal_amount = Decimal("0.00")
    company_amount = Decimal("0.00")
    quoted_items: list[TicketSaleQuoteItemOut] = []
    pricing_items: list[dict] = []
    split_items: list[dict] = []

    for requested in items:
        fare = fare_map[requested.fare_id]
        if fare.status != "ACTIVE":
            raise HTTPException(status_code=409, detail=f"La tarifa {fare.code} no esta activa")
        if empresa_transporte_id is not None and fare.empresa_transporte_id not in {None, empresa_transporte_id}:
            raise HTTPException(status_code=409, detail=f"La tarifa {fare.code} pertenece a otra empresa")

        quantity = int(requested.quantity)
        line_total = (_to_decimal(fare.total_amount_bs) * quantity).quantize(Decimal("0.01"))
        line_terminal = (_to_decimal(fare.terminal_fee_bs) * quantity).quantize(Decimal("0.01"))
        line_company = (_to_decimal(fare.company_amount_bs) * quantity).quantize(Decimal("0.01"))
        total += line_total
        terminal_amount += line_terminal
        company_amount += line_company

        quoted_items.append(
            TicketSaleQuoteItemOut(
                fare_id=fare.id,
                code=fare.code,
                name=fare.name,
                quantity=quantity,
                passenger_amount_bs=_to_decimal(fare.passenger_amount_bs),
                terminal_fee_bs=line_terminal,
                company_amount_bs=line_company,
                total_amount_bs=line_total,
            ),
        )
        pricing_items.append(
            {
                "fare_id": fare.id,
                "code": fare.code,
                "name": fare.name,
                "origin_label": fare.origin_label,
                "destination_label": fare.destination_label,
                "quantity": quantity,
                "passenger_amount_bs": float(_to_decimal(fare.passenger_amount_bs)),
                "terminal_fee_bs": float(_to_decimal(fare.terminal_fee_bs)),
                "company_amount_bs": float(_to_decimal(fare.company_amount_bs)),
                "total_amount_bs": float(line_total),
            }
        )

    if terminal_amount > 0:
        split_items.append({"recipient_type": "TERMINAL", "amount_bs": float(terminal_amount), "status": "PENDING"})
    if company_amount > 0:
        split_items.append(
            {
                "recipient_type": "EMPRESA_TRANSPORTE",
                "recipient_reference": str(empresa_transporte_id) if empresa_transporte_id is not None else None,
                "amount_bs": float(company_amount),
                "status": "PENDING",
            }
        )

    return TicketSaleQuoteOut(
        terminal_id=terminal_id,
        empresa_transporte_id=empresa_transporte_id,
        currency="BOB",
        items=quoted_items,
        total_amount_bs=total.quantize(Decimal("0.01")),
        pricing_snapshot_json=json.dumps(
            {
                "mode": "ticket_sale",
                "terminal_id": terminal_id,
                "empresa_transporte_id": empresa_transporte_id,
                "items": pricing_items,
                "total_amount_bs": float(total),
            },
            separators=(",", ":"),
        ),
        split_snapshot_json=json.dumps(
            {
                "items": split_items,
                "terminal_amount_bs": float(terminal_amount),
                "company_amount_bs": float(company_amount),
                "total_amount_bs": float(total),
            },
            separators=(",", ":"),
        ),
    )


@router.post("/quote", response_model=TicketSaleQuoteOut)
def quote_ticket_sale(
    payload: TicketSaleQuoteRequest,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    terminal_id = payload.terminal_id or principal.terminal_id
    if terminal_id is None:
        raise HTTPException(status_code=400, detail="terminal_id es obligatorio")
    if principal.terminal_id is not None and terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Cotizacion fuera del alcance del terminal autenticado")
    return _quote(db, terminal_id, payload.empresa_transporte_id, payload.items)


@router.post("/orders", response_model=ChargeOrderOut, status_code=status.HTTP_201_CREATED)
def create_ticket_sale_order(
    payload: TicketSaleOrderCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    terminal_id = payload.terminal_id or principal.terminal_id
    if terminal_id is None:
        raise HTTPException(status_code=400, detail="terminal_id es obligatorio")
    if principal.terminal_id is not None and terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Venta fuera del alcance del terminal autenticado")

    if payload.caja_sesion_id is not None:
        cash_session = db.execute(select(CajaSesion).where(CajaSesion.id == payload.caja_sesion_id)).scalar_one_or_none()
        if not cash_session:
            raise HTTPException(status_code=404, detail="Caja sesion no encontrada")
        if cash_session.status != "OPEN":
            raise HTTPException(status_code=409, detail="La caja sesion no esta abierta")

    quote = _quote(db, terminal_id, payload.empresa_transporte_id, payload.items)
    pricing_snapshot = json.loads(quote.pricing_snapshot_json)
    pricing_snapshot["passenger_name"] = payload.passenger_name
    pricing_snapshot["trip_reference"] = payload.trip_reference

    order = OrdenCobro(
        external_ref=payload.external_ref,
        tipo="TICKET_SALE",
        receiver_type="TICKET_SELLER",
        buyer_reference=payload.buyer_reference,
        terminal_id=terminal_id,
        taquilla_id=payload.taquilla_id or principal.taquilla_id,
        empresa_transporte_id=payload.empresa_transporte_id,
        caja_sesion_id=payload.caja_sesion_id,
        seller_user_id=principal.user_id,
        usuario_terminal_id=principal.usuario_terminal_id,
        total_amount_bs=quote.total_amount_bs,
        currency=quote.currency,
        status="READY_FOR_PAYMENT",
        pricing_snapshot_json=json.dumps(pricing_snapshot, separators=(",", ":")),
        split_snapshot_json=quote.split_snapshot_json,
    )
    db.add(order)
    db.flush()

    for item in quote.items:
        db.add(
            OrdenCobroItem(
                orden_cobro_id=order.id,
                item_type="TICKET_FARE",
                description=item.name,
                quantity=item.quantity,
                unit_amount_bs=_to_decimal(item.total_amount_bs / item.quantity),
                total_amount_bs=item.total_amount_bs,
                metadata_json=json.dumps(
                    {
                        "fare_id": item.fare_id,
                        "fare_code": item.code,
                        "passenger_name": payload.passenger_name,
                        "trip_reference": payload.trip_reference,
                    },
                    separators=(",", ":"),
                ),
            ),
        )

    db.flush()
    order.ble_payload_hint_json = _payment_order_payload(order)
    db.commit()
    db.refresh(order)
    return ChargeOrderOut.model_validate(order)
