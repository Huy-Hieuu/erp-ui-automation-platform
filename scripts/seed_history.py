"""Back-fill two weeks of synthetic history so the dashboards have something to show.

Every person, passport and company here is generated. Passports are rendered with the sample
generator, lightly degraded like real phone scans and read by the real document AI, and every
application goes through the real rules engine and the deterministic decision-support model.
Only the robot runs are reconstructed (with realistic retries and re-logins) instead of replayed,
and the matching records are imported into the mock ERP through its test hook so that ERP numbers
line up on both sides.

Run against the compose stack: `make demo` does it first. Running it twice is a no-op.
"""

import asyncio
import io
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
from PIL import Image, ImageEnhance, ImageFilter
from psycopg.types.json import Jsonb

import docai
import llm
from api import service
from api.rules import ShareholderIn, evaluate
from api.schemas import ApplicationSubmission
from core.config import get_settings
from core.db import Conn, connect
from docai.samples.generate import Specimen, mrz_lines, render

DAYS = 14
WORKERS = [f"robot-{n}" for n in range(1, 5)]
REGISTRAR = "registrar.demo"

GIVEN = [
    "AMIRA", "YOUSSEF", "SOFIA", "OMAR", "LENA", "TARIQ", "MAYA", "KARIM", "INES", "DANIEL",
    "NADIA", "RAFAEL", "HANA", "ELIAS", "SARA", "IBRAHIM", "MEI", "LUCA", "AISHA", "JONAS",
    "LAYLA", "MATEO", "NOOR", "VIKRAM", "CLARA", "SAMIR", "PRIYA", "HUGO", "ZARA", "ADRIAN",
]  # fmt: skip
SURNAMES = [
    "HADDAD", "NAKAMURA", "OKAFOR", "LINDQVIST", "MORENO", "RAHMAN", "PETROV", "SANTOS", "KHALIL",
    "VOGEL", "BENALI", "ASANTE", "FERREIRA", "IVANOVA", "MENDES", "SAYED", "BRANDT", "OSEI",
    "QURESHI", "LAURENT", "TAN", "ROSSI", "NAZARI", "DUBOIS", "MWANGI",
]  # fmt: skip
PLACES = ["NEW HARBOR", "CASTELMAR", "PORT VALE", "AMBERFORD", "LUMEN BAY", "WESTMERE", "ORLA"]

STEMS = [
    ("Amber Coast", "أمبر كوست"), ("Silver Reef", "سيلفر ريف"), ("Cedar Point", "سيدار بوينت"),
    ("North Gate", "نورث جيت"), ("Blue Lantern", "بلو لانترن"), ("Green Valley", "جرين فالي"),
    ("Copper Hill", "كوبر هيل"), ("Harbor Line", "هاربر لاين"), ("Sandstone", "ساندستون"),
    ("Palm Grove", "بالم جروف"), ("Iron Bridge", "آيرون بريدج"), ("Bright Path", "برايت باث"),
    ("Desert Rose", "ديزرت روز"), ("Crystal Bay", "كريستال باي"), ("Atlas Peak", "أطلس بيك"),
    ("Sapphire Sky", "سافاير سكاي"), ("Old Port", "أولد بورت"), ("Golden Thread", "جولدن ثريد"),
    ("Riverstone", "ريفرستون"), ("Cobalt Wave", "كوبالت ويف"), ("Willow Park", "ويلو بارك"),
    ("Summit Arc", "سميت آرك"), ("Horizon Field", "هورايزن فيلد"), ("Marble Arch", "ماربل آرتش"),
    ("Juniper", "جونيبر"), ("Saffron Street", "سافرون ستريت"), ("Pearl Dock", "بيرل دوك"),
    ("Lighthouse", "لايتهاوس"), ("Quiet Harbor", "كوايت هاربر"), ("Red Canyon", "ريد كانيون"),
    ("Starling", "ستارلينج"), ("Westwind", "ويستويند"), ("Granite Peak", "جرانيت بيك"),
    ("Ocean Crest", "أوشن كرست"), ("Maple Court", "مابل كورت"), ("Falcon Ridge", "فالكون ريدج"),
]  # fmt: skip


