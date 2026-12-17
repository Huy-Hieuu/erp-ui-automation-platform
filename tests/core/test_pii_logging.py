import logging

import pytest

from core.logging import RedactingFilter, TextFormatter, redact_text


@pytest.fixture
def capture() -> tuple[logging.Logger, list[str]]:
    lines: list[str] = []

    class ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(self.format(record))

    handler = ListHandler()
    handler.addFilter(RedactingFilter())
    handler.setFormatter(TextFormatter())
    logger = logging.getLogger("test.pii")
    logger.handlers[:] = [handler]
    logger.propagate = False
    return logger, lines


def test_patterns_are_scrubbed() -> None:
    text = redact_text(
        "P<UTOHADDAD<<AMIRA<NOUR<<<<<<<<<<<<<<<<<<<<< X1234567 a@b.example 1990-04-12 12/04/1990"
    )
    assert text == "[MRZ] [PASSPORT] [EMAIL] [DATE] [DATE]"


def test_message_args_extras_and_exceptions_are_redacted(capture) -> None:
    logger, lines = capture
    try:
        raise ValueError("bad passport X1234567")
    except ValueError:
        logger.exception(
            "failed for %s", "owner@example.com", extra={"full_name": "AMIRA HADDAD", "job_id": 7}
        )
    out = "\n".join(lines)
    for secret in ("X1234567", "owner@example.com", "AMIRA"):
        assert secret not in out
    assert "job_id=7" in out and "full_name=[REDACTED]" in out
