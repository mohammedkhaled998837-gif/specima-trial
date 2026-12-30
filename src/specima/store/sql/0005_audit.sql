-- Audit: every mutation, who made it, and the record on both sides of it.
CREATE TABLE audit_entries (
    id TEXT PRIMARY KEY,
    at TEXT NOT NULL,
    actor TEXT NOT NULL CHECK (length(trim(actor)) > 0),
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    before_json TEXT,
    after_json TEXT
);

CREATE INDEX audit_by_entity ON audit_entries (entity_type, entity_id, at);
CREATE INDEX audit_by_actor ON audit_entries (actor, at);
