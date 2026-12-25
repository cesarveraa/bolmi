from __future__ import annotations

import json

from sqlalchemy import insert

from app.models.models import Boleto, DesglosePago, FacturaSolicitud, TarifaPasaje


def test_ticket_sale_quote_order_reconcile_and_boleto(client, db_session, terminal_token):
    headers = {"Authorization": f"Bearer {terminal_token}"}

    db_session.execute(
        insert(TarifaPasaje).values(
            terminal_id=10,
            empresa_transporte_id=50,
            code="LP-CBBA",
            name="La Paz - Cochabamba",
            origin_label="La Paz",
            destination_label="Cochabamba",
            passenger_amount_bs=20,
            terminal_fee_bs=2,
            company_amount_bs=20,
            total_amount_bs=22,
            currency="BOB",
            status="ACTIVE",
        )
    )
    db_session.commit()

    cash_session = client.post(
        "/api/v1/cash-sessions/open",
        headers=headers,
        json={"opening_amount_bs": 0, "currency": "BOB"},
    ).json()

    quote_res = client.post(
        "/api/v1/ticket-sales/quote",
        headers=headers,
        json={
            "empresa_transporte_id": 50,
            "items": [{"fare_id": 1, "quantity": 2}],
        },
    )
    assert quote_res.status_code == 200, quote_res.text
    quote = quote_res.json()
    assert quote["total_amount_bs"] == "44.00"
    assert json.loads(quote["split_snapshot_json"])["terminal_amount_bs"] == 4.0

    order_res = client.post(
        "/api/v1/ticket-sales/orders",
        headers=headers,
        json={
            "caja_sesion_id": cash_session["id"],
            "empresa_transporte_id": 50,
            "passenger_name": "Lucia Flores",
            "trip_reference": "LP-CBBA-001",
            "items": [{"fare_id": 1, "quantity": 2}],
        },
    )
    assert order_res.status_code == 201, order_res.text
    order = order_res.json()
    assert order["tipo"] == "TICKET_SALE"
    assert order["receiver_type"] == "TICKET_SELLER"
    assert order["total_amount_bs"] == "44.00"
    assert order["items"][0]["description"] == "La Paz - Cochabamba"

    reconciled_res = client.post(
        f"/api/v1/charge-orders/{order['id']}/reconcile",
        headers=headers,
        json={
            "final_status": "PAID",
            "reconciliation_note": "Venta de pasaje confirmada",
            "payment_token_id": "token-ticket-sale-01",
            "payment_tx_id": "tx-ticket-sale-01",
            "emit_ticket": True,
            "ticket_number": "TKT-0001",
            "passenger_name": "Lucia Flores",
            "trip_reference": "LP-CBBA-001",
        },
    )
    assert reconciled_res.status_code == 200, reconciled_res.text

    ticket = db_session.query(Boleto).filter(Boleto.orden_cobro_id == order["id"]).one()
    assert ticket.ticket_number == "TKT-0001"
    breakdown = (
        db_session.query(DesglosePago)
        .filter(DesglosePago.orden_cobro_id == order["id"])
        .order_by(DesglosePago.id.asc())
        .all()
    )
    assert len(breakdown) == 2
    assert breakdown[0].recipient_type == "TERMINAL"
    assert float(breakdown[0].amount_bs) == 4.0
    assert breakdown[1].recipient_type == "EMPRESA_TRANSPORTE"
    assert float(breakdown[1].amount_bs) == 40.0


