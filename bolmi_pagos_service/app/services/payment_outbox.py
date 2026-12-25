"""Servicio del transactional outbox para eventos del rail de pagos.

API mínima:

  emit_payment_event(db, event_type, payment_token_id, tx_id,
                      owner_user_id, payload, idempotency_key=None)

  → Inserta una fila en `payment_outbox` en la sesión actual `db`. NO
    commit-ea — eso lo hace el caller con `db.commit()` junto con la
    mutación primaria. Esa es la **clave** del patrón: atomicidad.

  → Si `idempotency_key` no se pasa, se genera default
    `{event_type}:{tx_id_or_token}`. Si el INSERT colisiona con un
    evento ya encolado para el mismo key, se ignora silenciosamente
    (idempotency safe).

Diseño de event_type:

  payment.token.issued
  payment.token.consumed_locally     (BLE write OK pero sin redeem aún)
  payment.token.redeemed             (backend confirmó redemption)
  payment.token.redeem_rejected      (backend rechazó: duplicado, expired, etc)
  payment.token.revoked              (cliente revirtió antes de consumir)
  payment.token.charge_order_redeemed (terminal redimió, no minibus)

El payload JSON es libre pero debe incluir como mínimo:

  {
    "schema_version": "1",
    "event_type": "...",
    "occurred_at": "2026-05-15T...",
    "payment_token_id": "...",
    "tx_id": "...",
    "owner_user_id": 17,
    ...campos específicos del evento...
  }

El consumidor (FCM data-message al cliente, webhook a sindicato, etc.)
parsea según `event_type`.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.models import PaymentOutboxEvent

logger = logging.getLogger("bolmi_payments_outbox")


def _default_idempotency_key(event_type: str, tx_id: Optional[str], payment_token_id: Optional[UUID]) -> str:
    if tx_id:
        return f"{event_type}:{tx_id}"
    if payment_token_id:
        return f"{event_type}:{str(payment_token_id)}"
    # Fallback: random UUID. NO debería pasar en producción, pero
    # evitamos romper si alguien emite un evento sin referencias.
    return f"{event_type}:{uuid4()}"


def emit_payment_event(
    db: Session,
    *,
    event_type: str,
    payment_token_id: Optional[UUID] = None,
    tx_id: Optional[str] = None,
    owner_user_id: Optional[int] = None,
    payload: Optional[dict[str, Any]] = None,
    idempotency_key: Optional[str] = None,
) -> bool:
    """Encola un evento en el outbox dentro de la transacción actual.

    Devuelve True si la fila se insertó (evento nuevo), False si fue
    ignorado por conflict con `idempotency_key` (evento duplicado, ya
    estaba en outbox).

    NO commit-ea la sesión. El caller debe hacer `db.commit()`. Esa es
    la garantía atómica del patrón: si la mutación primaria rollback,
    este insert también.
    """
    key = idempotency_key or _default_idempotency_key(event_type, tx_id, payment_token_id)

    full_payload = {
        "schema_version": "1",
        "event_type": event_type,
        "occurred_at": datetime.utcnow().isoformat() + "Z",
        "payment_token_id": str(payment_token_id) if payment_token_id else None,
        "tx_id": tx_id,
        "owner_user_id": owner_user_id,
    }
    if payload:
        full_payload.update(payload)

    serialized = json.dumps(full_payload, separators=(",", ":"), default=str)

    # Para Postgres usamos `INSERT ... ON CONFLICT DO NOTHING` sobre
    # `idempotency_key`. Eso evita una excepción ruidosa cuando el
    # mismo evento se intenta encolar dos veces (ej. redeem hace retry
    # y el segundo encuentra que la fila ya existe).
    #
    # En SQLite (tests) `ON CONFLICT DO NOTHING` funciona desde 3.24+
    # via dialect-agnostic. Por compat, lo manejamos con try/except.
    try:
        stmt = pg_insert(PaymentOutboxEvent).values(
            event_type=event_type,
            payment_token_id=payment_token_id,
            tx_id=tx_id,
            owner_user_id=owner_user_id,
            idempotency_key=key,
            payload_json=serialized,
        ).on_conflict_do_nothing(index_elements=["idempotency_key"])
        result = db.execute(stmt)
        # rowcount=0 → conflict. rowcount=1 → insertado.
        inserted = (result.rowcount or 0) > 0
    except (NotImplementedError, AttributeError):
        # SQLite o dialect sin soporte de pg_insert: fallback simple
        # con try/except IntegrityError sobre la UNIQUE.
        event = PaymentOutboxEvent(
            event_type=event_type,
            payment_token_id=payment_token_id,
            tx_id=tx_id,
            owner_user_id=owner_user_id,
            idempotency_key=key,
            payload_json=serialized,
        )
        db.add(event)
        try:
            db.flush()
            inserted = True
        except IntegrityError:
            db.rollback()  # solo el savepoint local
            inserted = False

    logger.info(
        "payment_event_outbox_emit event=%s tx_id=%s payment_token_id=%s idempotency_key=%s inserted=%s",
        event_type,
        tx_id,
        payment_token_id,
        key,
        inserted,
    )
    return inserted
