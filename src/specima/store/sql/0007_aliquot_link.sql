-- Which part of the sample the bench actually used.
--
-- An ordered test may name the aliquot the analyst took to the instrument. The
-- column is nullable because a laboratory that never splits its samples is
-- still a laboratory: the link is recorded when the split was recorded.
ALTER TABLE sample_tests ADD COLUMN aliquot_id TEXT REFERENCES sample_aliquots (id);
