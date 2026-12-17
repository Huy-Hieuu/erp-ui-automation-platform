"""Azure AI Document Intelligence passport reader over plain REST (prebuilt-idDocument).

The prebuilt model reads the visual zone and the MRZ. Its field values are cross-checked
against our own TD3 parse of the MRZ text: a failed check digit downgrades the field.
"""

import base64
import os
import time
from collections.abc import Callable
from typing import Any

import httpx

from docai.models import CORE_FIELDS, FIELD_NAMES, FieldReading, MrzResult, PassportExtraction
from docai.mrz import TD3_LINE_LENGTH, parse_td3

API_VERSION = "2024-11-30"
MODEL_ID = "prebuilt-idDocument"
LOW_CONFIDENCE = 0.6

# Azure field name -> our field name.
AZURE_FIELDS = {
    "LastName": "surname",
    "FirstName": "given_names",
    "DocumentNumber": "passport_number",
    "Nationality": "nationality",
    "DateOfBirth": "date_of_birth",
    "Sex": "sex",
    "DateOfExpiration": "expiry_date",
    "CountryRegion": "issuing_country",
}
CHECKED_FIELDS = ("passport_number", "date_of_birth", "expiry_date")


class AzureDocumentIntelligenceError(RuntimeError):
    pass


def _field_value(field: dict[str, Any]) -> str | None:
    for key in ("valueDate", "valueCountryRegion", "valueString"):
        if field.get(key):
            return str(field[key])
    return field.get("content") or None


def _normalize(name: str, value: str) -> str:
    if name in ("date_of_birth", "expiry_date"):
        return value
    return " ".join(value.upper().replace("-", " ").split())


def _mrz_lines(text: str) -> list[str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) == 1 and len(lines[0]) == 2 * TD3_LINE_LENGTH:
        return [lines[0][:TD3_LINE_LENGTH], lines[0][TD3_LINE_LENGTH:]]
    return lines


class AzureDocumentIntelligence:
    def __init__(
        self,
        endpoint: str,
        key: str,
        *,
        client: httpx.Client | None = None,
        timeout_s: float = 60.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._key = key
        self._client = client
        self._timeout_s = timeout_s
        self._sleep = sleep

    @classmethod
    def from_env(cls) -> "AzureDocumentIntelligence | None":
        endpoint = os.environ.get("AZURE_DI_ENDPOINT")
        key = os.environ.get("AZURE_DI_KEY")
        return cls(endpoint, key) if endpoint and key else None

    def read_passport(self, image: bytes) -> PassportExtraction:
        if self._client is not None:
            return _to_extraction(self._analyze(self._client, image))
        with httpx.Client(timeout=30.0) as client:
            return _to_extraction(self._analyze(client, image))

    def _analyze(self, client: httpx.Client, image: bytes) -> dict[str, Any]:
        headers = {"Ocp-Apim-Subscription-Key": self._key}
        response = client.post(
            f"{self._endpoint}/documentintelligence/documentModels/{MODEL_ID}:analyze",
            params={"api-version": API_VERSION},
            headers=headers,
            json={"base64Source": base64.b64encode(image).decode("ascii")},
        )
        response.raise_for_status()
        operation_url = response.headers["Operation-Location"]
        delay = float(response.headers.get("Retry-After", 1.0))
        waited = 0.0
        while True:
            if waited >= self._timeout_s:
                raise AzureDocumentIntelligenceError(
                    f"analysis did not finish within {self._timeout_s:.0f}s"
                )
            self._sleep(delay)
            waited += delay
            poll = client.get(operation_url, headers=headers)
            poll.raise_for_status()
            body = poll.json()
            status = body.get("status")
            if status == "succeeded":
                return body.get("analyzeResult") or {}
            if status in ("failed", "canceled"):
                code = (body.get("error") or {}).get("code", "unknown")
                raise AzureDocumentIntelligenceError(f"analysis {status}: {code}")
            delay = min(delay * 1.5, 5.0)


def _parse_mrz(fields: dict[str, Any], warnings: list[str]) -> MrzResult | None:
    zone = fields.get("MachineReadableZone")
    text = _field_value(zone) if zone else None
    if not text:
        return None
    try:
        return parse_td3(_mrz_lines(text))
    except ValueError:
        warnings.append("MRZ could not be parsed")
        return None


def _to_extraction(result: dict[str, Any]) -> PassportExtraction:
    documents = result.get("documents") or []
    azure_fields: dict[str, Any] = documents[0].get("fields", {}) if documents else {}
    warnings: list[str] = [] if documents else ["No identity document detected"]
    mrz = _parse_mrz(azure_fields, warnings)
    if mrz is not None:
        warnings += [
            f"MRZ check digit failed for {name}" for name, ok in mrz.checks.items() if not ok
        ]
    by_name = {ours: azure_fields.get(theirs) for theirs, ours in AZURE_FIELDS.items()}

    fields: dict[str, FieldReading] = {}
    for name in FIELD_NAMES:
        reading = _field_reading(name, by_name.get(name), azure_fields, mrz, warnings)
        fields[name] = reading
        if reading.value is None:
            warnings.append(f"Missing field: {name}")
    warnings += [
        f"Low confidence: {name}"
        for name in CORE_FIELDS
        if fields[name].value is not None and fields[name].confidence < LOW_CONFIDENCE
    ]
    return PassportExtraction(
        provider="azure",
        fields=fields,
        mrz=mrz,
        overall_confidence=min(fields[name].confidence for name in CORE_FIELDS),
        warnings=warnings,
    )


def _field_reading(
    name: str,
    field: dict[str, Any] | None,
    azure_fields: dict[str, Any],
    mrz: MrzResult | None,
    warnings: list[str],
) -> FieldReading:
    value = _field_value(field) if field else None
    confidence = float(field.get("confidence", 0.0)) if field else 0.0
    source = "azure"
    mrz_value = mrz.fields.get(name) if mrz else None
    if value is None and mrz_value is not None:
        # Azure found the MRZ but not this visual field: use the MRZ reading.
        value, source = mrz_value, "mrz"
        confidence = float(azure_fields["MachineReadableZone"].get("confidence", 0.0))
    if value is None:
        return FieldReading(name=name, value=None, confidence=0.0, source="azure")

    value = _normalize(name, value)
    check_valid = None
    if mrz is not None and mrz_value is not None:
        if name in CHECKED_FIELDS and not mrz.checks[name]:
            check_valid = False
            confidence *= 0.2
        elif _normalize(name, mrz_value) != value:
            warnings.append(f"Azure value disagrees with MRZ for {name}")
            confidence *= 0.75
        elif name in CHECKED_FIELDS:
            check_valid = True
    return FieldReading(
        name=name,
        value=value,
        confidence=round(confidence, 3),
        source=source,
        check_digit_valid=check_valid,
    )
