-- A credit can name the invoice line it reverses, so a laboratory can take one test
-- off an invoice without crediting the whole visit.
ALTER TABLE credit_notes
    ADD COLUMN invoice_line_id TEXT REFERENCES invoice_lines (id) ON DELETE SET NULL;

CREATE INDEX credit_notes_by_line ON credit_notes (invoice_line_id);
