BEGIN;
CREATE TABLE academic_policy_versions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    department_id bigint NOT NULL REFERENCES departments(id),
    actor_id bigint NOT NULL REFERENCES user_profiles(id),
    settings jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX policies_department_latest ON academic_policy_versions (department_id, id DESC);
CREATE TRIGGER protect_policies BEFORE UPDATE OR DELETE ON academic_policy_versions
    FOR EACH ROW EXECUTE FUNCTION protect_marks_history();
ALTER TABLE academic_policy_versions ENABLE ROW LEVEL SECURITY;
COMMIT;
