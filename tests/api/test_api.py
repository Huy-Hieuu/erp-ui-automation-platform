import json
from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path

import httpx
import pytest

from api.main import create_app
from core.db import Pool

pytestmark = pytest.mark.db

SAMPLES = Path(__file__).resolve().parents[2] / "docai" / "samples"


@pytest.fixture
async def client(db: Pool) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(pool=db, today=date(2026, 12, 17))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


def body(**overrides) -> dict:
    return {
        "company_name_en": "Blue Harbor Logistics LLC",
        "company_name_ar": "بلو هاربر للخدمات اللوجستية ذ.م.م",
        "legal_form": "LLC",
        "activities": ["5229"],
        "capital": 150000,
        "contact_email": "founder@example.com",
        "shareholders": [
            {
                "full_name": "Test Person",
                "nationality": "UTO",
                "passport_number": "X1234567",
                "date_of_birth": "1990-04-12",
                "passport_expiry": "2031-02-01",
                "share_percent": 100,
            }
        ],
        **overrides,
    }


async def test_submit_runs_checks_and_enqueues_one_erp_job(
    client: httpx.AsyncClient, db: Pool
) -> None:
    resp = await client.post("/api/applications", json=body(), headers={"Idempotency-Key": "k-1"})
    assert resp.status_code == 201
    created = resp.json()
    assert created["status"] == "queued_for_erp" and created["reference"].startswith("APP-")

    again = await client.post("/api/applications", json=body(), headers={"Idempotency-Key": "k-1"})
    assert again.status_code == 200 and again.json()["id"] == created["id"]

    detail = (await client.get(f"/api/applications/{created['id']}")).json()
    assert detail["decision_support"]["recommendation"] in {"approve", "request_info"}
    assert {r["code"] for r in detail["rule_results"]} >= {
        "name.legal_suffix",
        "shareholder.total_shares",
    }
    assert [j["kind"] for j in detail["jobs"]] == ["erp.register_application"]
    assert [a["action"] for a in detail["audit"]][:2] == [
        "application.submitted",
        "rules.evaluated",
    ]
    audit_text = json.dumps(detail["audit"])
    assert "X1234567" not in audit_text and "founder@" not in audit_text


async def test_decision_only_accepted_in_review(client: httpx.AsyncClient, db: Pool) -> None:
    app_id = (await client.post("/api/applications", json=body())).json()["id"]
    decision = {"decision": "approve", "reason": "", "reviewer": "registrar.test"}
    assert (
        await client.post(f"/api/applications/{app_id}/decision", json=decision)
    ).status_code == 409

    async with db.connection() as conn:
        await conn.execute("UPDATE applications SET status = 'in_review'")
    resp = await client.post(f"/api/applications/{app_id}/decision", json=decision)
    assert resp.status_code == 202 and resp.json()["status"] == "decision_queued"
    assert (
        await client.post(f"/api/applications/{app_id}/decision", json=decision)
    ).status_code == 409


async def test_reject_requires_reason(client: httpx.AsyncClient, db: Pool) -> None:
    app_id = (await client.post("/api/applications", json=body())).json()["id"]
    async with db.connection() as conn:
        await conn.execute("UPDATE applications SET status = 'in_review'")
    resp = await client.post(
        f"/api/applications/{app_id}/decision",
        json={"decision": "reject", "reason": " ", "reviewer": "r.t"},
    )
    assert resp.status_code == 409


async def test_name_check_flags_registered_lookalike(client: httpx.AsyncClient) -> None:
    resp = await client.post(
        "/api/name-check", json={"name_en": "Noor Al Madina Trading LLC", "legal_form": "LLC"}
    )
    similar = [r for r in resp.json()["results"] if r["code"] == "name.similar"]
    assert similar[0]["severity"] == "fail"


