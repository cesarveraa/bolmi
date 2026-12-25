from __future__ import annotations

import json
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_UP

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import (
    BarrierAuthorization,
    CajaSesion,
    OrdenCobro,
    OrdenCobroItem,
    ParkingLaneRef,
    ParkingPlateEvent,
    ParkingStay,
    ParkingTarifaRef,
)
from app.schemas.common import PageMeta
from app.schemas.ordenes import ChargeOrderOut
from app.schemas.parking import (
    BarrierAuthorizationListResponse,
    BarrierAuthorizationOut,
    BarrierAuthorizationRequest,
    ParkingChargeOrderCreate,
    ParkingChargeOrderOut,
    ParkingEventIngestOut,
    ParkingPlateEventIngestRequest,
    ParkingPlateEventOut,
    ParkingQuoteOut,
    ParkingStayListResponse,
    ParkingStayOut,
)

router = APIRouter(prefix="/api/v1/parking", tags=["Parking"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


def _to_decimal(value: Decimal | float | int | None) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _load_tariff(db: Session, terminal_id: int, tarifa_id: int | None):
    stmt = select(ParkingTarifaRef)
    if tarifa_id is not None:
        stmt = stmt.where(ParkingTarifaRef.c.id == tarifa_id)
    else:
        stmt = stmt.where(
            ParkingTarifaRef.c.terminal_id == terminal_id,
            ParkingTarifaRef.c.estado == "ACTIVO",
        ).order_by(ParkingTarifaRef.c.id.asc())
    tarifa = db.execute(stmt).mappings().first()
    if not tarifa:
        raise HTTPException(status_code=404, detail="Tarifa de parqueo no encontrada")
    if int(tarifa["terminal_id"]) != terminal_id:
        raise HTTPException(status_code=403, detail="Tarifa fuera del alcance del terminal autenticado")
    return tarifa


def _compute_quote(stay: ParkingStay, tarifa) -> ParkingQuoteOut:
    if stay.entry_at is None or stay.exit_at is None:
        raise HTTPException(status_code=409, detail="La estancia aun no tiene entrada y salida completas")

    stayed_minutes = max(0, int((stay.exit_at - stay.entry_at).total_seconds() // 60))
    tolerance = int(tarifa["tolerance_minutes"] or 0)
    fraction_minutes = max(1, int(tarifa["fraction_minutes"] or 30))
    base_amount = _to_decimal(tarifa["base_amount_bs"])
    fraction_amount = _to_decimal(tarifa["fraction_amount_bs"])

    billable_minutes = max(0, stayed_minutes - tolerance)
    total = Decimal("0.00")
    if billable_minutes > 0:
        fractions = (
            Decimal(str(billable_minutes)) / Decimal(str(fraction_minutes))
        ).quantize(Decimal("1"), rounding=ROUND_UP)
        total = base_amount + (max(0, int(fractions) - 1) * fraction_amount)
    max_amount = tarifa.get("max_amount_bs")
    if max_amount is not None:
        total = min(total, _to_decimal(max_amount))

    snapshot = json.dumps(
        {
            "mode": "parking",
            "plate_number": stay.plate_number,
            "entry_at": stay.entry_at.isoformat() if stay.entry_at else None,
            "exit_at": stay.exit_at.isoformat() if stay.exit_at else None,
            "stayed_minutes": stayed_minutes,
            "billable_minutes": billable_minutes,
            "tariff": {
                "id": int(tarifa["id"]),
                "code": tarifa["code"],
                "name": tarifa["name"],
                "tolerance_minutes": tolerance,
                "fraction_minutes": fraction_minutes,
                "base_amount_bs": float(base_amount),
                "fraction_amount_bs": float(fraction_amount),
                "max_amount_bs": float(_to_decimal(max_amount)) if max_amount is not None else None,
            },
            "total_amount_bs": float(total),
        },
        separators=(",", ":"),
    )
    return ParkingQuoteOut(
        terminal_id=stay.terminal_id,
        parking_tarifa_id=stay.parking_tarifa_id,
        plate_number=stay.plate_number,
        stayed_minutes=stayed_minutes,
        billable_minutes=billable_minutes,
        currency=stay.currency,
        total_amount_bs=total,
        pricing_snapshot_json=snapshot,
    )


def _parking_payload(order: OrdenCobro) -> str:
    snapshot = {}
    if order.pricing_snapshot_json:
        try:
            snapshot = json.loads(order.pricing_snapshot_json)
        except Exception:
            snapshot = {}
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
            "metadata": {
                "sale_category": "PARKING_EXIT",
                "plate_number": snapshot.get("plate_number"),
                "stayed_minutes": snapshot.get("stayed_minutes"),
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


@router.post("/plate-events/ingest", response_model=ParkingEventIngestOut, status_code=status.HTTP_201_CREATED)
def ingest_plate_event(
    payload: ParkingPlateEventIngestRequest,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    terminal_id = payload.terminal_id or principal.terminal_id
    if terminal_id is None:
        raise HTTPException(status_code=400, detail="terminal_id es obligatorio")
    if principal.terminal_id is not None and terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Evento fuera del alcance del terminal autenticado")
    if payload.parking_lane_id is not None:
        lane = db.execute(
            select(ParkingLaneRef).where(ParkingLaneRef.c.id == payload.parking_lane_id),
        ).mappings().first()
        if not lane:
            raise HTTPException(status_code=404, detail="Carril de parqueo no encontrado")
    occurred_at = payload.occurred_at or datetime.utcnow()
    event = ParkingPlateEvent(
        terminal_id=terminal_id,
        parking_lane_id=payload.parking_lane_id,
        plate_number=payload.plate_number.upper().strip(),
        event_type=payload.event_type.upper(),
        source_type=payload.source_type.upper(),
        gate_code=payload.gate_code,
        capture_image_url=payload.capture_image_url,
        raw_payload_json=payload.raw_payload_json,
        correlation_key=payload.correlation_key,
        occurred_at=occurred_at,
    )
    db.add(event)
    db.flush()

    if event.event_type == "ENTRY":
        tarifa = _load_tariff(db, terminal_id, payload.parking_tarifa_id)
        stay = ParkingStay(
            terminal_id=terminal_id,
            parking_tarifa_id=int(tarifa["id"]),
            plate_number=event.plate_number,
            entry_event_id=event.id,
            entry_at=occurred_at,
            status="OPEN",
            payment_validation_status="NOT_REQUIRED",
            barrier_status="HOLD",
            vehicle_category=payload.vehicle_category,
            audit_log_json=json.dumps(
                [{"event": "ENTRY_REGISTERED", "at": occurred_at.isoformat()}],
                separators=(",", ":"),
            ),
        )
        db.add(stay)
        db.commit()
        db.refresh(event)
        db.refresh(stay)
        return ParkingEventIngestOut(
            event=ParkingPlateEventOut.model_validate(event),
            stay=ParkingStayOut.model_validate(stay),
            quote=None,
        )

    open_stay = db.execute(
        select(ParkingStay)
        .where(
            ParkingStay.terminal_id == terminal_id,
            ParkingStay.plate_number == event.plate_number,
            ParkingStay.status.in_(["OPEN", "ENTRY_REGISTERED"]),
        )
        .order_by(desc(ParkingStay.id)),
    ).scalars().first()

    if not open_stay:
        stay = ParkingStay(
            terminal_id=terminal_id,
            parking_tarifa_id=payload.parking_tarifa_id,
            plate_number=event.plate_number,
            exit_event_id=event.id,
            exit_at=occurred_at,
            status="EXIT_WITHOUT_ENTRY",
            payment_validation_status="REVIEW_REQUIRED",
            barrier_status="HOLD",
            vehicle_category=payload.vehicle_category,
            audit_log_json=json.dumps(
                [{"event": "EXIT_WITHOUT_ENTRY", "at": occurred_at.isoformat()}],
                separators=(",", ":"),
            ),
        )
        db.add(stay)
        db.commit()
        db.refresh(event)
        db.refresh(stay)
        return ParkingEventIngestOut(
            event=ParkingPlateEventOut.model_validate(event),
            stay=ParkingStayOut.model_validate(stay),
            quote=None,
        )

    tarifa = _load_tariff(db, terminal_id, open_stay.parking_tarifa_id)
    open_stay.exit_event_id = event.id
    open_stay.exit_at = occurred_at
    quote = _compute_quote(open_stay, tarifa)
    open_stay.stayed_minutes = quote.stayed_minutes
    open_stay.total_amount_bs = quote.total_amount_bs
    open_stay.currency = quote.currency
    open_stay.pricing_snapshot_json = quote.pricing_snapshot_json
    open_stay.status = "PAYMENT_PENDING"
    open_stay.payment_validation_status = "PENDING"
    open_stay.barrier_status = "HOLD"
    open_stay.audit_log_json = json.dumps(
        [
            {"event": "ENTRY_REGISTERED", "at": open_stay.entry_at.isoformat() if open_stay.entry_at else None},
            {"event": "EXIT_DETECTED", "at": occurred_at.isoformat()},
        ],
        separators=(",", ":"),
    )
    db.commit()
    db.refresh(event)
    db.refresh(open_stay)
    return ParkingEventIngestOut(
        event=ParkingPlateEventOut.model_validate(event),
        stay=ParkingStayOut.model_validate(open_stay),
        quote=quote,
    )


@router.get("/plate-events")
def list_plate_events(
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    stmt = select(ParkingPlateEvent)
    count_stmt = select(func.count()).select_from(ParkingPlateEvent)
    if principal.terminal_id is not None:
        stmt = stmt.where(ParkingPlateEvent.terminal_id == principal.terminal_id)
        count_stmt = count_stmt.where(ParkingPlateEvent.terminal_id == principal.terminal_id)
    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(ParkingPlateEvent.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return {
        "items": [ParkingPlateEventOut.model_validate(item) for item in items],
        "meta": PageMeta(page=page, page_size=page_size, total=total),
    }


@router.get("/stays", response_model=ParkingStayListResponse)
def list_parking_stays(
    status_filter: str | None = None,
    plate_number: str | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    stmt = select(ParkingStay)
    count_stmt = select(func.count()).select_from(ParkingStay)
    if principal.terminal_id is not None:
        stmt = stmt.where(ParkingStay.terminal_id == principal.terminal_id)
        count_stmt = count_stmt.where(ParkingStay.terminal_id == principal.terminal_id)
    if status_filter:
        stmt = stmt.where(ParkingStay.status == status_filter)
        count_stmt = count_stmt.where(ParkingStay.status == status_filter)
    if plate_number:
        normalized = plate_number.upper().strip()
        stmt = stmt.where(ParkingStay.plate_number == normalized)
        count_stmt = count_stmt.where(ParkingStay.plate_number == normalized)
    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(ParkingStay.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return ParkingStayListResponse(
        items=[ParkingStayOut.model_validate(item) for item in items],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@router.get("/stays/{stay_id}", response_model=ParkingStayOut)
def get_parking_stay(
    stay_id: int,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    stay = db.execute(select(ParkingStay).where(ParkingStay.id == stay_id)).scalar_one_or_none()
    if not stay:
        raise HTTPException(status_code=404, detail="Estancia de parqueo no encontrada")
    if principal.terminal_id is not None and stay.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Estancia fuera del alcance del terminal autenticado")
    return ParkingStayOut.model_validate(stay)


@router.post("/stays/{stay_id}/charge-order", response_model=ParkingChargeOrderOut)
def create_charge_order_for_stay(
    stay_id: int,
    payload: ParkingChargeOrderCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    stay = db.execute(select(ParkingStay).where(ParkingStay.id == stay_id)).scalar_one_or_none()
    if not stay:
        raise HTTPException(status_code=404, detail="Estancia de parqueo no encontrada")
    if principal.terminal_id is not None and stay.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Estancia fuera del alcance del terminal autenticado")
    if stay.exit_at is None:
        raise HTTPException(status_code=409, detail="La estancia aun no tiene salida registrada")
    if stay.charge_order_id is not None:
        order = db.execute(select(OrdenCobro).where(OrdenCobro.id == stay.charge_order_id)).scalar_one_or_none()
        if order:
            return ParkingChargeOrderOut(stay=ParkingStayOut.model_validate(stay), order=ChargeOrderOut.model_validate(order))

    if payload.caja_sesion_id is not None:
        cash_session = db.execute(select(CajaSesion).where(CajaSesion.id == payload.caja_sesion_id)).scalar_one_or_none()
        if not cash_session or cash_session.status != "OPEN":
            raise HTTPException(status_code=409, detail="La caja sesion no esta abierta")

    order = OrdenCobro(
        tipo="PARKING_EXIT",
        receiver_type="TERMINAL_DIRECT",
        buyer_reference=payload.buyer_reference,
        terminal_id=stay.terminal_id,
        taquilla_id=payload.taquilla_id or principal.taquilla_id,
        parking_stay_id=stay.id,
        caja_sesion_id=payload.caja_sesion_id,
        seller_user_id=principal.user_id,
        usuario_terminal_id=principal.usuario_terminal_id,
        total_amount_bs=stay.total_amount_bs,
        currency=stay.currency,
        status="READY_FOR_PAYMENT",
        pricing_snapshot_json=stay.pricing_snapshot_json,
        split_snapshot_json=json.dumps(
            {
                "items": [
                    {
                        "recipient_type": "TERMINAL",
                        "recipient_reference": str(stay.terminal_id),
                        "amount_bs": float(_to_decimal(stay.total_amount_bs)),
                        "status": "PENDING",
                        "settlement_mode": "DIRECT",
                    }
                ],
                "total_amount_bs": float(_to_decimal(stay.total_amount_bs)),
            },
            separators=(",", ":"),
        ),
        expires_at=payload.expires_at,
    )
    db.add(order)
    db.flush()
    db.add(
        OrdenCobroItem(
            orden_cobro_id=order.id,
            item_type="PARKING_STAY",
            description=f"Estadia de parqueo {stay.plate_number}",
            quantity=1,
            unit_amount_bs=stay.total_amount_bs,
            total_amount_bs=stay.total_amount_bs,
            metadata_json=stay.pricing_snapshot_json,
        ),
    )
    db.flush()
    order.ble_payload_hint_json = _parking_payload(order)
    stay.charge_order_id = order.id
    stay.status = "READY_FOR_PAYMENT"
    db.commit()
    db.refresh(order)
    db.refresh(stay)
    return ParkingChargeOrderOut(
        stay=ParkingStayOut.model_validate(stay),
        order=ChargeOrderOut.model_validate(order),
    )


@router.post("/stays/{stay_id}/barrier-authorizations", response_model=BarrierAuthorizationOut)
def authorize_barrier(
    stay_id: int,
    payload: BarrierAuthorizationRequest,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    stay = db.execute(select(ParkingStay).where(ParkingStay.id == stay_id)).scalar_one_or_none()
    if not stay:
        raise HTTPException(status_code=404, detail="Estancia de parqueo no encontrada")
    if principal.terminal_id is not None and stay.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Estancia fuera del alcance del terminal autenticado")

    decision = "OPEN_DENIED"
    reason = payload.reason or "Pago pendiente"
    expires_at = None
    if stay.status == "PAID" or stay.payment_validation_status in {"VALIDATED", "DEFERRED"}:
        decision = "OPEN_GRANTED"
        reason = payload.reason or "Pago validado para salida"
        stay.barrier_status = "AUTHORIZED"
        expires_at = datetime.utcnow() + timedelta(minutes=5)
    elif payload.allow_deferred_exit:
        decision = "OPEN_GRANTED"
        reason = payload.reason or "Salida diferida aprobada por terminal"
        stay.status = "DEFERRED_APPROVED"
        stay.payment_validation_status = "DEFERRED"
        stay.barrier_status = "AUTHORIZED"
        expires_at = datetime.utcnow() + timedelta(minutes=5)

    authorization = BarrierAuthorization(
        parking_stay_id=stay.id,
        decision=decision,
        reason=reason,
        gate_code=payload.gate_code,
        expires_at=expires_at,
    )
    db.add(authorization)
    db.commit()
    db.refresh(authorization)
    return BarrierAuthorizationOut.model_validate(authorization)


@router.get("/barrier-authorizations", response_model=BarrierAuthorizationListResponse)
def list_barrier_authorizations(
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    stmt = select(BarrierAuthorization)
    count_stmt = select(func.count()).select_from(BarrierAuthorization)
    if principal.terminal_id is not None:
        stmt = stmt.join(ParkingStay, ParkingStay.id == BarrierAuthorization.parking_stay_id).where(
            ParkingStay.terminal_id == principal.terminal_id,
        )
        count_stmt = count_stmt.join(ParkingStay, ParkingStay.id == BarrierAuthorization.parking_stay_id).where(
            ParkingStay.terminal_id == principal.terminal_id,
        )
    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(BarrierAuthorization.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return BarrierAuthorizationListResponse(
        items=[BarrierAuthorizationOut.model_validate(item) for item in items],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )
