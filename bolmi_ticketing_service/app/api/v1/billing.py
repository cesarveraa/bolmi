from __future__ import annotations

import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Subject, get_current_principal, require_roles
from app.models.models import Boleto, FacturaSolicitud, OrdenCobro
from app.schemas.common import PageMeta
from app.schemas.facturacion import (
    BillingReportRequest,
    BillingRequestCreate,
    BillingRequestListResponse,
    BillingRequestOut,
)

router = APIRouter(prefix="/api/v1/billing", tags=["Billing"])

TERMINAL_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


def _serialize_external_payload(
    order: OrdenCobro,
    payload: BillingRequestCreate,
    actor: Subject,
    ticket: Boleto | None = None,
) -> str:
    pricing_snapshot = {}
    split_snapshot = {}
    if order.pricing_snapshot_json:
        try:
            pricing_snapshot = json.loads(order.pricing_snapshot_json)
        except Exception:
            pricing_snapshot = {}
    if order.split_snapshot_json:
        try:
            split_snapshot = json.loads(order.split_snapshot_json)
        except Exception:
            split_snapshot = {}

    return json.dumps(
        {
            "order_id": order.id,
            "order_type": order.tipo,
            "terminal_id": order.terminal_id,
            "empresa_transporte_id": order.empresa_transporte_id,
            "amount_bs": float(order.total_amount_bs),
            "currency": order.currency,
            "pricing_snapshot": pricing_snapshot,
            "split_snapshot": split_snapshot,
            "ticket": {
                "ticket_number": ticket.ticket_number,
                "passenger_name": ticket.passenger_name,
                "trip_reference": ticket.trip_reference,
                "status": ticket.status,
            }
            if ticket
            else None,
            "buyer_user_id": actor.user_id,
            "buyer_email": actor.email or payload.delivery_email,
            "invoice_mode": payload.invoice_mode,
            "invoice_document_type": payload.invoice_document_type,
            "invoice_document_number": payload.invoice_document_number,
            "invoice_display_name": payload.invoice_display_name,
            "invoice_tax_id": payload.invoice_tax_id,
            "delivery_email": payload.delivery_email,
            "delivery_phone": payload.delivery_phone,
            "requested_by_context": actor.app_context,
        },
        separators=(",", ":"),
    )


def _ensure_billing_actor(subject: Subject) -> None:
    if subject.app_context not in {"CLIENTE", "PASAJERO", "TERMINAL"}:
        raise HTTPException(status_code=403, detail="Contexto no autorizado para facturacion")


@router.get("/requests", response_model=BillingRequestListResponse)
def list_billing_requests(
    order_id: int | None = None,
    status_filter: str | None = None,
    page: int = 1,
    page_size: int = 50,
    subject: Subject = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    _ensure_billing_actor(subject)
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)

    stmt = select(FacturaSolicitud)
    count_stmt = select(func.count()).select_from(FacturaSolicitud)
    if order_id is not None:
        stmt = stmt.where(FacturaSolicitud.orden_cobro_id == order_id)
        count_stmt = count_stmt.where(FacturaSolicitud.orden_cobro_id == order_id)
    if status_filter:
        stmt = stmt.where(FacturaSolicitud.status == status_filter)
        count_stmt = count_stmt.where(FacturaSolicitud.status == status_filter)

    if subject.app_context in {"CLIENTE", "PASAJERO"}:
        stmt = stmt.where(FacturaSolicitud.buyer_user_id == subject.user_id)
        count_stmt = count_stmt.where(FacturaSolicitud.buyer_user_id == subject.user_id)
    elif subject.terminal_id is not None:
        stmt = stmt.join(OrdenCobro, OrdenCobro.id == FacturaSolicitud.orden_cobro_id).where(OrdenCobro.terminal_id == subject.terminal_id)
        count_stmt = count_stmt.join(OrdenCobro, OrdenCobro.id == FacturaSolicitud.orden_cobro_id).where(OrdenCobro.terminal_id == subject.terminal_id)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(FacturaSolicitud.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return BillingRequestListResponse(items=[BillingRequestOut.model_validate(item) for item in items], meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post("/requests", response_model=BillingRequestOut, status_code=status.HTTP_201_CREATED)
def create_billing_request(
    payload: BillingRequestCreate,
    subject: Subject = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    _ensure_billing_actor(subject)
    order = db.execute(select(OrdenCobro).where(OrdenCobro.id == payload.order_id)).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    if order.reconciled_at is None and order.status not in {"PAID", "REMOTE_CONFIRMED"}:
        raise HTTPException(status_code=409, detail="La orden aun no esta pagada/reconciliada")
    if subject.app_context == "TERMINAL" and subject.terminal_id is not None and order.terminal_id != subject.terminal_id:
        raise HTTPException(status_code=403, detail="Orden fuera del alcance del terminal autenticado")
    ticket = db.execute(select(Boleto).where(Boleto.orden_cobro_id == order.id)).scalar_one_or_none()

    invoice_mode = payload.invoice_mode.strip().upper()
    if invoice_mode not in {"PHYSICAL", "ELECTRONIC"}:
        raise HTTPException(status_code=400, detail="invoice_mode debe ser PHYSICAL o ELECTRONIC")

    request_row = FacturaSolicitud(
        orden_cobro_id=order.id,
        buyer_user_id=subject.user_id if subject.app_context in {"CLIENTE", "PASAJERO"} else None,
        buyer_email=subject.email or payload.delivery_email,
        requested_by_context=subject.app_context,
        invoice_mode=invoice_mode,
        invoice_document_type=payload.invoice_document_type,
        invoice_document_number=payload.invoice_document_number,
        invoice_display_name=payload.invoice_display_name,
        invoice_tax_id=payload.invoice_tax_id,
        delivery_email=payload.delivery_email,
        delivery_phone=payload.delivery_phone,
        status="REQUESTED",
        external_system_name=payload.external_system_name or "CLIENT_BILLING_SYSTEM",
        external_payload_json=_serialize_external_payload(order, payload, subject, ticket),
    )
    db.add(request_row)
    db.commit()
    db.refresh(request_row)
    return BillingRequestOut.model_validate(request_row)


@router.post("/requests/{request_id}/report", response_model=BillingRequestOut)
def report_billing_request(
    request_id: int,
    payload: BillingReportRequest,
    principal: Subject = Depends(require_roles(TERMINAL_ROLES)),
    db: Session = Depends(get_db),
):
    request_row = db.execute(select(FacturaSolicitud).where(FacturaSolicitud.id == request_id)).scalar_one_or_none()
    if not request_row:
        raise HTTPException(status_code=404, detail="Solicitud de factura no encontrada")

    order = db.execute(select(OrdenCobro).where(OrdenCobro.id == request_row.orden_cobro_id)).scalar_one()
    if principal.terminal_id is not None and order.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Solicitud fuera del alcance del terminal autenticado")

    request_row.status = payload.status
    request_row.external_reference = payload.external_reference
    request_row.external_payload_json = payload.external_payload_json or request_row.external_payload_json
    request_row.last_error = payload.last_error
    if payload.status.upper() in {"REPORTED", "SENT"}:
        request_row.reported_at = datetime.utcnow()
    db.commit()
    db.refresh(request_row)
    return BillingRequestOut.model_validate(request_row)
