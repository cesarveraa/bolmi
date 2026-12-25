ALTER TABLE payment_token_redemption
ADD COLUMN IF NOT EXISTS decision_code VARCHAR(80);

ALTER TABLE payment_token_redemption
ADD COLUMN IF NOT EXISTS token_status_after VARCHAR(32);

CREATE INDEX IF NOT EXISTS idx_redemption_payment_token_requested
ON payment_token_redemption(payment_token_id, requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_redemption_decision_code
ON payment_token_redemption(decision_code);

CREATE UNIQUE INDEX IF NOT EXISTS ux_redemption_single_confirmed_per_token
ON payment_token_redemption(payment_token_id)
WHERE backend_status = 'CONFIRMED';
