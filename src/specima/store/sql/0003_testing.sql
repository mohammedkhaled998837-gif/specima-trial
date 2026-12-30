-- The bench: runs, the QC that gates them, and the results they produce.
CREATE TABLE runs (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    method_id TEXT NOT NULL REFERENCES methods (id) ON DELETE RESTRICT,
    instrument_id TEXT REFERENCES instruments (id) ON DELETE RESTRICT,
    analyst TEXT NOT NULL CHECK (length(trim(analyst)) > 0),
    status TEXT NOT NULL CHECK (status IN ('planned', 'running', 'completed', 'aborted')),
    started_at TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX runs_by_method ON runs (method_id, status);

CREATE TABLE run_tests (
    run_id TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    sample_test_id TEXT NOT NULL REFERENCES sample_tests (id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position >= 1),
    dilution_factor INTEGER NOT NULL DEFAULT 1 CHECK (dilution_factor >= 1),
    PRIMARY KEY (run_id, sample_test_id),
    UNIQUE (run_id, position)
);

CREATE TABLE qc_materials (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    lot TEXT NOT NULL,
    level TEXT NOT NULL CHECK (level IN ('low', 'normal', 'high')),
    method_id TEXT NOT NULL REFERENCES methods (id) ON DELETE RESTRICT,
    expiry_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE control_limits (
    id TEXT PRIMARY KEY,
    qc_material_id TEXT NOT NULL REFERENCES qc_materials (id) ON DELETE CASCADE,
    method_analyte_id TEXT NOT NULL REFERENCES method_analytes (id) ON DELETE RESTRICT,
    mean_value TEXT NOT NULL,
    sd_value TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (qc_material_id, method_analyte_id, effective_from)
);

CREATE TABLE qc_results (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    qc_material_id TEXT NOT NULL REFERENCES qc_materials (id) ON DELETE RESTRICT,
    method_analyte_id TEXT NOT NULL REFERENCES method_analytes (id) ON DELETE RESTRICT,
    value TEXT NOT NULL,
    entered_at TEXT NOT NULL,
    entered_by TEXT NOT NULL CHECK (length(trim(entered_by)) > 0),
    verdict TEXT NOT NULL CHECK (verdict IN ('pass', 'warn', 'fail')),
    rule TEXT,
    UNIQUE (run_id, qc_material_id, method_analyte_id)
);

CREATE TABLE results (
    id TEXT PRIMARY KEY,
    sample_test_id TEXT NOT NULL REFERENCES sample_tests (id) ON DELETE RESTRICT,
    value TEXT,
    qualifier TEXT NOT NULL CHECK (
        qualifier IN ('none', 'non_detect', 'estimated', 'rejected')
    ),
    dilution_factor INTEGER NOT NULL DEFAULT 1 CHECK (dilution_factor >= 1),
    entered_at TEXT NOT NULL,
    entered_by TEXT NOT NULL CHECK (length(trim(entered_by)) > 0),
    status TEXT NOT NULL CHECK (status IN ('draft', 'verified', 'released', 'amended')),
    verified_at TEXT,
    verified_by TEXT,
    comment TEXT,
    UNIQUE (sample_test_id)
);

CREATE INDEX results_by_status ON results (status);
