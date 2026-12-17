"""Read models for the review workspace."""

import re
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
        tally = {"pass": 0, "warn": 0, "fail": 0}
        for rule in rules:
            tally[rule["severity"]] += 1
        items.append({**r, "worst_severity": _worst(rules), "rule_counts": tally})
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


# A worker that has not checked in for this long is shown as offline.
ONLINE_SECONDS = 20
# How much robot history the operations timeline shows, ending at the latest step.
TIMELINE_MINUTES = 12

# Robot steps that mean "something went wrong and the robot worked around it".
_RECOVERY = "(s.outcome = 'retry' OR s.step IN ('relogin', 'retry'))"


def _natural(name: str) -> list[tuple[int, int | str]]:
    """'robot-2' sorts before 'robot-10'."""
    return [(0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"(\d+)", name) if p]


async def overview(conn: Conn, days: int) -> dict[str, Any]:
    """Dashboard metrics for the last `days` calendar days (UTC), today included."""
    window = {"days": days}
    since = "date_trunc('day', now() AT TIME ZONE 'UTC') - make_interval(days => %(days)s - 1)"
    since_tz = f"(({since}) AT TIME ZONE 'UTC')"

    daily = await (
        await conn.execute(
            f"""
            WITH days AS (
                SELECT generate_series({since}, date_trunc('day', now() AT TIME ZONE 'UTC'),
                                       interval '1 day')::date AS day
            ),
            finished AS (
                SELECT (j.finished_at AT TIME ZONE 'UTC')::date AS day, j.status,
                       EXISTS (SELECT 1 FROM robot_steps s WHERE s.job_id = j.id AND {_RECOVERY})
                           AS recovered
                FROM jobs j
                WHERE j.finished_at >= {since_tz} AND j.status IN ('succeeded', 'failed', 'dead')
            )
            SELECT d.day,
                (SELECT count(*) FROM applications a
                  WHERE (a.created_at AT TIME ZONE 'UTC')::date = d.day) AS submitted,
                (SELECT count(*) FROM applications a
                  WHERE (a.erp_entered_at AT TIME ZONE 'UTC')::date = d.day) AS entered,
                (SELECT count(*) FROM applications a
                  WHERE (a.decided_at AT TIME ZONE 'UTC')::date = d.day AND a.decision = 'approve')
                  AS approved,
                (SELECT count(*) FROM applications a
                  WHERE (a.decided_at AT TIME ZONE 'UTC')::date = d.day AND a.decision = 'reject')
                  AS rejected,
                (SELECT count(*) FROM finished f
                  WHERE f.day = d.day AND f.status = 'succeeded' AND NOT f.recovered) AS jobs_clean,
                (SELECT count(*) FROM finished f
                  WHERE f.day = d.day AND f.status = 'succeeded' AND f.recovered) AS jobs_recovered,
                (SELECT count(*) FROM finished f
                  WHERE f.day = d.day AND f.status <> 'succeeded') AS jobs_failed
            FROM days d ORDER BY d.day
            """,
            window,
        )
    ).fetchall()

    kpis = await (
        await conn.execute(
            f"""
            SELECT
                (SELECT count(*) FROM applications WHERE created_at >= {since_tz}) AS submitted,
                (SELECT count(*) FROM applications WHERE status = 'in_review') AS awaiting_decision,
                (SELECT count(*) FROM applications
                  WHERE decided_at >= {since_tz} AND decision = 'approve') AS approved,
                (SELECT count(*) FROM applications
                  WHERE decided_at >= {since_tz} AND decision = 'reject') AS rejected,
                (SELECT percentile_cont(0.5) WITHIN GROUP (
                        ORDER BY extract(epoch FROM j.finished_at - j.created_at))
                   FROM jobs j WHERE j.kind = 'erp.register_application'
                    AND j.status = 'succeeded' AND j.finished_at >= {since_tz})
                  AS median_entry_seconds,
                (SELECT count(*) FROM jobs
                  WHERE finished_at >= {since_tz} AND status = 'succeeded') AS jobs_succeeded,
                (SELECT count(*) FROM jobs
                  WHERE finished_at >= {since_tz} AND status IN ('failed', 'dead')) AS jobs_failed,
                (SELECT count(*) FROM robot_steps s
                  WHERE s.at >= {since_tz} AND s.step = 'relogin') AS relogins,
                (SELECT count(*) FROM robot_steps s
                  WHERE s.at >= {since_tz} AND s.outcome = 'retry') AS retries,
                (SELECT count(*) FROM robot_steps s
                  WHERE s.at >= {since_tz} AND s.outcome = 'skipped') AS resumed,
                (SELECT count(*) FROM robot_steps s
                  WHERE s.at >= {since_tz} AND s.step IN ('read_back', 'verify') AND s.outcome = 'ok')
                  AS read_backs
            """,
            window,
        )
    ).fetchone()
    assert kpis is not None

    status_rows = await (
        await conn.execute("SELECT status, count(*) AS n FROM applications GROUP BY status")
    ).fetchall()

    rule_rows = await (
        await conn.execute(
            f"""
            SELECT r->>'category' AS category, r->>'severity' AS severity, count(*) AS n
            FROM applications a CROSS JOIN jsonb_array_elements(a.rule_results) r
            WHERE a.created_at >= {since_tz}
            GROUP BY 1, 2
            """,
            window,
        )
    ).fetchall()
    rules: dict[str, dict[str, int]] = {}
    for r in rule_rows:
        rules.setdefault(r["category"], {"pass": 0, "warn": 0, "fail": 0})[r["severity"]] = r["n"]

    top_issues = await (
        await conn.execute(
            f"""
            SELECT r->>'code' AS code, r->>'category' AS category,
                   max(r->>'severity') AS severity, count(*) AS n
            FROM applications a CROSS JOIN jsonb_array_elements(a.rule_results) r
            WHERE a.created_at >= {since_tz} AND r->>'severity' <> 'pass'
            GROUP BY 1, 2 ORDER BY n DESC, code LIMIT 6
            """,
            window,
        )
    ).fetchall()

    # Field confidence in 0.05-wide bins from 0.50 to 1.00; bin 0 holds everything below 0.50.
    bins = [0] * 11
    for r in await (
        await conn.execute(
            f"""
            SELECT least(width_bucket((f.value->>'confidence')::float, 0.5, 1.0, 10), 10) AS bin,
                   count(*) AS n
            FROM documents d CROSS JOIN jsonb_each(d.extraction->'fields') f
            WHERE d.created_at >= {since_tz} AND f.value->>'confidence' IS NOT NULL
            GROUP BY 1
            """,
            window,
        )
    ).fetchall():
        bins[r["bin"]] += r["n"]
    documents = await (
        await conn.execute(
            f"""
            SELECT count(*) AS documents,
                   avg((extraction->>'overall_confidence')::float) AS mean_confidence,
                   count(*) FILTER (WHERE (extraction->'mrz'->>'valid')::boolean) AS mrz_valid
            FROM documents WHERE created_at >= {since_tz}
            """,
            window,
        )
    ).fetchone()

    activity = await (
        await conn.execute(
            """
            SELECT * FROM (
                SELECT DISTINCT ON (e.application_id)
                       e.id, e.at, e.actor, e.action, e.details, e.application_id, a.reference,
                       a.company_name_en
                FROM audit_events e LEFT JOIN applications a ON a.id = e.application_id
                WHERE e.action IN ('application.submitted', 'erp.record_verified', 'registrar.decision',
                                   'erp.decision_recorded', 'erp.job_failed',
                                   'erp.existing_record_reused')
                ORDER BY e.application_id, e.id DESC
            ) latest
            ORDER BY id DESC LIMIT 8
            """
        )
    ).fetchall()

    return {
        "days": days,
        "daily": daily,
        "kpis": kpis,
        "status_counts": {r["status"]: r["n"] for r in status_rows},
        "rules": rules,
        "top_issues": top_issues,
        "ocr": {
            "bins": bins,
            "documents": documents["documents"] if documents else 0,
            "mean_confidence": documents["mean_confidence"] if documents else None,
            "mrz_valid": documents["mrz_valid"] if documents else 0,
        },
        "activity": activity,
    }


