-- A ceiling on what a client may owe before the next invoice is refused. NULL means
-- no ceiling: an account with no agreed limit is not silently capped at zero.
ALTER TABLE clients ADD COLUMN credit_limit_cents INTEGER
    CHECK (credit_limit_cents IS NULL OR credit_limit_cents >= 0);
