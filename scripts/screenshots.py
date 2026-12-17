"""Capture README screenshots and the robot-run GIF from the running demo stack.

Usage (after `make demo`): `uv run python -m scripts.screenshots`
The robot recording stops the compose robot service, runs one robot locally with video
recording on, then starts the service again. Needs ffmpeg for the GIF.
"""

import asyncio
import shutil
import subprocess
import tempfile
from pathlib import Path

import httpx
from playwright.async_api import Page, async_playwright

from core import queue
from core.config import get_settings
from core.db import create_pool
from core.queue import Job
from robots.context import JobContext
from robots.erp import ErpClient
from robots.flows import FLOWS, Robot

WEB = "http://localhost:8080"
API = "http://localhost:8000/api"
ERP = "http://localhost:8100"
OUT = Path(__file__).resolve().parent.parent / "docs" / "images"
ROOT = OUT.parent.parent


async def shot(page: Page, name: str, *, full_page: bool = False) -> None:
    await page.wait_for_timeout(600)
    await page.screenshot(path=OUT / name, full_page=full_page)
    print("wrote", OUT / name)


async def workspace(page: Page) -> None:
    apps = httpx.get(f"{API}/applications").json()["items"]
    in_review = next(
        a
        for a in apps
        if a["status"] == "in_review" and a["worst_severity"] == "warn" and a["min_confidence"]
    )

    await page.goto(WEB + "/")
    await page.get_by_test_id("queue-row").first.wait_for()
    await shot(page, "review-queue.png")

    await page.goto(f"{WEB}/applications/{in_review['id']}")
    await page.get_by_test_id("approve-button").wait_for()
    await shot(page, "application-detail.png")
    await shot(page, "application-detail-full.png", full_page=True)

    await page.goto(WEB + "/robots")
    await shot(page, "robot-operations.png")

    await page.goto(WEB + "/portal")
    await shot(page, "customer-portal.png")


async def legacy_erp(page: Page) -> None:
    await page.goto(ERP + "/login")
    await page.get_by_label("User ID").fill("clerk")
    await page.get_by_label("Password").fill("clerk-demo-password")
    await page.get_by_role("button", name="Sign In").click()
    await page.goto(ERP + "/registrations?ref=&name=LLC")
    await page.get_by_role("link", name="Open").first.click()
    await shot(page, "legacy-erp.png")


async def robot_run(browser_type) -> None:
    """Record one register job end to end with the robot's own browser context."""
    sub = {
        "company_name_en": "Amber Coast Freight LLC",
        "company_name_ar": "أمبر كوست للشحن ذ.م.م",
        "legal_form": "LLC",
        "activities": ["5229"],
        "capital": 120000,
        "contact_email": "founder@example.com",
        "shareholders": [
            {"full_name": "DEMO HOLDER ONE", "nationality": "UTO", "passport_number": "D1000001",
             "date_of_birth": "1984-02-02", "passport_expiry": "2032-01-01", "share_percent": 55},
            {"full_name": "DEMO HOLDER TWO", "nationality": "ZZE", "passport_number": "D1000002",
             "date_of_birth": "1991-07-21", "passport_expiry": "2030-06-30", "share_percent": 45},
        ],
    }  # fmt: skip
    subprocess.run(["docker", "compose", "stop", "robots"], cwd=ROOT, check=True)
    try:
        httpx.post(f"{ERP}/__chaos", json={"latency_ms_min": 250, "latency_ms_max": 500, "random_failure_rate": 0,
                                           "random_slow_commit_rate": 0, "random_expire_rate": 0}).raise_for_status()  # fmt: skip
        httpx.post(f"{API}/applications", json=sub).raise_for_status()
        settings = get_settings()
        pool = create_pool(max_size=4)
        await pool.open(wait=True)
        video_dir = Path(tempfile.mkdtemp())
        browser = await browser_type.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1100, "height": 720},
            record_video_dir=video_dir,
            record_video_size={"width": 1100, "height": 720},
        )
        page = await context.new_page()
        erp = ErpClient(page, ERP, settings.erp_username, settings.erp_password, 8000)
        async with pool.connection() as conn:
            job: Job | None = await queue.claim(conn, "robot-demo")
        assert job is not None
        await FLOWS[job.kind](Robot(erp, JobContext(pool, job, "robot-demo")))
        async with pool.connection() as conn:
            await queue.complete(conn, job.id)
        await page.wait_for_timeout(1500)
        await context.close()
        await browser.close()
        await pool.close()
        webm = next(video_dir.glob("*.webm"))
        gif = OUT / "robot-run.gif"
        palette = video_dir / "palette.png"
        vf = "fps=8,scale=900:-1:flags=lanczos"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", webm, "-vf", f"{vf},palettegen", palette],
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                webm,
                "-i",
                palette,
                "-lavfi",
                f"{vf}[x];[x][1:v]paletteuse",
                gif,
            ],
            check=True,
        )
        shutil.rmtree(video_dir)
        print("wrote", gif)
    finally:
        # chaos settings live in memory: a restart restores the compose defaults
        subprocess.run(["docker", "compose", "restart", "mock-erp"], cwd=ROOT, check=True)
        subprocess.run(["docker", "compose", "start", "robots"], cwd=ROOT, check=True)


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        await robot_run(pw.chromium)
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page(
            viewport={"width": 1440, "height": 900}, device_scale_factor=2
        )
        await workspace(page)
        erp_page = await browser.new_page(viewport={"width": 1100, "height": 760})
        await legacy_erp(erp_page)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
