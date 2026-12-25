-- 004: Add reference_charge_order_id to payment_token
-- Fixes schema drift: SQLAlchemy model expects this column but no migration
-- ever created it. This causes 500 on POST /payment-tokens/issue and
-- GET /payment-tokens/wallet/me.

ALTER TABLE payment_token
ADD COLUMN IF NOT EXISTS reference_charge_order_id VARCHAR(120);

CREATE INDEX IF NOT EXISTS idx_payment_token_reference_charge_order
ON payment_token(reference_charge_order_id);
