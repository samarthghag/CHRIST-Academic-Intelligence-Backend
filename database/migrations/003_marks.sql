BEGIN;
CREATE TABLE marks_import_batches (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    offering_id bigint NOT NULL,
    assessment_id bigint NOT NULL,
    actor_id bigint NOT NULL REFERENCES user_profiles(id),
    state text NOT NULL CHECK (state IN ('validated','rejected','published')),
    source_digest text NOT NULL,
    source_extension text NOT NULL CHECK (source_extension IN ('csv','xlsx')),
    source_content bytea,
    storage_path text,
    row_count integer NOT NULL CHECK (row_count >= 0),
    base_version_id bigint,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (assessment_id, offering_id) REFERENCES assessments(id, offering_id),
    UNIQUE (id, offering_id, assessment_id),
    CHECK ((source_content IS NULL) <> (storage_path IS NULL))
);
CREATE TABLE marks_import_errors (
    batch_id bigint NOT NULL REFERENCES marks_import_batches(id),
    line integer NOT NULL,
    message text NOT NULL,
    PRIMARY KEY (batch_id, line, message)
);
CREATE TABLE marks_import_rows (
    batch_id bigint NOT NULL REFERENCES marks_import_batches(id),
    student_id bigint NOT NULL REFERENCES students(id),
    status text NOT NULL CHECK (status IN ('present','absent','missing','withheld','exempt')),
    mark numeric,
    PRIMARY KEY (batch_id, student_id),
    CHECK ((status = 'present' AND mark IS NOT NULL AND mark >= 0 AND mark < 'Infinity'::numeric)
        OR (status <> 'present' AND mark IS NULL))
);
CREATE SEQUENCE marks_version_id_seq AS bigint;
CREATE TABLE marks_versions (
    id bigint PRIMARY KEY DEFAULT nextval('marks_version_id_seq'),
    offering_id bigint NOT NULL,
    assessment_id bigint NOT NULL,
    batch_id bigint NOT NULL UNIQUE,
    version_number integer NOT NULL CHECK (version_number > 0),
    previous_version_id bigint,
    correction_reason text,
    actor_id bigint NOT NULL REFERENCES user_profiles(id),
    maximum numeric NOT NULL CHECK (maximum > 0 AND maximum < 'Infinity'::numeric),
    enrolled_count integer NOT NULL CHECK (enrolled_count >= 0),
    added_count integer NOT NULL CHECK (added_count >= 0),
    changed_count integer NOT NULL CHECK (changed_count >= 0),
    published_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (batch_id, offering_id, assessment_id) REFERENCES marks_import_batches(id, offering_id, assessment_id),
    UNIQUE (offering_id, assessment_id, version_number),
    UNIQUE (id, offering_id, assessment_id),
    FOREIGN KEY (previous_version_id, offering_id, assessment_id) REFERENCES marks_versions(id, offering_id, assessment_id),
    CHECK ((version_number = 1 AND previous_version_id IS NULL AND correction_reason IS NULL) OR
           (version_number > 1 AND previous_version_id IS NOT NULL AND correction_reason IS NOT NULL AND length(trim(correction_reason)) > 0))
);
ALTER SEQUENCE marks_version_id_seq OWNED BY marks_versions.id;
ALTER TABLE marks_import_batches ADD FOREIGN KEY (base_version_id, offering_id, assessment_id)
    REFERENCES marks_versions(id, offering_id, assessment_id);
CREATE TABLE marks_version_rows (
    version_id bigint NOT NULL,
    offering_id bigint NOT NULL,
    assessment_id bigint NOT NULL,
    student_id bigint NOT NULL REFERENCES students(id),
    status text NOT NULL CHECK (status IN ('present','absent','missing','withheld','exempt')),
    mark numeric,
    PRIMARY KEY (version_id, student_id),
    FOREIGN KEY (version_id, offering_id, assessment_id) REFERENCES marks_versions(id, offering_id, assessment_id)
        DEFERRABLE INITIALLY DEFERRED,
    CHECK ((status = 'present' AND mark IS NOT NULL AND mark >= 0 AND mark < 'Infinity'::numeric)
        OR (status <> 'present' AND mark IS NULL))
);

CREATE FUNCTION protect_marks_history() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Published marks history is immutable';
    END IF;
    IF TG_TABLE_NAME = 'marks_version_rows' THEN
        -- Serialize row insertion against the header that seals this version.
        PERFORM pg_advisory_xact_lock(NEW.version_id);
        IF EXISTS (SELECT 1 FROM marks_versions WHERE id = NEW.version_id) THEN
            RAISE EXCEPTION 'Published marks version is sealed';
        END IF;
    ELSE
        PERFORM pg_advisory_xact_lock(NEW.id);
        IF NOT EXISTS (SELECT 1 FROM marks_version_rows WHERE version_id = NEW.id)
            OR EXISTS (SELECT 1 FROM marks_version_rows WHERE version_id = NEW.id AND mark > NEW.maximum) THEN
            RAISE EXCEPTION 'Marks version requires a valid, nonempty snapshot';
        END IF;
        IF NEW.previous_version_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM marks_versions
            WHERE id = NEW.previous_version_id AND version_number = NEW.version_number - 1) THEN
            RAISE EXCEPTION 'Invalid previous version';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER protect_marks_headers BEFORE INSERT OR UPDATE OR DELETE ON marks_versions
    FOR EACH ROW EXECUTE FUNCTION protect_marks_history();
CREATE TRIGGER protect_marks_rows BEFORE INSERT OR UPDATE OR DELETE ON marks_version_rows
    FOR EACH ROW EXECUTE FUNCTION protect_marks_history();
CREATE INDEX import_history ON marks_import_batches (offering_id, assessment_id, id DESC);
CREATE INDEX marks_student_history ON marks_version_rows (student_id, version_id);
ALTER TABLE marks_import_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE marks_import_errors ENABLE ROW LEVEL SECURITY;
ALTER TABLE marks_import_rows ENABLE ROW LEVEL SECURITY;
ALTER TABLE marks_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE marks_version_rows ENABLE ROW LEVEL SECURITY;
COMMIT;
