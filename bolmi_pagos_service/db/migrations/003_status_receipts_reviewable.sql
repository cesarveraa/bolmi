ALTER TABLE payment_status_receipt
ADD COLUMN IF NOT EXISTS tx_id VARCHAR(120);

ALTER TABLE payment_status_receipt
ADD COLUMN IF NOT EXISTS reason_code VARCHAR(80);

CREATE INDEX IF NOT EXISTS idx_payment_status_receipt_tx_id
ON payment_status_receipt(tx_id);
