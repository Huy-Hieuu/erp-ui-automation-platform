import pytest

from api.rules.arabic import normalize_arabic, skeleton, transliterate
from api.rules.names import RegisteredName, arabic_consistency, check_name

REGISTER = [
    RegisteredName("NOUR AL MADINAH GENERAL TRADING LLC", "نور المدينه للتجارة العامة ذ.م.م"),
    RegisteredName("FALCON CREST TECHNOLOGIES LLC", "فالكون كرست للتقنية ذ.م.م"),
]


def by_code(results, code):
    return [r for r in results if r.code == code]


def test_clean_name_passes_everything() -> None:
    results = check_name(
        "Blue Harbor Logistics LLC", "بلو هاربر للخدمات اللوجستية ذ.م.م", "LLC", REGISTER
    )
    assert {r.severity for r in results} == {"pass"}, results


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("Blue Harbor Logistics", "name.legal_suffix"),
        ("Ministry Of Fun LLC", "name.forbidden_word"),
        ("General Trading LLC", "name.not_distinctive"),
        ("Star & Moon LLC!", "name.characters"),
    ],
)
def test_failing_names(name: str, code: str) -> None:
    assert by_code(check_name(name, None, "LLC", REGISTER), code)[0].severity == "fail"


def test_reserved_word_needs_approval() -> None:
    [result] = by_code(
        check_name("Royal Orchid Events LLC", None, "LLC", REGISTER), "name.reserved_word"
    )
    assert result.severity == "warn"


@pytest.mark.parametrize(
    "name",
    [
        "Noor Al Madina Trading LLC",  # spelling variant + different generic words
        "NOUR ALMADINAH L.L.C.",  # punctuation and spacing
        "Falcon Krest Solutions LLC",  # phonetic variant (c/k)
    ],
)
def test_similar_to_registered_name_fails(name: str) -> None:
    [result] = by_code(check_name(name, None, "LLC", REGISTER), "name.similar")
    assert result.severity == "fail", result.message


def test_similarity_also_checked_in_arabic() -> None:
    results = check_name("Bright City Trading LLC", "نُورُ المَدِينَة للتجارة ذ.م.م", "LLC", REGISTER)
    assert by_code(results, "name.similar")[0].severity == "fail"


def test_arabic_normalisation_folds_variants_and_diacritics() -> None:
    assert normalize_arabic("أَحْمَد") == normalize_arabic("احمد")
    assert normalize_arabic("مدينة") == normalize_arabic("مدينه")
    assert normalize_arabic("مـــدينة") == "مدينه"  # tatweel


def test_transliteration_skeletons_match_common_spellings() -> None:
    assert skeleton("Mohammed") == skeleton("Muhamad") == skeleton(transliterate("محمد"))
    assert skeleton("Noor") == skeleton("Nour") == skeleton(transliterate("نور"))


def test_arabic_name_consistency() -> None:
    assert arabic_consistency("Cedar Bridge Consulting LLC", "سيدار بريدج للاستشارات ذ.م.م") >= 70
    assert arabic_consistency("Blue Harbor Logistics LLC", "نجمة الصحراء ذ.م.م") < 70
    results = check_name("Blue Harbor Logistics LLC", "نجمة الصحراء ذ.م.م", "LLC", REGISTER)
    assert by_code(results, "name.arabic_mismatch")[0].severity == "warn"


def test_arabic_name_must_be_arabic_script() -> None:
    results = check_name("Blue Harbor Logistics LLC", "Blue Harbor", "LLC", REGISTER)
    assert by_code(results, "name.arabic_script")[0].severity == "fail"
