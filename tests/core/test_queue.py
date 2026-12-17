import asyncio
from uuid import UUID

import psycopg
import pytest

from core import queue
from core.db import Pool

pytestmark = pytest.mark.db


async def make_app(pool: Pool, ref: str) -> UUID:
    async with pool.connection() as conn:
        row = await (
            await conn.execute(
                "INSERT INTO applications (reference, status, company_name_en, legal_form, activities, capital, contact_email)"
                " VALUES (%s, 'queued_for_erp', 'X LLC', 'LLC', '{4711}', 1000, 'a@example.com') RETURNING id",
                (ref,),
            )
        ).fetchone()
    assert row
    return row["id"]


async def test_enqueue_is_idempotent(db: Pool) -> None:
    app_id = await make_app(db, "APP-1")
    async with db.connection() as conn:
        first = await queue.enqueue(conn, "erp.register_application", app_id, "register:APP-1")
        second = await queue.enqueue(conn, "erp.register_application", app_id, "register:APP-1")
    assert first[1] is True and second == (first[0], False)


async def test_concurrent_claims_never_share_a_job(db: Pool) -> None:
    async with db.connection() as conn:
        for i in range(20):
            await queue.enqueue(
                conn, "erp.register_application", await make_app(db, f"APP-{i}"), f"k{i}"
            )

    async def claim_all(worker: str) -> list[int]:
        got = []
        while True:
            async with db.connection() as conn:
                job = await queue.claim(conn, worker)
            if job is None:
                return got
            got.append(job.id)

    results = await asyncio.gather(*(claim_all(f"w{i}") for i in range(5)))
    claimed = [j for r in results for j in r]
    assert len(claimed) == 20 and len(set(claimed)) == 20


async def test_retryable_failure_backs_off_then_dies(db: Pool) -> None:
    app_id = await make_app(db, "APP-B")
    async with db.connection() as conn:
        await queue.enqueue(conn, "erp.register_application", app_id, "kb")
        await conn.execute("UPDATE jobs SET max_attempts = 2")
        job = await queue.claim(conn, "w")
        assert job and await queue.fail(conn, job, "timeout", retryable=True) == "queued"
        assert await queue.claim(conn, "w") is None  # backoff: not yet runnable
        await conn.execute("UPDATE jobs SET run_after = now()")
        job = await queue.claim(conn, "w")
        assert job and await queue.fail(conn, job, "timeout", retryable=True) == "dead"


async def test_permanent_failure_is_not_retried(db: Pool) -> None:
    app_id = await make_app(db, "APP-P")
    async with db.connection() as conn:
        await queue.enqueue(conn, "erp.register_application", app_id, "kp")
        job = await queue.claim(conn, "w")
        assert job and await queue.fail(conn, job, "validation", retryable=False) == "failed"


async def test_stale_running_jobs_are_requeued(db: Pool) -> None:
    app_id = await make_app(db, "APP-S")
    async with db.connection() as conn:
        await queue.enqueue(conn, "erp.register_application", app_id, "ks")
        await queue.claim(conn, "dead-worker")
        await conn.execute("UPDATE jobs SET locked_at = now() - interval '10 minutes'")
        assert await queue.requeue_stale(conn, 300) == 1
        assert (await queue.claim(conn, "w")) is not None


async def test_audit_log_is_append_only(db: Pool) -> None:
    async with db.connection() as conn:
        await conn.execute("INSERT INTO audit_events (actor, action) VALUES ('t', 'x')")
        with pytest.raises(psycopg.errors.RaiseException):
            await conn.execute("UPDATE audit_events SET action = 'y'")
        with pytest.raises(psycopg.errors.RaiseException):
            await conn.execute("DELETE FROM audit_events")
