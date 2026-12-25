from __future__ import annotations


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_wallet_bootstrap_and_issue_token(client, tokens):
    wallet_res = client.get(
        "/api/v1/payment-tokens/wallet/me",
        headers=auth_header(tokens["cliente"]),
    )
    assert wallet_res.status_code == 200, wallet_res.text
    wallet_body = wallet_res.json()
    assert float(wallet_body["available_balance_bs"]) == 20.0
    assert wallet_body["active_tokens_count"] == 0

    issue_res = client.post(
        "/api/v1/payment-tokens/issue",
        headers=auth_header(tokens["cliente"]),
        json={
            "amount_bs": 5.5,
            "currency": "BOB",
            "kind": "SIGNED_PAYMENT_TOKEN",
            "count": 1,
            "bind_to_device": True,
            "app_identifier": "com.bolmi.cliente",
            "revocable": True,
        },
    )
    assert issue_res.status_code == 201, issue_res.text
    issue_body = issue_res.json()
    assert len(issue_body["items"]) == 1
    issued = issue_body["items"][0]
    assert issued["payment_token_id"]
    assert issued["signed_token"]
    assert issued["device_binding"] == "cliente-device-1"
    assert issued["issuer"] == "bolmi-payments-test"
    assert issued["status_hint"] == "ISSUED"
    assert float(issue_body["wallet"]["available_balance_bs"]) == 14.5

    list_res = client.get(
        "/api/v1/payment-tokens",
        headers=auth_header(tokens["cliente"]),
    )
    assert list_res.status_code == 200, list_res.text
    list_body = list_res.json()
    assert list_body["wallet"]["active_tokens_count"] == 1
    assert list_body["items"][0]["payment_token_id"] == issued["payment_token_id"]


