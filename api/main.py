"""HTTP API for the customer portal and the registrar review workspace.

Run: `uvicorn api.main:app --port 8000`
"""

import json
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from psycopg.types.json import Jsonb

import docai
from api import queries, service
from api.catalog import catalog_json
from api.rules.names import check_name
from api.schemas import ApplicationSubmission, DecisionRequest, NameCheck
from core import audit, queue
from core.db import Pool, create_pool
from core.logging import configure_logging
from core.migrate import migrate

log = logging.getLogger("api")

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
SAMPLES_DIR = Path(docai.__file__).resolve().parent / "samples"
SAMPLE_MANIFEST = {
    s["file"]: s for s in json.loads((SAMPLES_DIR / "manifest.json").read_text(encoding="utf-8"))
}


def create_app(pool: Pool | None = None, today: date | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owned = pool is None
        app.state.pool = pool or create_pool()
        if owned:
            configure_logging()
            if os.environ.get("RUN_MIGRATIONS", "1") == "1":
                await migrate()
            await app.state.pool.open(wait=True)
        yield
        if owned:
            await app.state.pool.close()

    app = FastAPI(title="ERP automation platform API", lifespan=lifespan)
    app.state.pool = pool  # injected pools (tests) are usable without running the lifespan
    router = APIRouter(prefix="/api")

    def pool_of(request: Request) -> Pool:
        return request.app.state.pool

    def today_() -> date:
        return today or date.today()

    @router.get("/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    @router.get("/catalog")
    async def catalog() -> dict[str, Any]:
        return catalog_json()

    @router.post("/documents/passport", status_code=201)
    async def upload_passport(
        request: Request, file: Annotated[UploadFile, File()]
    ) -> dict[str, Any]:
        if not (file.content_type or "").startswith("image/"):
            raise HTTPException(415, "upload an image of the passport data page")
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "image too large (10 MB max)")
        extraction = await run_in_threadpool(docai.read_passport, data)
        async with pool_of(request).connection() as conn:
            row = await (
                await conn.execute(
                    "INSERT INTO documents (provider, content_type, image, extraction) VALUES (%s, %s, %s, %s) RETURNING id",
                    (extraction.provider, file.content_type, data, Jsonb(extraction.model_dump())),
                )
            ).fetchone()
            assert row is not None
            await audit.record(
                conn,
                "portal",
                "document.read",
                None,
                {
                    "document_id": str(row["id"]),
                    "provider": extraction.provider,
                    "confidence": extraction.overall_confidence,
                },
            )
        f = extraction.fields

        def value(name: str) -> str | None:
            return f[name].value if name in f else None

        given, surname = value("given_names"), value("surname")
        return {
            "document_id": row["id"],
            "provider": extraction.provider,
            "extraction": extraction.model_dump(),
            "suggested": {
                "full_name": " ".join(p for p in (given, surname) if p) or None,
                "nationality": value("nationality"),
                "passport_number": value("passport_number"),
                "date_of_birth": value("date_of_birth"),
                "passport_expiry": value("expiry_date"),
            },
        }

    @router.get("/documents/samples")
    async def passport_samples() -> list[dict[str, str]]:
        """Synthetic specimen passports, so the portal can be tried without a real document."""
        return [
            {
                "file": s["file"],
                "name": f"{s['given_names']} {s['surname']}".title(),
                "scenario": s["scenario"],
                "nationality": s["nationality"],
            }
            for s in SAMPLE_MANIFEST.values()
        ]

    @router.get("/documents/samples/{file}")
    async def passport_sample(file: str) -> Response:
        if file not in SAMPLE_MANIFEST:
            raise HTTPException(404, "sample not found")
        return Response(
            (SAMPLES_DIR / file).read_bytes(),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @router.get("/documents/{doc_id}/image")
    async def document_image(request: Request, doc_id: UUID) -> Response:
        async with pool_of(request).connection() as conn:
            row = await (
                await conn.execute(
                    "SELECT content_type, image FROM documents WHERE id = %s", (doc_id,)
                )
            ).fetchone()
        if row is None:
            raise HTTPException(404, "document not found")
        return Response(
            bytes(row["image"]),
            media_type=row["content_type"],
            headers={"Cache-Control": "private, max-age=300"},
        )

    @router.post("/name-check")
    async def name_check(request: Request, body: NameCheck) -> dict[str, Any]:
        async with pool_of(request).connection() as conn:
            names = await service.registered_names(conn)
        return {"results": check_name(body.name_en, body.name_ar, body.legal_form, names)}

    @router.post("/applications", status_code=201)
    async def submit(
        request: Request,
        body: ApplicationSubmission,
        response: Response,
        idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    ) -> dict[str, Any]:
        try:
            result = await service.submit_application(
                pool_of(request), body, idempotency_key, today_()
            )
        except service.NotFound as exc:
            raise HTTPException(422, str(exc)) from exc
        if result.pop("duplicate"):
            response.status_code = 200
        return result

    @router.get("/applications")
    async def list_applications(
        request: Request,
        status: str | None = None,
        q: Annotated[str | None, Query(max_length=100)] = None,
    ) -> dict[str, Any]:
        async with pool_of(request).connection() as conn:
            return await queries.list_applications(conn, status, q)

    @router.get("/applications/{app_id}")
    async def get_application(request: Request, app_id: UUID) -> dict[str, Any]:
        async with pool_of(request).connection() as conn:
            app = await queries.get_application(conn, app_id)
        if app is None:
            raise HTTPException(404, "application not found")
        return app

    @router.post("/applications/{app_id}/decision", status_code=202)
    async def decide(request: Request, app_id: UUID, body: DecisionRequest) -> dict[str, Any]:
        try:
            return await service.decide(pool_of(request), app_id, body)
        except service.NotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        except service.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.get("/jobs")
    async def jobs(
        request: Request, limit: Annotated[int, Query(ge=1, le=500)] = 50
    ) -> dict[str, Any]:
        async with pool_of(request).connection() as conn:
            return await queries.list_jobs(conn, limit)

    @router.get("/overview")
    async def overview(
        request: Request, days: Annotated[int, Query(ge=1, le=90)] = 14
    ) -> dict[str, Any]:
        async with pool_of(request).connection() as conn:
            return await queries.overview(conn, days)

    @router.get("/robots")
    async def robots(request: Request) -> dict[str, Any]:
        async with pool_of(request).connection() as conn:
            return await queries.robots(conn)

    @router.get("/robots/{worker}/frame")
    async def robot_frame(request: Request, worker: str) -> Response:
        async with pool_of(request).connection() as conn:
            frame = await queries.robot_frame(conn, worker)
        if frame is None:
            raise HTTPException(404, "no frame for this worker")
        return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @router.post("/jobs/{job_id}/retry", status_code=202)
    async def retry_job(request: Request, job_id: int) -> dict[str, str]:
        async with pool_of(request).connection() as conn, conn.transaction():
            if not await queue.retry(conn, job_id):
                raise HTTPException(409, "only failed or dead jobs can be retried")
            row = await (
                await conn.execute("SELECT application_id, kind FROM jobs WHERE id = %s", (job_id,))
            ).fetchone()
            assert row is not None
            await conn.execute(
                "UPDATE applications SET status = CASE WHEN %s = 'erp.record_decision' THEN 'decision_queued'"
                " ELSE 'queued_for_erp' END, last_error = NULL, updated_at = now() WHERE id = %s",
                (row["kind"], row["application_id"]),
            )
            await audit.record(
                conn, "operator", "erp.job_retried", row["application_id"], {"job_id": job_id}
            )
        return {"status": "queued"}

    app.include_router(router)
    return app


app = create_app()
