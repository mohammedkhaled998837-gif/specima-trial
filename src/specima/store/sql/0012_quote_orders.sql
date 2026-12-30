-- An ordered test remembers the quote it came from.
--
-- A quote that the client accepted is what authorises the work, so the ordered
-- test has to point back at it: an auditor asks "who agreed this price?" and the
-- answer is a document, not a memory. The column is nullable because most tests
-- are ordered without a quote.
ALTER TABLE sample_tests ADD COLUMN quote_id TEXT REFERENCES quotes (id);

CREATE INDEX sample_tests_by_quote ON sample_tests (quote_id);
