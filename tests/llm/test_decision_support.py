import json

import httpx
import pytest
from pydantic import ValidationError

from llm import ClaudeMessagesProvider, DecisionInput, FakeProvider, assess
from llm.providers import TOOL_NAME


def facts(*rules: tuple[str, str]) -> DecisionInput:
    return DecisionInput.model_validate(
        {
            "company_name_en": "Blue Harbor Logistics LLC",
            "company_name_ar": "بلو هاربر للخدمات اللوجستية ذ.م.م",
            "arabic_transliteration": "blw harbr",
            "legal_form": "LLC",
            "activities": ["Freight forwarding"],
            "capital": 150000,
            "shareholders": [
                {
                    "position": 1,
                    "nationality": "UTO",
                    "age_years": 36,
                    "share_percent": 100,
                    "document_confidence": 0.97,
                    "mrz_valid": True,
                }
            ],
            "rule_results": [
                {"code": c, "severity": s, "message": f"{c} message"} for c, s in rules
            ],
        }
    )


async def test_fake_provider_is_deterministic_and_follows_rules() -> None:
    fake = FakeProvider()
    assert (await fake.assess(facts())).recommendation == "approve"
    assert (await fake.assess(facts(("name.similar", "fail")))).recommendation == "reject"
    assert (
        await fake.assess(facts(("document.low_confidence", "warn")))
    ).recommendation == "request_info"
    mismatch = await fake.assess(facts(("name.arabic_mismatch", "warn")))
    assert mismatch.name_assessment.arabic_name_consistent is False
    assert await fake.assess(facts()) == await fake.assess(facts())


async def test_assess_tags_provider_and_model() -> None:
    result = await assess(facts(), FakeProvider())
    assert (result.provider, result.model) == ("fake", "fake-deterministic-1")


def _claude(handler) -> ClaudeMessagesProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ClaudeMessagesProvider(
        "anthropic", "https://llm.test/v1/messages", {"x-api-key": "k"}, "claude-test", client
    )


async def test_claude_provider_forces_structured_tool_output() -> None:
    seen: dict = {}
    answer = {
        "recommendation": "request_info",
        "confidence": 0.7,
        "summary": "Needs a clearer passport scan.",
        "name_assessment": {
            "english_name_ok": True,
            "arabic_name_consistent": True,
            "transliteration": "blw hrbr",
            "notes": "ok",
        },
        "risks": [{"severity": "medium", "text": "Low OCR confidence"}],
        "questions_for_applicant": ["Upload a clearer scan"],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(
            200, json={"content": [{"type": "tool_use", "name": TOOL_NAME, "input": answer}]}
        )

    result = await _claude(handler).assess(facts())
    assert result.recommendation == "request_info"
    assert seen["tool_choice"] == {"type": "tool", "name": TOOL_NAME}
    assert seen["tools"][0]["input_schema"]["properties"]["recommendation"]["enum"] == [
        "approve",
        "reject",
        "request_info",
    ]
    prompt = seen["messages"][0]["content"]
    assert "passport" not in prompt.lower() and "date_of_birth" not in prompt  # minimised input


async def test_claude_provider_rejects_malformed_output() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        bad = {"type": "tool_use", "name": TOOL_NAME, "input": {"recommendation": "maybe"}}
        return httpx.Response(200, json={"content": [bad]})

    with pytest.raises(ValidationError):
        await _claude(handler).assess(facts())