@dataclass(frozen=True)
class Sector:
    en: str
    ar: str
    activities: tuple[str, ...]
    capital: tuple[int, int]
    weight: int


SECTORS = [
    Sector("Logistics", "للخدمات اللوجستية", ("5229", "5210"), (150_000, 600_000), 6),
    Sector("General Trading", "للتجارة العامة", ("4711",), (100_000, 400_000), 7),
    Sector("Trading", "للتجارة", ("4630", "4719"), (120_000, 350_000), 4),
    Sector("Technologies", "للتقنية", ("6201", "6311"), (80_000, 300_000), 6),
    Sector("Consulting", "للاستشارات", ("7020",), (50_000, 150_000), 6),
    Sector("Consulting", "للاستشارات", ("7020", "7310"), (60_000, 180_000), 3),
    Sector("Restaurant", "مطعم", ("5610",), (60_000, 200_000), 4),
    Sector("Cafe", "مقهى", ("5610",), (50_000, 120_000), 2),
    Sector("Shipping", "للشحن", ("5229",), (200_000, 500_000), 3),
    Sector("Services", "للخدمات", ("8549",), (90_000, 160_000), 1),
    Sector("Services", "للخدمات", ("8610",), (300_000, 800_000), 1),
    Sector("Exchange", "للصرافة", ("6419",), (500_000, 2_500_000), 1),
]


@dataclass
class Person:
    spec: Specimen
    image: bytes = b""
    content_type: str = "image/png"
    extraction: dict[str, Any] = field(default_factory=dict)

    @property
    def full_name(self) -> str:
        return f"{self.spec.given_names} {self.spec.surname}"


def _people(rng: random.Random, anchor: date) -> list[Person]:
    people = []
    used: set[str] = set()
    for i in range(36):
        state = rng.choice(["UTO", "UTO", "ZZE", "ZZM"])
        number = {
            "UTO": lambda: f"X{rng.randint(1_000_000, 9_999_999)}",
            "ZZE": lambda: f"ZE{rng.randint(1_000_000, 9_999_999)}",
            "ZZM": lambda: f"M{rng.randint(10_000_000, 99_999_999)}",
        }[state]
        given = " ".join(rng.sample(GIVEN, 2)) if rng.random() < 0.6 else rng.choice(GIVEN)
        surname = rng.choice(SURNAMES)
        while f"{given} {surname}" in used:
            surname = rng.choice(SURNAMES)
        used.add(f"{given} {surname}")
        roll = rng.random()
        if i in (7, 23):  # two passports that run out during the two weeks
            expiry = anchor + timedelta(days=rng.randint(20, 80))
        elif roll < 0.03:
            expiry = anchor - timedelta(days=rng.randint(10, 200))
        else:
            expiry = anchor + timedelta(days=rng.randint(400, 3400))
        dob = (
            date(rng.randint(2009, 2011), rng.randint(1, 12), rng.randint(1, 28))
            if i == 31
            else date(rng.randint(1962, 2001), rng.randint(1, 12), rng.randint(1, 28))
        )
        spec = _specimen(i, state, number(), given, surname, dob, expiry, rng)
        # Tesseract tends to drop a trailing '0' at the right edge of the MRZ, which fails the
        # composite check. Keep that to a single person so the history has a realistic few.
        while i != 5 and mrz_lines(spec)[1][-1] == "0":
            spec = _specimen(i, state, number(), given, surname, dob, expiry, rng)
        people.append(Person(spec))
    return people


def _specimen(
    i: int,
    state: str,
    number: str,
    given: str,
    surname: str,
    dob: date,
    expiry: date,
    rng: random.Random,
) -> Specimen:
    return Specimen(
        file=f"history_{i:02d}.png",
        scenario="history",
        issuing_country=state,
        surname=surname,
        given_names=given,
        passport_number=number,
        nationality=state,
        date_of_birth=dob,
        sex=rng.choice("MF"),
        expiry_date=expiry,
        place_of_birth=rng.choice(PLACES),
        validity_years=5 if dob.year > 2005 else 10,
    )


