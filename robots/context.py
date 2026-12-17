"""Per-job state: checkpoints, step trace and application status updates in Postgres."""

import time
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any

from psycopg import sql
from psycopg.types.json import Jsonb

from core import audit
from core.db import Pool
from core.queue import Job
from robots.erp import ErpClient
from robots.errors import RobotError
from robots.mapping import ApplicationData, ShareholderData


class JobContext:
    def __init__(self, pool: Pool, job: Job, worker: str) -> None:
        self.pool = pool
        self.job = job
        self.worker = worker

    async def step[T](self, name: str, fn: Callable[[], Awaitable[T]], detail: str = "") -> T:
        """Run one robot step and record its outcome (never its data) in robot_steps."""
        started = time.perf_counter()
        try:
            result = await fn()
        except RobotError as exc:
            await self.trace(
                name, "retry" if exc.retryable else "error", ErpClient.describe(exc), started
            )
            raise
        except Exception as exc:
            await self.trace(name, "error", ErpClient.describe(exc), started)
            raise
        await self.trace(name, "ok", detail, started)
        return result

    async def trace(
        self, step: str, outcome: str, detail: str = "", started: float | None = None
    ) -> None:
        duration = int((time.perf_counter() - started) * 1000) if started else 0
        async with self.pool.connection() as conn:
            await conn.execute(
                "INSERT INTO robot_steps (job_id, attempt, worker, step, outcome, detail, duration_ms)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    self.job.id,
                    self.job.attempts,
                    self.worker,
                    step,
                    outcome,
                    detail[:500],
                    duration,
                ),
            )

    async def save_frame(self, step: str, frame: bytes | None) -> None:
        """Publish the worker's latest (masked) screen for the live operations view."""
        async with self.pool.connection() as conn:
            await conn.execute(
                "INSERT INTO robot_workers (worker, job_id, frame, frame_step, frame_at)"
                " VALUES (%s, %s, %s, %s, now())"
                " ON CONFLICT (worker) DO UPDATE SET job_id = EXCLUDED.job_id,"
                " frame = COALESCE(EXCLUDED.frame, robot_workers.frame),"
                " frame_step = EXCLUDED.frame_step, frame_at = now(), heartbeat_at = now()",
                (self.worker, self.job.id, frame, step),
            )

    async def checkpoint(self) -> tuple[str, dict[str, Any]]:
        async with self.pool.connection() as conn:
            row = await (
                await conn.execute(
                    "SELECT state, data FROM robot_checkpoints WHERE job_id = %s", (self.job.id,)
                )
            ).fetchone()
        return (row["state"], row["data"]) if row else ("start", {})

    async def save_checkpoint(self, state: str, data: dict[str, Any]) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                "INSERT INTO robot_checkpoints (job_id, state, data) VALUES (%s, %s, %s)"
                " ON CONFLICT (job_id) DO UPDATE SET state = EXCLUDED.state, data = EXCLUDED.data, updated_at = now()",
                (self.job.id, state, Jsonb(data)),
            )

    async def load_application(self) -> ApplicationData:
        async with self.pool.connection() as conn:
            app = await (
                await conn.execute(
                    "SELECT * FROM applications WHERE id = %s", (self.job.application_id,)
                )
            ).fetchone()
            assert app is not None, "job references a missing application"
            rows = await (
                await conn.execute(
                    "SELECT * FROM shareholders WHERE application_id = %s ORDER BY position",
                    (app["id"],),
                )
            ).fetchall()
        return ApplicationData(
            id=app["id"],
            reference=app["reference"],
            status=app["status"],
            company_name_en=app["company_name_en"],
            company_name_ar=app["company_name_ar"],
            legal_form=app["legal_form"],
            activities=list(app["activities"]),
            capital=Decimal(app["capital"]),
            shareholders=[
                ShareholderData(
                    full_name=r["full_name"],
                    nationality=r["nationality"],
                    passport_number=r["passport_number"],
                    date_of_birth=r["date_of_birth"],
                    share_percent=Decimal(r["share_percent"]),
                )
                for r in rows
            ],
            decision=app["decision"],
            decision_reason=app["decision_reason"],
        )

    async def update_application(
        self, action: str | None = None, details: dict[str, Any] | None = None, **fields: Any
    ) -> None:
        """Update application columns and, optionally, append an audit event in one transaction."""
        async with self.pool.connection() as conn, conn.transaction():
            if fields:
                assignments = sql.SQL(", ").join(
                    sql.SQL("{} = {}").format(sql.Identifier(name), sql.Placeholder(name))
                    for name in fields
                )
                await conn.execute(
                    sql.SQL(
                        "UPDATE applications SET {}, updated_at = now() WHERE id = %(id)s"
                    ).format(assignments),
                    {**fields, "id": self.job.application_id},
                )
            if action:
                await audit.record(
                    conn,
                    self.worker,
                    action,
                    self.job.application_id,
                    {"job_id": self.job.id, **(details or {})},
                )
