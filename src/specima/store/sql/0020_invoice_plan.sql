-- An invoice a client cannot settle on its due date is often not a bad debt; it is an
-- arrangement. The plan records the arrangement rather than the reminders: how many
-- installments, the first day, the step between them, and the balance it divided.
CREATE TABLE IF NOT EXISTS invoice_plans (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id),
    agreed_on TEXT NOT NULL,
    first_on TEXT NOT NULL,
    every_days INTEGER NOT NULL,
    installments INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,
    note TEXT,
    released_on TEXT,
    released_reason TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS invoice_plans_invoice ON invoice_plans (invoice_id);
CREATE INDEX IF NOT EXISTS invoice_plans_first_on ON invoice_plans (first_on);
