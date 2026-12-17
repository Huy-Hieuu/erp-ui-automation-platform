import json
import shutil
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from docai.samples.generate import SPECIMENS, manifest_entry
from docai.tesseract import LOW_CONFIDENCE, field_confidence, read_passport_tesseract

SAMPLES = Path(__file__).resolve().parents[2] / "docai" / "samples"
MANIFEST = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))
TODAY = date(2026, 12, 17)
EXPECTED_FIELDS = (
    "surname",
    "given_names",
    "passport_number",
    "nationality",
    "issuing_country",
    "date_of_birth",
    "sex",
    "expiry_date",
)


def needs_tesseract(test):
    skip = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
    return pytest.mark.ocr(skip(test))


def test_committed_manifest_matches_the_generator() -> None:
    assert [manifest_entry(spec) for spec in SPECIMENS] == MANIFEST
    for entry in MANIFEST:
        assert (SAMPLES / entry["file"]).stat().st_size < 250_000


def test_failed_check_digit_caps_confidence_even_when_the_visual_zone_agrees() -> None:
    assert field_confidence(0.99, False, (True, 0.99)) <= 0.2
    assert field_confidence(0.99, True, (True, 0.99)) > 0.99
    assert field_confidence(0.9, None, (False, 0.0)) < field_confidence(0.9, None, None)


@pytest.mark.parametrize(
    "entry",
    [entry for entry in MANIFEST if entry["scenario"] != "bad_check_digit"],
    ids=lambda entry: entry["file"],
)
@needs_tesseract
def test_reads_valid_samples_exactly(entry: dict[str, str]) -> None:
    extraction = read_passport_tesseract((SAMPLES / entry["file"]).read_bytes(), today=TODAY)

    assert {name: extraction.fields[name].value for name in EXPECTED_FIELDS} == {
        name: entry[name] for name in EXPECTED_FIELDS
    }
    assert extraction.mrz is not None and extraction.mrz.valid
    assert extraction.warnings == []
    assert extraction.overall_confidence >= LOW_CONFIDENCE


@needs_tesseract
def test_bad_check_digit_sample_is_flagged() -> None:
    entry = next(entry for entry in MANIFEST if entry["scenario"] == "bad_check_digit")

    extraction = read_passport_tesseract((SAMPLES / entry["file"]).read_bytes(), today=TODAY)

    assert extraction.mrz is not None
    assert not extraction.mrz.checks["passport_number"]
    number = extraction.fields["passport_number"]
    assert number.value == entry["passport_number"]
    assert number.check_digit_valid is False
    assert number.confidence < LOW_CONFIDENCE
    assert extraction.overall_confidence == number.confidence
    assert "MRZ check digit failed for passport_number" in extraction.warnings
    assert extraction.fields["date_of_birth"].value == entry["date_of_birth"]
    assert extraction.fields["date_of_birth"].check_digit_valid is True


@needs_tesseract
def test_page_without_mrz_asks_for_manual_entry() -> None:
    buffer = BytesIO()
    Image.new("RGB", (800, 560), "white").save(buffer, format="PNG")

    extraction = read_passport_tesseract(buffer.getvalue(), today=TODAY)

    assert extraction.mrz is None
    assert extraction.overall_confidence == 0.0
    assert all(field.value is None for field in extraction.fields.values())
    assert extraction.warnings == ["MRZ not found; enter passport details manually"]
