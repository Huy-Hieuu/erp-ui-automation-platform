"""Use cases: submit an application, record a registrar decision.

Every state change happens in one transaction together with its audit events and, when the ERP
must be updated, the write-queue job. The API never talks to the ERP: robots do.
"""

import logging
import secrets
from datetime import date
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

import llm
from api.catalog import ACTIVITIES
from api.rules import RegisteredName, RuleResult, ShareholderIn, evaluate
from api.rules.arabic import transliterate
from api.rules.business import age_on
from api.rules.names import distinctive_ar
from api.schemas import ApplicationSubmission, DecisionRequest
from core import audit, queue
from core.db import Conn, Pool

log = logging.getLogger("api.service")

_REF_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


def new_reference() -> str:
    return "APP-" + "".join(secrets.choice(_REF_ALPHABET) for _ in range(6))


async def registered_names(conn: Conn) -> list[RegisteredName]:
    rows = await (await conn.execute("SELECT name_en, name_ar FROM registered_names")).fetchall()
    return [RegisteredName(r["name_en"], r["name_ar"]) for r in rows]


async def _documents(conn: Conn, ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
    if not ids:
        return {}
    rows = await (
        await conn.execute("SELECT id, extraction FROM documents WHERE id = ANY(%s)", (ids,))
    ).fetchall()
    return {r["id"]: r["extraction"] for r in rows}


def decision_input(
    sub: ApplicationSubmission,
    docs: dict[UUID, dict[str, Any]],
    rules: list[RuleResult],
    today: date,
) -> llm.DecisionInput:
    """Minimised facts for the LLM: no personal names, passport numbers or birth dates."""
    shareholders = []
    for pos, sh in enumerate(sub.shareholders, start=1):
        doc = docs.get(sh.document_id) if sh.document_id else None
        shareholders.append(
            {
                "position": pos,
                "nationality": sh.nationality,
                "age_years": age_on(sh.date_of_birth, today),
                "share_percent": float(sh.share_percent),
                "document_confidence": doc.get("overall_confidence") if doc else None,
                "mrz_valid": (doc.get("mrz") or {}).get("valid") if doc else None,
            }
        )
    return llm.DecisionInput.model_validate(
        {
            "company_name_en": sub.company_name_en,
            "company_name_ar": sub.company_name_ar,
            "arabic_transliteration": transliterate(distinctive_ar(sub.company_name_ar))
            if sub.company_name_ar
            else None,
            "legal_form": sub.legal_form,
            "activities": [ACTIVITIES[c].name if c in ACTIVITIES else c for c in sub.activities],
            "capital": float(sub.capital),
            "shareholders": shareholders,
            "rule_results": [
                r.model_dump(include={"code", "severity", "message"})
                for r in rules
                if r.severity != "pass"
            ],
        }
    )


async def submit_application(
    pool: Pool, sub: ApplicationSubmission, submission_key: str | None, today: date
) -> dict[str, Any]:
    async with pool.connection() as conn:
        if submission_key:
            existing = await (
                await conn.execute(
                    "SELECT id, reference, status FROM applications WHERE submission_key = %s",
                    (submission_key,),
                )
            ).fetchone()
            if existing:
                return {**existing, "duplicate": True}
        docs = await _documents(conn, [s.document_id for s in sub.shareholders if s.document_id])
        names = await registered_names(conn)

    missing = {s.document_id for s in sub.shareholders if s.document_id} - docs.keys()
    if missing:
        raise NotFound("unknown document_id")

    rules = evaluate(
        name_en=sub.company_name_en,
        name_ar=sub.company_name_ar,
        legal_form=sub.legal_form,
        activities=sub.activities,
        capital=sub.capital,
        shareholders=[
            ShareholderIn(
                full_name=s.full_name,
                nationality=s.nationality,
                passport_number=s.passport_number,
                date_of_birth=s.date_of_birth,
                passport_expiry=s.passport_expiry,
                share_percent=s.share_percent,
                document=docs.get(s.document_id) if s.document_id else None,
            )
            for s in sub.shareholders
        ],
        registered=names,
        today=today,
    )

    support: dict[str, Any] | None
    try:
        support = (await llm.assess(decision_input(sub, docs, rules, today))).model_dump()
    except Exception as exc:  # decision support is advisory: never block intake on it
        log.warning("decision support unavailable: %s", type(exc).__name__)
        support = None

    reference = new_reference()
    async with pool.connection() as conn, conn.transaction():
        row = await (
            await conn.execute(
                """
                INSERT INTO applications (reference, submission_key, status, company_name_en, company_name_ar,
                    legal_form, activities, capital, contact_email, rule_results, decision_support)
                VALUES (%s, %s, 'queued_for_erp', %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, reference, status
                """,
                (
                    reference,
                    submission_key,
                    sub.company_name_en,
                    sub.company_name_ar,
                    sub.legal_form,
                    sub.activities,
                    sub.capital,
                    sub.contact_email,
                    Jsonb([r.model_dump() for r in rules]),
                    Jsonb(support) if support else None,
                ),
            )
        ).fetchone()
        assert row is not None
        app_id = row["id"]
        for pos, sh in enumerate(sub.shareholders, start=1):
            await conn.execute(
                "INSERT INTO shareholders (application_id, position, full_name, nationality, passport_number,"
                " date_of_birth, passport_expiry, share_percent, document_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    app_id,
                    pos,
                    sh.full_name,
                    sh.nationality,
                    sh.passport_number,
                    sh.date_of_birth,
                    sh.passport_expiry,
                    sh.share_percent,
                    sh.document_id,
                ),
            )
        counts = {s: sum(r.severity == s for r in rules) for s in ("pass", "warn", "fail")}
        await audit.record(
            conn,
            "portal",
            "application.submitted",
            app_id,
            {"reference": reference, "shareholders": len(sub.shareholders)},
        )
        await audit.record(conn, "system", "rules.evaluated", app_id, counts)
        if support:
            await audit.record(
                conn,
                "system",
                "decision_support.generated",
                app_id,
                {
                    "provider": support["provider"],
                    "model": support["model"],
                    "recommendation": support["recommendation"],
                },
            )
        job_id, _ = await queue.enqueue(
            conn, "erp.register_application", app_id, f"register:{reference}"
        )
        await audit.record(
            conn,
            "system",
            "erp.job_enqueued",
            app_id,
            {"job_id": job_id, "kind": "erp.register_application"},
        )
    log.info("application submitted", extra={"reference": reference, "job_id": job_id})
    return {**row, "duplicate": False}


