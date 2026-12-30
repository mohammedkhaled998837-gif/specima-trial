-- An allocation can be undone: money applied to the wrong invoice is a common mistake, and
-- deleting the row would erase the fact that it happened. The row stays, marked, and every
-- sum over allocations reads only the live ones.
ALTER TABLE payment_allocations ADD COLUMN reversed_at TEXT;
ALTER TABLE payment_allocations ADD COLUMN reversed_reason TEXT;
