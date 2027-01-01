-- Replace only the item table to widen its basis-point check. Keep all agreed prices.
CREATE TABLE new_price_list_items (
    id TEXT PRIMARY KEY,
    price_list_id TEXT NOT NULL REFERENCES price_lists (id) ON DELETE CASCADE,
    method_analyte_id TEXT NOT NULL REFERENCES method_analytes (id) ON DELETE RESTRICT,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    rush_surcharge_bp INTEGER NOT NULL DEFAULT 0 CHECK (rush_surcharge_bp BETWEEN 0 AND 10000),
    UNIQUE (price_list_id, method_analyte_id)
);

INSERT INTO new_price_list_items (id, price_list_id, method_analyte_id, price_cents, rush_surcharge_bp)
SELECT id, price_list_id, method_analyte_id, price_cents, rush_surcharge_bp FROM price_list_items;

DROP TABLE price_list_items;
ALTER TABLE new_price_list_items RENAME TO price_list_items;
