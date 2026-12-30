-- Catalog: what the laboratory can measure, for whom, and at what price.
CREATE TABLE analytes (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    default_unit TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE instruments (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    serial TEXT,
    status TEXT NOT NULL CHECK (status IN ('active', 'maintenance', 'retired')),
    calibrated_at TEXT,
    calibration_due_on TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE methods (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    technique TEXT NOT NULL,
    instrument_id TEXT REFERENCES instruments (id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL
);

CREATE TABLE method_analytes (
    id TEXT PRIMARY KEY,
    method_id TEXT NOT NULL REFERENCES methods (id) ON DELETE CASCADE,
    analyte_id TEXT NOT NULL REFERENCES analytes (id) ON DELETE RESTRICT,
    unit TEXT NOT NULL,
    detection_limit TEXT NOT NULL,
    reporting_limit TEXT NOT NULL,
    hold_hours INTEGER NOT NULL CHECK (hold_hours > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (method_id, analyte_id)
);

CREATE TABLE panels (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE panel_items (
    panel_id TEXT NOT NULL REFERENCES panels (id) ON DELETE CASCADE,
    method_analyte_id TEXT NOT NULL REFERENCES method_analytes (id) ON DELETE RESTRICT,
    position INTEGER NOT NULL CHECK (position >= 1),
    PRIMARY KEY (panel_id, method_analyte_id),
    UNIQUE (panel_id, position)
);

CREATE TABLE clients (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    contact_email TEXT,
    contact_phone TEXT,
    tax_rate_bp INTEGER NOT NULL DEFAULT 0 CHECK (tax_rate_bp BETWEEN 0 AND 10000),
    payment_terms_days INTEGER NOT NULL DEFAULT 30 CHECK (payment_terms_days BETWEEN 0 AND 365),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'on_hold', 'closed')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE sites (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES clients (id) ON DELETE RESTRICT,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    matrix TEXT NOT NULL CHECK (
        matrix IN (
            'drinking_water', 'surface_water', 'groundwater', 'wastewater',
            'soil', 'sludge', 'air', 'waste'
        )
    ),
    created_at TEXT NOT NULL,
    UNIQUE (client_id, code)
);

CREATE TABLE permit_limits (
    id TEXT PRIMARY KEY,
    site_id TEXT NOT NULL REFERENCES sites (id) ON DELETE CASCADE,
    analyte_id TEXT NOT NULL REFERENCES analytes (id) ON DELETE RESTRICT,
    comparison TEXT NOT NULL CHECK (comparison IN ('max', 'min', 'range')),
    lower_value TEXT,
    upper_value TEXT,
    unit TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    created_at TEXT NOT NULL,
    CHECK (comparison <> 'max' OR upper_value IS NOT NULL),
    CHECK (comparison <> 'min' OR lower_value IS NOT NULL),
    CHECK (comparison <> 'range' OR (lower_value IS NOT NULL AND upper_value IS NOT NULL)),
    CHECK (effective_to IS NULL OR effective_to >= effective_from)
);

CREATE INDEX permit_limits_by_site ON permit_limits (site_id, analyte_id, effective_from);

CREATE TABLE price_lists (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES clients (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (client_id, name, effective_from),
    CHECK (effective_to IS NULL OR effective_to >= effective_from)
);

CREATE TABLE price_list_items (
    id TEXT PRIMARY KEY,
    price_list_id TEXT NOT NULL REFERENCES price_lists (id) ON DELETE CASCADE,
    method_analyte_id TEXT NOT NULL REFERENCES method_analytes (id) ON DELETE RESTRICT,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    rush_surcharge_bp INTEGER NOT NULL DEFAULT 0 CHECK (rush_surcharge_bp BETWEEN 0 AND 500),
    UNIQUE (price_list_id, method_analyte_id)
);
