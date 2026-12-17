"""Translation between platform data and ERP screens, in both directions.

`*_form_values` produce what the robot types; `*_mismatches` compare what the ERP displays back
after saving. The ERP reformats some values on display (money gets separators, dates become
DD/MM/YYYY, legal-form codes become names), so comparison is on normalised values.
"""

import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from robots import screens

LEGAL_FORM_DISPLAY = {
    "LLC": "Limited Liability Company",
    "SOLE": "Sole Establishment",
    "BRANCH": "Branch of Foreign Company",
}


@dataclass(frozen=True)
class ShareholderData:
    full_name: str
    nationality: str
    passport_number: str
    date_of_birth: date
    share_percent: Decimal


@dataclass(frozen=True)
class ApplicationData:
    id: UUID
    reference: str
    status: str
    company_name_en: str
    company_name_ar: str | None
    legal_form: str
    activities: list[str]
    capital: Decimal
    shareholders: list[ShareholderData]
    decision: str | None
    decision_reason: str | None


def _text(value: str | None) -> str:
    return " ".join(unicodedata.normalize("NFC", value or "").split())


def _decimal(value: str) -> Decimal | None:
    try:
        return Decimal(value.replace(",", "").replace("%", "").strip())
    except InvalidOperation:
        return None


def company_form_values(app: ApplicationData) -> dict[str, str]:
    return {
        screens.COMPANY_NAME_EN: app.company_name_en,
        screens.COMPANY_NAME_AR: app.company_name_ar or "",
        screens.LEGAL_FORM: app.legal_form,
        screens.ACTIVITY_CODES: ",".join(app.activities),
        screens.SHARE_CAPITAL: f"{app.capital:.2f}",
        screens.EXTERNAL_REFERENCE: app.reference,
    }


def company_mismatches(app: ApplicationData, shown: dict[str, str]) -> list[str]:
    def codes(value: str) -> set[str]:
        return {c.strip() for c in value.split(",") if c.strip()}

    checks = {
        screens.COMPANY_NAME_EN: _text(shown.get(screens.COMPANY_NAME_EN))
        == _text(app.company_name_en),
        screens.COMPANY_NAME_AR: _text(shown.get(screens.COMPANY_NAME_AR))
        == _text(app.company_name_ar),
        screens.LEGAL_FORM: shown.get(screens.LEGAL_FORM) == LEGAL_FORM_DISPLAY[app.legal_form],
        screens.ACTIVITY_CODES: codes(shown.get(screens.ACTIVITY_CODES, "")) == set(app.activities),
        screens.SHARE_CAPITAL: _decimal(shown.get(screens.SHARE_CAPITAL, "")) == app.capital,
        screens.EXTERNAL_REFERENCE: shown.get(screens.EXTERNAL_REFERENCE) == app.reference,
    }
    return [label for label, ok in checks.items() if not ok]


def shareholder_form_values(sh: ShareholderData) -> dict[str, str]:
    return {
        screens.SH_FULL_NAME: sh.full_name,
        screens.SH_NATIONALITY: sh.nationality,
        screens.SH_PASSPORT: sh.passport_number,
        screens.SH_DOB: sh.date_of_birth.strftime("%d/%m/%Y"),
        screens.SH_SHARE: f"{sh.share_percent:.2f}",
    }


def shareholder_key(row: dict[str, str]) -> str:
    """Shareholders are identified by passport number: names are not unique, passports are."""
    return row.get(screens.SH_PASSPORT, "").strip().upper()


def shareholder_mismatches(sh: ShareholderData, row: dict[str, str]) -> list[str]:
    expected = shareholder_form_values(sh)
    checks = {
        screens.SH_FULL_NAME: _text(row.get(screens.SH_FULL_NAME)) == _text(sh.full_name),
        screens.SH_NATIONALITY: row.get(screens.SH_NATIONALITY) == sh.nationality,
        screens.SH_PASSPORT: shareholder_key(row) == sh.passport_number.upper(),
        screens.SH_DOB: row.get(screens.SH_DOB) == expected[screens.SH_DOB],
        screens.SH_SHARE: _decimal(row.get(screens.SH_SHARE, "")) == sh.share_percent,
    }
    return [label for label, ok in checks.items() if not ok]


ERP_DECISION_STATUS = {"approve": "Approved", "reject": "Rejected"}
