-- Money that went back out of a payment. A refund is not a reversal: the payment
-- did arrive, and the client got part of it back, so both facts stay on the record.
CREATE TABLE payment_refunds (
    id TEXT PRIMARY KEY,
    payment_id TEXT NOT NULL REFERENCES payments (id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    method TEXT NOT NULL CHECK (
        method IN ('bank_transfer', 'card', 'cash', 'cheque', 'other')
    ),
    refunded_on TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX payment_refunds_by_payment ON payment_refunds (payment_id);