def _scan(spec: Specimen, seed: int) -> tuple[bytes, str]:
    """Render a passport page and degrade it like a phone photo of the data page."""
    rng = random.Random(seed)
    image = render(spec, seed)
    if rng.random() < 0.6:
        out = io.BytesIO()
        image.save(out, "PNG", optimize=True)
        return out.getvalue(), "image/png"
    image = image.rotate(
        rng.uniform(-0.5, 0.5), resample=Image.Resampling.BICUBIC, fillcolor=(236, 236, 232)
    )
    image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0.2, 0.6)))
    image = ImageEnhance.Brightness(image).enhance(rng.uniform(0.86, 1.06))
    image = ImageEnhance.Contrast(image).enhance(rng.uniform(0.8, 1.0))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=rng.randint(55, 85))
    return out.getvalue(), "image/jpeg"


def _read(job: tuple[Specimen, int]) -> tuple[bytes, str, dict[str, Any]]:
    spec, seed = job
    image, content_type = _scan(spec, seed)
    return image, content_type, docai.read_passport(image).model_dump()


@dataclass
class Clock:
    """Hands out increasing timestamps for one robot run."""

    at: datetime

    def advance(self, rng: random.Random, low: int, high: int) -> tuple[datetime, int]:
        ms = rng.randint(low, high)
        self.at += timedelta(milliseconds=ms)
        return self.at, ms


Step = tuple[str, str, str, int, datetime, int]  # step, outcome, detail, duration_ms, at, attempt


def _register_run(
    rng: random.Random, start: datetime, shareholders: int, erp_id: int
) -> tuple[list[Step], int]:
    """A plausible register_application trace. Returns (steps, attempts)."""
    clock = Clock(start)
    steps: list[Step] = []
    attempt = 1

    def add(step: str, outcome: str = "ok", detail: str = "", low: int = 500, high: int = 1400):
        at, ms = clock.advance(rng, low, high)
        steps.append((step, outcome, detail, ms, at, attempt))

    def maybe_relogin() -> None:
        if rng.random() < 0.08:
            steps.append(
                ("relogin", "ok", "session had expired, signed in again", 0, clock.at, attempt)
            )

    add("find_existing", low=600, high=1500)
    maybe_relogin()
    roll = rng.random()
    if roll < 0.06:
        add("create", "retry", "ErpTimeout: no response after 'Save'", 8000, 8100)
        add("create:check", low=700, high=1300)
    elif roll < 0.16:
        add(
            "create",
            "retry",
            "ErpBusy: System Error: The system is busy. Please try again later. (ERR-5003: resource locked)",
            300,
            900,
        )
        add("create", low=1200, high=2600)
    else:
        add("create", low=1200, high=2600)
    if rng.random() < 0.05:
        add(
            "read_back",
            "retry",
            "ErpBusy: System Error: The system is busy. Please try again later. (ERR-5003: resource locked)",
            300,
            800,
        )
        clock.advance(rng, 2000, 2100)
        steps.append(("retry", "retry", "attempt 1 failed, retrying in 2s", 0, clock.at, attempt))
        attempt = 2
        clock.advance(rng, 1500, 4000)
        add("find_existing", "skipped", f"resuming from checkpoint (record {erp_id})", 0, 0)
    add("read_back", low=500, high=1100)
    maybe_relogin()
    for position in range(1, shareholders + 1):
        if rng.random() < 0.06:
            add(
                f"shareholder_{position}",
                "retry",
                "SessionExpired: session lost while submitting the shareholder form",
                400,
                900,
            )
            steps.append(
                ("relogin", "ok", "session had expired, signed in again", 0, clock.at, attempt)
            )
            add(f"shareholder_{position}:check", low=500, high=1000)
        add(f"shareholder_{position}", low=900, high=1900)
    add("verify", low=500, high=1000)
    return steps, attempt


