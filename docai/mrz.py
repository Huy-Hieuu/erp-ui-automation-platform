"""ICAO 9303 TD3 (passport) machine readable zone parsing.

Line 1: ``P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<``
Line 2: ``L898902C36UTO7408122F1204159ZE184226B<<<<<10``
"""

from datetime import date

from docai.models import MrzResult

TD3_LINE_LENGTH = 44
FILLER = "<"

# OCR confusions repaired only where the alphabet of a position is known.
_TO_DIGIT = str.maketrans(
    {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2", "G": "6"}
)
_TO_LETTER = str.maketrans({"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G"})

# Line 2 positions (0-based, end exclusive).
_NUMBER = slice(0, 9)
_NUMBER_CHECK = 9
_NATIONALITY = slice(10, 13)
_BIRTH = slice(13, 19)
_BIRTH_CHECK = 19
_SEX = 20
_EXPIRY = slice(21, 27)
_EXPIRY_CHECK = 27
_PERSONAL = slice(28, 42)
_PERSONAL_CHECK = 42
_COMPOSITE_CHECK = 43

_LINE2_NUMERIC = (_NUMBER_CHECK, *range(13, 20), *range(21, 28), _PERSONAL_CHECK, _COMPOSITE_CHECK)
_LINE2_ALPHA = (*range(10, 13), _SEX)
_LINE1_ALPHA = (0, *range(2, TD3_LINE_LENGTH))


def _char_value(char: str) -> int:
    if char.isdigit():
        return int(char)
    if "A" <= char <= "Z":
        return ord(char) - ord("A") + 10
    if char == FILLER:
        return 0
    raise ValueError(f"invalid MRZ character {char!r}")


def check_digit(data: str) -> int:
    """ICAO 9303 check digit: weights 7-3-1, digits as-is, A-Z as 10-35, '<' as 0."""
    weights = (7, 3, 1)
    return sum(_char_value(c) * weights[i % 3] for i, c in enumerate(data)) % 10


def normalize_line(raw: str) -> str:
    """Uppercase, drop whitespace, expand guillemets and pad or cut to 44 characters."""
    line = "".join(raw.upper().split())
    line = line.replace("«", "<<").replace("‹", "<")
    return line[:TD3_LINE_LENGTH].ljust(TD3_LINE_LENGTH, FILLER)


def _translate_positions(line: str, positions: tuple[int, ...], table: dict[int, str]) -> str:
    chars = list(line)
    for pos in positions:
        chars[pos] = chars[pos].translate(table)
    return "".join(chars)


def repair_ocr_confusions(line1: str, line2: str) -> tuple[str, str]:
    """Fix letter/digit confusions in positions whose alphabet is fixed by ICAO 9303.

    Alphanumeric fields (document number, personal number) are left untouched because
    either reading could be correct there.
    """
    line1 = _translate_positions(line1, _LINE1_ALPHA, _TO_LETTER)
    line2 = _translate_positions(line2, _LINE2_NUMERIC, _TO_DIGIT)
    line2 = _translate_positions(line2, _LINE2_ALPHA, _TO_LETTER)
    return line1, line2


def _check(data: str, digit_char: str, *, allow_filler: bool = False) -> bool:
    if digit_char == FILLER:
        return allow_filler and set(data) <= {FILLER}
    if not digit_char.isdigit():
        return False
    try:
        return check_digit(data) == int(digit_char)
    except ValueError:
        return False


def _mrz_date(yymmdd: str, *, pivot_year: int | None) -> str | None:
    """YYMMDD to YYYY-MM-DD. Birth dates use a pivot; expiry dates (pivot None) are 20xx."""
    if not yymmdd.isdigit():
        return None
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:])
    century = 1900 if pivot_year is not None and yy > pivot_year % 100 else 2000
    try:
        return date(century + yy, mm, dd).isoformat()
    except ValueError:
        return None


def _clean(text: str) -> str:
    return " ".join(text.replace(FILLER, " ").split())


def _names(name_field: str) -> tuple[str, str]:
    surname, _, given = name_field.partition("<<")
    return _clean(surname), _clean(given)


def parse_td3(lines: list[str], *, today: date | None = None) -> MrzResult:
    """Parse a TD3 MRZ into fields and per-check validity.

    Lines are normalized to 44 characters and OCR letter/digit confusions are repaired in
    positions that are strictly numeric or strictly alphabetic.
    """
    if len(lines) != 2:
        raise ValueError(f"TD3 MRZ has 2 lines, got {len(lines)}")
    line1, line2 = repair_ocr_confusions(normalize_line(lines[0]), normalize_line(lines[1]))
    if line1[0] != "P":
        raise ValueError("TD3 MRZ line 1 must start with 'P'")

    today = today or date.today()
    surname, given_names = _names(line1[5:])
    composite_data = line2[0:10] + line2[13:20] + line2[21:43]
    checks = {
        "passport_number": _check(line2[_NUMBER], line2[_NUMBER_CHECK]),
        "date_of_birth": _check(line2[_BIRTH], line2[_BIRTH_CHECK]),
        "expiry_date": _check(line2[_EXPIRY], line2[_EXPIRY_CHECK]),
        "personal_number": _check(line2[_PERSONAL], line2[_PERSONAL_CHECK], allow_filler=True),
        "composite": _check(composite_data, line2[_COMPOSITE_CHECK]),
    }
    sex = line2[_SEX]
    candidates = {
        "document_type": _clean(line1[0:2]),
        "issuing_country": _clean(line1[2:5]),
        "surname": surname,
        "given_names": given_names,
        "passport_number": _clean(line2[_NUMBER]),
        "nationality": _clean(line2[_NATIONALITY]),
        "date_of_birth": _mrz_date(line2[_BIRTH], pivot_year=today.year),
        "sex": "X" if sex == FILLER else sex,
        "expiry_date": _mrz_date(line2[_EXPIRY], pivot_year=None),
        "personal_number": _clean(line2[_PERSONAL]),
    }
    fields = {name: value for name, value in candidates.items() if value}
    return MrzResult(
        format="TD3",
        lines=[line1, line2],
        valid=all(checks.values()),
        checks=checks,
        fields=fields,
    )


def compose_td3(
    *,
    issuing_country: str,
    surname: str,
    given_names: str,
    passport_number: str,
    nationality: str,
    date_of_birth: date,
    sex: str,
    expiry_date: date,
    personal_number: str = "",
) -> list[str]:
    """Build a valid TD3 MRZ. Used by the sample generator and tests."""

    def mrz_text(text: str) -> str:
        return FILLER.join(text.upper().replace("-", " ").split())

    names = f"{mrz_text(surname)}<<{mrz_text(given_names)}"
    line1 = f"P<{issuing_country:<<3}{names}"[:TD3_LINE_LENGTH].ljust(TD3_LINE_LENGTH, FILLER)
    number = passport_number.ljust(9, FILLER)
    personal = personal_number.ljust(14, FILLER)
    birth = date_of_birth.strftime("%y%m%d")
    expiry = expiry_date.strftime("%y%m%d")
    personal_check = FILLER if not personal_number else str(check_digit(personal))
    body = (
        f"{number}{check_digit(number)}{nationality:<<3}{birth}{check_digit(birth)}{sex}"
        f"{expiry}{check_digit(expiry)}{personal}{personal_check}"
    )
    composite = check_digit(body[0:10] + body[13:20] + body[21:43])
    return [line1, f"{body}{composite}"]
