BEGIN;
CREATE TABLE marks_import_reviews (
    batch_id bigint PRIMARY KEY REFERENCES marks_import_batches(id),
    reviewer_id bigint NOT NULL REFERENCES user_profiles(id),
    decision text NOT NULL CHECK (decision IN ('approve','reject')),
    reason text NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 500),
    reviewed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER protect_import_reviews BEFORE UPDATE OR DELETE ON marks_import_reviews
    FOR EACH ROW EXECUTE FUNCTION protect_marks_history();
ALTER TABLE marks_import_reviews ENABLE ROW LEVEL SECURITY;
COMMIT;