def _decision_run(rng: random.Random, start: datetime) -> list[Step]:
    clock = Clock(start)
    steps: list[Step] = []
    for step, low, high in (
        ("find_existing", 600, 1400),
        ("set_status:check", 500, 1000),
        ("set_status", 900, 1800),
        ("verify", 500, 1000),
    ):
        at, ms = clock.advance(rng, low, high)
        steps.append((step, "ok", "", ms, at, 1))
    return steps


def _business_time(rng: random.Random, day: date) -> datetime:
    minutes = int(rng.triangular(5 * 60, 16 * 60, 9 * 60))
    return datetime.combine(day, time(), UTC) + timedelta(
        minutes=minutes, seconds=rng.randint(0, 59)
    )


@dataclass
class Draft:
    reference: str
    submitted_at: datetime
    sub: ApplicationSubmission
    people: list[Person]
    rules: list[dict[str, Any]]
    support: dict[str, Any]
    worst: str
    erp_invalid: bool


async def _draft(
    rng: random.Random, people: list[Person], at: datetime, registered: list, erp_invalid: bool
) -> Draft:
    stem_en, stem_ar = rng.choice(STEMS)
    sector = rng.choices(SECTORS, weights=[s.weight for s in SECTORS])[0]
    sole = rng.random() < 0.07
    suffix_en, suffix_ar = ("", "") if sole else (" LLC", " ذ.م.م")
    name_en = f"{stem_en} {sector.en}{suffix_en}"
    if erp_invalid:
        name_en = f"{stem_en} {sector.en}{suffix_en}!"
    count = 1 if sole else rng.choices([1, 2, 3, 4], weights=[3, 5, 3, 1])[0]
    holders = rng.sample(people, count)
    shares = _split(rng, count)
    capital = rng.randrange(sector.capital[0], sector.capital[1] + 1, 10_000)
    domain = stem_en.lower().replace(" ", "-")
    sub = ApplicationSubmission.model_validate(
        {
            "company_name_en": name_en,
            "company_name_ar": f"{stem_ar} {sector.ar}{suffix_ar}",
            "legal_form": "SOLE" if sole else "LLC",
            "activities": list(sector.activities),
            "capital": capital,
            "contact_email": f"founders@{domain}.example",
            "shareholders": [
                {
                    "full_name": p.full_name,
                    "nationality": p.spec.nationality,
                    "passport_number": p.spec.passport_number,
                    "date_of_birth": p.spec.date_of_birth.isoformat(),
                    "passport_expiry": p.spec.expiry_date.isoformat(),
                    "share_percent": str(share),
                }
                for p, share in zip(holders, shares, strict=True)
            ],
        }
    )
    today = at.date()
    docs = {UUID(int=i + 1): p.extraction for i, p in enumerate(holders)}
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
                document=p.extraction,
            )
            for s, p in zip(sub.shareholders, holders, strict=True)
        ],
        registered=registered,
        today=today,
    )
    with_docs = sub.model_copy(
        update={
            "shareholders": [
                s.model_copy(update={"document_id": doc_id})
                for s, doc_id in zip(sub.shareholders, docs, strict=True)
            ]
        }
    )
    support = await llm.assess(
        service.decision_input(with_docs, docs, rules, today), provider=llm.FakeProvider()
    )
    severities = {r.severity for r in rules}
    worst = "fail" if "fail" in severities else "warn" if "warn" in severities else "pass"
    return Draft(
        reference=service.new_reference(),
        submitted_at=at,
        sub=sub,
        people=holders,
        rules=[r.model_dump() for r in rules],
        support=support.model_dump(),
        worst=worst,
        erp_invalid=erp_invalid,
    )


