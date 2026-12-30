-- An invoice can name the quote it bills, so an accepted offer is billed once.
ALTER TABLE invoices
    ADD COLUMN quote_id TEXT REFERENCES quotes (id) ON DELETE SET NULL;

-- One invoice per quote: the unique index is what stops a quote being billed twice.
CREATE UNIQUE INDEX invoices_one_per_quote ON invoices (quote_id) WHERE quote_id IS NOT NULL;
