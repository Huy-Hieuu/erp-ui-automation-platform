"""Robot flows as resumable, idempotent state machines.

The core primitive is `ensure`: LOOK whether the effect already exists, ACT only if it does not,
and after any ambiguous outcome (timeout, lost session) LOOK again before acting again.
Together with per-job checkpoints this makes every flow safe to run twice, crash halfway or be
retried by another worker without creating duplicate ERP records.

register_application:
    start -> find_existing -> (create) -> read_back -> (correct) -> company_verified
          -> shareholders (ensure each) -> verify -> done
record_decision:
    find_record -> set_status (ensure) -> verify -> done
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from robots import mapping, screens
from robots.context import JobContext
from robots.erp import ErpClient, ErpRecord
from robots.errors import (
    DuplicateRecords,
    ErpBusy,
    ErpTimeout,
    SessionExpired,
    VerificationFailed,
)

log = logging.getLogger("robots.flows")

AMBIGUOUS = (ErpTimeout, SessionExpired)


class Robot:
    def __init__(
        self,
        erp: ErpClient,
        ctx: JobContext,
        *,
        settle_seconds: float = 1.5,
        ensure_attempts: int = 3,
    ) -> None:
        self.erp = erp
        self.ctx = ctx
        self.settle_seconds = settle_seconds
        self.ensure_attempts = ensure_attempts

    async def step[T](self, name: str, fn: Callable[[], Awaitable[T]], detail: str = "") -> T:
        relogins = self.erp.relogins
        try:
            return await self.ctx.step(name, fn, detail)
        finally:
            if self.erp.relogins > relogins:
                await self.ctx.trace("relogin", "ok", "session had expired, signed in again")
            await self._publish_frame(name)

    async def _publish_frame(self, step: str) -> None:
        # The live view is cosmetic: a lost frame must never fail or mask a job outcome.
        try:
            await self.ctx.save_frame(step, await self.erp.frame())
        except Exception as exc:
            log.warning("could not publish robot frame: %s", type(exc).__name__)

    async def ensure[T](
        self,
        name: str,
        look: Callable[[], Awaitable[T | None]],
        act: Callable[[], Awaitable[Any]],
        *,
        looked: bool = False,
    ) -> T:
        """Make an effect exist exactly once. Returns what `look` (or `act`) found or produced."""
        for attempt in range(self.ensure_attempts + 1):
            if not looked:
                found = await self.step(f"{name}:check", look)
                if found is not None:
                    return found
            looked = False
            if attempt == self.ensure_attempts:
                break
            try:
                produced = await self.step(name, act)
                if produced is not None:
                    return produced
            except AMBIGUOUS:
                # The write may have landed. Give the ERP a moment, then look before writing again.
                await asyncio.sleep(self.settle_seconds)
            except ErpBusy:
                await asyncio.sleep(self.settle_seconds * (attempt + 1))
        raise ErpBusy(f"{name}: effect still missing after {self.ensure_attempts} attempts")


async def register_application(robot: Robot) -> None:
    ctx, erp = robot.ctx, robot.erp
    app = await ctx.load_application()
    await ctx.update_application(status="erp_entering", last_error=None)
    company_values = mapping.company_form_values(app)

    _state, data = await ctx.checkpoint()
    erp_id: int | None = data.get("erp_id")

    async def find_existing() -> int | None:
        matches = await erp.find_by_reference(app.reference)
        if len(matches) > 1:
            raise DuplicateRecords(f"{len(matches)} ERP records carry reference {app.reference}")
        return matches[0].erp_id if matches else None

    if erp_id is None:
        erp_id = await robot.step("find_existing", find_existing)
        if erp_id is not None:
            await ctx.trace(
                "create", "skipped", "record with this reference already exists, resuming"
            )
            await ctx.update_application(
                action="erp.existing_record_reused", details={"erp_id": erp_id}
            )
        else:
            erp_id = await robot.ensure(
                "create",
                find_existing,
                lambda: erp.create_registration(company_values),
                looked=True,
            )
        await ctx.save_checkpoint("created", {"erp_id": erp_id})
    else:
        await ctx.trace("find_existing", "skipped", f"resuming from checkpoint (record {erp_id})")

    record = await robot.step("read_back", lambda: erp.read_registration(erp_id))
    await ctx.update_application(
        action="erp.record_entered",
        details={"erp_number": record.erp_number},
        erp_number=record.erp_number,
        erp_entered_at=datetime.now(UTC),
    )

    if mismatches := mapping.company_mismatches(app, record.fields):
        await robot.step(
            "correct",
            lambda: erp.update_registration(erp_id, company_values),
            detail="re-entered: " + ", ".join(mismatches),
        )
        record = await robot.step("read_back", lambda: erp.read_registration(erp_id))
        if mismatches := mapping.company_mismatches(app, record.fields):
            raise VerificationFailed(
                "ERP still shows different values for: " + ", ".join(mismatches)
            )
    await ctx.save_checkpoint("company_verified", {"erp_id": erp_id})

    present = {mapping.shareholder_key(row) for row in record.shareholders}
    for position, sh in enumerate(app.shareholders, start=1):
        if sh.passport_number.upper() in present:
            continue

        async def look_shareholder(
            passport: str = sh.passport_number.upper(),
        ) -> dict[str, str] | None:
            current = await erp.read_registration(erp_id)
            return next(
                (r for r in current.shareholders if mapping.shareholder_key(r) == passport), None
            )

        await robot.ensure(
            f"shareholder_{position}",
            look_shareholder,
            lambda sh=sh: erp.add_shareholder(erp_id, mapping.shareholder_form_values(sh)),
            looked=True,
        )

    record = await robot.step("verify", lambda: erp.read_registration(erp_id))
    problems = _verify(app, record)
    if problems:
        raise VerificationFailed("; ".join(problems))
    await ctx.save_checkpoint("verified", {"erp_id": erp_id})
    checked = len(company_values) + 5 * len(app.shareholders)
    await ctx.update_application(
        action="erp.record_verified",
        details={
            "erp_number": record.erp_number,
            "fields_checked": checked,
            "relogins": erp.relogins,
        },
        status="in_review",
        erp_verified=True,
    )
    log.info("registration verified", extra={"job_id": ctx.job.id, "erp_number": record.erp_number})


def _verify(app: mapping.ApplicationData, record: ErpRecord) -> list[str]:
    problems = [
        f"company field differs: {label}"
        for label in mapping.company_mismatches(app, record.fields)
    ]
    rows = {mapping.shareholder_key(r): r for r in record.shareholders}
    if len(record.shareholders) != len(app.shareholders):
        problems.append(
            f"ERP shows {len(record.shareholders)} shareholders, expected {len(app.shareholders)}"
        )
    for position, sh in enumerate(app.shareholders, start=1):
        row = rows.get(sh.passport_number.upper())
        if row is None:
            problems.append(f"shareholder {position} missing")
        elif diff := mapping.shareholder_mismatches(sh, row):
            problems.append(f"shareholder {position} differs: {', '.join(diff)}")
    return problems


async def record_decision(robot: Robot) -> None:
    ctx, erp = robot.ctx, robot.erp
    app = await ctx.load_application()
    if app.decision not in mapping.ERP_DECISION_STATUS:
        raise VerificationFailed("application has no registrar decision to record")
    target = mapping.ERP_DECISION_STATUS[app.decision]
    remarks = app.decision_reason or ""

    async def locate() -> int:
        matches = await erp.find_by_reference(app.reference)
        if len(matches) != 1:
            raise DuplicateRecords(
                f"expected exactly one ERP record for {app.reference}, found {len(matches)}"
            )
        return matches[0].erp_id

    erp_id = await robot.step("find_existing", locate)

    async def look() -> ErpRecord | None:
        current = await erp.read_registration(erp_id)
        return current if current.fields.get(screens.STATUS) == target else None

    await robot.ensure("set_status", look, lambda: erp.set_status(erp_id, target, remarks))
    record = await robot.step("verify", lambda: erp.read_registration(erp_id))
    if record.fields.get(screens.STATUS) != target or " ".join(
        record.fields.get(screens.REMARKS, "").split()
    ) != " ".join(remarks.split()):
        raise VerificationFailed("ERP status or remarks differ from the registrar decision")
    await ctx.update_application(
        action="erp.decision_recorded",
        details={"erp_number": record.erp_number, "erp_status": target},
        status="approved" if app.decision == "approve" else "rejected",
    )


FLOWS: dict[str, Callable[[Robot], Awaitable[None]]] = {
    "erp.register_application": register_application,
    "erp.record_decision": record_decision,
}
