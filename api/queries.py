"""Read models for the review workspace."""

from typing import Any
from uuid import UUID

from api.catalog import ACTIVITIES
from api.rules.models import SEVERITY_ORDER
from core.db import Conn


def _worst(rule_results: list[dict[str, Any]]) -> str:
    return max(
        (r["severity"] for r in rule_results), key=SEVERITY_ORDER.__getitem__, default="pass"
    )


async def list_applications(conn: Conn, status: str | None, q: str | None) -> dict[str, Any]:
    rows = await (
        await conn.execute(
            """
            SELECT a.id, a.reference, a.company_name_en, a.company_name_ar, a.status, a.erp_number,
                   a.rule_results, a.decision_support->>'recommendation' AS recommendation,
                   a.created_at, a.updated_at,
                   count(s.id) AS shareholder_count,
                   min((d.extraction->>'overall_confidence')::float) AS min_confidence
            FROM applications a
            LEFT JOIN shareholders s ON s.application_id = a.id
            LEFT JOIN documents d ON d.id = s.document_id
            WHERE (%(status)s::text IS NULL OR a.status = %(status)s)
              AND (%(q)s::text IS NULL OR a.reference ILIKE %(like)s OR a.company_name_en ILIKE %(like)s
                   OR a.erp_number ILIKE %(like)s)
            GROUP BY a.id
            ORDER BY a.updated_at DESC
            LIMIT 200
            """,
            {"status": status, "q": q or None, "like": f"%{q}%"},
        )
    ).fetchall()
    counts = {
        r["status"]: r["n"]
        for r in await (
            await conn.execute("SELECT status, count(*) AS n FROM applications GROUP BY status")
        ).fetchall()
    }
    items = []
    for r in rows:
        rules = r.pop("rule_results")
        items.append({**r, "worst_severity": _worst(rules)})
    return {"items": items, "counts": counts}


async def get_application(conn: Conn, app_id: UUID) -> dict[str, Any] | None:
    app = await (
        await conn.execute("SELECT * FROM applications WHERE id = %s", (app_id,))
    ).fetchone()
    if app is None:
        return None
    shareholders = await (
        await conn.execute(
            """
            SELECT s.*, d.provider, d.extraction
            FROM shareholders s LEFT JOIN documents d ON d.id = s.document_id
            WHERE s.application_id = %s ORDER BY s.position
            """,
            (app_id,),
        )
    ).fetchall()
    jobs = await (
        await conn.execute(
            "SELECT id, kind, status, attempts, last_error, locked_by, created_at, finished_at"
            " FROM jobs WHERE application_id = %s ORDER BY id",
            (app_id,),
        )
    ).fetchall()
    steps = await (
        await conn.execute(
            "SELECT job_id, attempt, step, outcome, detail, duration_ms, worker, at FROM robot_steps"
            " WHERE job_id = ANY(%s) ORDER BY id",
            ([j["id"] for j in jobs],),
        )
    ).fetchall()
    audit = await (
        await conn.execute(
            "SELECT id, at, actor, action, details FROM audit_events WHERE application_id = %s ORDER BY id",
            (app_id,),
        )
    ).fetchall()

    def document(s: dict[str, Any]) -> dict[str, Any] | None:
        ext = s["extraction"]
        if not ext:
            return None
        return {
            "id": s["document_id"],
            "provider": s["provider"],
            "overall_confidence": ext.get("overall_confidence"),
            "fields": list(ext.get("fields", {}).values()),
            "mrz": ext.get("mrz"),
            "warnings": ext.get("warnings", []),
        }

    return {
        "id": app["id"],
        "reference": app["reference"],
        "status": app["status"],
        "company": {
            "name_en": app["company_name_en"],
            "name_ar": app["company_name_ar"],
            "legal_form": app["legal_form"],
            "activities": [
                {"code": c, "name": ACTIVITIES[c].name if c in ACTIVITIES else c}
                for c in app["activities"]
            ],
            "capital": float(app["capital"]),
        },
        "contact_email": app["contact_email"],
        "shareholders": [
            {
                "id": s["id"],
                "position": s["position"],
                "full_name": s["full_name"],
                "nationality": s["nationality"],
                "passport_number": s["passport_number"],
                "date_of_birth": s["date_of_birth"],
                "passport_expiry": s["passport_expiry"],
                "share_percent": float(s["share_percent"]),
                "document": document(s),
            }
            for s in shareholders
        ],
        "rule_results": app["rule_results"],
        "decision_support": app["decision_support"],
        "erp": {
            "number": app["erp_number"],
            "entered_at": app["erp_entered_at"],
            "verified": app["erp_verified"],
        },
        "decision": (
            {
                "decision": app["decision"],
                "reason": app["decision_reason"],
                "decided_by": app["decided_by"],
                "decided_at": app["decided_at"],
            }
            if app["decision"]
            else None
        ),
        "last_error": app["last_error"],
        "jobs": [{**j, "steps": [s for s in steps if s["job_id"] == j["id"]]} for j in jobs],
        "audit": audit,
        "created_at": app["created_at"],
        "updated_at": app["updated_at"],
    }


async def list_jobs(conn: Conn, limit: int) -> dict[str, Any]:
    items = await (
        await conn.execute(
            """
            SELECT j.id, j.kind, j.status, j.attempts, j.application_id, a.reference, j.last_error,
                   j.locked_by, j.created_at, j.finished_at, j.run_after
            FROM jobs j JOIN applications a ON a.id = j.application_id
            ORDER BY j.id DESC LIMIT %s
            """,
            (limit,),
        )
    ).fetchall()
    stats = {s: 0 for s in ("queued", "running", "succeeded", "failed", "dead")}
    for r in await (
        await conn.execute("SELECT status, count(*) AS n FROM jobs GROUP BY status")
    ).fetchall():
        stats[r["status"]] = r["n"]
    return {"items": items, "stats": stats}