async def test_list_and_jobs_endpoints(client: httpx.AsyncClient) -> None:
    await client.post("/api/applications", json=body())
    listing = (await client.get("/api/applications")).json()
    assert listing["counts"] == {"queued_for_erp": 1}
    assert listing["items"][0]["worst_severity"] in {"pass", "warn"}
    jobs = (await client.get("/api/jobs")).json()
    assert jobs["stats"]["queued"] == 1


@pytest.mark.ocr
async def test_passport_upload_prefills_application(client: httpx.AsyncClient) -> None:
    manifest = json.loads((SAMPLES / "manifest.json").read_text())
    sample = manifest[0]
    resp = await client.post(
        "/api/documents/passport",
        files={"file": (sample["file"], (SAMPLES / sample["file"]).read_bytes(), "image/png")},
    )
    assert resp.status_code == 201
    suggested = resp.json()["suggested"]
    assert suggested["passport_number"] == sample["passport_number"]
    assert suggested["date_of_birth"] == sample["date_of_birth"]
    assert suggested["full_name"] == f"{sample['given_names']} {sample['surname']}"
    image = await client.get(f"/api/documents/{resp.json()['document_id']}/image")
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"


async def test_overview_counts_submissions_and_rule_outcomes(client: httpx.AsyncClient) -> None:
    await client.post("/api/applications", json=body())
    overview = (await client.get("/api/overview?days=7")).json()
    assert overview["days"] == 7 and len(overview["daily"]) == 7
    assert overview["kpis"]["submitted"] == 1
    assert overview["status_counts"] == {"queued_for_erp": 1}
    assert sum(sum(c.values()) for c in overview["rules"].values()) > 0
    assert [a["action"] for a in overview["activity"]] == ["application.submitted"]
    assert (await client.get("/api/overview?days=0")).status_code == 422


async def test_robots_show_live_worker_with_masked_frame(
    client: httpx.AsyncClient, db: Pool
) -> None:
    await client.post("/api/applications", json=body())
    async with db.connection() as conn:
        job = await (await conn.execute("SELECT id FROM jobs")).fetchone()
        assert job is not None
        await conn.execute(
            "INSERT INTO robot_steps (job_id, attempt, worker, step, outcome, duration_ms)"
            " VALUES (%s, 1, 'robot-2', 'find_existing', 'ok', 400),"
            " (%s, 1, 'robot-2', 'create', 'retry', 900)",
            (job["id"], job["id"]),
        )
        await conn.execute(
            "INSERT INTO robot_workers (worker, job_id, frame, frame_step, frame_at)"
            " VALUES ('robot-2', %s, %s, 'create', now()), ('robot-10', NULL, NULL, NULL, NULL)",
            (job["id"], b"\xff\xd8jpeg"),
        )

    pool = (await client.get("/api/robots")).json()
    assert [w["name"] for w in pool["workers"]] == ["robot-2", "robot-10"]
    busy, idle = pool["workers"]
    assert busy["online"] and busy["busy"] and busy["frame_step"] == "create"
    assert [s["step"] for s in busy["steps"]] == ["find_existing", "create"]
    assert busy["stats"]["recoveries"] == 1
    assert idle["online"] and not idle["busy"] and idle["frame_at"] is None
    assert len(pool["timeline"]["steps"]) == 2
    assert pool["timeline"]["jobs"][str(job["id"])]["reference"].startswith("APP-")

    frame = await client.get("/api/robots/robot-2/frame")
    assert frame.status_code == 200 and frame.headers["content-type"] == "image/jpeg"
    assert frame.content == b"\xff\xd8jpeg"
    assert (await client.get("/api/robots/robot-10/frame")).status_code == 404


async def test_sample_passports_are_listed_and_served(client: httpx.AsyncClient) -> None:
    samples = (await client.get("/api/documents/samples")).json()
    assert samples and {"file", "name", "scenario", "nationality"} <= samples[0].keys()
    image = await client.get(f"/api/documents/samples/{samples[0]['file']}")
    assert image.status_code == 200 and image.content.startswith(b"\x89PNG")
    assert (await client.get("/api/documents/samples/manifest.json")).status_code == 404
