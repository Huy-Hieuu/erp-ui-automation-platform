"""Passport document AI: offline Tesseract MRZ reader or Azure AI Document Intelligence."""

import logging
import time

from docai.azure import AzureDocumentIntelligence
from docai.models import FieldReading, MrzResult, PassportExtraction
from docai.tesseract import read_passport_tesseract

__all__ = ["FieldReading", "MrzResult", "PassportExtraction", "read_passport"]

logger = logging.getLogger("docai")


def read_passport(image: bytes) -> PassportExtraction:
    """Read a passport data page. Uses Azure when AZURE_DI_ENDPOINT and AZURE_DI_KEY are set.

    Only non-PII metadata is logged: never field values or MRZ text.
    """
    started = time.perf_counter()
    azure = AzureDocumentIntelligence.from_env()
    extraction = azure.read_passport(image) if azure else read_passport_tesseract(image)
    logger.info(
        "passport read provider=%s bytes=%d mrz_found=%s mrz_valid=%s "
        "overall_confidence=%.3f warnings=%d duration_ms=%d",
        extraction.provider,
        len(image),
        extraction.mrz is not None,
        extraction.mrz.valid if extraction.mrz else None,
        extraction.overall_confidence,
        len(extraction.warnings),
        (time.perf_counter() - started) * 1000,
    )
    return extraction
