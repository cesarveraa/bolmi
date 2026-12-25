-- 005: Add charge_order_token_redemption table
-- Fixes schema drift: SQLAlchemy model `ChargeOrderTokenRedemption`
-- (app/models/models.py:203) defines the `charge_order_token_redemption`
-- table used by the terminal-side BLE redeem flow, but no migration
-- ever created it in PostgreSQL. Only SQLite test fixtures got the table
-- via `Base.metadata.create_all`. Production requests to
-- `POST /api/v1/payment-tokens/{id}/charge-order-redeem` hit an
-- `UndefinedTable` at the first `INSERT INTO charge_order_token_redemption`
-- and return 500 with no controlled business error.
--
-- This migration creates the table with the same columns, indexes and
-- check constraints declared in the model so the redeem endpoint can
-- complete end-to-end.

CREATE TABLE IF NOT EXISTS charge_order_token_redemption (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_token_id UUID NOT NULL REFERENCES payment_token(id),
    tx_id VARCHAR(120) NOT NULL UNIQUE,
    reference_charge_order_id VARCHAR(120),
    usuario_terminal_id BIGINT NOT NULL,
    terminal_id BIGINT NOT NULL,
    taquilla_id BIGINT,
    terminal_device_id VARCHAR(100),
    payer_user_id BIGINT REFERENCES usuario(id),
    payer_device_id VARCHAR(100),
    payer_cert_thumbprint VARCHAR(150),
    amount_cents BIGINT NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'BOB',
    source_channel VARCHAR(20) NOT NULL DEFAULT 'BLE',
    local_status VARCHAR(40) NOT NULL,
    local_verification_reason TEXT,
    backend_status VARCHAR(40) NOT NULL DEFAULT 'PENDING',
    decision_code VARCHAR(80),
    token_status_after VARCHAR(32),
    rejection_reason VARCHAR(255),
    raw_payload_json TEXT,
    observed_at TIMESTAMP NOT NULL,
    requested_at TIMESTAMP NOT NULL DEFAULT now(),
    resolved_at TIMESTAMP,
    CONSTRAINT chk_charge_order_redemption_amount_positive CHECK (amount_cents > 0),
    CONSTRAINT chk_charge_order_redemption_backend_status CHECK (
        backend_status IN (
            'PENDING',
            'CONFIRMED',
            'REJECTED_DUPLICATE',
            'REJECTED_INVALID',
            'REJECTED_REVOKED',
            'REJECTED_EXPIRED'
        )
    )
);

CREATE INDEX IF NOT EXISTS idx_charge_order_redemption_payment_token_id
ON charge_order_token_redemption(payment_token_id);

CREATE INDEX IF NOT EXISTS idx_charge_order_redemption_order_ref
ON charge_order_token_redemption(reference_charge_order_id);

CREATE INDEX IF NOT EXISTS idx_charge_order_redemption_terminal_id
ON charge_order_token_redemption(terminal_id);
