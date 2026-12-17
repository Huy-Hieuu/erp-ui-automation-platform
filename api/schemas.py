from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator


class ShareholderSubmission(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    nationality: str = Field(pattern=r"^[A-Za-z]{3}$")
    passport_number: str = Field(pattern=r"^[A-Za-z0-9]{5,9}$")
    date_of_birth: date
    passport_expiry: date
    share_percent: Decimal = Field(gt=0, le=100, decimal_places=2)
    document_id: UUID | None = None

    @field_validator("full_name")
    @classmethod
    def _upper_name(cls, v: str) -> str:
        return " ".join(v.upper().split())

    @field_validator("nationality", "passport_number")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()


class ApplicationSubmission(BaseModel):
    company_name_en: str = Field(min_length=1, max_length=120)
    company_name_ar: str | None = Field(default=None, max_length=120)
    legal_form: Literal["LLC", "SOLE", "BRANCH"]
    activities: list[str] = Field(min_length=1, max_length=20)
    capital: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    contact_email: EmailStr
    shareholders: list[ShareholderSubmission] = Field(min_length=1, max_length=50)

    @field_validator("company_name_en")
    @classmethod
    def _squash(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("company_name_ar")
    @classmethod
    def _blank_is_none(cls, v: str | None) -> str | None:
        return " ".join(v.split()) or None if v else None


class NameCheck(BaseModel):
    name_en: str = Field(max_length=120)
    name_ar: str | None = Field(default=None, max_length=120)
    legal_form: Literal["LLC", "SOLE", "BRANCH"] = "LLC"


class DecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str = Field(default="", max_length=500)
    reviewer: str = Field(min_length=2, max_length=60)
