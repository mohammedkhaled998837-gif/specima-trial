-- Credit notes become a column of their own.
--
-- A credit note used to be folded into the invoice's total, which destroyed the
-- one relation an accountant checks first: total = net + tax. The total an
-- invoice was issued for is now restored, and what was credited back sits in
-- `credited_cents`, so the balance is total - paid - credited everywhere.
ALTER TABLE invoices ADD COLUMN credited_cents INTEGER NOT NULL DEFAULT 0;

-- A credit note carries the tax it reverses, split the way the invoice split it.
ALTER TABLE credit_notes ADD COLUMN net_cents INTEGER NOT NULL DEFAULT 0;
ALTER TABLE credit_notes ADD COLUMN tax_cents INTEGER NOT NULL DEFAULT 0;

UPDATE invoices
   SET total_cents = net_cents + tax_cents,
       credited_cents = coalesce(
           (SELECT sum(cn.amount_cents) FROM credit_notes cn WHERE cn.invoice_id = invoices.id),
           0
       );

UPDATE credit_notes
   SET net_cents = (
           amount_cents * 10000
           + ((SELECT i.tax_rate_bp FROM invoices i WHERE i.id = credit_notes.invoice_id) + 10000) / 2
       ) / ((SELECT i.tax_rate_bp FROM invoices i WHERE i.id = credit_notes.invoice_id) + 10000);

UPDATE credit_notes SET tax_cents = amount_cents - net_cents;
