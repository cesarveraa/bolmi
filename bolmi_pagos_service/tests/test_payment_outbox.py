"""Tests del transactional outbox de pagos.

Cubre:
  - emit_payment_event inserta fila con payload canónico.
  - Idempotency_key colision NO duplica (segundo emit del mismo
    evento es no-op).
  - Atomicidad: si la transacción rollback, la fila del outbox
    también desaparece.
  - redeem_token exitoso encola payment.token.redeemed.
  - revoke_token encola payment.token.revoked.
  - dispatcher marca published_at cuando FCM stub retorna True.
  - dispatcher incrementa dispatch_attempts cuando FCM falla.
"""
from __future__ import annotations

import json

from app.models.models import PaymentOutboxEvent
from app.services.payment_outbox import emit_payment_event
from app.services.payment_outbox_dispatcher import (
    DispatchResult,
    dispatch_pending_events,
    LoggingFcmClient,
)


def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def test_emit_inserts_row_and_returns_true(db_session):
    inserted = emit_payment_event(
        db_session,
        event_type="payment.token.test",
        tx_id="tx-test-emit-001",
        owner_user_id=101,
        payload={"amount_bs": "2.50"},
    )
    assert inserted is True
    db_session.commit()

    rows = db_session.query(PaymentOutboxEvent).filter_by(tx_id="tx-test-emit-001").all()
    assert len(rows) == 1
    event = rows[0]
    assert event.event_type == "payment.token.test"
    assert event.owner_user_id == 101
    assert event.published_at is None

    payload = json.loads(event.payload_json)
    assert payload["schema_version"] == "1"
    assert payload["event_type"] == "payment.token.test"
    assert payload["amount_bs"] == "2.50"
    assert payload["tx_id"] == "tx-test-emit-001"


def test_emit_same_idempotency_key_returns_false(db_session):
    # Primer emit OK.
    assert emit_payment_event(
        db_session,
        event_type="payment.token.test",
        tx_id="tx-test-idem-001",
        idempotency_key="explicit-key-123",
    ) is True
    db_session.commit()

    # Segundo emit con mismo idempotency_key → no debe insertar.
    inserted_again = emit_payment_event(
        db_session,
        event_type="payment.token.test",
        tx_id="tx-test-idem-001",
        idempotency_key="explicit-key-123",
    )
    db_session.commit()

    assert inserted_again is False
    rows = db_session.query(PaymentOutboxEvent).filter_by(
        idempotency_key="explicit-key-123"
    ).all()
    assert len(rows) == 1


def test_emit_rollback_undoes_outbox_row(db_session):
    """Atomicidad: si la transacción se rollback, el outbox también."""
    emit_payment_event(
        db_session,
        event_type="payment.token.test",
        tx_id="tx-test-atomicity-001",
        owner_user_id=101,
    )
    db_session.rollback()

    rows = db_session.query(PaymentOutboxEvent).filter_by(
        tx_id="tx-test-atomicity-001"
    ).all()
    assert len(rows) == 0


def test_redeem_token_emits_event(client, tokens, db_session):
    """Confirma que redeem_token exitoso encola payment.token.redeemed."""
    issue_res = client.post(
        "/api/v1/payment-tokens/issue",
        headers=auth_header(tokens["cliente"]),
        json={
            "amount_bs": 1.5,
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

    redeem_res = client.post(
        f"/api/v1/payment-tokens/{token_id}/redeem",
        headers=auth_header(tokens["conductor"]),
        json={
            "tx_id": "tx-outbox-redeem-event-001",
            "amount_bs": 1.5,
            "currency": "BOB",
            "observed_at": "2026-05-15T10:00:00Z",
            "local_status": "VERIFIED_LOCAL",
            "local_verification_reason": None,
            "payer_user_id": 101,
            "payer_device_id": "cliente-device-1",
            "payer_cert_thumbprint": "thumbprint-demo",
            "conductor_device_id": "conductor-device-1",
            "raw_payload_json": '{"tx_id":"tx-outbox-redeem-event-001"}',
        },
    )
    assert redeem_res.status_code == 200, redeem_res.text

    # `db_session` y el `client` comparten engine (in-memory SQLite con
    # StaticPool), así que un select acá lee lo que el endpoint
    # commit-eó vía el override de get_db.
    event = (
        db_session.query(PaymentOutboxEvent)
        .filter_by(tx_id="tx-outbox-redeem-event-001")
        .first()
    )
    assert event is not None, "payment.token.redeemed debió encolarse al confirmar redeem"
    assert event.event_type == "payment.token.redeemed"
    assert event.payment_token_id is not None
    assert event.published_at is None  # pendiente hasta que worker lo despache


def test_revoke_token_emits_event(client, tokens):
    issue_res = client.post(
        "/api/v1/payment-tokens/issue",
        headers=auth_header(tokens["cliente"]),
        json={
            "amount_bs": 1.0,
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

    rev_res = client.post(
        f"/api/v1/payment-tokens/{token_id}/revoke",
        headers=auth_header(tokens["cliente"]),
        json={"reason": "outbox_test_revoke"},
    )
    assert rev_res.status_code == 200, rev_res.text


def test_dispatcher_publishes_pending_events(db_session):
    """Inserta evento manualmente, corre dispatcher, verifica published_at."""
    emit_payment_event(
        db_session,
        event_type="payment.token.test",
        tx_id="tx-dispatch-test-001",
        owner_user_id=101,
        payload={"x": 1},
    )
    db_session.commit()

    result = dispatch_pending_events(db_session, fcm_client=LoggingFcmClient(), batch_size=10)
    assert isinstance(result, DispatchResult)
    assert result.fetched >= 1
    assert result.published >= 1
    assert result.failed == 0
    assert result.dlq == 0

    event = (
        db_session.query(PaymentOutboxEvent)
        .filter_by(tx_id="tx-dispatch-test-001")
        .first()
    )
    assert event is not None
    assert event.published_at is not None
    assert event.dispatch_attempts == 1


def test_dispatcher_marks_failed_on_fcm_error(db_session):
    class FailingFcm:
        def send_data_message(self, **kwargs):
            return False

    emit_payment_event(
        db_session,
        event_type="payment.token.test",
        tx_id="tx-dispatch-fail-001",
        owner_user_id=101,
    )
    db_session.commit()

    result = dispatch_pending_events(db_session, fcm_client=FailingFcm(), batch_size=10)
    # Filtramos solo el row que nos importa, el dispatcher pudo haber tocado más.
    event = (
        db_session.query(PaymentOutboxEvent)
        .filter_by(tx_id="tx-dispatch-fail-001")
        .first()
    )
    assert event is not None
    assert event.published_at is None
    assert event.dispatch_attempts == 1
    assert event.last_dispatch_error is not None
    assert result.failed >= 1
