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
from playwright.async_api import Browser, Page, async_playwright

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
SAMPLES = ROOT / "docai" / "samples"
DEMO_WORKER = "robot-1"  # the compose pool is stopped while recording, so reuse its first name

SUBMISSION = {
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
LIVE_COMPANIES = [
    ("Saffron Lane Trading LLC", "سافرون لين للتجارة ذ.م.م"),
    ("Northwind Data Services LLC", "نورثويند لخدمات البيانات ذ.م.م"),
    ("Harbor Light Consulting LLC", "هاربر لايت للاستشارات ذ.م.م"),
    ("Copper Ridge Logistics LLC", "كوبر ريدج للخدمات اللوجستية ذ.م.م"),
    ("Pearl Bay Shipping LLC", "بيرل باي للشحن ذ.م.م"),
    ("Silver Dune Catering LLC", "سيلفر ديون للتموين ذ.م.م"),
]


async def shot(page: Page, name: str, *, full_page: bool = False) -> None:
    await page.wait_for_timeout(700)
    await page.screenshot(path=OUT / name, full_page=full_page)
    print("wrote", OUT / name)


async def workspace(browser: Browser, theme: str) -> None:
    """Overview, queue and one application, in light or dark."""
    page = await browser.new_page(
        viewport={"width": 1440, "height": 900}, device_scale_factor=2, color_scheme=theme
    )
    suffix = "" if theme == "light" else "-dark"
    apps = httpx.get(f"{API}/applications?status=in_review").json()["items"]
    in_review = next(
        (a for a in apps if a["worst_severity"] == "warn" and a["min_confidence"]), apps[0]
    )

    await page.goto(WEB + "/")
    await page.locator(".kpis").wait_for()
    await shot(page, f"overview{suffix}.png")

    await page.goto(WEB + "/queue")
    await page.get_by_test_id("queue-row").first.wait_for()
    await shot(page, f"review-queue{suffix}.png")

    await page.goto(f"{WEB}/applications/{in_review['id']}")
    await page.get_by_test_id("approve-button").wait_for()
    await shot(page, f"application-detail{suffix}.png")
    if theme == "light":
        await shot(page, "application-detail-full.png", full_page=True)
    await page.close()


async def robots_live(browser: Browser) -> None:
    """Queue a handful of applications and catch the robot pool mid-run."""
    for i, (name_en, name_ar) in enumerate(LIVE_COMPANIES):
        holder = {**SUBMISSION["shareholders"][0], "share_percent": 100,
                  "passport_number": f"L{4000001 + i}"}  # fmt: skip
        sub = {**SUBMISSION, "company_name_en": name_en, "company_name_ar": name_ar,
               "shareholders": [holder]}  # fmt: skip
        httpx.post(f"{API}/applications", json=sub).raise_for_status()
    page = await browser.new_page(
        viewport={"width": 1440, "height": 900}, device_scale_factor=2, color_scheme="dark"
    )
    await page.goto(WEB + "/robots")
    for _ in range(120):
        pool = httpx.get(f"{API}/robots").json()
        busy = [w for w in pool["workers"] if w["busy"] and w["frame_at"] and len(w["steps"]) > 3]
        if len(busy) >= 3:
            break
        await page.wait_for_timeout(500)
    await page.wait_for_timeout(1600)  # one poll cycle, so frames and steps are on screen
    await shot(page, "robot-operations.png")
    await page.close()


async def portal(browser: Browser) -> None:
    """The customer portal on its shareholders step, right after a passport was read."""
    page = await browser.new_page(
        viewport={"width": 1440, "height": 1480}, device_scale_factor=2, locale="en-GB"
    )
    await page.goto(WEB + "/portal")
    await page.get_by_label("Name in English").fill("Cedar Point Logistics LLC")
    await page.get_by_label("Name in Arabic").fill("سيدار بوينت للخدمات اللوجستية ذ.م.م")
    await page.get_by_role("button", name="Continue").click()
    await page.locator(".activity-option").first.click()
    await page.get_by_label("Share capital").fill("250000")
    await page.get_by_label("Contact email").fill("founder@cedarpoint.com")
    await page.get_by_role("button", name="Continue").click()
    await page.locator("input[type=file]").first.set_input_files(
        SAMPLES / "passport_04_expiring_soon.png"
    )
    await page.locator(".mrz").first.wait_for(timeout=20000)
    await page.get_by_label("Share of company").fill("100")
    await page.get_by_label("Share of company").blur()
    await page.evaluate("window.scrollTo(0, 0)")
    await shot(page, "customer-portal.png")
    await page.close()


async def legacy_erp(page: Page) -> None:
    await page.goto(ERP + "/login")
    await page.get_by_label("User ID").fill("clerk")
    await page.get_by_label("Password").fill("clerk-demo-password")
    await page.get_by_role("button", name="Sign In").click()
    await page.goto(ERP + "/registrations?ref=&name=LLC")
    approved = page.get_by_role("row").filter(has_text="Approved")
    await approved.get_by_role("link", name="Open").first.click()
    await shot(page, "legacy-erp.png")


async def robot_run(browser_type) -> None:
    """Record one register job end to end with the robot's own browser context."""
    subprocess.run(["docker", "compose", "stop", "robots"], cwd=ROOT, check=True)
    try:
        httpx.post(f"{ERP}/__chaos", json={"latency_ms_min": 250, "latency_ms_max": 500, "random_failure_rate": 0,
                                           "random_slow_commit_rate": 0, "random_expire_rate": 0}).raise_for_status()  # fmt: skip
        httpx.post(f"{API}/applications", json=SUBMISSION).raise_for_status()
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
            job: Job | None = await queue.claim(conn, DEMO_WORKER)
        assert job is not None
        await FLOWS[job.kind](Robot(erp, JobContext(pool, job, DEMO_WORKER)))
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
        await robots_live(browser)
        for theme in ("light", "dark"):
            await workspace(browser, theme)
        await portal(browser)
        erp_page = await browser.new_page(
            viewport={"width": 1280, "height": 800}, device_scale_factor=2
        )
        await legacy_erp(erp_page)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
