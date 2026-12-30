-- A client account carries one billing email and one phone, and that is the person to invoice,
-- not the person to call when a sample arrives unsealed or a result needs a decision. The desk
-- needs several names per account, one of them the one to ring first.
CREATE TABLE IF NOT EXISTS client_contacts (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES clients (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    role TEXT,
    email TEXT,
    phone TEXT,
    primary_flag INTEGER NOT NULL DEFAULT 0 CHECK (primary_flag IN (0, 1)),
    created_at TEXT NOT NULL,
    UNIQUE (client_id, name)
);

CREATE INDEX IF NOT EXISTS client_contacts_client ON client_contacts (client_id, primary_flag);