def _split(rng: random.Random, count: int) -> list[Decimal]:
    if count == 1:
        return [Decimal(100)]
    cuts = sorted(rng.sample(range(10, 91, 5), count - 1))
    parts = [b - a for a, b in zip([0, *cuts], [*cuts, 100], strict=True)]
    if any(p < 5 for p in parts):
        parts = [100 // count] * (count - 1) + [100 - (100 // count) * (count - 1)]
    return [Decimal(p) for p in parts]


async def _audit(
    conn: Conn, at: datetime, actor: str, action: str, app_id: UUID, details: dict
) -> None:
    await conn.execute(
        "INSERT INTO audit_events (at, actor, action, application_id, details)"
        " VALUES (%s, %s, %s, %s, %s)",
        (at, actor, action, app_id, Jsonb(details)),
    )


async def _job(
    conn: Conn,
    kind: str,
    app_id: UUID,
    key: str,
    status: str,
    attempts: int,
    created: datetime,
    finished: datetime,
    error: str | None,
    worker: str,
    steps: list[Step],
) -> int:
    row = await (
        await conn.execute(
            "INSERT INTO jobs (kind, application_id, idempotency_key, status, attempts, run_after,"
            " last_error, created_at, updated_at, finished_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (kind, app_id, key, status, attempts, created, error, created, finished, finished),
        )
    ).fetchone()
    assert row is not None
    for step, outcome, detail, ms, at, attempt in steps:
        await conn.execute(
            "INSERT INTO robot_steps (job_id, attempt, worker, step, outcome, detail, duration_ms, at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (row["id"], attempt, worker, step, outcome, detail, ms, at),
        )
    return row["id"]


DECISION_REASONS = {
    "approve": [
        "All checks passed.",
        "Documents verified against the passports.",
        "Approved after document review.",
        "Activities and capital in order.",
    ],
    "reject_info": [
        "Applicant did not answer the information request within 5 working days.",
        "Passport scan could not be verified; please re-apply with a clear copy.",
    ],
}


async def seed(erp_url: str) -> None:
    rng = random.Random(20261217)
    now = datetime.now(UTC)
    today = now.date()
    async with await connect() as conn:
        older = await (
            await conn.execute(
                "SELECT count(*) AS n FROM applications WHERE created_at < now() - interval '1 day'"
            )
        ).fetchone()
        if older and older["n"] > 0:
            print("   history already present, skipping")
            return
        registered = await service.registered_names(conn)

    people = _people(rng, today - timedelta(days=DAYS))
    print(f"   reading {len(people)} synthetic passports with document AI")
    with ProcessPoolExecutor(max_workers=4) as pool:
        for person, (image, content_type, extraction) in zip(
            people,
            pool.map(_read, [(p.spec, 7000 + i) for i, p in enumerate(people)]),
            strict=True,
        ):
            person.image, person.content_type, person.extraction = image, content_type, extraction

    drafts: list[Draft] = []
    for offset in range(DAYS, 0, -1):
        day = today - timedelta(days=offset)
        volume = rng.randint(1, 3) if day.weekday() >= 5 else rng.randint(4, 9)
        for i in range(volume):
            at = _business_time(rng, day)
            # One ERP validation failure last week and one this week keep the failure path visible.
            invalid = offset in (9, 2) and i == 0
            drafts.append(await _draft(rng, people, at, registered, invalid))
    drafts.sort(key=lambda d: d.submitted_at)

    plans = [_plan(rng, d, now) for d in drafts]
    erp_records = [p["erp"] for p in plans if p["erp"]]
    imported = (
        httpx.post(f"{erp_url}/__test/import", json=erp_records, timeout=60)
        .raise_for_status()
        .json()
    )
    erp_numbers = {r["external_ref"]: r["erp_number"] for r in imported}

    async with await connect() as conn, conn.transaction():
        for draft, plan in zip(drafts, plans, strict=True):
            await _insert(conn, rng, draft, plan, erp_numbers.get(draft.reference))
    decided = sum(1 for p in plans if p["decision"])
    print(f"   {len(drafts)} applications over {DAYS} days, {decided} decided")


def _plan(rng: random.Random, d: Draft, now: datetime) -> dict[str, Any]:
    """Decide what happened to one application: robot entry, registrar decision, write-back."""
    worker = rng.choice(WORKERS)
    claim = d.submitted_at + timedelta(seconds=rng.uniform(1.5, 30))
    erp_id = rng.randint(1, 999)
    if d.erp_invalid:
        steps: list[Step] = [
            ("find_existing", "ok", "", 900, claim + timedelta(milliseconds=900), 1),
            (
                "create",
                "error",
                "ERP validation: Company Name (English) contains invalid characters.",
                1700,
                claim + timedelta(milliseconds=2600),
                1,
            ),
        ]
        return {"worker": worker, "steps": steps, "attempts": 1, "erp": None, "decision": None}

    steps, attempts = _register_run(rng, claim, len(d.people), erp_id)
    entered = steps[-1][4]
    age = now - d.submitted_at
    decision: dict[str, Any] | None = None
    if age > timedelta(hours=30) or (age > timedelta(hours=6) and rng.random() < 0.4):
        if d.worst == "fail":
            kind = "reject"
            first = next(r for r in d.rules if r["severity"] == "fail")
            reason = first["message"]
        elif d.support["recommendation"] == "request_info" and rng.random() < 0.3:
            kind, reason = "reject", rng.choice(DECISION_REASONS["reject_info"])
        else:
            kind, reason = "approve", rng.choice(DECISION_REASONS["approve"])
        at = entered + timedelta(hours=rng.uniform(1.5, 26))
        if at > now - timedelta(minutes=20):
            at = now - timedelta(minutes=rng.randint(20, 90))
        decision = {
            "kind": kind,
            "reason": reason,
            "at": at,
            "worker": rng.choice(WORKERS),
            "steps": _decision_run(rng, at + timedelta(seconds=rng.uniform(1, 12))),
        }
    erp_status = (
        {"approve": "Approved", "reject": "Rejected"}[decision["kind"]] if decision else "Pending"
    )
    erp = {
        "external_ref": d.reference,
        "name_en": d.sub.company_name_en,
        "name_ar": d.sub.company_name_ar,
        "legal_form": d.sub.legal_form,
        "activity_codes": d.sub.activities,
        "capital": f"{d.sub.capital:.2f}",
        "status": erp_status,
        "remarks": decision["reason"] if decision else "",
        "at": entered.isoformat(),
        "shareholders": [
            {
                "full_name": s.full_name,
                "nationality": s.nationality,
                "passport_no": s.passport_number,
                "date_of_birth": s.date_of_birth.isoformat(),
                "share_pct": f"{s.share_percent:.2f}",
            }
            for s in d.sub.shareholders
        ],
    }
    return {
        "worker": worker,
        "steps": steps,
        "attempts": attempts,
        "erp": erp,
        "decision": decision,
    }


async def _insert(
    conn: Conn, rng: random.Random, d: Draft, plan: dict[str, Any], erp_number: str | None
) -> None:
    sub, at = d.sub, d.submitted_at
    steps: list[Step] = plan["steps"]
    decision = plan["decision"]
    entered = steps[-1][4]
    if d.erp_invalid:
        status, error = "erp_failed", steps[-1][2]
    elif decision:
        status, error = ("approved" if decision["kind"] == "approve" else "rejected"), None
    else:
        status, error = "in_review", None
    read_back = next((s[4] for s in steps if s[0] == "read_back" and s[1] == "ok"), entered)
    last = decision["steps"][-1][4] if decision else entered

    row = await (
        await conn.execute(
            """
            INSERT INTO applications (reference, status, company_name_en, company_name_ar, legal_form,
                activities, capital, contact_email, rule_results, decision_support, erp_number,
                erp_entered_at, erp_verified, decision, decision_reason, decided_by, decided_at,
                last_error, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                d.reference,
                status,
                sub.company_name_en,
                sub.company_name_ar,
                sub.legal_form,
                sub.activities,
                sub.capital,
                sub.contact_email,
                Jsonb(d.rules),
                Jsonb(d.support),
                erp_number,
                read_back if erp_number else None,
                erp_number is not None,
                decision["kind"] if decision else None,
                decision["reason"] if decision else None,
                REGISTRAR if decision else None,
                decision["at"] if decision else None,
                error,
                at,
                last,
            ),
        )
    ).fetchone()
    assert row is not None
    app_id = row["id"]

    for position, (s, person) in enumerate(zip(sub.shareholders, d.people, strict=True), start=1):
        uploaded = at - timedelta(minutes=rng.randint(3, 25), seconds=rng.randint(0, 59))
        doc = await (
            await conn.execute(
                "INSERT INTO documents (provider, content_type, image, extraction, created_at)"
                " VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (
                    person.extraction["provider"],
                    person.content_type,
                    person.image,
                    Jsonb(person.extraction),
                    uploaded,
                ),
            )
        ).fetchone()
        assert doc is not None
        await _audit(
            conn,
            uploaded,
            "portal",
            "document.read",
            app_id,
            {
                "document_id": str(doc["id"]),
                "provider": person.extraction["provider"],
                "confidence": person.extraction["overall_confidence"],
            },
        )
        await conn.execute(
            "INSERT INTO shareholders (application_id, position, full_name, nationality,"
            " passport_number, date_of_birth, passport_expiry, share_percent, document_id)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                app_id,
                position,
                s.full_name,
                s.nationality,
                s.passport_number,
                s.date_of_birth,
                s.passport_expiry,
                s.share_percent,
                doc["id"],
            ),
        )

    counts = {sev: sum(r["severity"] == sev for r in d.rules) for sev in ("pass", "warn", "fail")}
    await _audit(
        conn,
        at,
        "portal",
        "application.submitted",
        app_id,
        {"reference": d.reference, "shareholders": len(sub.shareholders)},
    )
    await _audit(conn, at, "system", "rules.evaluated", app_id, counts)
    await _audit(
        conn,
        at,
        "system",
        "decision_support.generated",
        app_id,
        {
            "provider": d.support["provider"],
            "model": d.support["model"],
            "recommendation": d.support["recommendation"],
        },
    )

    worker = plan["worker"]
    job_status = "failed" if d.erp_invalid else "succeeded"
    job_id = await _job(
        conn,
        "erp.register_application",
        app_id,
        f"register:{d.reference}",
        job_status,
        plan["attempts"],
        at,
        entered + timedelta(milliseconds=60),
        error,
        worker,
        steps,
    )
    await _audit(
        conn,
        at,
        "system",
        "erp.job_enqueued",
        app_id,
        {"job_id": job_id, "kind": "erp.register_application"},
    )
    if d.erp_invalid:
        await _audit(
            conn,
            entered,
            worker,
            "erp.job_failed",
            app_id,
            {"job_id": job_id, "error": error, "final_status": "failed"},
        )
        return
    relogins = sum(1 for s in steps if s[0] == "relogin")
    await _audit(
        conn,
        read_back,
        worker,
        "erp.record_entered",
        app_id,
        {"job_id": job_id, "erp_number": erp_number},
    )
    await _audit(
        conn,
        entered,
        worker,
        "erp.record_verified",
        app_id,
        {
            "job_id": job_id,
            "erp_number": erp_number,
            "fields_checked": 6 + 5 * len(sub.shareholders),
            "relogins": relogins,
        },
    )
    if not decision:
        return
    await _audit(
        conn,
        decision["at"],
        REGISTRAR,
        "registrar.decision",
        app_id,
        {"decision": decision["kind"]},
    )
    decision_steps: list[Step] = decision["steps"]
    decision_job = await _job(
        conn,
        "erp.record_decision",
        app_id,
        f"decision:{d.reference}",
        "succeeded",
        1,
        decision["at"],
        decision_steps[-1][4] + timedelta(milliseconds=60),
        None,
        decision["worker"],
        decision_steps,
    )
    await _audit(
        conn,
        decision["at"],
        "system",
        "erp.job_enqueued",
        app_id,
        {"job_id": decision_job, "kind": "erp.record_decision"},
    )
    await _audit(
        conn,
        decision_steps[-1][4],
        decision["worker"],
        "erp.decision_recorded",
        app_id,
        {
            "job_id": decision_job,
            "erp_number": erp_number,
            "erp_status": "Approved" if decision["kind"] == "approve" else "Rejected",
        },
    )


def main() -> None:
    erp_url = get_settings().erp_base_url
    try:
        asyncio.run(seed(erp_url))
    except httpx.HTTPError as exc:
        sys.exit(f"could not import history into the mock ERP at {erp_url}: {exc}")


if __name__ == "__main__":
    main()
