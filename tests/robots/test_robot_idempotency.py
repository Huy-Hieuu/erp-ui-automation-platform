"""Robots against the mock ERP with injected faults. The invariant under test, every time:
each application ends up as exactly ONE ERP record whose read-back matches the application."""

import asyncio
from collections.abc import AsyncIterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from playwright.async_api import Browser, async_playwright

from api import service
from api.schemas import ApplicationSubmission, DecisionRequest
from core import queue
from core.config import Settings
from core.db import Pool
from robots.worker import Worker
from tests.conftest import MockErp

pytestmark = [pytest.mark.db, pytest.mark.browser]

TODAY = date(2026, 12, 17)


@pytest.fixture(scope="module")
async def browser() -> AsyncIterator[Browser]:
    async with async_playwright() as pw:
        b = await pw.chromium.launch(headless=True)
        yield b
        await b.close()


@pytest.fixture(autouse=True)
def fast_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(queue, "BACKOFF_BASE_SECONDS", 0.05)


def settings(erp: MockErp, db_url: str, tmp_path: Path) -> Settings:
    return Settings(
        database_url=db_url,
        erp_base_url=erp.url,
        erp_username="robot",
        erp_password="robot-demo-password",
        robot_concurrency=1,
        robot_step_timeout_ms=1500,
        llm_provider="fake",
        artifacts_dir=tmp_path,
        log_format="text",
    )


def submission(
    n: int = 1, *, name: str | None = None, shareholders: int = 2
) -> ApplicationSubmission:
    share = Decimal(100) / shareholders
    return ApplicationSubmission.model_validate(
        {
            "company_name_en": name or f"Test Harbor {n} Logistics LLC",
            "company_name_ar": "تست هاربر للخدمات اللوجستية ذ.م.م",
            "legal_form": "LLC",
            "activities": ["5229", "5210"],
            "capital": 150000,
            "contact_email": "owner@example.com",
            "shareholders": [
                {
                    "full_name": f"TEST PERSON {n} {i}",
                    "nationality": "UTO",
                    "passport_number": f"T{n:03d}{i:04d}",
                    "date_of_birth": "1988-03-14",
                    "passport_expiry": "2031-05-01",
                    "share_percent": str(share.quantize(Decimal("0.01"))),
                }
                for i in range(shareholders)
            ],
        }
    )


async def submit(pool: Pool, sub: ApplicationSubmission) -> str:
    result = await service.submit_application(pool, sub, None, TODAY)
    return str(result["id"])


async def drain(workers: list[Worker], pool: Pool, timeout: float = 90) -> None:
    """Run all workers concurrently until no job is queued or running."""

    async def loop(worker: Worker) -> None:
        while True:
            if not await worker.run_once():
                async with pool.connection() as conn:
                    row = await (
                        await conn.execute(
                            "SELECT count(*) AS n FROM jobs WHERE status IN ('queued', 'running')"
                        )
                    ).fetchone()
                if row and row["n"] == 0:
                    return
                await asyncio.sleep(0.05)

    try:
        await asyncio.wait_for(asyncio.gather(*(loop(w) for w in workers)), timeout)
    finally:
        for w in workers:
            await w.close()


def workers(n: int, browser: Browser, pool: Pool, s: Settings) -> list[Worker]:
    return [Worker(f"test-robot-{i + 1}", browser, pool, s, settle_seconds=0.2) for i in range(n)]


async def application(pool: Pool, app_id: str) -> dict:
    async with pool.connection() as conn:
        row = await (
            await conn.execute("SELECT * FROM applications WHERE id = %s", (app_id,))
        ).fetchone()
    assert row is not None
    return row


async def steps(pool: Pool, app_id: str) -> list[tuple[str, str]]:
    async with pool.connection() as conn:
        rows = await (
            await conn.execute(
                "SELECT s.step, s.outcome FROM robot_steps s JOIN jobs j ON j.id = s.job_id"
                " WHERE j.application_id = %s ORDER BY s.id",
                (app_id,),
            )
        ).fetchall()
    return [(r["step"], r["outcome"]) for r in rows]


def assert_single_record(erp: MockErp, reference: str, shareholders: int) -> dict:
    records = [r for r in erp.registrations() if r["external_ref"] == reference]
    assert len(records) == 1, f"expected one ERP record for {reference}, found {len(records)}"
    assert records[0]["shareholders"] == shareholders
    return records[0]


async def test_enters_and_verifies_application(
    db: Pool, mock_erp: MockErp, browser: Browser, db_url: str, tmp_path: Path
) -> None:
    app_id = await submit(db, submission(shareholders=3))
    await drain(workers(1, browser, db, settings(mock_erp, db_url, tmp_path)), db)

    app = await application(db, app_id)
    assert app["status"] == "in_review"
    assert app["erp_verified"] is True
    record = assert_single_record(mock_erp, app["reference"], 3)
    assert app["erp_number"] == record["erp_number"]
    assert ("verify", "ok") in await steps(db, app_id)


