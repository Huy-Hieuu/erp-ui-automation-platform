import base64
import json
from datetime import date
from typing import Any

import httpx
import pytest

from docai.azure import AzureDocumentIntelligence, AzureDocumentIntelligenceError
from docai.mrz import compose_td3

ENDPOINT = "https://docai-demo.cognitiveservices.example.test"
OPERATION = (
    f"{ENDPOINT}/documentintelligence/documentModels/prebuilt-idDocument/analyzeResults/op-1"
)
IMAGE = b"\x89PNG fake passport bytes"


def _mrz_text(passport_number_check: str | None = None) -> str:
    line1, line2 = compose_td3(
        issuing_country="UTO",
        surname="HADDAD",
        given_names="AMIRA NOUR",
        passport_number="X1234567",
        nationality="UTO",
        date_of_birth=date(1990, 4, 12),
        sex="F",
        expiry_date=date(2031, 2, 1),
    )
    if passport_number_check is not None:
        line2 = line2[:9] + passport_number_check + line2[10:]
    return f"{line1}\n{line2}"


def _analyze_result(mrz_text: str) -> dict[str, Any]:
    def string(value: str, confidence: float) -> dict[str, Any]:
        return {"type": "string", "valueString": value, "content": value, "confidence": confidence}

    def day(value: str, confidence: float) -> dict[str, Any]:
        return {"type": "date", "valueDate": value, "content": value, "confidence": confidence}

    def country(value: str, confidence: float) -> dict[str, Any]:
        return {"type": "countryRegion", "valueCountryRegion": value, "confidence": confidence}

    return {
        "apiVersion": "2024-11-30",
        "modelId": "prebuilt-idDocument",
        "documents": [
            {
                "docType": "idDocument.passport",
                "confidence": 0.99,
                "fields": {
                    "DocumentNumber": string("X1234567", 0.97),
                    "FirstName": string("Amira Nour", 0.95),
                    "LastName": string("Haddad", 0.96),
                    "DateOfBirth": day("1990-04-12", 0.94),
                    "DateOfExpiration": day("2031-02-01", 0.93),
                    "Nationality": country("UTO", 0.92),
                    "Sex": string("F", 0.91),
                    "CountryRegion": country("UTO", 0.9),
                    "MachineReadableZone": string(mrz_text, 0.98),
                },
            }
        ],
    }


class FakeAzure:
    """Mock transport for the analyze call plus `running_polls` polls before success."""

    def __init__(self, result: dict[str, Any] | None, *, running_polls: int = 2) -> None:
        self.result = result
        self.running_polls = running_polls
        self.polls = 0
        self.posted: dict[str, Any] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Ocp-Apim-Subscription-Key"] == "test-key"
        if request.method == "POST":
            assert (
                request.url.path
                == "/documentintelligence/documentModels/prebuilt-idDocument:analyze"
            )
            assert request.url.params["api-version"] == "2024-11-30"
            self.posted = json.loads(request.content)
            return httpx.Response(
                202, headers={"Operation-Location": OPERATION, "Retry-After": "1"}
            )
        assert str(request.url) == OPERATION
        self.polls += 1
        if self.polls <= self.running_polls:
            return httpx.Response(200, json={"status": "running"})
        if self.result is None:
            return httpx.Response(
                200, json={"status": "failed", "error": {"code": "InvalidContent"}}
            )
        return httpx.Response(200, json={"status": "succeeded", "analyzeResult": self.result})


def _reader(
    fake: FakeAzure, sleeps: list[float], timeout_s: float = 60.0
) -> AzureDocumentIntelligence:
    return AzureDocumentIntelligence(
        f"{ENDPOINT}/",
        "test-key",
        client=httpx.Client(transport=httpx.MockTransport(fake)),
        timeout_s=timeout_s,
        sleep=sleeps.append,
    )


def test_maps_fields_after_polling_with_backoff() -> None:
    fake = FakeAzure(_analyze_result(_mrz_text()))
    sleeps: list[float] = []

    extraction = _reader(fake, sleeps).read_passport(IMAGE)

    assert base64.b64decode(fake.posted["base64Source"]) == IMAGE
    assert fake.polls == 3
    assert sleeps == [1.0, 1.5, 2.25]
    assert extraction.provider == "azure"
    values = {name: field.value for name, field in extraction.fields.items()}
    assert values == {
        "surname": "HADDAD",
        "given_names": "AMIRA NOUR",
        "passport_number": "X1234567",
        "nationality": "UTO",
        "date_of_birth": "1990-04-12",
        "sex": "F",
        "expiry_date": "2031-02-01",
        "issuing_country": "UTO",
    }
    assert all(field.source == "azure" for field in extraction.fields.values())
    assert extraction.fields["surname"].confidence == 0.96
    assert extraction.fields["passport_number"].check_digit_valid is True
    assert extraction.fields["surname"].check_digit_valid is None
    assert extraction.mrz is not None and extraction.mrz.valid
    assert extraction.overall_confidence == 0.91
    assert extraction.warnings == []


def test_failed_mrz_check_digit_downgrades_the_field() -> None:
    fake = FakeAzure(_analyze_result(_mrz_text(passport_number_check="0")), running_polls=0)

    extraction = _reader(fake, []).read_passport(IMAGE)

    number = extraction.fields["passport_number"]
    assert number.value == "X1234567"
    assert number.check_digit_valid is False
    assert number.confidence < 0.6
    assert extraction.fields["date_of_birth"].check_digit_valid is True
    assert extraction.overall_confidence == number.confidence
    assert "MRZ check digit failed for passport_number" in extraction.warnings
    assert "Low confidence: passport_number" in extraction.warnings


def test_mrz_fills_fields_azure_did_not_return() -> None:
    result = _analyze_result(_mrz_text())
    del result["documents"][0]["fields"]["DocumentNumber"]
    fake = FakeAzure(result, running_polls=0)

    extraction = _reader(fake, []).read_passport(IMAGE)

    number = extraction.fields["passport_number"]
    assert (number.value, number.source, number.check_digit_valid) == ("X1234567", "mrz", True)


def test_failed_analysis_raises() -> None:
    with pytest.raises(AzureDocumentIntelligenceError, match="InvalidContent"):
        _reader(FakeAzure(None, running_polls=0), []).read_passport(IMAGE)


def test_polling_gives_up_after_timeout() -> None:
    sleeps: list[float] = []
    fake = FakeAzure(_analyze_result(_mrz_text()), running_polls=1000)

    with pytest.raises(AzureDocumentIntelligenceError, match="did not finish"):
        _reader(fake, sleeps, timeout_s=10).read_passport(IMAGE)

    assert sum(sleeps) >= 10
    assert fake.polls == len(sleeps)
