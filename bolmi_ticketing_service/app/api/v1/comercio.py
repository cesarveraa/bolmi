from __future__ import annotations

import json
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import (
    CajaSesion,
    ComercioCatalogoItemRef,
    ComercioInternoRef,
    ComercioVenta,
    ComercioVentaItem,
    OrdenCobro,
    OrdenCobroItem,
)
from app.schemas.comercio import ComercioVentaCreate, ComercioVentaListResponse, ComercioVentaOut
from app.schemas.common import PageMeta

router = APIRouter(prefix="/api/v1/internal-commerce", tags=["Internal Commerce"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


def _to_decimal(value: Decimal | float | int | None) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _load_merchant(db: Session, comercio_interno_id: int):
    merchant = db.execute(
        select(ComercioInternoRef).where(ComercioInternoRef.c.id == comercio_interno_id),
    ).mappings().first()
    if not merchant:
        raise HTTPException(status_code=404, detail="Comercio interno no encontrado")
    if merchant.get("estado") != "ACTIVO":
        raise HTTPException(status_code=409, detail="Comercio interno no esta activo")
    return merchant


def _build_split_snapshot(merchant, total: Decimal) -> str:
    settlement_mode = str(merchant.get("settlement_mode") or "DIRECT_MERCHANT").upper()
    terminal_id = merchant.get("terminal_id")
    merchant_id = merchant.get("id")
    destination_ref = merchant.get("cuenta_recaudacion_ref")
    items: list[dict] = []
    if settlement_mode == "TERMINAL_DIRECT":
        items.append(
            {
                "recipient_type": "TERMINAL",
                "recipient_reference": str(terminal_id) if terminal_id is not None else None,
                "amount_bs": float(total),
                "status": "PENDING",
                "settlement_mode": "DIRECT",
            }
        )
    elif settlement_mode == "SHARED":
        terminal_share_pct = Decimal("0.15")
        try:
            metadata_json = merchant.get("metadata_json")
            if metadata_json:
                metadata = json.loads(metadata_json)
                terminal_share_pct = Decimal(str(metadata.get("terminal_share_pct", "0.15")))
        except Exception:
            terminal_share_pct = Decimal("0.15")
        terminal_amount = (total * terminal_share_pct).quantize(Decimal("0.01"))
        merchant_amount = (total - terminal_amount).quantize(Decimal("0.01"))
        if terminal_amount > 0:
            items.append(
                {
                    "recipient_type": "TERMINAL",
                    "recipient_reference": str(terminal_id) if terminal_id is not None else None,
                    "amount_bs": float(terminal_amount),
                    "status": "PENDING",
                    "settlement_mode": "SPLIT",
                }
            )
        if merchant_amount > 0:
            items.append(
                {
                    "recipient_type": "COMERCIO_INTERNO",
                    "recipient_reference": str(merchant_id),
                    "amount_bs": float(merchant_amount),
                    "status": "PENDING",
                    "settlement_mode": "SPLIT",
                    "destination_account_ref": destination_ref,
                }
            )
    else:
        items.append(
            {
                "recipient_type": "COMERCIO_INTERNO",
                "recipient_reference": str(merchant_id),
                "amount_bs": float(total),
                "status": "PENDING",
                "settlement_mode": "DIRECT",
                "destination_account_ref": destination_ref,
            }
        )
    return json.dumps(
        {
            "items": items,
            "settlement_mode": settlement_mode,
            "total_amount_bs": float(total),
        },
        separators=(",", ":"),
    )


def _payment_order_payload(order: OrdenCobro) -> str:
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
            "metadata": snapshot,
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


def _serialize_sale(venta: ComercioVenta, sale_items: list[ComercioVentaItem]) -> ComercioVentaOut:
    return ComercioVentaOut.model_validate(venta).model_copy(update={"items": sale_items})


@router.post("/sales", response_model=ComercioVentaOut, status_code=status.HTTP_201_CREATED)
def create_commerce_sale(
    payload: ComercioVentaCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    merchant = _load_merchant(db, payload.comercio_interno_id)
    terminal_id = payload.terminal_id or principal.terminal_id or merchant["terminal_id"]
    if terminal_id is None:
        raise HTTPException(status_code=400, detail="terminal_id es obligatorio")
    if principal.terminal_id is not None and terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Venta fuera del alcance del terminal autenticado")
    if int(merchant["terminal_id"]) != terminal_id:
        raise HTTPException(status_code=409, detail="El comercio pertenece a otro terminal")
    if not payload.items:
        raise HTTPException(status_code=400, detail="La venta debe tener al menos un item")

    if payload.caja_sesion_id is not None:
        cash_session = db.execute(
            select(CajaSesion).where(CajaSesion.id == payload.caja_sesion_id),
        ).scalar_one_or_none()
        if not cash_session or cash_session.status != "OPEN":
            raise HTTPException(status_code=409, detail="La caja sesion no esta abierta")

    catalog_map: dict[int, dict] = {}
    catalog_ids = [item.catalog_item_id for item in payload.items if item.catalog_item_id is not None]
    if catalog_ids:
        for row in db.execute(
            select(ComercioCatalogoItemRef).where(ComercioCatalogoItemRef.c.id.in_(catalog_ids)),
        ).mappings():
            catalog_map[int(row["id"])] = row

    total = Decimal("0.00")
    snapshot_items: list[dict] = []
    venta = ComercioVenta(
        terminal_id=terminal_id,
        comercio_interno_id=payload.comercio_interno_id,
        caja_sesion_id=payload.caja_sesion_id,
        seller_user_id=principal.user_id,
        usuario_terminal_id=principal.usuario_terminal_id,
        total_amount_bs=0,
        currency="BOB",
        status="READY_FOR_PAYMENT",
    )
    db.add(venta)
    db.flush()

    for item in payload.items:
        catalog_item = catalog_map.get(item.catalog_item_id) if item.catalog_item_id is not None else None
        if item.catalog_item_id is not None and catalog_item is None:
            raise HTTPException(status_code=404, detail="Item de catalogo no encontrado")
        if catalog_item is not None and int(catalog_item["comercio_interno_id"]) != payload.comercio_interno_id:
            raise HTTPException(status_code=409, detail="El item no pertenece a este comercio")
        if catalog_item is not None and str(catalog_item["estado"]) != "ACTIVO":
            raise HTTPException(status_code=409, detail="El item de catalogo no esta activo")

        description = item.description or (str(catalog_item["nombre"]) if catalog_item is not None else None)
        if not description:
            raise HTTPException(status_code=400, detail="Cada item necesita descripcion o catalog_item_id")
        unit_amount = item.unit_amount_bs
        if unit_amount is None and catalog_item is not None:
            unit_amount = _to_decimal(catalog_item["precio_bs"])
        if unit_amount is None:
            raise HTTPException(status_code=400, detail="Cada item necesita monto o catalog_item_id con precio")
        total_amount = (_to_decimal(unit_amount) * item.quantity).quantize(Decimal("0.01"))
        total += total_amount

        db.add(
            ComercioVentaItem(
                comercio_venta_id=venta.id,
                catalog_item_id=item.catalog_item_id,
                description=description,
                quantity=item.quantity,
                unit_amount_bs=_to_decimal(unit_amount),
                total_amount_bs=total_amount,
                metadata_json=item.metadata_json,
            )
        )
        snapshot_items.append(
            {
                "catalog_item_id": item.catalog_item_id,
                "description": description,
                "quantity": item.quantity,
                "unit_amount_bs": float(_to_decimal(unit_amount)),
                "total_amount_bs": float(total_amount),
            }
        )

    sale_snapshot = json.dumps(
        {
            "mode": "internal_commerce",
            "comercio_interno_id": payload.comercio_interno_id,
            "categoria": merchant.get("categoria"),
            "settlement_mode": merchant.get("settlement_mode"),
            "items": snapshot_items,
            "total_amount_bs": float(total),
        },
        separators=(",", ":"),
    )

    order = OrdenCobro(
        tipo="INTERNAL_COMMERCE",
        receiver_type="MERCHANT_COUNTER",
        buyer_reference=payload.buyer_reference,
        terminal_id=terminal_id,
        taquilla_id=principal.taquilla_id,
        comercio_interno_id=payload.comercio_interno_id,
        caja_sesion_id=payload.caja_sesion_id,
        seller_user_id=principal.user_id,
        usuario_terminal_id=principal.usuario_terminal_id,
        total_amount_bs=total,
        currency="BOB",
        status="READY_FOR_PAYMENT",
        pricing_snapshot_json=sale_snapshot,
        split_snapshot_json=_build_split_snapshot(merchant, total),
    )
    db.add(order)
    db.flush()

    item_rows = db.execute(
        select(ComercioVentaItem).where(ComercioVentaItem.comercio_venta_id == venta.id),
    ).scalars().all()
    for item_row in item_rows:
        db.add(
            OrdenCobroItem(
                orden_cobro_id=order.id,
                item_type="COMMERCE_ITEM",
                description=item_row.description,
                quantity=item_row.quantity,
                unit_amount_bs=item_row.unit_amount_bs,
                total_amount_bs=item_row.total_amount_bs,
                metadata_json=item_row.metadata_json,
            )
        )

    db.flush()
    order.ble_payload_hint_json = _payment_order_payload(order)
    venta.total_amount_bs = total
    venta.orden_cobro_id = order.id
    venta.sale_snapshot_json = sale_snapshot
    db.commit()
    db.refresh(venta)
    sale_items = db.execute(
        select(ComercioVentaItem)
        .where(ComercioVentaItem.comercio_venta_id == venta.id)
        .order_by(desc(ComercioVentaItem.id)),
    ).scalars().all()
    return _serialize_sale(venta, sale_items)


@router.get("/sales", response_model=ComercioVentaListResponse)
def list_commerce_sales(
    comercio_interno_id: int | None = None,
    status_filter: str | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    stmt = select(ComercioVenta)
    count_stmt = select(func.count()).select_from(ComercioVenta)
    if principal.terminal_id is not None:
        stmt = stmt.where(ComercioVenta.terminal_id == principal.terminal_id)
        count_stmt = count_stmt.where(ComercioVenta.terminal_id == principal.terminal_id)
    if comercio_interno_id is not None:
        stmt = stmt.where(ComercioVenta.comercio_interno_id == comercio_interno_id)
        count_stmt = count_stmt.where(ComercioVenta.comercio_interno_id == comercio_interno_id)
    if status_filter:
        stmt = stmt.where(ComercioVenta.status == status_filter)
        count_stmt = count_stmt.where(ComercioVenta.status == status_filter)
    total = db.execute(count_stmt).scalar_one()
    sales = list(
        db.execute(
            stmt.order_by(ComercioVenta.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    items: list[ComercioVentaOut] = []
    for sale in sales:
        sale_items = db.execute(
            select(ComercioVentaItem)
            .where(ComercioVentaItem.comercio_venta_id == sale.id)
            .order_by(desc(ComercioVentaItem.id)),
        ).scalars().all()
        items.append(_serialize_sale(sale, sale_items))
    return ComercioVentaListResponse(items=items, meta=PageMeta(page=page, page_size=page_size, total=total))
