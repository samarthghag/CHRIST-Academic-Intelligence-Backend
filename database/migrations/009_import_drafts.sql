BEGIN;
ALTER TABLE marks_import_batches DROP CONSTRAINT marks_import_batches_state_check;
ALTER TABLE marks_import_batches ADD CONSTRAINT marks_import_batches_state_check
    CHECK (state IN ('draft','validated','rejected','published'));
ALTER TABLE marks_import_batches ADD COLUMN column_mapping jsonb;
COMMIT;