async def robots(conn: Conn) -> dict[str, Any]:
    """Live state of the robot pool: who is up, what each worker is doing, recent steps."""
    registered = {
        r["worker"]: r
        for r in await (
            await conn.execute(
                "SELECT worker, heartbeat_at, job_id, frame IS NOT NULL AS has_frame, frame_step,"
                " frame_at, now() - heartbeat_at < make_interval(secs => %s) AS online"
                " FROM robot_workers",
                (ONLINE_SECONDS,),
            )
        ).fetchall()
    }
    last_job = {
        r["worker"]: r["job_id"]
        for r in await (
            await conn.execute(
                "SELECT DISTINCT ON (worker) worker, job_id FROM robot_steps ORDER BY worker, id DESC"
            )
        ).fetchall()
    }
    totals = {
        r["worker"]: r
        for r in await (
            await conn.execute(
                f"""
                SELECT s.worker, count(DISTINCT s.job_id) AS jobs, count(*) AS steps,
                       count(*) FILTER (WHERE {_RECOVERY}) AS recoveries,
                       count(*) FILTER (WHERE s.step = 'relogin') AS relogins,
                       max(s.at) AS last_step_at
                FROM robot_steps s WHERE s.at > now() - interval '24 hours'
                GROUP BY s.worker
                """
            )
        ).fetchall()
    }
    names = sorted(registered.keys() | last_job.keys(), key=_natural)

    current = {n: (registered.get(n) or {}).get("job_id") or last_job.get(n) for n in names}
    end_row = await (await conn.execute("SELECT max(at) AS end_at FROM robot_steps")).fetchone()
    end_at = end_row["end_at"] if end_row else None
    lanes: list[dict[str, Any]] = []
    if end_at is not None:
        lanes = await (
            await conn.execute(
                "SELECT s.id, s.worker, s.job_id, s.attempt, s.step, s.outcome, s.duration_ms, s.at"
                " FROM robot_steps s WHERE s.at > %s - make_interval(mins => %s)"
                " ORDER BY s.id LIMIT 2000",
                (end_at, TIMELINE_MINUTES),
            )
        ).fetchall()

    job_ids = {j for j in current.values() if j} | {s["job_id"] for s in lanes}
    jobs = {
        j["id"]: j
        for j in await (
            await conn.execute(
                "SELECT j.id, j.kind, j.status, j.attempts, j.application_id, a.reference,"
                " a.company_name_en, j.created_at, j.finished_at"
                " FROM jobs j JOIN applications a ON a.id = j.application_id WHERE j.id = ANY(%s)",
                (list(job_ids),),
            )
        ).fetchall()
    }
    current_ids = [j for j in current.values() if j]
    steps = await (
        await conn.execute(
            "SELECT job_id, attempt, step, outcome, detail, duration_ms, worker, at"
            " FROM robot_steps WHERE job_id = ANY(%s) ORDER BY id",
            (current_ids,),
        )
    ).fetchall()

    workers = []
    for name in names:
        reg = registered.get(name)
        job_id = current[name]
        job = jobs.get(job_id) if job_id else None
        stat = totals.get(name)
        workers.append(
            {
                "name": name,
                "online": bool(reg and reg["online"]),
                "busy": bool(reg and reg["job_id"] and reg["online"]),
                "heartbeat_at": reg["heartbeat_at"] if reg else None,
                "frame_at": reg["frame_at"] if reg and reg["has_frame"] else None,
                "frame_step": reg["frame_step"] if reg else None,
                "job": job,
                "steps": [s for s in steps if s["job_id"] == job_id and s["worker"] == name],
                "stats": {
                    "jobs": stat["jobs"] if stat else 0,
                    "steps": stat["steps"] if stat else 0,
                    "recoveries": stat["recoveries"] if stat else 0,
                    "relogins": stat["relogins"] if stat else 0,
                    "last_step_at": stat["last_step_at"] if stat else None,
                },
            }
        )

    job_stats = {s: 0 for s in ("queued", "running", "succeeded", "failed", "dead")}
    for r in await (
        await conn.execute("SELECT status, count(*) AS n FROM jobs GROUP BY status")
    ).fetchall():
        job_stats[r["status"]] = r["n"]

    return {
        "workers": workers,
        "timeline": {
            "end": end_at,
            "minutes": TIMELINE_MINUTES,
            "steps": lanes,
            "jobs": {
                str(j["id"]): {
                    "reference": j["reference"],
                    "kind": j["kind"],
                    "status": j["status"],
                    "application_id": j["application_id"],
                }
                for j in jobs.values()
            },
        },
        "stats": job_stats,
    }


async def robot_frame(conn: Conn, worker: str) -> bytes | None:
    row = await (
        await conn.execute("SELECT frame FROM robot_workers WHERE worker = %s", (worker,))
    ).fetchone()
    return bytes(row["frame"]) if row and row["frame"] is not None else None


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
