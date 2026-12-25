from __future__ import annotations

import json

from app.models.models import CajaSesion, DesglosePago, OrdenCobro


def test_fixed_fee_charge_order_happy_path(client, db_session, terminal_token):
    headers = {"Authorization": f"Bearer {terminal_token}"}

    open_res = client.post(
        "/api/v1/cash-sessions/open",
        headers=headers,
        json={
            "opening_amount_bs": 5,
            "currency": "BOB",
            "notes": "Apertura MVP terminal",
        },
    )
    assert open_res.status_code == 201, open_res.text
    cash_session = open_res.json()
    assert cash_session["status"] == "OPEN"
    assert cash_session["terminal_id"] == 10
    assert cash_session["taquilla_id"] == 3

    order_res = client.post(
        "/api/v1/charge-orders",
        headers=headers,
        json={
            "tipo": "FIXED_FEE",
            "receiver_type": "TERMINAL_DIRECT",
            "caja_sesion_id": cash_session["id"],
            "total_amount_bs": 2.5,
            "currency": "BOB",
            "pricing_snapshot_json": json.dumps({"mode": "fixed_fee", "catalog_code": "BATHROOM"}),
            "items": [
                {
                    "item_type": "BATHROOM_FEE",
                    "description": "Uso de baño",
                    "quantity": 1,
                    "unit_amount_bs": 2.5,
                    "total_amount_bs": 2.5,
                }
            ],
        },
    )
    assert order_res.status_code == 201, order_res.text
    order = order_res.json()
    assert order["status"] == "READY_FOR_PAYMENT"
    assert order["terminal_id"] == 10
    assert order["taquilla_id"] == 3
    assert len(order["items"]) == 1

    payment_order_payload = json.loads(order["ble_payload_hint_json"])
    assert payment_order_payload["type"] == "PAYMENT_ORDER"
    assert payment_order_payload["schema_version"] == "bolmi_payment_order_v1"
    assert payment_order_payload["buyer_mode"] == "READ_ONLY_CONFIRMATION"
    assert payment_order_payload["order_type"] == "FIXED_FEE"
    assert payment_order_payload["items"][0]["item_type"] == "BATHROOM_FEE"

    detail_res = client.get(f"/api/v1/charge-orders/{order['id']}", headers=headers)
    assert detail_res.status_code == 200, detail_res.text
    assert detail_res.json()["id"] == order["id"]

    announced_res = client.post(
        f"/api/v1/charge-orders/{order['id']}/status",
        headers=headers,
        json={"status": "ANNOUNCED", "reason": "Bridge BLE activo"},
    )
    assert announced_res.status_code == 200, announced_res.text
    assert announced_res.json()["status"] == "ANNOUNCED"

    reconciled_res = client.post(
        f"/api/v1/charge-orders/{order['id']}/reconcile",
        headers=headers,
        json={
            "final_status": "PAID",
            "reconciliation_note": "Cobro fijo confirmado por payments-service",
            "payment_token_id": "token-fixed-fee-01",
            "payment_tx_id": "tx-fixed-fee-01",
            "breakdown_items": [],
        },
    )
    assert reconciled_res.status_code == 200, reconciled_res.text
    reconciled = reconciled_res.json()
    assert reconciled["status"] == "PAID"
    assert reconciled["payment_token_id"] == "token-fixed-fee-01"
    assert reconciled["payment_tx_id"] == "tx-fixed-fee-01"
    assert reconciled["reconciled_at"] is not None

    order_row = db_session.query(OrdenCobro).filter(OrdenCobro.id == order["id"]).one()
    assert order_row.status == "PAID"
    assert order_row.reconciled_at is not None
    assert order_row.payment_tx_id == "tx-fixed-fee-01"

    breakdown_rows = (
        db_session.query(DesglosePago)
        .filter(DesglosePago.orden_cobro_id == order["id"])
        .all()
    )
    assert len(breakdown_rows) == 1
    assert breakdown_rows[0].recipient_type == "TERMINAL"
    assert float(breakdown_rows[0].amount_bs) == 2.5
    assert breakdown_rows[0].status == "RECONCILED"

    history_res = client.get("/api/v1/history/orders", headers=headers)
    assert history_res.status_code == 200, history_res.text
    history = history_res.json()
    assert history["meta"]["total"] == 1
    assert history["items"][0]["id"] == order["id"]

    close_res = client.post(
        f"/api/v1/cash-sessions/{cash_session['id']}/close",
        headers=headers,
        json={
            "closing_amount_bs": 7.5,
            "expected_amount_bs": 7.5,
            "difference_amount_bs": 0,
            "notes": "Cierre MVP terminal",
        },
    )
    assert close_res.status_code == 200, close_res.text
    closed = close_res.json()
    assert closed["status"] == "CLOSED"
    assert closed["closed_at"] is not None

    cash_session_row = db_session.query(CajaSesion).filter(CajaSesion.id == cash_session["id"]).one()
    assert cash_session_row.status == "CLOSED"
