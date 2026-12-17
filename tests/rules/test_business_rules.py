from datetime import date
from decimal import Decimal

from api.rules.business import ShareholderIn, check_activities, check_shareholders

TODAY = date(2026, 12, 17)


def codes(results, severity):
    return {r.code for r in results if r.severity == severity}


def sh(**overrides) -> ShareholderIn:
    base = {
        "full_name": "TEST PERSON",
        "nationality": "UTO",
        "passport_number": "X1234567",
        "date_of_birth": date(1990, 4, 12),
        "passport_expiry": date(2031, 2, 1),
        "share_percent": Decimal(100),
        "document": None,
    }
    return ShareholderIn(**{**base, **overrides})


def doc(valid: bool = True, confidence: float = 0.97, passport: str = "X1234567") -> dict:
    return {
        "mrz": {"valid": valid, "checks": {"passport_number": valid, "date_of_birth": True}},
        "fields": {
            "passport_number": {"value": passport, "confidence": confidence},
            "date_of_birth": {"value": "1990-04-12", "confidence": 0.99},
            "expiry_date": {"value": "2031-02-01", "confidence": 0.99},
            "nationality": {"value": "UTO", "confidence": 0.99},
        },
    }


def test_valid_activities_and_capital() -> None:
    results = check_activities(["5229", "6201"], Decimal(150_000), "LLC")
    assert codes(results, "fail") == set() and codes(results, "warn") == set()


def test_finance_cannot_mix_with_trading_and_needs_more_capital() -> None:
    results = check_activities(["6419", "4711"], Decimal(150_000), "LLC")
    assert {"activity.incompatible", "capital.minimum"} <= codes(results, "fail")
    assert "activity.external_approval" in codes(results, "warn")


def test_unknown_activity() -> None:
    assert "activity.unknown" in codes(check_activities(["0000"], Decimal(60_000), "LLC"), "fail")


def test_shares_must_total_100() -> None:
    results = check_shareholders(
        [sh(share_percent=Decimal(60)), sh(passport_number="Y7654321", share_percent=Decimal(30))],
        "LLC",
        TODAY,
    )
    assert "shareholder.total_shares" in codes(results, "fail")


def test_minor_and_expired_passport_fail() -> None:
    results = check_shareholders(
        [sh(date_of_birth=date(2010, 6, 1), passport_expiry=date(2026, 1, 1))], "LLC", TODAY
    )
    assert {"shareholder.minor", "document.expired"} <= codes(results, "fail")


def test_passport_expiring_soon_warns() -> None:
    assert "document.expiring" in codes(
        check_shareholders([sh(passport_expiry=date(2027, 2, 15))], "LLC", TODAY), "warn"
    )


def test_sole_establishment_has_one_owner() -> None:
    two = [sh(share_percent=Decimal(50)), sh(passport_number="Y7654321", share_percent=Decimal(50))]
    assert "shareholder.count" in codes(check_shareholders(two, "SOLE", TODAY), "fail")


def test_duplicate_passports_fail() -> None:
    two = [sh(share_percent=Decimal(50)), sh(share_percent=Decimal(50))]
    assert "shareholder.duplicate" in codes(check_shareholders(two, "LLC", TODAY), "fail")


def test_document_checks() -> None:
    assert "document.verified" in codes(
        check_shareholders([sh(document=doc())], "LLC", TODAY), "pass"
    )
    assert "document.mrz_check_failed" in codes(
        check_shareholders([sh(document=doc(valid=False))], "LLC", TODAY), "fail"
    )
    assert "document.low_confidence" in codes(
        check_shareholders([sh(document=doc(confidence=0.5))], "LLC", TODAY), "warn"
    )
    assert "document.mismatch" in codes(
        check_shareholders([sh(document=doc(passport="X1234568"))], "LLC", TODAY), "warn"
    )
    assert "document.missing" in codes(check_shareholders([sh()], "LLC", TODAY), "warn")


def test_rule_messages_never_contain_personal_data() -> None:
    results = check_shareholders(
        [sh(document=doc(passport="X1234568"), date_of_birth=date(2010, 6, 1))], "LLC", TODAY
    )
    text = " ".join(r.message for r in results)
    assert "X123456" not in text and "TEST PERSON" not in text and "2010" not in text
