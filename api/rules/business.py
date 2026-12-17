"""Activity, capital, shareholder and identity-document rules."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from api.catalog import ACTIVITIES, APPROVING_AUTHORITY, FINANCE_MIN_CAPITAL, LEGAL_FORMS
from api.rules.models import RuleResult

LOW_CONFIDENCE = 0.80
EXPIRY_WARNING_DAYS = 180
ADULT_AGE = 18


@dataclass(frozen=True)
class ShareholderIn:
    full_name: str
    nationality: str
    passport_number: str
    date_of_birth: date
    passport_expiry: date
    share_percent: Decimal
    document: dict[str, Any] | None  # PassportExtraction JSON, when a document was uploaded


def _r(
    code: str, category: str, severity: str, message: str, field: str | None = None
) -> RuleResult:
    return RuleResult(code=code, category=category, severity=severity, message=message, field=field)  # type: ignore[arg-type]


def age_on(born: date, today: date) -> int:
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def check_activities(codes: Sequence[str], capital: Decimal, legal_form: str) -> list[RuleResult]:
    results: list[RuleResult] = []
    if not 1 <= len(codes) <= 10:
        results.append(
            _r(
                "activity.count",
                "activity",
                "fail",
                "Select between 1 and 10 activities.",
                "activities",
            )
        )
    unknown = [c for c in codes if c not in ACTIVITIES]
    if unknown:
        results.append(
            _r(
                "activity.unknown",
                "activity",
                "fail",
                f"Unknown activity codes: {', '.join(unknown)}.",
                "activities",
            )
        )
    known = [ACTIVITIES[c] for c in codes if c in ACTIVITIES]
    groups = {a.group for a in known}
    if "finance" in groups and "trading" in groups:
        results.append(
            _r(
                "activity.incompatible",
                "activity",
                "fail",
                "Financial activities cannot be combined with trading.",
                "activities",
            )
        )
    for group in sorted(groups & APPROVING_AUTHORITY.keys()):
        names = ", ".join(a.name for a in known if a.group == group)
        results.append(
            _r(
                "activity.external_approval",
                "activity",
                "warn",
                f"{names} requires approval from {APPROVING_AUTHORITY[group]}.",
                "activities",
            )
        )
    if known and not results:
        results.append(
            _r(
                "activity.valid",
                "activity",
                "pass",
                f"{len(known)} activities valid and compatible.",
                "activities",
            )
        )

    form = LEGAL_FORMS.get(legal_form)
    minimum = max(
        form.min_capital if form else Decimal(0),
        FINANCE_MIN_CAPITAL if "finance" in groups else Decimal(0),
    )
    if capital < minimum:
        results.append(
            _r(
                "capital.minimum",
                "capital",
                "fail",
                f"Capital must be at least {minimum:,.0f} for this application.",
                "capital",
            )
        )
    else:
        results.append(
            _r(
                "capital.minimum",
                "capital",
                "pass",
                f"Capital meets the {minimum:,.0f} minimum.",
                "capital",
            )
        )
    return results


def check_shareholders(
    shareholders: Sequence[ShareholderIn], legal_form: str, today: date
) -> list[RuleResult]:
    results: list[RuleResult] = []
    form = LEGAL_FORMS.get(legal_form)
    if form and not form.min_shareholders <= len(shareholders) <= form.max_shareholders:
        results.append(
            _r(
                "shareholder.count",
                "shareholder",
                "fail",
                f"{form.name} needs {form.min_shareholders} to {form.max_shareholders} shareholders, got {len(shareholders)}.",
            )
        )
    total = sum((s.share_percent for s in shareholders), Decimal(0))
    if total != Decimal(100):
        results.append(
            _r(
                "shareholder.total_shares",
                "shareholder",
                "fail",
                f"Shares add up to {total:.2f}%, not 100%.",
            )
        )
    else:
        results.append(
            _r("shareholder.total_shares", "shareholder", "pass", "Shares add up to 100%.")
        )
    dupes = [
        p for p, n in Counter(s.passport_number.upper() for s in shareholders).items() if n > 1
    ]
    if dupes:
        results.append(
            _r(
                "shareholder.duplicate",
                "shareholder",
                "fail",
                "The same passport is used by more than one shareholder.",
            )
        )

    for pos, sh in enumerate(shareholders, start=1):
        who = f"Shareholder {pos}"
        if age_on(sh.date_of_birth, today) < ADULT_AGE:
            results.append(
                _r("shareholder.minor", "shareholder", "fail", f"{who} is under {ADULT_AGE}.")
            )
        days_left = (sh.passport_expiry - today).days
        if days_left < 0:
            results.append(
                _r("document.expired", "document", "fail", f"{who}: passport has expired.")
            )
        elif days_left < EXPIRY_WARNING_DAYS:
            results.append(
                _r(
                    "document.expiring",
                    "document",
                    "warn",
                    f"{who}: passport expires in {days_left} days.",
                )
            )
        results.extend(_check_document(who, sh))
    return results


def _check_document(who: str, sh: ShareholderIn) -> list[RuleResult]:
    doc = sh.document
    if doc is None:
        return [_r("document.missing", "document", "warn", f"{who}: no passport scan uploaded.")]
    results: list[RuleResult] = []
    mrz = doc.get("mrz")
    if mrz is None:
        results.append(
            _r(
                "document.mrz_unreadable",
                "document",
                "warn",
                f"{who}: passport MRZ could not be read.",
            )
        )
    elif not mrz.get("valid"):
        failed = ", ".join(k.replace("_", " ") for k, ok in mrz.get("checks", {}).items() if not ok)
        results.append(
            _r(
                "document.mrz_check_failed",
                "document",
                "fail",
                f"{who}: MRZ check digit failed ({failed}).",
            )
        )
    fields = doc.get("fields", {})
    low = sorted(
        name.replace("_", " ")
        for name, f in fields.items()
        if f.get("confidence", 1) < LOW_CONFIDENCE
    )
    if low:
        results.append(
            _r(
                "document.low_confidence",
                "document",
                "warn",
                f"{who}: low OCR confidence for {', '.join(low)}.",
            )
        )

    def read(name: str) -> str | None:
        return (fields.get(name) or {}).get("value")

    typed = {
        "passport number": (sh.passport_number.upper(), read("passport_number")),
        "date of birth": (sh.date_of_birth.isoformat(), read("date_of_birth")),
        "expiry date": (sh.passport_expiry.isoformat(), read("expiry_date")),
        "nationality": (sh.nationality.upper(), read("nationality")),
    }
    differs = [
        label for label, (entered, extracted) in typed.items() if extracted and entered != extracted
    ]
    if differs:
        results.append(
            _r(
                "document.mismatch",
                "document",
                "warn",
                f"{who}: entered {', '.join(differs)} differs from the passport.",
            )
        )
    if not results:
        results.append(
            _r(
                "document.verified",
                "document",
                "pass",
                f"{who}: passport read and matches the application.",
            )
        )
    return results
