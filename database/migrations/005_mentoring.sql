BEGIN;
CREATE TABLE mentoring_assignments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    student_id bigint NOT NULL REFERENCES students(id),
    mentor_id bigint NOT NULL REFERENCES user_profiles(id),
    department_id bigint NOT NULL REFERENCES departments(id),
    assigned_by bigint NOT NULL REFERENCES user_profiles(id),
    assigned_at timestamptz NOT NULL DEFAULT now(),
    ended_at timestamptz
);
CREATE UNIQUE INDEX one_current_mentor ON mentoring_assignments (student_id) WHERE ended_at IS NULL;
CREATE INDEX mentoring_mentor ON mentoring_assignments (mentor_id, id DESC);
CREATE INDEX mentoring_department ON mentoring_assignments (department_id, id DESC);
CREATE TABLE mentoring_records (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    assignment_id bigint NOT NULL REFERENCES mentoring_assignments(id),
    actor_id bigint NOT NULL REFERENCES user_profiles(id),
    meeting_date date NOT NULL,
    review_date date CHECK (review_date >= meeting_date),
    concern text NOT NULL,
    notes text NOT NULL,
    recommendation text NOT NULL,
    status text NOT NULL CHECK (status IN ('not_started','in_progress','monitoring','improved','further_support','closed')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX mentoring_record_assignment ON mentoring_records (assignment_id, id DESC);
ALTER TABLE mentoring_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE mentoring_records ENABLE ROW LEVEL SECURITY;
COMMIT;
