-- Aliquots: the parts a sample is split into before the bench works on it.
--
-- One bottle of groundwater feeds several methods, and the parts are what the
-- analyst actually takes to the instrument. An aliquot belongs to exactly one
-- sample, carries the label written on its tube, and is created by a named
-- analyst so the split is attributable years later.
CREATE TABLE sample_aliquots (
    id TEXT PRIMARY KEY,
    sample_id TEXT NOT NULL REFERENCES samples (id) ON DELETE RESTRICT,
    label TEXT NOT NULL,
    volume_ml TEXT,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL CHECK (length(trim(created_by)) > 0),
    UNIQUE (sample_id, label)
);

CREATE INDEX aliquots_by_sample ON sample_aliquots (sample_id, label);
