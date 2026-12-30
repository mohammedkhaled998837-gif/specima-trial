-- Hold-time extension requests.
--
-- A method carries a hold time: the interval after collection within which the
-- analysis is still valid. A sample that arrives late, or an instrument that is
-- down, turns that into a decision the laboratory has to make and record: the
-- analyst asks for more time, and someone with the authority grants or refuses
-- it. The test's due date moves only when the request is approved.
CREATE TABLE hold_extensions (
    id TEXT PRIMARY KEY,
    sample_test_id TEXT NOT NULL REFERENCES sample_tests (id) ON DELETE RESTRICT,
    requested_hours INTEGER NOT NULL CHECK (requested_hours > 0),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    requested_at TEXT NOT NULL,
    requested_by TEXT NOT NULL CHECK (length(trim(requested_by)) > 0),
    status TEXT NOT NULL CHECK (status IN ('requested', 'approved', 'refused')),
    decided_at TEXT,
    decided_by TEXT,
    decision_note TEXT
);

CREATE INDEX hold_extensions_by_test ON hold_extensions (sample_test_id, requested_at);
