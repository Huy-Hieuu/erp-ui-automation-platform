-- Core schema: applications, documents, the ERP write queue, robot checkpoints and audit.

CREATE TABLE applications (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    reference        text NOT NULL UNIQUE,          -- portal reference, also the ERP idempotency key
    submission_key   text UNIQUE,                   -- client Idempotency-Key: double-submits return the same application
    status           text NOT NULL CHECK (status IN (
                         'submitted', 'queued_for_erp', 'erp_entering', 'in_review',
                         'decision_queued', 'approved', 'rejected', 'erp_failed')),
    company_name_en  text NOT NULL,
    company_name_ar  text,
    legal_form       text NOT NULL,
    activities       text[] NOT NULL,
    capital          numeric(14, 2) NOT NULL CHECK (capital > 0),
    contact_email    text NOT NULL,
    rule_results     jsonb NOT NULL DEFAULT '[]',
    decision_support jsonb,
    erp_number       text,
    erp_entered_at   timestamptz,
    erp_verified     boolean NOT NULL DEFAULT false,
    decision         text CHECK (decision IN ('approve', 'reject')),
    decision_reason  text,
    decided_by       text,
    decided_at       timestamptz,
    last_error       text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX applications_status_idx ON applications (status, updated_at DESC);

CREATE TABLE documents (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind         text NOT NULL DEFAULT 'passport',
    provider     text NOT NULL,
    content_type text NOT NULL,
    image        bytea NOT NULL,
    extraction   jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE shareholders (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id  uuid NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    position        int NOT NULL,
    full_name       text NOT NULL,
    nationality     text NOT NULL,
    passport_number text NOT NULL,
    date_of_birth   date NOT NULL,
    passport_expiry date NOT NULL,
    share_percent   numeric(5, 2) NOT NULL CHECK (share_percent > 0 AND share_percent <= 100),
    document_id     uuid REFERENCES documents (id),
    UNIQUE (application_id, position)
);

-- Names already on the register (a read-only mirror used for similarity checks).
CREATE TABLE registered_names (
    id      serial PRIMARY KEY,
    name_en text NOT NULL,
    name_ar text
);

-- The ERP write queue. Every write to the ERP goes through here and is executed by a robot.
CREATE TABLE jobs (
    id              bigserial PRIMARY KEY,
    kind            text NOT NULL CHECK (kind IN ('erp.register_application', 'erp.record_decision')),
    application_id  uuid NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    idempotency_key text NOT NULL UNIQUE,
    payload         jsonb NOT NULL DEFAULT '{}',
    status          text NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'dead')),
    attempts        int NOT NULL DEFAULT 0,
    max_attempts    int NOT NULL DEFAULT 5,
    run_after       timestamptz NOT NULL DEFAULT now(),
    locked_by       text,
    locked_at       timestamptz,
    last_error      text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz
);
CREATE INDEX jobs_claim_idx ON jobs (run_after) WHERE status = 'queued';

-- One row per job: the last state a robot reached, so a retry resumes instead of redoing work.
CREATE TABLE robot_checkpoints (
    job_id     bigint PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
    state      text NOT NULL,
    data       jsonb NOT NULL DEFAULT '{}',
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Step-level trace of every robot action (no field values, only outcomes).
CREATE TABLE robot_steps (
    id          bigserial PRIMARY KEY,
    job_id      bigint NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
    attempt     int NOT NULL,
    worker      text NOT NULL,
    step        text NOT NULL,
    outcome     text NOT NULL CHECK (outcome IN ('ok', 'retry', 'error', 'skipped')),
    detail      text,
    duration_ms int NOT NULL DEFAULT 0,
    at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX robot_steps_job_idx ON robot_steps (job_id, id);

-- Append-only audit log.
CREATE TABLE audit_events (
    id             bigserial PRIMARY KEY,
    at             timestamptz NOT NULL DEFAULT now(),
    actor          text NOT NULL,
    action         text NOT NULL,
    application_id uuid REFERENCES applications (id),
    details        jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX audit_events_app_idx ON audit_events (application_id, id);

CREATE FUNCTION audit_events_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only';
END;
$$;
CREATE TRIGGER audit_events_no_update BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION audit_events_immutable();