def test_redeem_and_block_reuse(client, tokens):
    issue_res = client.post(
        "/api/v1/payment-tokens/issue",
        headers=auth_header(tokens["cliente"]),
        json={
            "amount_bs": 3,
            "currency": "BOB",
            "kind": "SIGNED_PAYMENT_TOKEN",
            "count": 1,
            "bind_to_device": True,
            "app_identifier": "com.bolmi.cliente",
            "revocable": True,
        },
    )
    issued = issue_res.json()["items"][0]
    token_id = issued["payment_token_id"]

    verify_res = client.post(
        "/api/v1/payment-tokens/verify",
        headers=auth_header(tokens["conductor"]),
        json={
            "payment_token_id": token_id,
            "amount_bs": 3,
            "currency": "BOB",
            "payer_user_id": 101,
            "payer_device_id": "cliente-device-1",
        },
    )
    assert verify_res.status_code == 200, verify_res.text
    assert verify_res.json()["valid"] is True

    redeem_res = client.post(
        f"/api/v1/payment-tokens/{token_id}/redeem",
        headers=auth_header(tokens["conductor"]),
        json={
            "tx_id": "tx-real-ble-0001",
            "amount_bs": 3,
            "currency": "BOB",
            "observed_at": "2026-03-27T12:00:00Z",
            "local_status": "VERIFIED_LOCAL",
            "local_verification_reason": "Firma BLE y token backend validos",
            "payer_user_id": 101,
            "payer_device_id": "cliente-device-1",
            "payer_cert_thumbprint": "thumbprint-demo",
            "conductor_device_id": "conductor-device-9",
            "raw_payload_json": "{\"tx_id\":\"tx-real-ble-0001\"}",
        },
    )
    assert redeem_res.status_code == 200, redeem_res.text
    redeem_body = redeem_res.json()
    assert redeem_body["recommended_conductor_status"] == "REMOTE_CONFIRMED"
    assert redeem_body["recommended_client_status"] == "REMOTE_CONFIRMED"
    assert redeem_body["decision_code"] == "TOKEN_REDEEMED"
    assert redeem_body["redemption"]["backend_status"] == "CONFIRMED"
    assert redeem_body["redemption"]["decision_code"] == "TOKEN_REDEEMED"
    assert redeem_body["status_receipt"]["status"] == "SPENT"
    assert redeem_body["token"]["status_hint"] == "SPENT"

    replay_res = client.post(
        f"/api/v1/payment-tokens/{token_id}/redeem",
        headers=auth_header(tokens["conductor"]),
        json={
            "tx_id": "tx-real-ble-0001",
            "amount_bs": 3,
            "currency": "BOB",
            "observed_at": "2026-03-27T12:00:00Z",
            "local_status": "VERIFIED_LOCAL",
            "local_verification_reason": "Replay del outbox",
            "payer_user_id": 101,
            "payer_device_id": "cliente-device-1",
            "payer_cert_thumbprint": "thumbprint-demo",
            "conductor_device_id": "conductor-device-9",
            "raw_payload_json": "{\"tx_id\":\"tx-real-ble-0001\"}",
        },
    )
    assert replay_res.status_code == 200, replay_res.text
    replay_body = replay_res.json()
    assert replay_body["decision_code"] == "REDEMPTION_REPLAY_TX"
    assert replay_body["recommended_conductor_status"] == "REMOTE_CONFIRMED"
    assert replay_body["redemption"]["idempotent_replay"] is True
    assert replay_body["redemption"]["backend_status"] == "CONFIRMED"

    status_res = client.get(
        f"/api/v1/payment-tokens/{token_id}/status?tx_id=tx-real-ble-0001",
        headers=auth_header(tokens["cliente"]),
    )
    assert status_res.status_code == 200, status_res.text
    status_body = status_res.json()
    assert status_body["valid"] is True
    assert status_body["decision_code"] == "TOKEN_REDEEMED"
    assert status_body["recommended_client_status"] == "REMOTE_CONFIRMED"
    assert status_body["matching_redemption"]["backend_status"] == "CONFIRMED"

    spent_other_tx_status_res = client.get(
        f"/api/v1/payment-tokens/{token_id}/status?tx_id=tx-real-ble-0002",
        headers=auth_header(tokens["cliente"]),
    )
    assert spent_other_tx_status_res.status_code == 200, spent_other_tx_status_res.text
    spent_other_tx_status_body = spent_other_tx_status_res.json()
    assert spent_other_tx_status_body["valid"] is False
    assert spent_other_tx_status_body["decision_code"] == "TOKEN_ALREADY_REDEEMED"
    assert spent_other_tx_status_body["recommended_client_status"] == "REMOTE_REJECTED"
    assert spent_other_tx_status_body["matching_redemption"] is None

    duplicate_res = client.post(
        f"/api/v1/payment-tokens/{token_id}/redeem",
        headers=auth_header(tokens["conductor"]),
        json={
            "tx_id": "tx-real-ble-0002",
            "amount_bs": 3,
            "currency": "BOB",
            "observed_at": "2026-03-27T12:05:00Z",
            "local_status": "VERIFIED_LOCAL",
            "local_verification_reason": "Segundo intento",
            "payer_user_id": 101,
            "payer_device_id": "cliente-device-1",
            "payer_cert_thumbprint": "thumbprint-demo",
            "conductor_device_id": "conductor-device-9",
            "raw_payload_json": "{\"tx_id\":\"tx-real-ble-0002\"}",
        },
    )
    assert duplicate_res.status_code == 200, duplicate_res.text
    duplicate_body = duplicate_res.json()
    assert duplicate_body["recommended_conductor_status"] == "REMOTE_REJECTED"
    assert duplicate_body["recommended_client_status"] == "REMOTE_REJECTED"
    assert duplicate_body["decision_code"] == "TOKEN_ALREADY_REDEEMED"
    assert duplicate_body["redemption"]["backend_status"] == "REJECTED_DUPLICATE"
    assert duplicate_body["redemption"]["decision_code"] == "TOKEN_ALREADY_REDEEMED"
    assert (
        duplicate_body["redemption"]["duplicate_of_redemption_id"]
        == redeem_body["redemption"]["redemption_id"]
    )

    duplicate_status_res = client.get(
        "/api/v1/payment-tokens/redemptions/by-tx/tx-real-ble-0002",
        headers=auth_header(tokens["conductor"]),
    )
    assert duplicate_status_res.status_code == 200, duplicate_status_res.text
    duplicate_status_body = duplicate_status_res.json()
    assert duplicate_status_body["recommended_conductor_status"] == "REMOTE_REJECTED"
    assert duplicate_status_body["redemption"]["backend_status"] == "REJECTED_DUPLICATE"
    assert (
        duplicate_status_body["redemption"]["duplicate_of_redemption_id"]
        == redeem_body["redemption"]["redemption_id"]
    )


