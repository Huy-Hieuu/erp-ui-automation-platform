"""End-to-end demo: customers apply through the API, robots enter everything into the ERP,
a registrar approves and rejects, robots write the decisions back.

Run against the compose stack: `make demo` (or `python -m scripts.demo` with API_URL set).
All people and passports are synthetic (fictional issuing states, generated images).
"""

import json
import os
import sys
import time
from pathlib import Path

import httpx

from scripts import seed_history

API = os.environ.get("API_URL", "http://localhost:8000") + "/api"
SAMPLES = Path(__file__).resolve().parent.parent / "docai" / "samples"
MANIFEST = {m["file"]: m for m in json.loads((SAMPLES / "manifest.json").read_text())}

APPLICATIONS = [
    # (English name, Arabic name, legal form, activities, capital, [(passport file, share %)], registrar action)
    ("Blue Harbor Logistics LLC", "بلو هاربر للخدمات اللوجستية ذ.م.م", "LLC", ["5229", "5210"], 250_000,
     [("passport_01_clean.png", 60), ("passport_02_clean.png", 40)], ("approve", "All checks passed.")),
    ("Cedar Bridge Consulting LLC", "سيدار بريدج للاستشارات ذ.م.م", "LLC", ["7020"], 80_000,
     [("passport_03_clean.png", 100)], ("approve", "Approved after document review.")),
    ("Noor Al Madina Trading LLC", "نور المدينة للتجارة ذ.م.م", "LLC", ["4711"], 120_000,
     [("passport_04_expiring_soon.png", 100)], ("reject", "Name too similar to an existing registration.")),
    ("Falcon Peak Software LLC", "قمة الصقر للبرمجيات ذ.م.م", "LLC", ["6201", "6311"], 300_000,
     [("passport_02_clean.png", 50), ("passport_03_clean.png", 50)], None),
    ("Little Sprouts Training LLC", "ليتل سبراوتس للتدريب ذ.م.م", "LLC", ["8549"], 90_000,
     [("passport_01_clean.png", 70), ("passport_05_minor.png", 30)], None),
    ("Quartz Ridge Exchange LLC", "كوارتز ريدج للصرافة ذ.م.م", "LLC", ["6419", "4711"], 500_000,
     [("passport_06_bad_check_digit.png", 100)], None),
    ("Star & Moon Events LLC!", None, "LLC", ["7310"], 60_000,
     [("passport_03_clean.png", 100)], None),
]  # fmt: skip

ACTIVE = {"queued_for_erp", "erp_entering", "decision_queued"}


def wait_for_api(client: httpx.Client) -> None:
    for _ in range(60):
        try:
            if client.get(f"{API}/health").status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(1)
    sys.exit("API did not become healthy")


def upload(client: httpx.Client, file: str) -> dict:
    resp = client.post(
        f"{API}/documents/passport",
        files={"file": (file, (SAMPLES / file).read_bytes(), "image/png")},
    )
    resp.raise_for_status()
    return resp.json()


def wait_until_settled(client: httpx.Client, ids: list[str], timeout: float = 600) -> list[dict]:
    deadline = time.monotonic() + timeout
    while True:
        apps = [client.get(f"{API}/applications/{i}").json() for i in ids]
        busy = [a for a in apps if a["status"] in ACTIVE]
        print(f"  {len(apps) - len(busy)}/{len(apps)} settled", end="\r", flush=True)
        if not busy:
            print()
            return apps
        if time.monotonic() > deadline:
            sys.exit(f"timed out waiting for robots: {[a['reference'] for a in busy]}")
        time.sleep(2)


def main() -> None:
    with httpx.Client(timeout=60) as client:
        wait_for_api(client)
        print("1. Back-filling two weeks of synthetic history for the dashboards")
        seed_history.main()
        print("2. Customers apply through the portal API (passport OCR + rules + decision support)")
        submitted: list[tuple[str, tuple[str, str] | None]] = []
        for name_en, name_ar, form, activities, capital, holders, action in APPLICATIONS:
            shareholders = []
            for file, share in holders:
                doc = upload(client, file)
                s = doc["suggested"]
                shareholders.append(
                    {**s, "share_percent": share, "document_id": doc["document_id"]}
                )
            resp = client.post(
                f"{API}/applications",
                json={
                    "company_name_en": name_en,
                    "company_name_ar": name_ar,
                    "legal_form": form,
                    "activities": activities,
                    "capital": capital,
                    "contact_email": "founder@example.com",
                    "shareholders": shareholders,
                },
            )
            resp.raise_for_status()
            app = resp.json()
            submitted.append((app["id"], action))
            print(f"   {app['reference']}  {name_en}")

        print(
            "3. Robots enter and verify every application in the ERP (watch http://localhost:8080/robots)"
        )
        apps = wait_until_settled(client, [i for i, _ in submitted])

        print("4. Registrar decisions are written back to the ERP by robots")
        for app, (_, action) in zip(apps, submitted, strict=True):
            if action and app["status"] == "in_review":
                decision, reason = action
                client.post(
                    f"{API}/applications/{app['id']}/decision",
                    json={"decision": decision, "reason": reason, "reviewer": "registrar.demo"},
                ).raise_for_status()
        apps = wait_until_settled(client, [i for i, _ in submitted])

        print("\n   reference   status       ERP number        rules  AI      company")
        for a in apps:
            fails = sum(r["severity"] == "fail" for r in a["rule_results"])
            warns = sum(r["severity"] == "warn" for r in a["rule_results"])
            rec = (a["decision_support"] or {}).get("recommendation", "-")
            print(
                f"   {a['reference']}  {a['status']:<12} {a['erp']['number'] or '-':<17} {fails}F/{warns}W  "
                f"{rec:<7} {a['company']['name_en']}"
            )
        print(
            "\nOpen the review workspace: http://localhost:8080  |  legacy ERP: http://localhost:8100 (clerk / clerk-demo-password)"
        )


if __name__ == "__main__":
    main()
