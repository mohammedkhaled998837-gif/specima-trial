-- Quotations: what the laboratory offers before any sample arrives.
--
-- A quote is a priced offer with a validity window, not a charge. It carries the
-- same arithmetic an invoice will: net, the client's tax rate, tax, total. The
-- lines name the method-analyte that was quoted so a clerk can see which price
-- list answered for each one.
CREATE TABLE quotes (
    id TEXT PRIMARY KEY,
    number TEXT NOT NULL UNIQUE,
    client_id TEXT NOT NULL REFERENCES clients (id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (
        status IN ('draft', 'sent', 'accepted', 'declined', 'expired')
    ),
    issue_date TEXT NOT NULL,
    valid_until TEXT NOT NULL,
    net_cents INTEGER NOT NULL CHECK (net_cents >= 0),
    tax_rate_bp INTEGER NOT NULL CHECK (tax_rate_bp BETWEEN 0 AND 10000),
    tax_cents INTEGER NOT NULL CHECK (tax_cents >= 0),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (valid_until >= issue_date),
    CHECK (total_cents = net_cents + tax_cents)
);

CREATE INDEX quotes_by_client ON quotes (client_id, status);
CREATE INDEX quotes_by_validity ON quotes (status, valid_until);

CREATE TABLE quote_lines (
    id TEXT PRIMARY KEY,
    quote_id TEXT NOT NULL REFERENCES quotes (id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position >= 1),
    method_analyte_id TEXT NOT NULL REFERENCES method_analytes (id) ON DELETE RESTRICT,
    description TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
    price_source TEXT NOT NULL CHECK (price_source IN ('price_list', 'catalog')),
    UNIQUE (quote_id, position),
    CHECK (amount_cents = quantity * unit_price_cents)
);
