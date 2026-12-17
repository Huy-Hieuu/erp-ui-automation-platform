"""Deterministic rules engine. Rules decide; the LLM only explains and advises."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from api.rules.business import ShareholderIn, check_activities, check_shareholders
from api.rules.models import RuleResult, worst
from api.rules.names import RegisteredName, check_name

__all__ = ["RegisteredName", "RuleResult", "ShareholderIn", "evaluate", "worst"]


def evaluate(
    *,
    name_en: str,
    name_ar: str | None,
    legal_form: str,
    activities: Sequence[str],
    capital: Decimal,
    shareholders: Sequence[ShareholderIn],
    registered: Sequence[RegisteredName],
    today: date,
) -> list[RuleResult]:
    return [
        *check_name(name_en, name_ar, legal_form, registered),
        *check_activities(activities, capital, legal_form),
        *check_shareholders(shareholders, legal_form, today),
    ]