def test_revoke_unused_token_releases_wallet(client, tokens):
    issue_res = client.post(
        "/api/v1/payment-tokens/issue",
        headers=auth_header(tokens["cliente"]),
        json={
            "amount_bs": 4,
            "currency": "BOB",
            "kind": "SIGNED_PAYMENT_TOKEN",
            "count": 1,
            "bind_to_device": True,
            "app_identifier": "com.bolmi.cliente",
            "revocable": True,
        },
    )
    token_id = issue_res.json()["items"][0]["payment_token_id"]

    revoke_res = client.post(
        f"/api/v1/payment-tokens/{token_id}/revoke",
        headers=auth_header(tokens["cliente"]),
        json={"reason": "Pago cancelado por el pasajero"},
    )
    assert revoke_res.status_code == 200, revoke_res.text
    revoke_body = revoke_res.json()
    assert revoke_body["status_hint"] == "REVOKED"
    assert revoke_body["latest_status_receipt"]["status"] == "REVOKED"

    wallet_res = client.get(
        "/api/v1/payment-tokens/wallet/me",
        headers=auth_header(tokens["cliente"]),
    )
    assert wallet_res.status_code == 200, wallet_res.text
    assert float(wallet_res.json()["available_balance_bs"]) == 20.0


def test_status_receipt_endpoint_supports_pending_and_final_review(client, tokens):
    issue_res = client.post(
        "/api/v1/payment-tokens/issue",
        headers=auth_header(tokens["cliente"]),
        json={
            "amount_bs": 2.5,
            "currency": "BOB",
            "kind": "SIGNED_PAYMENT_TOKEN",
            "count": 1,
            "bind_to_device": True,
            "app_identifier": "com.bolmi.cliente",
            "revocable": True,
        },
    )
    token_id = issue_res.json()["items"][0]["payment_token_id"]

    pending_receipt_res = client.get(
        f"/api/v1/payment-tokens/{token_id}/receipt?tx_id=tx-review-pending-01",
        headers=auth_header(tokens["cliente"]),
    )
    assert pending_receipt_res.status_code == 200, pending_receipt_res.text
    pending_receipt = pending_receipt_res.json()
    assert pending_receipt["payment_token_id"] == token_id
    assert pending_receipt["tx_id"] == "tx-review-pending-01"
    assert pending_receipt["status"] == "ACTIVE"
    assert pending_receipt["reason_code"] == "TOKEN_READY"
    assert pending_receipt["issuer"] == "bolmi-payments-test"

    redeem_res = client.post(
        f"/api/v1/payment-tokens/{token_id}/redeem",
        headers=auth_header(tokens["conductor"]),
        json={
            "tx_id": "tx-review-final-01",
            "amount_bs": 2.5,
            "currency": "BOB",
            "observed_at": "2026-03-28T12:00:00Z",
            "local_status": "VERIFIED_LOCAL",
            "local_verification_reason": "Revision operativa",
            "payer_user_id": 101,
            "payer_device_id": "cliente-device-1",
            "payer_cert_thumbprint": "thumbprint-demo",
            "conductor_device_id": "conductor-device-9",
            "raw_payload_json": "{\"tx_id\":\"tx-review-final-01\"}",
        },
    )
    assert redeem_res.status_code == 200, redeem_res.text

    final_receipt_res = client.get(
        f"/api/v1/payment-tokens/{token_id}/receipt?tx_id=tx-review-final-01",
        headers=auth_header(tokens["conductor"]),
    )
    assert final_receipt_res.status_code == 200, final_receipt_res.text
    final_receipt = final_receipt_res.json()
    assert final_receipt["tx_id"] == "tx-review-final-01"
    assert final_receipt["status"] == "SPENT"
    assert final_receipt["reason_code"] == "TOKEN_REDEEMED"
    assert final_receipt["issuer"] == "bolmi-payments-test"


