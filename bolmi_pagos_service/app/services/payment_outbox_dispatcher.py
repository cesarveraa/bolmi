"""Worker que dispatch-ea eventos del payment_outbox a destinos reales.

Diseño:

  1. Lee N filas pendientes con `published_at IS NULL`, ordenado por
     `created_at` ASC. Usa `SELECT ... FOR UPDATE SKIP LOCKED` para
     que varios workers (en escala futura) puedan correr en paralelo
     sin tocarse las mismas filas.

  2. Para cada fila, intenta dispatch al destino:
       - FCM data-message al `owner_user_id` (si tenemos device_token
         registrado para él).
       - Webhook a sindicato (cuando se integre, hoy stub).

     Cada destino es idempotente: el consumidor mira
     `idempotency_key` y descarta duplicados.

  3. Si dispatch OK → `published_at = NOW()`. Si falla → incrementa
     `dispatch_attempts` y guarda `last_dispatch_error`. Quedará en
     pending para la próxima vuelta del worker (retry implícito).

  4. Si `dispatch_attempts >= MAX_ATTEMPTS`, marca DLQ-ish: deja
     `published_at` null y `last_dispatch_error` con prefijo
     `MAX_ATTEMPTS_EXCEEDED`. Op humano debe investigar.

FCM client:
  El cliente Firebase real requiere `firebase-admin` Python SDK con
  service account JSON. Para no atar el código a credenciales que
  todavía no están provisioned, exponemos un `FcmClient` protocol y
  un `LoggingFcmClient` default que solo loggea. Cuando el equipo
  configure Firebase, swap-eamos por `FirebaseAdminFcmClient` sin
  tocar el dispatcher.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Protocol

from sqlalchemy.orm import Session

from app.models.models import PaymentOutboxEvent

logger = logging.getLogger("bolmi_payments_outbox_dispatch")

MAX_ATTEMPTS = 10  # Tras 10 retries, deja la fila como DLQ-ish.
DISPATCH_BATCH_SIZE = 50


class FcmClient(Protocol):
    """Interfaz mínima del cliente FCM que el dispatcher usa."""

    def send_data_message(
        self,
        *,
        target_user_id: int,
        event_type: str,
        payload: dict,
    ) -> bool:
        """Devuelve True si el envío fue aceptado por FCM (o stub OK)."""
        ...


class LoggingFcmClient:
    """FcmClient stub: solo loggea. Útil en dev hasta tener creds Firebase."""

    def send_data_message(
        self,
        *,
        target_user_id: int,
        event_type: str,
        payload: dict,
    ) -> bool:
        logger.info(
            "fcm_stub_send target_user_id=%s event_type=%s payload_keys=%s",
            target_user_id,
            event_type,
            list(payload.keys()),
        )
        # Devolvemos True para no marcar la fila como failed. En el
        # cliente real, esto puede fallar si el device_token expiró.
        return True


@dataclass
class DispatchResult:
    fetched: int
    published: int
    failed: int
    dlq: int  # rows que llegaron a MAX_ATTEMPTS sin éxito


def dispatch_pending_events(
    db: Session,
    *,
    fcm_client: Optional[FcmClient] = None,
    batch_size: int = DISPATCH_BATCH_SIZE,
) -> DispatchResult:
    """Procesa N eventos pendientes del outbox.

    El caller debe pasar una `Session` con autocommit OFF; el
    dispatcher hace commits parciales por fila para que un fallo
    en una no rollback-ee todas las anteriores.

    Si `fcm_client` no se pasa, usa `LoggingFcmClient` (no envía
    nada real, solo loggea).
    """
    client = fcm_client or LoggingFcmClient()

    # SELECT FOR UPDATE SKIP LOCKED: si varios workers corren en
    # paralelo (en futuro), cada uno toma un subset distinto. En el
    # caso de un solo worker, equivale a un SELECT normal.
    #
    # Para SQLite (tests), `FOR UPDATE` se ignora y `SKIP LOCKED` no
    # existe. La query funciona igual; el comportamiento concurrente
    # no aplica en tests.
    pending = (
        db.query(PaymentOutboxEvent)
        .filter(PaymentOutboxEvent.published_at.is_(None))
        .filter(PaymentOutboxEvent.dispatch_attempts < MAX_ATTEMPTS)
        .order_by(PaymentOutboxEvent.created_at.asc())
        .limit(batch_size)
        .with_for_update(skip_locked=True)
        .all()
    )

    if not pending:
        return DispatchResult(fetched=0, published=0, failed=0, dlq=0)

    published = 0
    failed = 0
    dlq = 0

    for event in pending:
        try:
            payload = json.loads(event.payload_json)
        except json.JSONDecodeError as exc:
            event.last_dispatch_error = f"payload_json_invalid: {exc}"[:500]
            event.dispatch_attempts += 1
            if event.dispatch_attempts >= MAX_ATTEMPTS:
                event.last_dispatch_error = (
                    f"MAX_ATTEMPTS_EXCEEDED: {event.last_dispatch_error}"
                )[:500]
                dlq += 1
            failed += 1
            db.commit()
            continue

        sent_ok = False
        last_error: Optional[str] = None

        # Destino FCM: si tenemos owner_user_id, intentamos enviar
        # data-message al cliente para que apure el polling local.
        # No bloqueamos si el envío falla (best-effort), pero contamos
        # el attempt.
        if event.owner_user_id is not None:
            try:
                sent_ok = client.send_data_message(
                    target_user_id=int(event.owner_user_id),
                    event_type=event.event_type,
                    payload=payload,
                )
            except Exception as exc:  # noqa: BLE001 - capturamos todo
                last_error = f"fcm_error: {exc}"
                logger.exception(
                    "fcm_dispatch_failed event_id=%s event_type=%s tx_id=%s",
                    event.id,
                    event.event_type,
                    event.tx_id,
                )
        else:
            # Sin target → no podemos enviar a FCM. Para el dispatcher
            # actual eso es "no aplica", no error. Marcamos publicado.
            sent_ok = True

        if sent_ok:
            event.published_at = datetime.utcnow()
            event.dispatch_attempts += 1
            published += 1
            logger.info(
                "outbox_event_published event_id=%s event_type=%s tx_id=%s attempts=%s",
                event.id,
                event.event_type,
                event.tx_id,
                event.dispatch_attempts,
            )
        else:
            event.dispatch_attempts += 1
            event.last_dispatch_error = (last_error or "dispatch_returned_false")[:500]
            if event.dispatch_attempts >= MAX_ATTEMPTS:
                event.last_dispatch_error = (
                    f"MAX_ATTEMPTS_EXCEEDED: {event.last_dispatch_error}"
                )[:500]
                dlq += 1
            failed += 1

        db.commit()

    return DispatchResult(
        fetched=len(pending),
        published=published,
        failed=failed,
        dlq=dlq,
    )
