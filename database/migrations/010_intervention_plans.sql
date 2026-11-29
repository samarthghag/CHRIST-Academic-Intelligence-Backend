BEGIN;
CREATE TABLE intervention_plans (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    assignment_id bigint NOT NULL REFERENCES mentoring_assignments(id),
    actor_id bigint NOT NULL REFERENCES user_profiles(id),
    goal text NOT NULL,
    steps text NOT NULL,
    target_date date NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id,assignment_id)
);
CREATE INDEX intervention_assignment_plans ON intervention_plans (assignment_id,id DESC);
ALTER TABLE mentoring_records ADD COLUMN plan_id bigint;
ALTER TABLE mentoring_records ADD FOREIGN KEY (plan_id,assignment_id) REFERENCES intervention_plans(id,assignment_id);
CREATE INDEX intervention_progress ON mentoring_records (plan_id,id DESC) WHERE plan_id IS NOT NULL;
ALTER TABLE intervention_plans ENABLE ROW LEVEL SECURITY;
COMMIT;
