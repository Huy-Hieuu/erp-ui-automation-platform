-- One row per robot worker: liveness heartbeat, what it is doing now and its latest screen.
-- The frame is a masked JPEG of the ERP page (inputs and table cells blanked in the browser),
-- so it carries no personal data.
CREATE TABLE robot_workers (
    worker       text PRIMARY KEY,
    heartbeat_at timestamptz NOT NULL DEFAULT now(),
    job_id       bigint REFERENCES jobs (id) ON DELETE SET NULL,
    frame        bytea,
    frame_step   text,
    frame_at     timestamptz
);
