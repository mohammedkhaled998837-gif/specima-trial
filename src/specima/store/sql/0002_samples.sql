-- Intake: what arrived, how it was sealed, and what was ordered on it.
CREATE TABLE samples (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    client_id TEXT NOT NULL REFERENCES clients (id) ON DELETE RESTRICT,
    site_id TEXT REFERENCES sites (id) ON DELETE RESTRICT,
    matrix TEXT NOT NULL CHECK (
        matrix IN (
            'drinking_water', 'surface_water', 'groundwater', 'wastewater',
            'soil', 'sludge', 'air', 'waste'
        )
    ),
    collected_at TEXT NOT NULL,
    received_at TEXT,
    temperature_c TEXT,
    sealed INTEGER NOT NULL DEFAULT 1 CHECK (sealed IN (0, 1)),
    status TEXT NOT NULL CHECK (
        status IN (
            'registered', 'received', 'in_testing', 'resulted',
            'verified', 'released', 'archived', 'rejected', 'disposed'
        )
    ),
    rejection_reason TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX samples_by_client ON samples (client_id, status);
CREATE INDEX samples_by_collected ON samples (collected_at);

CREATE TABLE containers (
    id TEXT PRIMARY KEY,
    sample_id TEXT NOT NULL REFERENCES samples (id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    preservative TEXT,
    volume_ml INTEGER CHECK (volume_ml IS NULL OR volume_ml > 0),
    created_at TEXT NOT NULL
);

CREATE TABLE custody_events (
    id TEXT PRIMARY KEY,
    sample_id TEXT NOT NULL REFERENCES samples (id) ON DELETE CASCADE,
    at TEXT NOT NULL,
    actor TEXT NOT NULL CHECK (length(trim(actor)) > 0),
    action TEXT NOT NULL CHECK (
        action IN ('relinquished', 'received', 'stored', 'retrieved', 'disposed')
    ),
    counterparty TEXT,
    note TEXT
);

CREATE INDEX custody_by_sample ON custody_events (sample_id, at);

CREATE TABLE sample_tests (
    id TEXT PRIMARY KEY,
    sample_id TEXT NOT NULL REFERENCES samples (id) ON DELETE CASCADE,
    method_analyte_id TEXT NOT NULL REFERENCES method_analytes (id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (
        status IN (
            'ordered', 'scheduled', 'running', 'resulted',
            'verified', 'released', 'cancelled'
        )
    ),
    ordered_at TEXT NOT NULL,
    due_at TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    rush INTEGER NOT NULL DEFAULT 0 CHECK (rush IN (0, 1)),
    cancelled_reason TEXT,
    UNIQUE (sample_id, method_analyte_id)
);

CREATE INDEX sample_tests_by_status ON sample_tests (status, due_at);
