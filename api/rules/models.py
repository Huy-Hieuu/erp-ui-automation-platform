from typing import Literal

from pydantic import BaseModel

Severity = Literal["pass", "warn", "fail"]
Category = Literal["name", "activity", "capital", "shareholder", "document"]

SEVERITY_ORDER = {"pass": 0, "warn": 1, "fail": 2}


class RuleResult(BaseModel):
    """One rule outcome. Messages are shown to registrars and sent to the LLM: never put
    personal data (names of people, passport numbers, dates of birth) in them."""

    code: str
    category: Category
    severity: Severity
    message: str
    field: str | None = None


def worst(results: list[RuleResult]) -> Severity:
    return max((r.severity for r in results), key=SEVERITY_ORDER.__getitem__, default="pass")
