"""Postgres-backed job queue for ERP writes.

- Enqueue is idempotent: every job carries a unique idempotency key, a second enqueue is a no-op.
- Workers claim with `FOR UPDATE SKIP LOCKED`, so N workers never pick the same job and never block
  each other.
- A claim is a lease: a worker that dies leaves `running` jobs that `requeue_stale` hands back.
- Failures are either retryable (requeued with exponential backoff) or final.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from core.db import Conn

BACKOFF_BASE_SECONDS = 2.0
BACKOFF_CAP_SECONDS = 120.0


@dataclass(frozen=True)
class Job:
    id: int
    kind: str
    application_id: UUID
    idempotency_key: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    created_at: datetime

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Job":
        return cls(**{f: row[f] for f in cls.__dataclass_fields__})


def backoff_seconds(attempts: int) -> float:
    return min(BACKOFF_CAP_SECONDS, BACKOFF_BASE_SECONDS * 2 ** max(attempts - 1, 0))


async def enqueue(
    conn: Conn,
    kind: str,
    application_id: UUID,
    idempotency_key: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, bool]:
    """Returns (job_id, created). `created` is False when the key was already queued."""
    row = await (
        await conn.execute(
            "INSERT INTO jobs (kind, application_id, idempotency_key, payload)"
            " VALUES (%s, %s, %s, %s) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
            (kind, application_id, idempotency_key, Jsonb(payload or {})),
        )
    ).fetchone()
    if row:
        return row["id"], True
    existing = await (
        await conn.execute("SELECT id FROM jobs WHERE idempotency_key = %s", (idempotency_key,))
    ).fetchone()
    assert existing is not None
    return existing["id"], False


async def claim(conn: Conn, worker: str) -> Job | None:
    row = await (
        await conn.execute(
            """
            UPDATE jobs SET status = 'running', locked_by = %(worker)s, locked_at = now(),
                            attempts = attempts + 1, updated_at = now()
            WHERE id = (
                SELECT id FROM jobs
                WHERE status = 'queued' AND run_after <= now()
                ORDER BY run_after, id
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            RETURNING *
            """,
            {"worker": worker},
        )
    ).fetchone()
    return Job.from_row(row) if row else None


async def complete(conn: Conn, job_id: int) -> None:
    await conn.execute(
        "UPDATE jobs SET status = 'succeeded', last_error = NULL, locked_by = NULL,"
        " finished_at = now(), updated_at = now() WHERE id = %s",
        (job_id,),
    )


async def fail(conn: Conn, job: Job, error: str, *, retryable: bool) -> str:
    """Record a failed attempt. Returns the new status: queued (retry later), failed or dead."""
    if retryable and job.attempts < job.max_attempts:
        status = "queued"
    else:
        status = "dead" if retryable else "failed"
    await conn.execute(
        """
        UPDATE jobs SET status = %(status)s, last_error = %(error)s, locked_by = NULL,
               run_after = now() + make_interval(secs => %(delay)s), updated_at = now(),
               finished_at = CASE WHEN %(status)s = 'queued' THEN NULL ELSE now() END
        WHERE id = %(id)s
        """,
        {
            "status": status,
            "error": error[:2000],
            "delay": backoff_seconds(job.attempts),
            "id": job.id,
        },
    )
    return status


async def retry(conn: Conn, job_id: int) -> bool:
    """Manual retry of a failed or dead job by an operator."""
    cur = await conn.execute(
        "UPDATE jobs SET status = 'queued', attempts = 0, run_after = now(), finished_at = NULL,"
        " updated_at = now() WHERE id = %s AND status IN ('failed', 'dead')",
        (job_id,),
    )
    return cur.rowcount == 1


async def requeue_stale(conn: Conn, lease_seconds: int) -> int:
    """Return jobs whose worker vanished (lease expired) to the queue."""
    cur = await conn.execute(
        "UPDATE jobs SET status = 'queued', locked_by = NULL, updated_at = now()"
        " WHERE status = 'running' AND locked_at < now() - make_interval(secs => %s)",
        (lease_seconds,),
    )
    return cur.rowcount
