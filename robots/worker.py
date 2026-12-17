"""Robot worker pool: one headless Chromium, N isolated browser contexts (one ERP session each).

Each worker loops: claim a job (SKIP LOCKED) -> run its flow -> complete, or fail with retry/backoff.
A reaper hands back jobs whose worker died. SIGTERM stops claiming and lets running jobs finish.

Run: `python -m robots.worker [--concurrency N]`
"""

import argparse
import asyncio
import contextlib
import logging
import os
import random
import signal
import socket
from pathlib import Path

from playwright.async_api import Browser, BrowserContext, async_playwright

from core import queue
from core.config import Settings, get_settings
from core.db import Pool, create_pool
from core.logging import configure_logging
from robots.context import JobContext
from robots.erp import ErpClient
from robots.errors import RobotError
from robots.flows import FLOWS, Robot

log = logging.getLogger("robots.worker")

LEASE_SECONDS = 300


class Worker:
    def __init__(
        self,
        name: str,
        browser: Browser,
        pool: Pool,
        settings: Settings,
        *,
        settle_seconds: float = 1.5,
    ) -> None:
        self.name = name
        self.browser = browser
        self.pool = pool
        self.settings = settings
        self.settle_seconds = settle_seconds
        self._context: BrowserContext | None = None
        self._erp: ErpClient | None = None

    async def _client(self) -> ErpClient:
        if self._erp is None or self._erp.page.is_closed():
            await self.close()
            self._context = await self.browser.new_context(
                viewport={"width": 1280, "height": 900}, locale="en-GB"
            )
            page = await self._context.new_page()
            s = self.settings
            self._erp = ErpClient(
                page, s.erp_base_url, s.erp_username, s.erp_password, s.robot_step_timeout_ms
            )
        return self._erp

    async def close(self) -> None:
        if self._context is not None:
            with contextlib.suppress(Exception):
                await self._context.close()
        self._context = None
        self._erp = None

    async def heartbeat(self, job_id: int | None = None) -> None:
        """Liveness for the operations view: which workers are up and what they hold."""
        async with self.pool.connection() as conn:
            await conn.execute(
                "INSERT INTO robot_workers (worker, job_id) VALUES (%s, %s)"
                " ON CONFLICT (worker) DO UPDATE SET heartbeat_at = now(), job_id = EXCLUDED.job_id",
                (self.name, job_id),
            )

    async def run_once(self) -> bool:
        """Claim and run at most one job. Returns False when the queue had nothing ready."""
        async with self.pool.connection() as conn:
            job = await queue.claim(conn, self.name)
        if job is None:
            await self.heartbeat()
            return False
        await self.heartbeat(job.id)
        ctx = JobContext(self.pool, job, self.name)
        log.info("claimed job", extra={"job_id": job.id, "kind": job.kind, "attempt": job.attempts})
        erp = await self._client()
        try:
            await FLOWS[job.kind](Robot(erp, ctx, settle_seconds=self.settle_seconds))
        except Exception as exc:
            await self._fail(ctx, erp, exc)
        else:
            async with self.pool.connection() as conn:
                await queue.complete(conn, job.id)
            log.info("job succeeded", extra={"job_id": job.id})
        await self.heartbeat()
        return True

    async def _fail(self, ctx: JobContext, erp: ErpClient, exc: Exception) -> None:
        job = ctx.job
        retryable = exc.retryable if isinstance(exc, RobotError) else True
        error = ErpClient.describe(exc)
        shots = self.settings.artifacts_dir / "screenshots"
        shots.mkdir(parents=True, exist_ok=True)
        await erp.screenshot(str(shots / f"job-{job.id}-attempt-{job.attempts}.png"))
        async with self.pool.connection() as conn:
            status = await queue.fail(conn, job, error, retryable=retryable)
        log.warning(
            "job attempt failed", extra={"job_id": job.id, "status": status, "error": error}
        )
        if status == "queued":
            await ctx.trace(
                "retry",
                "retry",
                f"attempt {job.attempts} failed, retrying in {queue.backoff_seconds(job.attempts):.0f}s",
            )
            await ctx.update_application(last_error=error)
        else:
            await ctx.update_application(
                action="erp.job_failed",
                details={"error": error, "final_status": status},
                status="erp_failed",
                last_error=error,
            )
        if not isinstance(exc, RobotError):
            await self.close()  # unknown browser state: start the next job from a fresh context

    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                busy = await self.run_once()
            except Exception:
                log.exception("worker loop error")
                busy = False
            if not busy:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=1.0 + random.random())
        await self.close()


async def reaper(pool: Pool, stop: asyncio.Event) -> None:
    while not stop.is_set():
        async with pool.connection() as conn:
            if n := await queue.requeue_stale(conn, LEASE_SECONDS):
                log.warning("requeued stale jobs", extra={"count": n})
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=30)


async def main(concurrency: int) -> None:
    settings = get_settings()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    pool = create_pool(max_size=concurrency + 2)
    await pool.open(wait=True)
    prefix = (
        os.environ.get("ROBOT_NAME_PREFIX") or f"robot-{socket.gethostname().split('.')[0][:12]}"
    )
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        workers = [Worker(f"{prefix}-{i + 1}", browser, pool, settings) for i in range(concurrency)]
        log.info("robot pool started", extra={"workers": concurrency, "erp": settings.erp_base_url})
        await asyncio.gather(reaper(pool, stop), *(w.run(stop) for w in workers))
        await browser.close()
    await pool.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--concurrency", type=int, default=get_settings().robot_concurrency)
    args = parser.parse_args()
    configure_logging()
    Path(get_settings().artifacts_dir).mkdir(parents=True, exist_ok=True)
    asyncio.run(main(args.concurrency))
