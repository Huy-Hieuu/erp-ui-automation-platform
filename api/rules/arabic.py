"""Arabic normalisation and transliteration for name checks.

Arabic names arrive with optional diacritics, letter variants (أ إ آ ا), tatweel stretching and
presentation forms. Two spellings of the same name must compare equal, and an Arabic name must be
comparable with its English counterpart. We do that in three steps:
1. `normalize_arabic`: canonical Arabic (no diacritics, unified letter variants).
2. `transliterate`: rough Latin rendering, letter by letter.
3. `skeleton`: a consonant skeleton of any Latin string, so "Noor", "Nour" and "نور" all become "nr".
"""

import re
import unicodedata

_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_VARIANTS = str.maketrans(
    {"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي", "ء": ""}
)
_NON_LETTERS = re.compile(r"[^\u0621-\u064A\s]")

_TRANSLIT = {
    "ا": "a", "ب": "b", "ت": "t", "ث": "th", "ج": "j", "ح": "h", "خ": "kh", "د": "d", "ذ": "dh",
    "ر": "r", "ز": "z", "س": "s", "ش": "sh", "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "",
    "غ": "gh", "ف": "f", "ق": "q", "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h", "و": "w",
    "ي": "y", "پ": "p", "چ": "ch", "گ": "g", "ڤ": "v",
}  # fmt: skip

# Digraphs first, then single letters that sound alike across the two scripts.
_SKELETON_MAP = [
    ("kh", "k"), ("gh", "g"), ("sh", "s"), ("ch", "s"), ("th", "t"), ("dh", "d"), ("ph", "f"),
    ("ck", "k"), ("ce", "se"), ("ci", "si"), ("cy", "sy"), ("q", "k"), ("c", "k"), ("x", "ks"), ("z", "s"), ("p", "b"), ("v", "f"), ("j", "g"),
]  # fmt: skip

ARABIC_LETTERS = re.compile(r"[\u0600-\u06FF]")


def has_arabic(text: str) -> bool:
    return bool(ARABIC_LETTERS.search(text))


def normalize_arabic(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _DIACRITICS.sub("", text).translate(_VARIANTS)
    text = _NON_LETTERS.sub(" ", text)
    return " ".join(text.split())


def transliterate(text: str) -> str:
    words = []
    for word in normalize_arabic(text).split():
        if word.startswith("ال") and len(word) > 3:  # definite article: "al-"
            word = word[2:]
            prefix = "al "
        else:
            prefix = ""
        words.append(prefix + "".join(_TRANSLIT.get(ch, "") for ch in word))
    return " ".join(words)


def skeleton(latin: str) -> str:
    """Consonant skeleton: lower-case, merge similar sounds, drop vowels/semi-vowels and repeats."""
    text = re.sub(
        r"[^a-z ]",
        "",
        unicodedata.normalize("NFKD", latin).encode("ascii", "ignore").decode().lower(),
    )
    for src, dst in _SKELETON_MAP:
        text = text.replace(src, dst)
    words = []
    for word in text.split():
        word = re.sub(r"[aeiouwyh]", "", word) if len(word) > 1 else word
        word = re.sub(r"(.)\1+", r"\1", word)
        if word:
            words.append(word)
    return " ".join(words)
