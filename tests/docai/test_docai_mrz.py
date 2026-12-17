from datetime import date

import pytest

from docai.mrz import check_digit, compose_td3, normalize_line, parse_td3

# ICAO Doc 9303 Part 4 specimen passport.
SPECIMEN = [
    "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
    "L898902C36UTO7408122F1204159ZE184226B<<<<<10",
]
TODAY = date(2026, 12, 17)


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ("L898902C3", 6),
        ("740812", 2),
        ("120415", 9),
        ("ZE184226B<<<<<", 1),
        ("L898902C36" + "7408122" + "1204159ZE184226B<<<<<1", 0),
        ("<<<<<<<<<<<<<<", 0),
    ],
)
def test_check_digit_known_vectors(data: str, expected: int) -> None:
    assert check_digit(data) == expected


def test_parse_td3_icao_specimen() -> None:
    result = parse_td3(SPECIMEN, today=TODAY)

    assert result.valid
    assert result.checks == {
        "passport_number": True,
        "date_of_birth": True,
        "expiry_date": True,
        "personal_number": True,
        "composite": True,
    }
    assert result.fields == {
        "document_type": "P",
        "issuing_country": "UTO",
        "surname": "ERIKSSON",
        "given_names": "ANNA MARIA",
        "passport_number": "L898902C3",
        "nationality": "UTO",
        "date_of_birth": "1974-08-12",
        "sex": "F",
        "expiry_date": "2012-04-15",
        "personal_number": "ZE184226B",
    }


def test_birth_dates_pivot_on_current_year_and_expiry_is_always_2000s() -> None:
    lines = compose_td3(
        issuing_country="UTO",
        surname="OSEI",
        given_names="ZAINAB AMA",
        passport_number="X9045528",
        nationality="UTO",
        date_of_birth=date(2010, 3, 9),
        sex="F",
        expiry_date=date(2099, 5, 20),
    )
    assert parse_td3(lines, today=TODAY).fields["date_of_birth"] == "2010-03-09"
    assert parse_td3(lines, today=TODAY).fields["expiry_date"] == "2099-05-20"
    # In 2008 a birth year of "10" cannot be in the future, so it belongs to the 1900s.
    assert parse_td3(lines, today=date(2008, 1, 1)).fields["date_of_birth"] == "1910-03-09"


def test_ocr_confusions_are_repaired_only_where_the_alphabet_is_fixed() -> None:
    line1 = "P<UT0ER1K5SON<<ANNA<MAR1A<<<<<<<<<<<<<<<<<<<"
    # O/I/B in dates and check digits, 0 in the nationality; the document number keeps its C.
    line2 = "L898902C3GUT07408I22F12O4l59ZE184226B<<<<<1O"

    result = parse_td3([line1, line2], today=TODAY)

    assert result.lines == SPECIMEN
    assert result.valid
    assert result.fields["surname"] == "ERIKSSON"
    assert result.fields["passport_number"] == "L898902C3"


def test_document_number_is_not_repaired() -> None:
    line2 = "L8989O2C36UTO7408122F1204159ZE184226B<<<<<10"

    result = parse_td3([SPECIMEN[0], line2], today=TODAY)

    assert result.fields["passport_number"] == "L8989O2C3"
    assert not result.checks["passport_number"]


def test_bad_check_digit_is_detected() -> None:
    line2 = SPECIMEN[1][:9] + "7" + SPECIMEN[1][10:]

    result = parse_td3([SPECIMEN[0], line2], today=TODAY)

    assert not result.valid
    assert not result.checks["passport_number"]
    assert not result.checks["composite"]
    assert result.checks["date_of_birth"]
    assert result.checks["expiry_date"]


def test_names_with_spaces_and_normalized_lengths() -> None:
    line1 = "p<uto el<mansouri<<youssef<karim"  # short, lowercase, with a stray space
    line2 = "L898902C36UTO7408122M1204159ZE184226B«<<<10"

    result = parse_td3([line1, line2], today=TODAY)

    assert result.lines[0] == normalize_line("P<UTOEL<MANSOURI<<YOUSSEF<KARIM")
    assert len(result.lines[0]) == len(result.lines[1]) == 44
    assert result.fields["surname"] == "EL MANSOURI"
    assert result.fields["given_names"] == "YOUSSEF KARIM"
    assert result.checks["composite"]


def test_compose_td3_round_trips_through_the_parser() -> None:
    lines = compose_td3(
        issuing_country="ZZM",
        surname="LINDQVIST",
        given_names="SOFIA MEI",
        passport_number="M58214906",
        nationality="ZZM",
        date_of_birth=date(1978, 6, 27),
        sex="F",
        expiry_date=date(2033, 12, 5),
        personal_number="MR7781204A",
    )

    result = parse_td3(lines, today=TODAY)

    assert result.valid
    assert result.fields["personal_number"] == "MR7781204A"
    assert result.fields["date_of_birth"] == "1978-06-27"


@pytest.mark.parametrize(
    "lines",
    [[SPECIMEN[0]], [SPECIMEN[1], SPECIMEN[0]]],
)
def test_rejects_input_that_is_not_a_td3_mrz(lines: list[str]) -> None:
    with pytest.raises(ValueError):
        parse_td3(lines, today=TODAY)
