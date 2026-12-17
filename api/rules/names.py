"""Company name rules: format, legal suffix, reserved/forbidden words, similarity, Arabic consistency."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from rapidfuzz import fuzz

from api.catalog import LEGAL_FORMS
from api.rules.arabic import has_arabic, normalize_arabic, skeleton, transliterate
from api.rules.models import RuleResult

FORBIDDEN = {"GOVERNMENT", "MINISTRY", "POLICE", "MILITARY", "COURT", "OLYMPIC", "INTERPOL"}
RESERVED = {
    "ROYAL",
    "NATIONAL",
    "FEDERAL",
    "BANK",
    "INSURANCE",
    "CENTRAL",
    "UNIVERSITY",
    "HOSPITAL",
    "ISLAMIC",
}
FORBIDDEN_AR = {"حكومه", "وزاره", "شرطه", "عسكري", "محكمه"}
RESERVED_AR = {
    "ملكي",
    "ملكيه",
    "وطني",
    "وطنيه",
    "اتحادي",
    "بنك",
    "مصرف",
    "تامين",
    "جامعه",
    "مستشفي",
}

LEGAL_SUFFIXES = {"LLC", "L.L.C.", "L.L.C", "EST", "EST.", "BRANCH", "LTD", "FZE", "FZCO"}
# Words that describe rather than distinguish. Two names that differ only in these are "the same".
GENERIC_EN = {
    "AND", "&", "THE", "AL", "EL", "CO", "COMPANY", "GROUP", "HOLDING", "HOLDINGS", "INTERNATIONAL",
    "GENERAL", "TRADING", "SERVICES", "SOLUTIONS", "LOGISTICS", "TECHNOLOGY", "TECHNOLOGIES", "TECH",
    "CONSULTANCY", "CONSULTING", "RESTAURANT", "CAFE", "MANAGEMENT", "ENTERPRISES", "GLOBAL", "FREIGHT",
    "SHIPPING",
}  # fmt: skip
GENERIC_AR = {
    "ذ", "م", "ذمم", "شركه", "مؤسسه", "موسسه", "فرع", "للتجاره", "التجاره", "العامه", "عامه", "للخدمات",
    "الخدمات", "اللوجستيه", "لوجستيه", "للحلول", "الحلول", "التقنيه", "للتقنيه", "تقنيه", "للاستشارات",
    "الاستشارات", "للشحن", "الشحن", "مطعم", "مقهي", "مجموعه", "القابضه", "الدوليه", "دوليه", "و", "ال", "لل",
}  # fmt: skip

_ALLOWED_EN = re.compile(r"^[A-Za-z0-9 &.,'()-]+$")
SIMILAR_FAIL = 92
SIMILAR_WARN = 80
ARABIC_CONSISTENT = 70


@dataclass(frozen=True)
class RegisteredName:
    name_en: str
    name_ar: str | None


def _words_en(name: str) -> list[str]:
    return re.sub(
        r"[^A-Z0-9& ]", " ", name.upper().replace("L.L.C.", "LLC").replace("L.L.C", "LLC")
    ).split()


def distinctive_en(name: str) -> str:
    return " ".join(w for w in _words_en(name) if w not in GENERIC_EN and w not in LEGAL_SUFFIXES)


def distinctive_ar(name: str) -> str:
    words = []
    for word in normalize_arabic(name).split():
        if word in GENERIC_AR:
            continue
        if word.startswith("ال") and len(word) > 3:
            word = word[2:]
        words.append(word)
    return " ".join(words)


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return max(fuzz.token_sort_ratio(a, b), fuzz.token_sort_ratio(skeleton(a), skeleton(b)))


def check_name(
    name_en: str, name_ar: str | None, legal_form: str, registered: Sequence[RegisteredName]
) -> list[RuleResult]:
    results: list[RuleResult] = []

    def add(code: str, severity: str, message: str, field: str = "company_name_en") -> None:
        results.append(
            RuleResult(code=code, category="name", severity=severity, message=message, field=field)
        )  # type: ignore[arg-type]

    name_en = " ".join(name_en.split())
    words = set(_words_en(name_en))

    if not 3 <= len(name_en) <= 60:
        add("name.length", "fail", "English name must be between 3 and 60 characters.")
    if not _ALLOWED_EN.match(name_en):
        add(
            "name.characters",
            "fail",
            "English name may only contain Latin letters, digits and & . , ' ( ) -.",
        )

    form = LEGAL_FORMS.get(legal_form)
    if form and form.suffix:
        last = _words_en(name_en)[-1:] or [""]
        if last[0] != form.suffix:
            add("name.legal_suffix", "fail", f"{form.name} names must end with '{form.suffix}'.")
        else:
            add("name.legal_suffix", "pass", f"Ends with the required '{form.suffix}' suffix.")

    if hits := sorted(words & FORBIDDEN):
        add("name.forbidden_word", "fail", f"Contains a prohibited word: {', '.join(hits)}.")
    if hits := sorted(words & RESERVED):
        add(
            "name.reserved_word",
            "warn",
            f"Contains a reserved word that needs special approval: {', '.join(hits)}.",
        )
    if not distinctive_en(name_en):
        add(
            "name.not_distinctive",
            "fail",
            "Name consists only of generic words and a legal suffix.",
        )

    # Similarity against the register, on the distinctive part, in both scripts.
    mine_en, mine_ar = distinctive_en(name_en), distinctive_ar(name_ar) if name_ar else ""
    best: tuple[float, RegisteredName | None] = (0.0, None)
    for reg in registered:
        score = _similarity(mine_en, distinctive_en(reg.name_en))
        if mine_ar and reg.name_ar:
            score = max(score, fuzz.ratio(mine_ar, distinctive_ar(reg.name_ar)))
        if score > best[0]:
            best = (score, reg)
    score, match = best
    if match and score >= SIMILAR_FAIL:
        add(
            "name.similar",
            "fail",
            f"Too similar to registered company '{match.name_en}' ({score:.0f}% match).",
        )
    elif match and score >= SIMILAR_WARN:
        add(
            "name.similar",
            "warn",
            f"Resembles registered company '{match.name_en}' ({score:.0f}% match).",
        )
    elif mine_en:
        add("name.similar", "pass", "No similar registered name found.")

    if not name_ar:
        add("name.arabic_missing", "warn", "No Arabic name provided.", "company_name_ar")
        return results
    if not has_arabic(name_ar):
        add(
            "name.arabic_script",
            "fail",
            "Arabic name must be written in Arabic script.",
            "company_name_ar",
        )
        return results
    ar_words = set(normalize_arabic(name_ar).split())
    if ar_words & FORBIDDEN_AR:
        add(
            "name.forbidden_word",
            "fail",
            "Arabic name contains a prohibited word.",
            "company_name_ar",
        )
    if ar_words & RESERVED_AR:
        add(
            "name.reserved_word",
            "warn",
            "Arabic name contains a reserved word that needs special approval.",
            "company_name_ar",
        )

    consistency = arabic_consistency(name_en, name_ar)
    if consistency >= ARABIC_CONSISTENT:
        add(
            "name.arabic_consistent",
            "pass",
            f"Arabic name matches the English name ({consistency:.0f}%).",
            "company_name_ar",
        )
    else:
        add(
            "name.arabic_mismatch",
            "warn",
            f"Arabic name does not appear to render the English name ({consistency:.0f}% match).",
            "company_name_ar",
        )
    return results


def arabic_consistency(name_en: str, name_ar: str) -> float:
    """How well the transliterated Arabic distinctive part matches the English distinctive part."""
    en = skeleton(distinctive_en(name_en))
    ar = skeleton(transliterate(distinctive_ar(name_ar)))
    if not en or not ar:
        return 0.0
    return max(fuzz.token_sort_ratio(en, ar), fuzz.ratio(en.replace(" ", ""), ar.replace(" ", "")))
