"""Reference data for the fictional registry: legal forms and licensable activities."""

from dataclasses import asdict, dataclass
from decimal import Decimal


@dataclass(frozen=True)
class LegalForm:
    code: str
    name: str
    suffix: str | None  # the English name must end with this
    min_capital: Decimal
    min_shareholders: int
    max_shareholders: int


@dataclass(frozen=True)
class Activity:
    code: str
    name: str
    group: str
    requires_approval: bool = False


LEGAL_FORMS: dict[str, LegalForm] = {
    f.code: f
    for f in (
        LegalForm("LLC", "Limited Liability Company", "LLC", Decimal(50_000), 1, 50),
        LegalForm("SOLE", "Sole Establishment", None, Decimal(10_000), 1, 1),
        LegalForm("BRANCH", "Branch of Foreign Company", "BRANCH", Decimal(100_000), 1, 1),
    )
}

ACTIVITIES: dict[str, Activity] = {
    a.code: a
    for a in (
        Activity("4711", "General trading", "trading"),
        Activity("4719", "Retail of consumer goods", "trading"),
        Activity("4630", "Wholesale of food and beverages", "trading"),
        Activity("5229", "Freight forwarding", "logistics"),
        Activity("5210", "Warehousing and storage", "logistics"),
        Activity("6201", "Software development", "technology"),
        Activity("6311", "Data processing and hosting", "technology"),
        Activity("7020", "Management consultancy", "consulting"),
        Activity("7310", "Advertising and marketing", "consulting"),
        Activity("5610", "Restaurants and cafes", "food"),
        Activity("6419", "Money exchange", "finance", requires_approval=True),
        Activity("6612", "Securities brokerage", "finance", requires_approval=True),
        Activity("8610", "Medical clinic", "health", requires_approval=True),
        Activity("8549", "Training institute", "education", requires_approval=True),
    )
}

APPROVING_AUTHORITY = {
    "finance": "the Financial Services Regulator",
    "health": "the Health Authority",
    "education": "the Education Council",
}

FINANCE_MIN_CAPITAL = Decimal(2_000_000)


def catalog_json() -> dict:
    return {
        "legal_forms": [
            {
                "code": f.code,
                "name": f.name,
                "suffix": f.suffix,
                "min_capital": float(f.min_capital),
            }
            for f in LEGAL_FORMS.values()
        ],
        "activities": [asdict(a) for a in ACTIVITIES.values()],
    }
