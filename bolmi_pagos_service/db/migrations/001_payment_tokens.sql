CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE UNIQUE INDEX IF NOT EXISTS idx_billetera_usuario_unique
ON billetera(usuario_id);

CREATE TABLE IF NOT EXISTS payment_token (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id BIGINT NOT NULL REFERENCES usuario(id),
    billetera_id BIGINT NOT NULL REFERENCES billetera(id),
    amount_cents BIGINT NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'BOB',
    kind VARCHAR(40) NOT NULL DEFAULT 'SIGNED_PAYMENT_TOKEN',
    version INT NOT NULL DEFAULT 1,
    nonce_or_serial VARCHAR(120) NOT NULL UNIQUE,
    issuer VARCHAR(120) NOT NULL,
    issuer_key_id VARCHAR(120) NOT NULL,
    app_identifier VARCHAR(80),
    device_binding VARCHAR(100),
    max_redemptions INT NOT NULL DEFAULT 1,
    redemption_count INT NOT NULL DEFAULT 0,
    revocable BOOLEAN NOT NULL DEFAULT TRUE,
    metadata_hash VARCHAR(128),
    token_jws TEXT NOT NULL,
    token_signature TEXT NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'ISSUED',
    status_hint VARCHAR(32) NOT NULL DEFAULT 'ISSUED',
    issued_at TIMESTAMP NOT NULL DEFAULT now(),
    expires_at TIMESTAMP NOT NULL,
    spent_at TIMESTAMP,
    revoked_at TIMESTAMP,
    revocation_reason VARCHAR(255),
    reserved_movement_id BIGINT REFERENCES movimiento_billetera(id),
    released_movement_id BIGINT REFERENCES movimiento_billetera(id),
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT chk_payment_token_amount_positive CHECK (amount_cents > 0),
    CONSTRAINT chk_payment_token_status CHECK (status IN ('ISSUED', 'REDEEMED', 'SPENT', 'REVOKED', 'EXPIRED')),
    CONSTRAINT chk_payment_token_status_hint CHECK (status_hint IN ('ISSUED', 'PENDING_REDEMPTION', 'SPENT', 'REVOKED', 'EXPIRED'))
);

CREATE INDEX IF NOT EXISTS idx_payment_token_owner_status
ON payment_token(owner_user_id, status);

CREATE INDEX IF NOT EXISTS idx_payment_token_expires_at
ON payment_token(expires_at);

CREATE TABLE IF NOT EXISTS payment_token_redemption (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_token_id UUID NOT NULL REFERENCES payment_token(id),
    tx_id VARCHAR(120) NOT NULL UNIQUE,
    conductor_usuario_sindicato_id BIGINT NOT NULL REFERENCES usuario_sindicato(id),
    conductor_device_id VARCHAR(100),
    payer_user_id BIGINT REFERENCES usuario(id),
    payer_device_id VARCHAR(100),
    payer_cert_thumbprint VARCHAR(150),
    amount_cents BIGINT NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'BOB',
    source_channel VARCHAR(20) NOT NULL DEFAULT 'BLE',
    local_status VARCHAR(40) NOT NULL,
    local_verification_reason TEXT,
    backend_status VARCHAR(40) NOT NULL DEFAULT 'PENDING',
    duplicate_of_redemption_id UUID REFERENCES payment_token_redemption(id),
    rejection_reason VARCHAR(255),
    raw_payload_json TEXT,
    observed_at TIMESTAMP NOT NULL,
    requested_at TIMESTAMP NOT NULL DEFAULT now(),
    resolved_at TIMESTAMP,
    CONSTRAINT chk_redemption_amount_positive CHECK (amount_cents > 0),
    CONSTRAINT chk_redemption_backend_status CHECK (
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

CREATE INDEX IF NOT EXISTS idx_redemption_payment_token_id
ON payment_token_redemption(payment_token_id);

CREATE INDEX IF NOT EXISTS idx_redemption_observed_at
ON payment_token_redemption(observed_at);

CREATE TABLE IF NOT EXISTS payment_status_receipt (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_token_id UUID NOT NULL REFERENCES payment_token(id),
    redemption_id UUID REFERENCES payment_token_redemption(id),
    status VARCHAR(20) NOT NULL,
    signed_by_backend VARCHAR(120) NOT NULL,
    checked_at TIMESTAMP NOT NULL,
    expires_at TIMESTAMP,
    signature TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT chk_payment_status_receipt_status CHECK (
        status IN ('ACTIVE', 'REVOKED', 'SPENT', 'EXPIRED', 'UNKNOWN')
    )
);

CREATE INDEX IF NOT EXISTS idx_payment_status_receipt_token_checked
ON payment_status_receipt(payment_token_id, checked_at);
