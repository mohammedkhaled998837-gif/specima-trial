-- Work counters.
--
-- Each row is one thing the laboratory actually did: a sample registered, a
-- result released, an invoice issued. The counter is bumped inside the same
-- transaction as the work, so a scraper reading this table sees exactly the work
-- the database committed. An action that rolls back leaves no counter behind,
-- and there is no separate bookkeeping pass that can fall out of step.
CREATE TABLE counters (
    name TEXT PRIMARY KEY CHECK (length(trim(name)) > 0),
    value INTEGER NOT NULL CHECK (value >= 0),
    updated_at TEXT NOT NULL
);