def test_charge_order_redeem_with_reference_and_idempotency(client, tokens):
    issue_res = client.post(
        "/api/v1/payment-tokens/issue",
        headers=auth_header(tokens["cliente"]),
        json={
            "amount_bs": 2.5,
            "currency": "BOB",
            "kind": "SIGNED_PAYMENT_TOKEN",
            "count": 1,
            "bind_to_device": True,
            "app_identifier": "app.bolmi.cliente",
            "reference_charge_order_id": "order-fixed-fee-1001",
            "revocable": True,
        },
    )
    assert issue_res.status_code == 201, issue_res.text
    issued = issue_res.json()["items"][0]
    token_id = issued["payment_token_id"]
    assert issued["reference_charge_order_id"] == "order-fixed-fee-1001"

    redeem_res = client.post(
        f"/api/v1/payment-tokens/{token_id}/charge-order-redeem",
        headers=auth_header(tokens["terminal"]),
        json={
            "tx_id": "tx-charge-order-0001",
            "reference_charge_order_id": "order-fixed-fee-1001",
            "amount_bs": 2.5,
            "currency": "BOB",
            "observed_at": "2026-04-10T12:00:00Z",
            "local_status": "BLE_RECEIVED",
            "local_verification_reason": "Cobro fijo confirmado por TerminalApp",
            "payer_user_id": 101,
            "payer_device_id": "cliente-device-1",
            "payer_cert_thumbprint": "thumbprint-demo",
            "terminal_device_id": "terminal-device-1",
            "taquilla_id": 3,
            "raw_payload_json": "{\"tx_id\":\"tx-charge-order-0001\"}",
        },
    )
    assert redeem_res.status_code == 200, redeem_res.text
    redeem_body = redeem_res.json()
    assert redeem_body["recommended_terminal_status"] == "REMOTE_CONFIRMED"
    assert redeem_body["recommended_client_status"] == "REMOTE_CONFIRMED"
    assert redeem_body["decision_code"] == "TOKEN_REDEEMED"
    assert redeem_body["token"]["status_hint"] == "SPENT"
    assert redeem_body["redemption"]["backend_status"] == "CONFIRMED"
    assert redeem_body["redemption"]["reference_charge_order_id"] == "order-fixed-fee-1001"
    assert redeem_body["status_receipt"]["status"] == "SPENT"

    replay_res = client.post(
        f"/api/v1/payment-tokens/{token_id}/charge-order-redeem",
        headers=auth_header(tokens["terminal"]),
        json={
            "tx_id": "tx-charge-order-0001",
            "reference_charge_order_id": "order-fixed-fee-1001",
            "amount_bs": 2.5,
            "currency": "BOB",
            "observed_at": "2026-04-10T12:00:00Z",
            "local_status": "BLE_RECEIVED",
            "local_verification_reason": "Replay del outbox terminal",
            "payer_user_id": 101,
            "payer_device_id": "cliente-device-1",
            "payer_cert_thumbprint": "thumbprint-demo",
            "terminal_device_id": "terminal-device-1",
            "taquilla_id": 3,
            "raw_payload_json": "{\"tx_id\":\"tx-charge-order-0001\"}",
        },
    )
    assert replay_res.status_code == 200, replay_res.text
    replay_body = replay_res.json()
    assert replay_body["decision_code"] == "REDEMPTION_REPLAY_TX"
    assert replay_body["redemption"]["idempotent_replay"] is True
    assert replay_body["redemption"]["backend_status"] == "CONFIRMED"

    status_res = client.get(
        f"/api/v1/payment-tokens/{token_id}/status?tx_id=tx-charge-order-0001",
        headers=auth_header(tokens["cliente"]),
    )
    assert status_res.status_code == 200, status_res.text
    status_body = status_res.json()
    assert status_body["valid"] is True
    assert status_body["decision_code"] == "TOKEN_REDEEMED"
    assert status_body["recommended_client_status"] == "REMOTE_CONFIRMED"
    assert status_body["matching_redemption"]["redemption_channel"] == "TERMINAL"
    assert status_body["matching_redemption"]["backend_status"] == "CONFIRMED"