async def decide(pool: Pool, app_id: UUID, req: DecisionRequest) -> dict[str, Any]:
    async with pool.connection() as conn, conn.transaction():
        app = await (
            await conn.execute(
                "SELECT id, reference, status FROM applications WHERE id = %s FOR UPDATE", (app_id,)
            )
        ).fetchone()
        if app is None:
            raise NotFound("application not found")
        if app["status"] != "in_review":
            raise Conflict(f"application is {app['status']}, decisions are only accepted in review")
        if req.decision == "reject" and not req.reason.strip():
            raise Conflict("a reason is required to reject")
        await conn.execute(
            "UPDATE applications SET status = 'decision_queued', decision = %s, decision_reason = %s,"
            " decided_by = %s, decided_at = now(), updated_at = now() WHERE id = %s",
            (req.decision, req.reason.strip(), req.reviewer, app_id),
        )
        await audit.record(
            conn, req.reviewer, "registrar.decision", app_id, {"decision": req.decision}
        )
        job_id, _ = await queue.enqueue(
            conn, "erp.record_decision", app_id, f"decision:{app['reference']}"
        )
        await audit.record(
            conn,
            "system",
            "erp.job_enqueued",
            app_id,
            {"job_id": job_id, "kind": "erp.record_decision"},
        )
    return {"status": "decision_queued", "job_id": job_id}
