BEGIN;
CREATE TABLE ai_threads (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id bigint NOT NULL REFERENCES user_profiles(id),
    offering_id bigint NOT NULL REFERENCES course_offerings(id),
    title text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ai_threads_owner ON ai_threads (owner_id, id DESC);
CREATE TABLE analysis_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    thread_id bigint NOT NULL REFERENCES ai_threads(id),
    parent_id bigint,
    user_question text NOT NULL,
    tool text NOT NULL,
    policy_version_id bigint REFERENCES academic_policy_versions(id),
    result jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id,thread_id),
    FOREIGN KEY (parent_id,thread_id) REFERENCES analysis_runs(id,thread_id)
);
CREATE INDEX analysis_thread_runs ON analysis_runs (thread_id,id DESC);
CREATE TABLE analysis_dataset_references (
    run_id bigint NOT NULL REFERENCES analysis_runs(id),
    version_id bigint NOT NULL REFERENCES marks_versions(id),
    PRIMARY KEY (run_id,version_id)
);
ALTER TABLE ai_threads ENABLE ROW LEVEL SECURITY;
ALTER TABLE analysis_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE analysis_dataset_references ENABLE ROW LEVEL SECURITY;
COMMIT;
