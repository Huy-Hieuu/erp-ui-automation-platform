"""Decision-support providers.

- `fake`: deterministic, derived from rule outcomes. Used by tests and the offline demo.
- `anthropic`: Claude via the Anthropic Messages API.
- `foundry`: Claude deployed in Azure AI Foundry (same Messages API shape, Azure endpoint + key).

Structured output is enforced with a single forced tool call whose input schema is the pydantic
model; the response is validated with that same model, so a malformed answer fails loudly.
"""

import json
import os
from typing import Protocol

import httpx

from llm.schema import DecisionInput, DecisionSupport, DecisionSupportResult, NameAssessment, Risk

TOOL_NAME = "record_decision_support"

SYSTEM_PROMPT = """You support a company registrar who reviews new company formation applications.
You receive structured facts: proposed company names (English and Arabic), legal form, business
activities, capital, anonymised shareholder facts and the outcome of deterministic rule checks.
Rules are authoritative: never contradict a failed rule, but explain it and weigh warnings.
Assess whether the Arabic company name is a faithful rendering of the English name (meaning or
transliteration). Recommend approve, reject or request_info, list concrete risks and the exact
questions the registrar should ask the applicant. Be concise and factual. You are advisory only."""


class Provider(Protocol):
    name: str
    model: str

    async def assess(self, facts: DecisionInput) -> DecisionSupport: ...


class FakeProvider:
    """Deterministic stand-in with the same contract as a real model."""

    name = "fake"
    model = "fake-deterministic-1"

    async def assess(self, facts: DecisionInput) -> DecisionSupport:
        fails = [r for r in facts.rule_results if r.severity == "fail"]
        warns = [r for r in facts.rule_results if r.severity == "warn"]
        blocking = [r for r in fails if r.code.split(".")[0] in {"name", "activity", "capital"}]
        if blocking:
            recommendation, confidence = "reject", 0.86
        elif fails or any(r.code.startswith(("document.", "shareholder.")) for r in warns):
            recommendation, confidence = "request_info", 0.74
        else:
            recommendation, confidence = "approve", 0.91 if not warns else 0.78
        arabic_mismatch = any(r.code == "name.arabic_mismatch" for r in warns + fails)
        risks = [Risk(severity="high", text=r.message) for r in fails] + [
            Risk(severity="medium", text=r.message) for r in warns
        ]
        questions = [_question(r.code, r.message) for r in fails + warns]
        verdict = {
            "approve": "can be approved",
            "reject": "should be rejected",
            "request_info": "needs more information",
        }
        summary = (
            f"{facts.company_name_en} ({facts.legal_form}, {len(facts.activities)} activities, "
            f"{len(facts.shareholders)} shareholders) {verdict[recommendation]}. "
            f"{len(fails)} rule(s) failed and {len(warns)} raised warnings."
        )
        return DecisionSupport(
            recommendation=recommendation,
            confidence=confidence,
            summary=summary,
            name_assessment=NameAssessment(
                english_name_ok=not any(
                    r.code.startswith("name.") and r.severity == "fail" for r in fails
                ),
                arabic_name_consistent=facts.company_name_ar is not None and not arabic_mismatch,
                transliteration=facts.arabic_transliteration,
                notes="Arabic name does not render the English name."
                if arabic_mismatch
                else "Names are consistent.",
            ),
            risks=risks,
            questions_for_applicant=[q for q in dict.fromkeys(questions) if q],
        )


def _question(code: str, message: str) -> str:
    prefix = code.split(".")[0]
    return {
        "name": f"Please propose an alternative company name ({message.rstrip('.')}).",
        "document": "Please upload a clearer scan of the passport data page.",
        "shareholder": f"Please clarify: {message.rstrip('.')}.",
        "activity": f"Please confirm the business activities ({message.rstrip('.')}).",
    }.get(prefix, "")


class ClaudeMessagesProvider:
    """Claude through the Messages API, with structured output via a forced tool call."""

    def __init__(
        self,
        name: str,
        url: str,
        headers: dict[str, str],
        model: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self._url = url
        self._headers = {
            "content-type": "application/json",
            "anthropic-version": "2023-06-01",
            **headers,
        }
        self._client = client

    def request_body(self, facts: DecisionInput) -> dict:
        return {
            "model": self.model,
            "max_tokens": 1500,
            "temperature": 0,
            "system": SYSTEM_PROMPT,
            "tools": [
                {
                    "name": TOOL_NAME,
                    "description": "Record the decision support for the registrar.",
                    "input_schema": DecisionSupport.model_json_schema(),
                }
            ],
            "tool_choice": {"type": "tool", "name": TOOL_NAME},
            "messages": [
                {
                    "role": "user",
                    "content": "Application facts (JSON):\n" + facts.model_dump_json(indent=2),
                }
            ],
        }

    async def assess(self, facts: DecisionInput) -> DecisionSupport:
        client = self._client or httpx.AsyncClient(timeout=60)
        try:
            resp = await client.post(
                self._url, headers=self._headers, json=self.request_body(facts)
            )
            resp.raise_for_status()
        finally:
            if self._client is None:
                await client.aclose()
        for block in resp.json().get("content", []):
            if block.get("type") == "tool_use" and block.get("name") == TOOL_NAME:
                data = block["input"]
                return DecisionSupport.model_validate(
                    json.loads(data) if isinstance(data, str) else data
                )
        raise ValueError("model response did not contain the structured decision")


def get_provider(name: str | None = None) -> Provider:
    name = name or os.environ.get("LLM_PROVIDER", "fake")
    if name == "fake":
        return FakeProvider()
    if name == "anthropic":
        return ClaudeMessagesProvider(
            "anthropic",
            os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com") + "/v1/messages",
            {"x-api-key": os.environ["ANTHROPIC_API_KEY"]},
            os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5"),
        )
    if name == "foundry":
        # e.g. https://<resource>.services.ai.azure.com/anthropic
        return ClaudeMessagesProvider(
            "foundry",
            os.environ["AZURE_FOUNDRY_ENDPOINT"].rstrip("/") + "/v1/messages",
            {"x-api-key": os.environ["AZURE_FOUNDRY_API_KEY"]},
            os.environ.get("AZURE_FOUNDRY_DEPLOYMENT", "claude-sonnet-4-5"),
        )
    raise ValueError(f"unknown LLM provider: {name}")


async def assess(facts: DecisionInput, provider: Provider | None = None) -> DecisionSupportResult:
    provider = provider or get_provider()
    result = await provider.assess(facts)
    return DecisionSupportResult(
        **result.model_dump(), provider=provider.name, model=provider.model
    )
