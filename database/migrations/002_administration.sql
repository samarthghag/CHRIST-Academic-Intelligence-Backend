BEGIN;
-- The API resolves one application role per identity. Review duplicate assignments before applying.
ALTER TABLE user_role_assignments ADD CONSTRAINT one_application_role UNIQUE (user_id);
ALTER TABLE user_profiles ADD COLUMN linked_at timestamptz;

CREATE TABLE audit_logs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_id bigint REFERENCES user_profiles(id),
    department_id bigint REFERENCES departments(id),
    action text NOT NULL,
    entity_type text NOT NULL,
    entity_id bigint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_department_latest ON audit_logs (department_id, id DESC);
ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;
COMMIT;
