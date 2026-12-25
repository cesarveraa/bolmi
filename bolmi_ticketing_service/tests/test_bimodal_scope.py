from __future__ import annotations

import json
from datetime import datetime, timedelta

from sqlalchemy import insert

from app.core.db import Base
from app.models.models import (
    BarrierAuthorization,
    Boleto,
    ComercioVenta,
    DesglosePago,
    FacturaSolicitud,
    OrdenCobro,
    ParkingStay,
)
from conftest import make_terminal_token


def _open_cash_session(client, headers):
    response = client.post(
        "/api/v1/cash-sessions/open",
        headers=headers,
        json={
            "opening_amount_bs": 10,
            "currency": "BOB",
            "notes": "Caja laboratorio Bimodal",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_parking_exit_flow_creates_charge_order_and_barrier_auth(
    client,
    db_session,
    terminal_token,
):
    headers = {"Authorization": f"Bearer {terminal_token}"}
    db_session.execute(
        insert(Base.metadata.tables["parking_tarifa"]).values(
            id=701,
            terminal_id=10,
            code="PARK-LAB-01",
            name="Parqueo laboratorio",
            tolerance_minutes=15,
            fraction_minutes=30,
            base_amount_bs=5,
            fraction_amount_bs=2,
            max_amount_bs=20,
            currency="BOB",
            estado="ACTIVO",
        ),
    )
    db_session.execute(
        insert(Base.metadata.tables["parking_lane"]).values(
            id=801,
            terminal_id=10,
            codigo="LANE-IN-01",
            nombre="Ingreso laboratorio",
            lane_type="ENTRY",
            camera_code="CAM-IN-01",
            barrier_code="BAR-IN-01",
            estado="ACTIVO",
        ),
    )
    db_session.commit()

    entry_at = datetime(2026, 4, 13, 8, 0, 0)
    exit_at = entry_at + timedelta(minutes=95)

    entry_res = client.post(
        "/api/v1/parking/plate-events/ingest",
        headers=headers,
        json={
            "terminal_id": 10,
            "parking_lane_id": 801,
            "parking_tarifa_id": 701,
            "plate_number": "1234ABC",
            "event_type": "ENTRY",
            "source_type": "CAMERA",
            "gate_code": "IN-01",
            "occurred_at": entry_at.isoformat(),
        },
    )
    assert entry_res.status_code == 201, entry_res.text
    stay = entry_res.json()["stay"]
    assert stay["status"] == "OPEN"

    exit_res = client.post(
        "/api/v1/parking/plate-events/ingest",
        headers=headers,
        json={
            "terminal_id": 10,
            "parking_lane_id": 801,
            "plate_number": "1234ABC",
            "event_type": "EXIT",
            "source_type": "CAMERA",
            "gate_code": "OUT-01",
            "occurred_at": exit_at.isoformat(),
        },
    )
    assert exit_res.status_code == 201, exit_res.text
    parking_exit = exit_res.json()
    assert parking_exit["stay"]["status"] == "PAYMENT_PENDING"
    assert parking_exit["quote"]["stayed_minutes"] == 95
    assert float(parking_exit["quote"]["total_amount_bs"]) == 9.0

    cash = _open_cash_session(client, headers)
    order_res = client.post(
        f"/api/v1/parking/stays/{stay['id']}/charge-order",
        headers=headers,
        json={
            "buyer_reference": "VEH-1234ABC",
            "caja_sesion_id": cash["id"],
        },
    )
    assert order_res.status_code == 200, order_res.text
    order_payload = order_res.json()["order"]
    assert order_payload["tipo"] == "PARKING_EXIT"

    reconciled_res = client.post(
        f"/api/v1/charge-orders/{order_payload['id']}/reconcile",
        headers=headers,
        json={
            "final_status": "PAID",
            "reconciliation_note": "Salida validada en laboratorio",
            "payment_tx_id": "TX-PARK-01",
        },
    )
    assert reconciled_res.status_code == 200, reconciled_res.text
    assert reconciled_res.json()["status"] == "PAID"

    stay_row = db_session.query(ParkingStay).filter(ParkingStay.id == stay["id"]).one()
    assert stay_row.status == "PAID"
    assert stay_row.payment_validation_status == "VALIDATED"
    assert stay_row.barrier_status == "AUTHORIZED"

    barrier_rows = (
        db_session.query(BarrierAuthorization)
        .filter(BarrierAuthorization.parking_stay_id == stay["id"])
        .all()
    )
    assert len(barrier_rows) == 1
    assert barrier_rows[0].decision == "OPEN_GRANTED"

    breakdown_rows = (
        db_session.query(DesglosePago)
        .filter(DesglosePago.orden_cobro_id == order_payload["id"])
        .all()
    )
    assert len(breakdown_rows) == 1
    assert breakdown_rows[0].recipient_type == "TERMINAL"
    assert float(breakdown_rows[0].amount_bs) == 9.0


def test_internal_commerce_sale_split_liquidation_and_billing_report(
    client,
    db_session,
    terminal_token,
    client_token,
):
    headers = {"Authorization": f"Bearer {terminal_token}"}
    client_headers = {"Authorization": f"Bearer {client_token}"}
    admin_headers = {"Authorization": f"Bearer {make_terminal_token(role='ADMIN_TERMINAL')}"}
    db_session.execute(
        insert(Base.metadata.tables["comercio_interno"]).values(
            id=901,
            terminal_id=10,
            categoria="KIOSCO",
            settlement_mode="SHARED",
            cuenta_recaudacion_ref="MERCHANT-ACC-01",
            metadata_json='{"terminal_share_pct":0.20}',
            estado="ACTIVO",
        ),
    )
    db_session.execute(
        insert(Base.metadata.tables["comercio_catalogo_item"]).values(
            id=902,
            comercio_interno_id=901,
            nombre="Agua 600ml",
            tipo_servicio="PRODUCTO",
            precio_bs=10,
            currency="BOB",
            estado="ACTIVO",
        ),
    )
    db_session.commit()

    cash = _open_cash_session(client, headers)
    sale_res = client.post(
        "/api/v1/internal-commerce/sales",
        headers=headers,
        json={
            "terminal_id": 10,
            "comercio_interno_id": 901,
            "caja_sesion_id": cash["id"],
            "buyer_reference": "buyer@bolmi.dev",
            "items": [
                {
                    "catalog_item_id": 902,
                    "quantity": 2,
                }
            ],
        },
    )
    assert sale_res.status_code == 201, sale_res.text
    sale = sale_res.json()
    assert float(sale["total_amount_bs"]) == 20.0
    assert sale["status"] == "READY_FOR_PAYMENT"

    order_id = sale["orden_cobro_id"]
    reconcile_res = client.post(
        f"/api/v1/charge-orders/{order_id}/reconcile",
        headers=headers,
        json={
            "final_status": "PAID",
            "reconciliation_note": "Venta interna pagada",
            "payment_tx_id": "TX-COMMERCE-01",
        },
    )
    assert reconcile_res.status_code == 200, reconcile_res.text

    sale_row = db_session.query(ComercioVenta).filter(ComercioVenta.id == sale["id"]).one()
    assert sale_row.status == "PAID"
    assert sale_row.reconciled_at is not None

    breakdown_list_res = client.get("/api/v1/liquidaciones/desgloses", headers=headers)
    assert breakdown_list_res.status_code == 200, breakdown_list_res.text
    breakdown_items = [
        item
        for item in breakdown_list_res.json()["items"]
        if item["orden_cobro_id"] == order_id
    ]
    assert len(breakdown_items) == 2
    amounts = {item["recipient_type"]: float(item["amount_bs"]) for item in breakdown_items}
    assert amounts["TERMINAL"] == 4.0
    assert amounts["COMERCIO_INTERNO"] == 16.0

    merchant_breakdown = next(
        item for item in breakdown_items if item["recipient_type"] == "COMERCIO_INTERNO"
    )
    update_breakdown_res = client.post(
        f"/api/v1/liquidaciones/desgloses/{merchant_breakdown['id']}/status",
        headers=admin_headers,
        json={
            "liquidation_status": "SETTLED",
            "liquidation_reference": "LIQ-COM-01",
            "destination_account_ref": "MERCHANT-ACC-01",
        },
    )
    assert update_breakdown_res.status_code == 200, update_breakdown_res.text
    assert update_breakdown_res.json()["liquidation_status"] == "SETTLED"
    assert update_breakdown_res.json()["destination_account_ref"] == "MERCHANT-ACC-01"

    billing_res = client.post(
        "/api/v1/billing/requests",
        headers=client_headers,
        json={
            "order_id": order_id,
            "invoice_mode": "ELECTRONIC",
            "invoice_document_type": "NIT",
            "invoice_document_number": "90000077",
            "invoice_display_name": "Cliente Comercio",
            "invoice_tax_id": "90000077",
            "delivery_email": "cliente.comercio@bolmi.dev",
            "external_system_name": "BIMODAL_BILLING",
        },
    )
    assert billing_res.status_code == 201, billing_res.text
    billing_request = billing_res.json()
    assert billing_request["status"] == "REQUESTED"
    assert billing_request["buyer_user_id"] == 901

    report_res = client.post(
        f"/api/v1/billing/requests/{billing_request['id']}/report",
        headers=headers,
        json={
            "status": "REPORTED",
            "external_reference": "FISCAL-REP-01",
            "external_payload_json": json.dumps({"reported": True}),
        },
    )
    assert report_res.status_code == 200, report_res.text
    assert report_res.json()["status"] == "REPORTED"

    billing_row = db_session.query(FacturaSolicitud).filter(FacturaSolicitud.id == billing_request["id"]).one()
    assert billing_row.external_reference == "FISCAL-REP-01"
    assert billing_row.reported_at is not None


def test_ticket_sale_split_ticket_and_billing_payload(
    client,
    db_session,
    terminal_token,
    client_token,
):
    headers = {"Authorization": f"Bearer {terminal_token}"}
    client_headers = {"Authorization": f"Bearer {client_token}"}
    db_session.execute(
        insert(Base.metadata.tables["tarifa_pasaje"]).values(
            id=601,
            terminal_id=10,
            empresa_transporte_id=50,
            code="LP-SCZ-LAB",
            name="La Paz - Santa Cruz",
            origin_label="La Paz",
            destination_label="Santa Cruz",
            passenger_amount_bs=20,
            terminal_fee_bs=3,
            company_amount_bs=17,
            total_amount_bs=23,
            currency="BOB",
            status="ACTIVE",
        ),
    )
    db_session.commit()

    cash = _open_cash_session(client, headers)
    order_res = client.post(
        "/api/v1/ticket-sales/orders",
        headers=headers,
        json={
            "terminal_id": 10,
            "empresa_transporte_id": 50,
            "caja_sesion_id": cash["id"],
            "buyer_reference": "cliente.ticket@bolmi.dev",
            "passenger_name": "Pasajero Laboratorio",
            "trip_reference": "LAB-LP-SCZ-01",
            "items": [
                {
                    "fare_id": 601,
                    "quantity": 2,
                }
            ],
        },
    )
    assert order_res.status_code == 201, order_res.text
    order = order_res.json()
    assert order["tipo"] == "TICKET_SALE"
    assert float(order["total_amount_bs"]) == 46.0

    reconcile_res = client.post(
        f"/api/v1/charge-orders/{order['id']}/reconcile",
        headers=headers,
        json={
            "final_status": "PAID",
            "reconciliation_note": "Venta de pasaje pagada",
            "payment_tx_id": "TX-TICKET-01",
            "emit_ticket": True,
            "ticket_number": "BIM-0001",
            "passenger_name": "Pasajero Laboratorio",
            "trip_reference": "LAB-LP-SCZ-01",
        },
    )
    assert reconcile_res.status_code == 200, reconcile_res.text

    ticket_row = db_session.query(Boleto).filter(Boleto.orden_cobro_id == order["id"]).one()
    assert ticket_row.ticket_number == "BIM-0001"

    breakdown_rows = (
        db_session.query(DesglosePago)
        .filter(DesglosePago.orden_cobro_id == order["id"])
        .all()
    )
    assert len(breakdown_rows) == 2
    by_recipient = {row.recipient_type: float(row.amount_bs) for row in breakdown_rows}
    assert by_recipient["TERMINAL"] == 6.0
    assert by_recipient["EMPRESA_TRANSPORTE"] == 34.0

    billing_res = client.post(
        "/api/v1/billing/requests",
        headers=client_headers,
        json={
            "order_id": order["id"],
            "invoice_mode": "ELECTRONIC",
            "invoice_document_type": "NIT",
            "invoice_document_number": "90000111",
            "invoice_display_name": "Pasajero Laboratorio",
            "invoice_tax_id": "90000111",
            "delivery_email": "pasajero.lab@bolmi.dev",
            "external_system_name": "BIMODAL_BILLING",
        },
    )
    assert billing_res.status_code == 201, billing_res.text
    payload = json.loads(billing_res.json()["external_payload_json"])
    assert payload["order_type"] == "TICKET_SALE"
    assert payload["ticket"]["ticket_number"] == "BIM-0001"
    assert payload["ticket"]["trip_reference"] == "LAB-LP-SCZ-01"

    order_row = db_session.query(OrdenCobro).filter(OrdenCobro.id == order["id"]).one()
    assert order_row.status == "PAID"