async def test_timeout_after_commit_does_not_duplicate(
    db: Pool, mock_erp: MockErp, browser: Browser, db_url: str, tmp_path: Path
) -> None:
    """The ERP saves the record but answers after the robot gave up: the classic duplicate trap."""
    app_id = await submit(db, submission())
    mock_erp.chaos(slow_next_commits=1, slow_commit_ms=3000)
    await drain(workers(1, browser, db, settings(mock_erp, db_url, tmp_path)), db)

    app = await application(db, app_id)
    assert app["status"] == "in_review"
    assert_single_record(mock_erp, app["reference"], 2)
    trace = await steps(db, app_id)
    assert ("create", "retry") in trace, trace  # timed out...
    assert ("create:check", "ok") in trace  # ...looked again and found it instead of re-creating


async def test_session_expiry_mid_flow_relogs_in(
    db: Pool, mock_erp: MockErp, browser: Browser, db_url: str, tmp_path: Path
) -> None:
    app_id = await submit(db, submission())
    mock_erp.chaos(expire_next_posts=3)
    await drain(workers(1, browser, db, settings(mock_erp, db_url, tmp_path)), db)

    app = await application(db, app_id)
    assert app["status"] == "in_review"
    assert_single_record(mock_erp, app["reference"], 2)
    assert ("relogin", "ok") in await steps(db, app_id)


async def test_busy_errors_are_retried(
    db: Pool, mock_erp: MockErp, browser: Browser, db_url: str, tmp_path: Path
) -> None:
    app_id = await submit(db, submission())
    mock_erp.chaos(fail_next_saves=4)
    await drain(workers(1, browser, db, settings(mock_erp, db_url, tmp_path)), db)

    app = await application(db, app_id)
    assert app["status"] == "in_review"
    assert_single_record(mock_erp, app["reference"], 2)


async def test_rerun_after_crash_reuses_existing_record(
    db: Pool, mock_erp: MockErp, browser: Browser, db_url: str, tmp_path: Path
) -> None:
    """A worker that dies after saving loses its checkpoint; the next run must find the record."""
    app_id = await submit(db, submission())
    s = settings(mock_erp, db_url, tmp_path)
    await drain(workers(1, browser, db, s), db)
    async with db.connection() as conn:
        await conn.execute("DELETE FROM robot_checkpoints")
        await conn.execute("UPDATE jobs SET status = 'queued', attempts = 0")

    await drain(workers(1, browser, db, s), db)

    app = await application(db, app_id)
    assert app["status"] == "in_review"
    assert_single_record(mock_erp, app["reference"], 2)
    assert ("create", "skipped") in await steps(db, app_id)


async def test_parallel_workers_under_chaos(
    db: Pool, mock_erp: MockErp, browser: Browser, db_url: str, tmp_path: Path
) -> None:
    ids = [await submit(db, submission(n)) for n in range(8)]
    mock_erp.chaos(
        random_failure_rate=0.15,
        random_expire_rate=0.1,
        random_slow_commit_rate=0.1,
        slow_commit_ms=2000,
    )
    await drain(workers(4, browser, db, settings(mock_erp, db_url, tmp_path)), db, timeout=180)

    for app_id in ids:
        app = await application(db, app_id)
        assert app["status"] == "in_review", (app["status"], app["last_error"])
        assert_single_record(mock_erp, app["reference"], 2)
    assert len(mock_erp.registrations()) == 8
    async with db.connection() as conn:
        workers_used = await (
            await conn.execute("SELECT count(DISTINCT worker) AS n FROM robot_steps")
        ).fetchone()
    assert workers_used and workers_used["n"] > 1


async def test_erp_validation_error_stops_without_retry(
    db: Pool, mock_erp: MockErp, browser: Browser, db_url: str, tmp_path: Path
) -> None:
    app_id = await submit(db, submission(name="Star & Moon Trading LLC!"))
    await drain(workers(1, browser, db, settings(mock_erp, db_url, tmp_path)), db)

    app = await application(db, app_id)
    assert app["status"] == "erp_failed"
    assert "invalid characters" in app["last_error"]
    async with db.connection() as conn:
        job = await (await conn.execute("SELECT status, attempts FROM jobs")).fetchone()
    assert job == {"status": "failed", "attempts": 1}
    assert mock_erp.registrations() == []
    assert list(tmp_path.glob("screenshots/job-*.png")), "a masked failure screenshot is kept"


async def test_decision_write_back_is_idempotent(
    db: Pool, mock_erp: MockErp, browser: Browser, db_url: str, tmp_path: Path
) -> None:
    app_id = await submit(db, submission())
    s = settings(mock_erp, db_url, tmp_path)
    await drain(workers(1, browser, db, s), db)

    from uuid import UUID

    await service.decide(
        db,
        UUID(app_id),
        DecisionRequest(decision="approve", reason="All checks passed", reviewer="registrar.test"),
    )
    mock_erp.chaos(slow_next_commits=1, slow_commit_ms=3000)
    await drain(workers(1, browser, db, s), db)

    app = await application(db, app_id)
    assert app["status"] == "approved"
    record = assert_single_record(mock_erp, app["reference"], 2)
    assert record["status"] == "Approved"