def test_billing_request_client_and_terminal_report(client, db_session, terminal_token, client_token):
    terminal_headers = {"Authorization": f"Bearer {terminal_token}"}
    client_headers = {"Authorization": f"Bearer {client_token}"}

    open_cash = client.post(
        "/api/v1/cash-sessions/open",
        headers=terminal_headers,
        json={"opening_amount_bs": 0, "currency": "BOB"},
    ).json()
    order = client.post(
        "/api/v1/charge-orders",
        headers=terminal_headers,
        json={
            "tipo": "FIXED_FEE",
            "receiver_type": "TERMINAL_DIRECT",
            "caja_sesion_id": open_cash["id"],
            "total_amount_bs": 3,
            "currency": "BOB",
            "items": [
                {
                    "item_type": "TERMINAL_FEE",
                    "description": "Uso de terminal",
                    "quantity": 1,
                    "unit_amount_bs": 3,
                    "total_amount_bs": 3,
                }
            ],
        },
    ).json()
    reconcile = client.post(
        f"/api/v1/charge-orders/{order['id']}/reconcile",
        headers=terminal_headers,
        json={
            "final_status": "PAID",
            "reconciliation_note": "Cobro confirmado",
            "payment_token_id": "token-terminal-01",
            "payment_tx_id": "tx-terminal-01",
        },
    )
    assert reconcile.status_code == 200, reconcile.text

    billing_create = client.post(
        "/api/v1/billing/requests",
        headers=client_headers,
        json={
            "order_id": order["id"],
            "invoice_mode": "ELECTRONIC",
            "invoice_document_type": "CI",
            "invoice_document_number": "901122",
            "invoice_display_name": "Cliente Demo",
            "invoice_tax_id": "901122",
            "delivery_email": "factura@demo.test",
        },
    )
    assert billing_create.status_code == 201, billing_create.text
    billing_request = billing_create.json()
    assert billing_request["requested_by_context"] == "CLIENTE"
    assert billing_request["status"] == "REQUESTED"

    report = client.post(
        f"/api/v1/billing/requests/{billing_request['id']}/report",
        headers=terminal_headers,
        json={
            "status": "REPORTED",
            "external_reference": "FAC-EXT-001",
            "external_payload_json": "{\"sent\":true}",
        },
    )
    assert report.status_code == 200, report.text
    reported = report.json()
    assert reported["status"] == "REPORTED"
    assert reported["external_reference"] == "FAC-EXT-001"

    request_row = db_session.query(FacturaSolicitud).filter(FacturaSolicitud.id == billing_request["id"]).one()
    assert request_row.reported_at is not None


def test_ticket_sale_billing_payload_and_cash_session_listing(
    client, db_session, terminal_token, client_token
):
    terminal_headers = {"Authorization": f"Bearer {terminal_token}"}
    client_headers = {"Authorization": f"Bearer {client_token}"}

    db_session.execute(
        insert(TarifaPasaje).values(
            terminal_id=10,
            empresa_transporte_id=50,
            code="LP-ORU",
            name="La Paz - Oruro",
            origin_label="La Paz",
            destination_label="Oruro",
            passenger_amount_bs=15,
            terminal_fee_bs=1,
            company_amount_bs=15,
            total_amount_bs=16,
            currency="BOB",
            status="ACTIVE",
        )
    )
    db_session.commit()

    cash_session = client.post(
        "/api/v1/cash-sessions/open",
        headers=terminal_headers,
        json={"opening_amount_bs": 20, "currency": "BOB"},
    ).json()

    listed_cash = client.get("/api/v1/cash-sessions", headers=terminal_headers)
    assert listed_cash.status_code == 200, listed_cash.text
    assert listed_cash.json()["items"][0]["id"] == cash_session["id"]

    order_res = client.post(
        "/api/v1/ticket-sales/orders",
        headers=terminal_headers,
        json={
            "caja_sesion_id": cash_session["id"],
            "empresa_transporte_id": 50,
            "passenger_name": "Mario Quispe",
            "trip_reference": "LP-ORU-009",
            "items": [{"fare_id": 1, "quantity": 1}],
        },
    )
    assert order_res.status_code == 201, order_res.text
    order = order_res.json()

    reconcile = client.post(
        f"/api/v1/charge-orders/{order['id']}/reconcile",
        headers=terminal_headers,
        json={
            "final_status": "PAID",
            "reconciliation_note": "Venta ticket sale confirmada",
            "payment_token_id": "token-ticket-sale-billing",
            "payment_tx_id": "tx-ticket-sale-billing",
            "emit_ticket": True,
            "ticket_number": "TKT-0009",
            "passenger_name": "Mario Quispe",
            "trip_reference": "LP-ORU-009",
        },
    )
    assert reconcile.status_code == 200, reconcile.text

    billing_create = client.post(
        "/api/v1/billing/requests",
        headers=client_headers,
        json={
            "order_id": order["id"],
            "invoice_mode": "PHYSICAL",
            "invoice_document_type": "CI",
            "invoice_document_number": "998877",
            "invoice_display_name": "Mario Quispe",
            "invoice_tax_id": "998877",
            "delivery_phone": "71234567",
        },
    )
    assert billing_create.status_code == 201, billing_create.text
    payload = json.loads(billing_create.json()["external_payload_json"])
    assert payload["order_type"] == "TICKET_SALE"
    assert payload["ticket"]["ticket_number"] == "TKT-0009"
    assert payload["ticket"]["trip_reference"] == "LP-ORU-009"
    assert payload["pricing_snapshot"]["passenger_name"] == "Mario Quispe"