# ---------------------------------------------------------------------------
# dev-credit endpoint gate
#
# El endpoint POST /payment-tokens/wallet/dev-credit estaba expuesto sin gate
# de feature-flag: cualquier cliente autenticado podía acuñar saldo contra el
# backend de pagos en producción. Añadimos la dependency `_require_dev_credit_
# enabled` que devuelve 404 cuando `settings.DEV_CREDIT_ENABLED` es False, así
# desde afuera el endpoint queda indistinguible de "no existe".
#
# El conftest del paquete fuerza `DEV_CREDIT_ENABLED=true`, así que el camino
# habilitado se valida ejerciendo el endpoint directamente. El camino deshabili-
# tado se valida overrideando la dependency en el app de prueba — es la única
# forma limpia de simular el flag apagado sin re-importar Settings cacheado.
# ---------------------------------------------------------------------------

def test_wallet_dev_credit_enabled_returns_ok(client, tokens):
    res = client.post(
        "/api/v1/payment-tokens/wallet/dev-credit",
        headers=auth_header(tokens["cliente"]),
        json={"amount_bs": 2.5, "description": "dev credit smoke test"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert float(body["available_balance_bs"]) >= 22.5


def test_wallet_dev_credit_disabled_returns_404(client, tokens):
    from fastapi import HTTPException, status as fa_status

    from app.api.v1.payment_tokens import _require_dev_credit_enabled

    def _deny():
        raise HTTPException(
            status_code=fa_status.HTTP_404_NOT_FOUND, detail="Not Found"
        )

    client.app.dependency_overrides[_require_dev_credit_enabled] = _deny
    try:
        res = client.post(
            "/api/v1/payment-tokens/wallet/dev-credit",
            headers=auth_header(tokens["cliente"]),
            json={"amount_bs": 99.0, "description": "should be blocked"},
        )
        assert res.status_code == 404, res.text
        assert res.json()["detail"] == "Not Found"
    finally:
        client.app.dependency_overrides.pop(_require_dev_credit_enabled, None)


# ---------------------------------------------------------------------------
# /status ETag/304 contract
#
# El endpoint GET /payment-tokens/{id}/status emite un ETag fuerte basado en
# el hash del response. Cuando el cliente repite el poll con
# `If-None-Match: <etag>`, si el status no cambió devolvemos 304 sin body —
# ahorra ~70-90% del payload en cada repoll exitoso. Cuando algo SÍ cambia
# (issue → redeem) el hash cambia y vuelve a 200 con cuerpo nuevo.
# ---------------------------------------------------------------------------

def test_status_etag_returns_304_when_unchanged(client, tokens):
    issue_res = client.post(
        "/api/v1/payment-tokens/issue",
        headers=auth_header(tokens["cliente"]),
        json={
            "amount_bs": 3.0,
            "currency": "BOB",
            "kind": "SIGNED_PAYMENT_TOKEN",
            "count": 1,
            "bind_to_device": True,
            "app_identifier": "com.bolmi.cliente",
            "revocable": True,
        },
    )
    assert issue_res.status_code == 201, issue_res.text
    token_id = issue_res.json()["items"][0]["payment_token_id"]

    first = client.get(
        f"/api/v1/payment-tokens/{token_id}/status",
        headers=auth_header(tokens["cliente"]),
    )
    assert first.status_code == 200, first.text
    etag = first.headers.get("ETag")
    assert etag, "Endpoint debe emitir header ETag siempre"
    assert first.headers.get("Cache-Control") == "no-cache, must-revalidate"

    revalidate = client.get(
        f"/api/v1/payment-tokens/{token_id}/status",
        headers={**auth_header(tokens["cliente"]), "If-None-Match": etag},
    )
    assert revalidate.status_code == 304, revalidate.text
    assert revalidate.headers.get("ETag") == etag
    # 304 no debe traer body
    assert revalidate.content == b"" or revalidate.text == ""


def test_status_etag_changes_after_redeem(client, tokens):
    # Emitimos un token y guardamos el ETag inicial.
    issue_res = client.post(
        "/api/v1/payment-tokens/issue",
        headers=auth_header(tokens["cliente"]),
        json={
            "amount_bs": 4.0,
            "currency": "BOB",
            "kind": "SIGNED_PAYMENT_TOKEN",
            "count": 1,
            "bind_to_device": True,
            "app_identifier": "com.bolmi.cliente",
            "revocable": True,
        },
    )
    assert issue_res.status_code == 201, issue_res.text
    token_id = issue_res.json()["items"][0]["payment_token_id"]

    before = client.get(
        f"/api/v1/payment-tokens/{token_id}/status",
        headers=auth_header(tokens["cliente"]),
    )
    assert before.status_code == 200
    etag_before = before.headers.get("ETag")
    assert etag_before

    # Redeem cambia backend_status; el ETag debe cambiar.
    redeem_res = client.post(
        f"/api/v1/payment-tokens/{token_id}/redeem",
        headers=auth_header(tokens["conductor"]),
        json={
            "tx_id": "tx-etag-change-test-0001",
            "amount_bs": 4.0,
            "currency": "BOB",
            "observed_at": "2026-05-14T10:00:00Z",
            "local_status": "VERIFIED_LOCAL",
            "local_verification_reason": None,
            "payer_user_id": 101,
            "payer_device_id": "cliente-device-1",
            "payer_cert_thumbprint": "thumbprint-demo",
            "conductor_device_id": "conductor-device-1",
            "raw_payload_json": "{\"tx_id\":\"tx-etag-change-test-0001\"}",
        },
    )
    assert redeem_res.status_code == 200, redeem_res.text

    # Mandamos el ETag viejo a propósito: debe NO match (cambió el status).
    after = client.get(
        f"/api/v1/payment-tokens/{token_id}/status?tx_id=tx-etag-change-test-0001",
        headers={**auth_header(tokens["cliente"]), "If-None-Match": etag_before},
    )
    # Status pasó a REMOTE_CONFIRMED → debe devolver 200 con body nuevo, NO 304.
    assert after.status_code == 200, after.text
    etag_after = after.headers.get("ETag")
    assert etag_after
    assert etag_after != etag_before, "ETag debe cambiar cuando cambia el response"


# ---------------------------------------------------------------------------
# /health y /ready
#
# /health es liveness puro (no toca DB). /ready hace DB ping + chequeo de
# tablas requeridas. Cloud Run debería apuntar livenessProbe→/health y
# readinessProbe→/ready, así un blip de Cloud SQL solo saca la instancia
# del pool en lugar de matar el contenedor.
# ---------------------------------------------------------------------------

def test_health_endpoint_returns_ok_without_db(client):
    res = client.get("/health")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "bolmi_pagos_service"


def test_ready_endpoint_returns_ready_when_db_ok(client):
    res = client.get("/ready")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "ready"
    assert body["database"] == "reachable"
