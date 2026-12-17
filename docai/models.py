"""Pydantic models shared by every document AI provider."""

from typing import Literal

from pydantic import BaseModel

FieldSource = Literal["mrz", "viz", "azure"]

CORE_FIELDS = (
    "surname",
    "given_names",
    "passport_number",
    "nationality",
    "date_of_birth",
    "sex",
    "expiry_date",
)
FIELD_NAMES = (*CORE_FIELDS, "issuing_country")


class FieldReading(BaseModel):
    name: str
    value: str | None
    confidence: float
    source: FieldSource
    check_digit_valid: bool | None = None


class MrzResult(BaseModel):
    format: Literal["TD3"]
    lines: list[str]
    valid: bool
    checks: dict[str, bool]
    fields: dict[str, str]


class PassportExtraction(BaseModel):
    provider: Literal["tesseract", "azure"]
    fields: dict[str, FieldReading]
    mrz: MrzResult | None
    overall_confidence: float
    warnings: list[str]
