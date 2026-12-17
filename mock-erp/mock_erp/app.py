"""CorpReg 4.2 web application (FastAPI + server-rendered Jinja templates).

Hostile-by-design traits the robots must survive:
- idle sessions expire (ERP_SESSION_TTL_SECONDS) and every POST needs a one-time form token
- element ids are regenerated on every render, only labels are stable
- every response is slow (ERP_LATENCY_MS_MIN/MAX)
- validation errors come back as HTTP 200 pages with an error summary
- chaos hooks: busy errors, commits that succeed but answer too late, sessions dropped mid-flow
"""

import asyncio
import os
import random
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from mock_erp.reference import ACTIVITY_CODES, LEGAL_FORMS, STATUSES
from mock_erp.store import Registration, Store

HERE = Path(__file__).resolve().parent
USERS = {
    os.environ.get("ERP_USERNAME", "robot"): os.environ.get("ERP_PASSWORD", "robot-demo-password"),
    "clerk": "clerk-demo-password",
}
COOKIE = "CORPREG_SESSIONID"

# Stable form field names; ids are random per render.
F = {
    "name_en": "ctl00$cph$txtCompanyNameEn",
    "name_ar": "ctl00$cph$txtCompanyNameAr",
    "legal_form": "ctl00$cph$ddlLegalForm",
    "activity_codes": "ctl00$cph$txtActivityCodes",
    "capital": "ctl00$cph$txtShareCapital",
    "external_ref": "ctl00$cph$txtExternalRef",
    "full_name": "ctl00$cph$txtFullName",
    "nationality": "ctl00$cph$txtNationality",
    "passport_no": "ctl00$cph$txtPassportNo",
    "date_of_birth": "ctl00$cph$txtDob",
    "share_pct": "ctl00$cph$txtSharePct",
    "status": "ctl00$cph$ddlStatus",
    "remarks": "ctl00$cph$txtRemarks",
    "token": "__VIEWSTATE",
}


class Chaos(BaseModel):
    latency_ms_min: int = int(os.environ.get("ERP_LATENCY_MS_MIN", "150"))
    latency_ms_max: int = int(os.environ.get("ERP_LATENCY_MS_MAX", "700"))
    session_ttl_seconds: int = int(os.environ.get("ERP_SESSION_TTL_SECONDS", "300"))
    slow_commit_ms: int = int(os.environ.get("ERP_SLOW_COMMIT_MS", "15000"))
    random_failure_rate: float = float(os.environ.get("ERP_RANDOM_FAILURE_RATE", "0"))
    random_slow_commit_rate: float = float(os.environ.get("ERP_RANDOM_SLOW_COMMIT_RATE", "0"))
    random_expire_rate: float = float(os.environ.get("ERP_RANDOM_EXPIRE_RATE", "0"))
    # Deterministic one-shot faults, used by tests.
    fail_next_saves: int = 0
    slow_next_commits: int = 0
    expire_next_posts: int = 0


@dataclass
class Session:
    user: str
    last_seen: float
    form_tokens: set[str] = field(default_factory=set)


class LegacyShareholder(BaseModel):
    full_name: str
    nationality: str
    passport_no: str
    date_of_birth: str  # ISO
    share_pct: str


class LegacyRecord(BaseModel):
    """A historical registration back-filled for demos (test hook only)."""

    external_ref: str
    name_en: str
    name_ar: str | None = None
    legal_form: str
    activity_codes: list[str]
    capital: str
    status: str
    remarks: str = ""
    at: datetime
    shareholders: list[LegacyShareholder]


class ChaosUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    latency_ms_min: int | None = None
    latency_ms_max: int | None = None
    session_ttl_seconds: int | None = None
    slow_commit_ms: int | None = None
    random_failure_rate: float | None = None
    random_slow_commit_rate: float | None = None
    random_expire_rate: float | None = None
    fail_next_saves: int | None = None
    slow_next_commits: int | None = None
    expire_next_posts: int | None = None


def _fid() -> str:
    return f"ctl00_cph_{secrets.token_hex(4)}"


def _fmt_money(value: str) -> str:
    return f"{Decimal(value):,.2f}"


def _fmt_date(iso: str) -> str:
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d/%m/%Y")


def _fmt_stamp(iso: str) -> str:
    """Timestamps the way the ERP prints them: 17/12/2026 13:36."""
    return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")


