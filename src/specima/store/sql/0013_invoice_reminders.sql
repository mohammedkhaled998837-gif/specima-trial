-- Chasing money: the reminders sent about an invoice, and when.
CREATE TABLE invoice_reminders (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    sent_on TEXT NOT NULL,
    channel TEXT NOT NULL CHECK (channel IN ('email', 'phone', 'letter', 'in_person', 'other')),
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX invoice_reminders_by_invoice ON invoice_reminders (invoice_id, sent_on);
