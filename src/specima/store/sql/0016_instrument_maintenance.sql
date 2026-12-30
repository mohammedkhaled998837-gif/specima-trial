-- What it costs to keep an instrument working: a window out of service, its reason and
-- what the repair or the service contract came to.
CREATE TABLE instrument_maintenance (
    id TEXT PRIMARY KEY,
    instrument_id TEXT NOT NULL REFERENCES instruments (id) ON DELETE RESTRICT,
    started_on TEXT NOT NULL,
    ended_on TEXT,
    reason TEXT NOT NULL,
    cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
    vendor TEXT,
    created_at TEXT NOT NULL,
    CHECK (ended_on IS NULL OR ended_on >= started_on)
);

CREATE INDEX instrument_maintenance_by_instrument
    ON instrument_maintenance (instrument_id, started_on);
