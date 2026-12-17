"""Structured input and output for registrar decision support.

The input is deliberately minimised: no passport numbers, birth dates or personal names leave
the platform. The model sees ages, nationalities, shares, document quality and rule outcomes.
"""

from typing import Literal

from pydantic import BaseModel, Field


class ShareholderFacts(BaseModel):
    position: int
    nationality: str
    age_years: int
    share_percent: float
    document_confidence: float | None = Field(description="Lowest per-field OCR confidence, 0..1")
    mrz_valid: bool | None


class RuleOutcome(BaseModel):
    code: str
    severity: Literal["pass", "warn", "fail"]
    message: str


class DecisionInput(BaseModel):
    company_name_en: str
    company_name_ar: str | None
    arabic_transliteration: str | None = Field(
        description="Latin consonant skeleton of the Arabic name"
    )
    legal_form: str
    activities: list[str]
    capital: float
    shareholders: list[ShareholderFacts]
    rule_results: list[RuleOutcome]


class NameAssessment(BaseModel):
    english_name_ok: bool
    arabic_name_consistent: bool = Field(
        description="Arabic name is a faithful rendering of the English name"
    )
    transliteration: str | None
    notes: str


class Risk(BaseModel):
    severity: Literal["low", "medium", "high"]
    text: str


class DecisionSupport(BaseModel):
    """What the model must return. Advisory only: the registrar always decides."""

    recommendation: Literal["approve", "reject", "request_info"]
    confidence: float = Field(ge=0, le=1)
    summary: str = Field(description="Two or three sentences for the registrar")
    name_assessment: NameAssessment
    risks: list[Risk]
    questions_for_applicant: list[str]


class DecisionSupportResult(DecisionSupport):
    provider: str
    model: str
