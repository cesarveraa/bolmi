-- 007: Transactional outbox para eventos del rail de pagos
--
-- Patrón canonical: cualquier mutación de estado (redeem confirmado,
-- revoke, expire, etc.) inserta acá en la misma transacción que la
-- mutación. Un worker separado lee `published_at IS NULL` y publica
-- al broker real (FCM, webhook a sindicato, etc.).
--
-- Garantías:
--  - Atomicidad: rollback de la mutación = rollback del evento.
--  - At-least-once: worker reintenta hasta confirmación. Consumidor
--    debe ser idempotente.
--  - Orden no garantizado entre eventos del mismo token. El consumidor
--    reconcilia via timestamps o estado actual del backend.

CREATE TABLE IF NOT EXISTS payment_outbox (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type          VARCHAR(80) NOT NULL,
    payment_token_id    UUID REFERENCES payment_token(id),
    tx_id               VARCHAR(120),
    owner_user_id       BIGINT REFERENCES usuario(id),
    idempotency_key     VARCHAR(160) NOT NULL UNIQUE,
    payload_json        TEXT NOT NULL,
    created_at          TIMESTAMP NOT NULL DEFAULT NOW(),
    published_at        TIMESTAMP,
    last_dispatch_error VARCHAR(500),
    dispatch_attempts   INTEGER NOT NULL DEFAULT 0
);

-- Path caliente del worker: SELECT WHERE published_at IS NULL.
-- Index parcial: solo cubre las filas pendientes, no infla con
-- históricos. Para Bolmi a escala B ~3.000 pagos/día = ~3-5 eventos
-- pendientes en steady state.
CREATE INDEX IF NOT EXISTS idx_payment_outbox_pending
  ON payment_outbox (created_at)
  WHERE published_at IS NULL;

-- Auditoría: buscar todos los eventos de un pago.
CREATE INDEX IF NOT EXISTS idx_payment_outbox_payment_token
  ON payment_outbox (payment_token_id);

CREATE INDEX IF NOT EXISTS idx_payment_outbox_tx_id
  ON payment_outbox (tx_id);