_NAME_EN = re.compile(r"^[A-Za-z0-9 &.,'()-]+$")
_ARABIC = re.compile(r"[\u0600-\u06FF]")


def create_app(db_path: Path | None = None, *, test_hooks: bool | None = None) -> FastAPI:
    app = FastAPI(title="CorpReg 4.2", docs_url=None, redoc_url=None, openapi_url=None)
    store = Store(db_path or Path(os.environ.get("ERP_DB_PATH", "data/corpreg.sqlite3")))
    chaos = Chaos()
    sessions: dict[str, Session] = {}
    hooks = test_hooks if test_hooks is not None else os.environ.get("ERP_TEST_HOOKS", "1") == "1"
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals.update(fid=_fid, F=F, money=_fmt_money, date=_fmt_date, stamp=_fmt_stamp)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    app.state.store = store
    app.state.chaos = chaos

    @app.middleware("http")
    async def slow_everything(request: Request, call_next: Any) -> Response:
        if not request.url.path.startswith(("/__", "/static")):
            await asyncio.sleep(random.uniform(chaos.latency_ms_min, chaos.latency_ms_max) / 1000)
        return await call_next(request)

    # ---- sessions -------------------------------------------------------------------------

    def current_session(request: Request) -> Session | None:
        token = request.cookies.get(COOKIE)
        sess = sessions.get(token or "")
        if sess is None:
            return None
        if time.monotonic() - sess.last_seen > chaos.session_ttl_seconds:
            sessions.pop(token or "", None)
            return None
        sess.last_seen = time.monotonic()
        return sess

    def to_login(request: Request, expired: bool) -> RedirectResponse:
        target = f"/login?next={request.url.path}"
        if expired:
            target += "&expired=1"
        return RedirectResponse(target, status_code=303)

    def render(
        request: Request, template: str, sess: Session | None, status_code: int = 200, **ctx: Any
    ) -> HTMLResponse:
        token = secrets.token_urlsafe(16)
        if sess is not None:
            sess.form_tokens.add(token)
            if len(sess.form_tokens) > 50:
                sess.form_tokens.pop()
        return templates.TemplateResponse(
            request,
            template,
            {"user": sess.user if sess else None, "form_token": token, **ctx},
            status_code=status_code,
        )

    def busy(request: Request, sess: Session | None) -> HTMLResponse:
        return render(
            request,
            "error.html",
            sess,
            status_code=503,
            title="System Error",
            message="The system is busy. Please try again later. (ERR-5003: resource locked)",
        )

    async def guard_post(
        request: Request,
    ) -> tuple[Session | None, dict[str, str], Response | None]:
        """Session, form-token and chaos checks shared by every state-changing POST."""
        form = {k: str(v) for k, v in (await request.form()).items()}
        token = request.cookies.get(COOKIE, "")
        if chaos.expire_next_posts > 0 or random.random() < chaos.random_expire_rate:
            chaos.expire_next_posts = max(0, chaos.expire_next_posts - 1)
            sessions.pop(token, None)
        sess = current_session(request)
        if sess is None:
            return None, form, to_login(request, expired=True)
        posted = form.get(F["token"], "")
        if posted not in sess.form_tokens:
            return (
                sess,
                form,
                render(
                    request,
                    "error.html",
                    sess,
                    status_code=409,
                    title="Page Expired",
                    message="This page has expired. Please reload the page and try again. (ERR-4091)",
                ),
            )
        sess.form_tokens.discard(posted)
        if chaos.fail_next_saves > 0 or random.random() < chaos.random_failure_rate:
            chaos.fail_next_saves = max(0, chaos.fail_next_saves - 1)
            return sess, form, busy(request, sess)
        return sess, form, None

    async def after_commit() -> None:
        """Simulates a commit that succeeds while the HTTP response arrives too late."""
        if chaos.slow_next_commits > 0 or random.random() < chaos.random_slow_commit_rate:
            chaos.slow_next_commits = max(0, chaos.slow_next_commits - 1)
            await asyncio.sleep(chaos.slow_commit_ms / 1000)

    def load(reg_id: int) -> Registration | None:
        return store.get(reg_id)

    # ---- auth -----------------------------------------------------------------------------

    @app.get("/")
    async def root() -> RedirectResponse:
        return RedirectResponse("/home", status_code=303)

    @app.get("/login")
    async def login_page(request: Request, expired: int = 0, next: str = "/home") -> HTMLResponse:
        return render(request, "login.html", None, expired=bool(expired), next=next, error=None)

    @app.post("/login")
    async def login(request: Request) -> Response:
        form = await request.form()
        user, password = str(form.get("txtUserId", "")), str(form.get("txtPassword", ""))
        next_url = str(form.get("next", "/home"))
        if not next_url.startswith("/") or next_url.startswith("//"):
            next_url = "/home"
        if USERS.get(user) != password:
            return render(
                request,
                "login.html",
                None,
                expired=False,
                next=next_url,
                error="Invalid user ID or password.",
            )
        token = secrets.token_urlsafe(24)
        sessions[token] = Session(user=user, last_seen=time.monotonic())
        resp = RedirectResponse(next_url, status_code=303)
        resp.set_cookie(COOKIE, token, httponly=True, samesite="lax")
        return resp

    @app.get("/logout")
    async def logout(request: Request) -> RedirectResponse:
        sessions.pop(request.cookies.get(COOKIE, ""), None)
        return RedirectResponse("/login", status_code=303)

    # ---- screens --------------------------------------------------------------------------

    @app.get("/home")
    async def home(request: Request) -> Response:
        if not (sess := current_session(request)):
            return to_login(request, expired=COOKIE in request.cookies)
        records = store.search()
        tray = {status: sum(1 for r in records if r.status == status) for status in STATUSES}
        return render(request, "home.html", sess, recent=records[:8], tray=tray)

    @app.get("/registrations")
    async def search(request: Request, ref: str = "", name: str = "") -> Response:
        if not (sess := current_session(request)):
            return to_login(request, expired=COOKIE in request.cookies)
        searched = bool(ref or name)
        results = store.search(ref, name) if searched else []
        return render(
            request, "search.html", sess, ref=ref, name=name, searched=searched, results=results
        )

    def validate_registration(form: dict[str, str]) -> tuple[dict[str, str], list[str]]:
        data = {
            k: form.get(F[k], "").strip()
            for k in (
                "name_en",
                "name_ar",
                "legal_form",
                "activity_codes",
                "capital",
                "external_ref",
            )
        }
        errors: list[str] = []
        if not data["name_en"]:
            errors.append("Company Name (English) is required.")
        elif len(data["name_en"]) > 60:
            errors.append("Company Name (English) cannot exceed 60 characters.")
        elif not _NAME_EN.match(data["name_en"]):
            errors.append("Company Name (English) contains invalid characters.")
        if data["name_ar"] and not _ARABIC.search(data["name_ar"]):
            errors.append("Company Name (Arabic) must be written in Arabic script.")
        if data["legal_form"] not in LEGAL_FORMS:
            errors.append("Legal Form is required.")
        codes = [c.strip() for c in data["activity_codes"].split(",") if c.strip()]
        if not codes:
            errors.append("At least one Activity Code is required.")
        for code in codes:
            if code not in ACTIVITY_CODES:
                errors.append(f"Activity Code {code} is not valid.")
        if len(codes) > 10:
            errors.append("A maximum of 10 Activity Codes is allowed.")
        data["activity_codes"] = ",".join(codes)
        try:
            if not re.fullmatch(r"\d+(\.\d{1,2})?", data["capital"]):
                raise InvalidOperation
            if Decimal(data["capital"]) < 1000:
                errors.append("Share Capital must be at least 1,000.00.")
        except InvalidOperation:
            errors.append("Share Capital must be numeric without separators (e.g. 150000.00).")
        if len(data["external_ref"]) > 20:
            errors.append("External Reference cannot exceed 20 characters.")
        return data, errors

    @app.get("/registrations/new")
    async def new_registration(request: Request) -> Response:
        if not (sess := current_session(request)):
            return to_login(request, expired=COOKIE in request.cookies)
        return render(
            request,
            "registration_form.html",
            sess,
            reg=None,
            values={},
            errors=[],
            legal_forms=LEGAL_FORMS,
        )

    @app.post("/registrations/new")
    async def create_registration(request: Request) -> Response:
        sess, form, early = await guard_post(request)
        if early:
            return early
        data, errors = validate_registration(form)
        if errors:
            return render(
                request,
                "registration_form.html",
                sess,
                reg=None,
                values=data,
                errors=errors,
                legal_forms=LEGAL_FORMS,
            )
        reg = store.create(data)
        await after_commit()
        return RedirectResponse(f"/registrations/{reg.id}?saved=1", status_code=303)

    @app.get("/registrations/{reg_id}")
    async def detail(request: Request, reg_id: int, saved: int = 0) -> Response:
        if not (sess := current_session(request)):
            return to_login(request, expired=COOKIE in request.cookies)
        if not (reg := load(reg_id)):
            return render(
                request,
                "error.html",
                sess,
                status_code=404,
                title="Not Found",
                message="Record not found.",
            )
        return render(
            request, "detail.html", sess, reg=reg, saved=bool(saved), legal_forms=LEGAL_FORMS
        )

    @app.get("/registrations/{reg_id}/edit")
    async def edit_page(request: Request, reg_id: int) -> Response:
        if not (sess := current_session(request)):
            return to_login(request, expired=COOKIE in request.cookies)
        if not (reg := load(reg_id)):
            return render(
                request,
                "error.html",
                sess,
                status_code=404,
                title="Not Found",
                message="Record not found.",
            )
        values = {
            "name_en": reg.name_en,
            "name_ar": reg.name_ar or "",
            "legal_form": reg.legal_form,
            "activity_codes": ",".join(reg.activity_codes),
            "capital": reg.capital,
            "external_ref": reg.external_ref or "",
        }
        return render(
            request,
            "registration_form.html",
            sess,
            reg=reg,
            values=values,
            errors=[],
            legal_forms=LEGAL_FORMS,
        )

    @app.post("/registrations/{reg_id}/edit")
    async def edit(request: Request, reg_id: int) -> Response:
        sess, form, early = await guard_post(request)
        if early:
            return early
        if not (reg := load(reg_id)):
            return render(
                request,
                "error.html",
                sess,
                status_code=404,
                title="Not Found",
                message="Record not found.",
            )
        data, errors = validate_registration(form)
        if errors:
            return render(
                request,
                "registration_form.html",
                sess,
                reg=reg,
                values=data,
                errors=errors,
                legal_forms=LEGAL_FORMS,
            )
        store.update(reg_id, data)
        await after_commit()
        return RedirectResponse(f"/registrations/{reg_id}?saved=1", status_code=303)

    @app.get("/registrations/{reg_id}/shareholders/new")
    async def shareholder_page(request: Request, reg_id: int) -> Response:
        if not (sess := current_session(request)):
            return to_login(request, expired=COOKIE in request.cookies)
        if not (reg := load(reg_id)):
            return render(
                request,
                "error.html",
                sess,
                status_code=404,
                title="Not Found",
                message="Record not found.",
            )
        return render(request, "shareholder_form.html", sess, reg=reg, values={}, errors=[])

    @app.post("/registrations/{reg_id}/shareholders/new")
    async def add_shareholder(request: Request, reg_id: int) -> Response:
        sess, form, early = await guard_post(request)
        if early:
            return early
        if not (reg := load(reg_id)):
            return render(
                request,
                "error.html",
                sess,
                status_code=404,
                title="Not Found",
                message="Record not found.",
            )
        data = {
            k: form.get(F[k], "").strip()
            for k in ("full_name", "nationality", "passport_no", "date_of_birth", "share_pct")
        }
        errors: list[str] = []
        if not data["full_name"]:
            errors.append("Full Name is required.")
        if not re.fullmatch(r"[A-Z]{3}", data["nationality"]):
            errors.append("Nationality must be a 3-letter country code.")
        if not re.fullmatch(r"[A-Z0-9]{5,9}", data["passport_no"]):
            errors.append("Passport No. must be 5 to 9 letters or digits.")
        try:
            data["date_of_birth"] = (
                datetime.strptime(data["date_of_birth"], "%d/%m/%Y").date().isoformat()
            )
        except ValueError:
            errors.append("Date of Birth must be in DD/MM/YYYY format.")
        try:
            pct = Decimal(data["share_pct"])
            if not 0 < pct <= 100:
                raise InvalidOperation
            total = sum((Decimal(s.share_pct) for s in reg.shareholders), Decimal(0)) + pct
            if total > 100:
                errors.append(f"Total shareholding would be {total:.2f}%, which exceeds 100%.")
            data["share_pct"] = f"{pct:.2f}"
        except InvalidOperation:
            errors.append("Share (%) must be a number between 0 and 100.")
        if errors:
            return render(
                request,
                "shareholder_form.html",
                sess,
                reg=reg,
                values=form_values(form),
                errors=errors,
            )
        store.add_shareholder(reg_id, data)
        await after_commit()
        return RedirectResponse(f"/registrations/{reg_id}?saved=1", status_code=303)

    def form_values(form: dict[str, str]) -> dict[str, str]:
        return {k: form.get(v, "") for k, v in F.items()}

    @app.get("/registrations/{reg_id}/status")
    async def status_page(request: Request, reg_id: int) -> Response:
        if not (sess := current_session(request)):
            return to_login(request, expired=COOKIE in request.cookies)
        if not (reg := load(reg_id)):
            return render(
                request,
                "error.html",
                sess,
                status_code=404,
                title="Not Found",
                message="Record not found.",
            )
        return render(
            request, "status_form.html", sess, reg=reg, statuses=STATUSES, values={}, errors=[]
        )

    @app.post("/registrations/{reg_id}/status")
    async def change_status(request: Request, reg_id: int) -> Response:
        sess, form, early = await guard_post(request)
        if early:
            return early
        if not (reg := load(reg_id)):
            return render(
                request,
                "error.html",
                sess,
                status_code=404,
                title="Not Found",
                message="Record not found.",
            )
        status, remarks = form.get(F["status"], ""), form.get(F["remarks"], "").strip()
        errors: list[str] = []
        if status not in STATUSES:
            errors.append("New Status is required.")
        elif reg.status in {"Approved", "Rejected"} and status != reg.status:
            errors.append(f"A {reg.status.lower()} registration cannot be changed.")
        if status == "Rejected" and not remarks:
            errors.append("Remarks are mandatory when rejecting a registration.")
        if status in {"Approved", "Rejected"} and not reg.shareholders:
            errors.append("Cannot finalise a registration without shareholders.")
        if errors:
            return render(
                request,
                "status_form.html",
                sess,
                reg=reg,
                statuses=STATUSES,
                values={"status": status, "remarks": remarks},
                errors=errors,
            )
        store.set_status(reg_id, status, remarks)
        await after_commit()
        return RedirectResponse(f"/registrations/{reg_id}?saved=1", status_code=303)

    # ---- test hooks (never present in a real ERP; disabled with ERP_TEST_HOOKS=0) ---------

    if hooks:

        @app.get("/__chaos")
        async def chaos_state() -> Chaos:
            return chaos

        @app.post("/__chaos")
        async def chaos_update(update: ChaosUpdate) -> Chaos:
            for key, value in update.model_dump(exclude_none=True).items():
                setattr(chaos, key, value)
            return chaos

        @app.post("/__test/reset")
        async def reset() -> dict[str, bool]:
            store.reset()
            sessions.clear()
            fresh = Chaos()
            for key in Chaos.model_fields:
                setattr(chaos, key, getattr(fresh, key))
            return {"ok": True}

        @app.post("/__test/import")
        async def import_records(records: list[LegacyRecord]) -> list[dict[str, str]]:
            imported = []
            for r in records:
                reg = store.import_legacy(
                    {
                        "external_ref": r.external_ref,
                        "name_en": r.name_en,
                        "name_ar": r.name_ar or "",
                        "legal_form": r.legal_form,
                        "activity_codes": ",".join(r.activity_codes),
                        "capital": r.capital,
                    },
                    r.status,
                    r.remarks,
                    r.at.isoformat(timespec="seconds"),
                    [s.model_dump() for s in r.shareholders],
                )
                imported.append({"external_ref": r.external_ref, "erp_number": reg.erp_number})
            return imported

        @app.get("/__test/registrations")
        async def dump() -> JSONResponse:
            return JSONResponse(
                [
                    {
                        "id": r.id,
                        "erp_number": r.erp_number,
                        "external_ref": r.external_ref,
                        "status": r.status,
                        "shareholders": len(r.shareholders),
                    }
                    for r in store.all()
                ]
            )

    return app
