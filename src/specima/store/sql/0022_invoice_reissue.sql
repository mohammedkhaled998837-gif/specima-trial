-- A voided invoice is replaced once, and the replacement says which document it stands in for.
--
-- `invoice reissue` copies a voided invoice's lines into a new document. Nothing recorded the link
-- back to the voided invoice, so the same voided invoice could be reissued twice and the client
-- billed twice for work that was only ever done once. The quote path already answers this with a
-- unique index (`invoices_one_per_quote`); this is the same rule for the reissue path.
ALTER TABLE invoices
    ADD COLUMN reissued_from_id TEXT REFERENCES invoices (id) ON DELETE SET NULL;

-- One replacement per voided invoice: the unique index is what stops the same work billed twice.
CREATE UNIQUE INDEX invoices_one_replacement ON invoices (reissued_from_id)
    WHERE reissued_from_id IS NOT NULL;
