"""Offline passport reader: Tesseract OCR on the MRZ, cross-checked against the visual zone.

The MRZ is printed at a fixed pitch, so the reader first segments each MRZ row into its 44
glyph cells. Filler ``<`` glyphs are recognized by shape (they are shorter than letters and
digits) and blanked out, because Tesseract's LSTM model miscounts long ``<`` runs. Tesseract
then reads the remaining characters with per-character boxes and confidences, and each
character is placed in the cell it overlaps. If segmentation does not yield two 44-cell rows
(noisy photos, touching glyphs) the reader falls back to plain line OCR.
"""

import re
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from itertools import pairwise
from statistics import median

import pytesseract
from PIL import Image, ImageDraw, ImageOps
from rapidfuzz import fuzz, process

from docai.models import CORE_FIELDS, FIELD_NAMES, FieldReading, MrzResult, PassportExtraction
from docai.mrz import FILLER, TD3_LINE_LENGTH, normalize_line, parse_td3

ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
MRZ_ROW_CONFIG = f"--psm 7 -c tessedit_char_whitelist={ALNUM} -c hocr_char_boxes=1"
MRZ_TEXT_CONFIG = f"--psm 6 -c tessedit_char_whitelist={ALNUM}{FILLER}"
VIZ_CONFIG = "--psm 11"
# Fraction of the page height where the MRZ search band starts; widened if nothing is found.
MRZ_BANDS = (0.5, 0.0)
TARGET_MRZ_WIDTH = 2000
BORDER = 20
MIN_ROW_HEIGHT = 8
FILLER_HEIGHT_RATIO = 0.75
LOW_CONFIDENCE = 0.6
VIZ_MATCH_SCORE = 90

# MRZ line and character span that each field is read from.
FIELD_SPAN = {
    "issuing_country": (0, slice(2, 5)),
    "surname": (0, slice(5, 44)),
    "given_names": (0, slice(5, 44)),
    "passport_number": (1, slice(0, 10)),
    "nationality": (1, slice(10, 13)),
    "date_of_birth": (1, slice(13, 20)),
    "sex": (1, slice(20, 21)),
    "expiry_date": (1, slice(21, 28)),
}
CHECKED_FIELDS = ("passport_number", "date_of_birth", "expiry_date")
VIZ_FIELDS = ("surname", "given_names", "passport_number")

# Letters and digits that OCR confuses, folded to one form before comparing VIZ and MRZ text.
_FOLD_CONFUSIONS = str.maketrans("OQDILZSBG", "000112586")

_HOCR_CHAR = re.compile(
    r"<span class='ocrx_cinfo' title='x_bboxes (\d+) \d+ (\d+) \d+; x_conf ([\d.]+)'>([^<]+)</span>"
)

Box = tuple[int, int, int, int]  # left, top, right, bottom


@dataclass(frozen=True)
class MrzLine:
    text: str
    confidences: list[float]  # one 0..1 value per character
    top: int  # pixel row in the binarized band


@dataclass(frozen=True)
class MrzRead:
    result: MrzResult
    confidences: tuple[list[float], list[float]]
    top: int  # first MRZ pixel row in the original page


def _otsu_threshold(gray: Image.Image) -> int:
    histogram = gray.histogram()
    total = sum(histogram)
    weighted_total = sum(i * count for i, count in enumerate(histogram))
    background_weight = 0
    background_sum = 0.0
    best_threshold, best_variance = 127, -1.0
    for level, count in enumerate(histogram):
        background_weight += count
        if background_weight == 0:
            continue
        foreground_weight = total - background_weight
        if foreground_weight == 0:
            break
        background_sum += level * count
        background_mean = background_sum / background_weight
        foreground_mean = (weighted_total - background_sum) / foreground_weight
        variance = background_weight * foreground_weight * (background_mean - foreground_mean) ** 2
        if variance > best_variance:
            best_threshold, best_variance = level, variance
    return best_threshold


def _binarize(gray: Image.Image, target_width: int) -> tuple[Image.Image, float]:
    """Upscale to the target width, apply an Otsu threshold and add a white border."""
    scale = max(1.0, target_width / gray.width)
    if scale > 1.0:
        gray = gray.resize((round(gray.width * scale), round(gray.height * scale)), Image.LANCZOS)
    threshold = _otsu_threshold(gray)
    binary = gray.point(lambda value: 255 if value > threshold else 0)
    return ImageOps.expand(binary, border=BORDER, fill=255), scale


def _ink_runs(ink: Image.Image, *, axis: int, min_length: int = 1) -> list[tuple[int, int]]:
    """Runs of rows (axis 0) or columns (axis 1) that contain any ink."""
    size = (1, ink.height) if axis == 0 else (ink.width, 1)
    profile = ink.convert("F").resize(size, Image.BOX).load()
    length = size[1] if axis == 0 else size[0]
    runs, start = [], None
    for i in range(length + 1):
        has_ink = i < length and profile[(0, i) if axis == 0 else (i, 0)] > 0
        if has_ink and start is None:
            start = i
        elif not has_ink and start is not None:
            if i - start >= min_length:
                runs.append((start, i))
            start = None
    return runs


def _text_rows(binary: Image.Image) -> list[list[Box]]:
    """Segment a binarized image into text rows, each a list of glyph boxes."""
    ink = ImageOps.invert(binary)
    rows = []
    for top, bottom in _ink_runs(ink, axis=0, min_length=MIN_ROW_HEIGHT):
        strip = ink.crop((0, top, ink.width, bottom))
        glyphs = []
        for left, right in _ink_runs(strip, axis=1):
            _, glyph_top, _, glyph_bottom = strip.crop((left, 0, right, strip.height)).getbbox()
            glyphs.append((left, top + glyph_top, right, top + glyph_bottom))
        rows.append(glyphs)
    return rows


def _read_glyph_row(binary: Image.Image, glyphs: list[Box]) -> MrzLine:
    tallest = max(bottom - top for _, top, _, bottom in glyphs)
    filler = [bottom - top < FILLER_HEIGHT_RATIO * tallest for _, top, _, bottom in glyphs]
    top = min(box[1] for box in glyphs)
    bottom = max(box[3] for box in glyphs)
    strip = binary.crop((0, top, binary.width, bottom))
    draw = ImageDraw.Draw(strip)
    for (left, _, right, _), is_filler in zip(glyphs, filler, strict=True):
        if is_filler:
            draw.rectangle((left, 0, right - 1, strip.height), fill=255)
    strip = ImageOps.expand(strip, border=BORDER, fill=255)
    hocr = pytesseract.image_to_pdf_or_hocr(strip, extension="hocr", config=MRZ_ROW_CONFIG)

    centers = [(left + right) / 2 + BORDER for left, _, right, _ in glyphs]
    best: dict[int, tuple[str, float]] = {}
    for x0, x1, conf, char in _HOCR_CHAR.findall(hocr.decode()):
        center = (int(x0) + int(x1)) / 2
        slot = min(range(len(centers)), key=lambda i: abs(centers[i] - center))
        if not filler[slot] and (slot not in best or float(conf) > best[slot][1]):
            best[slot] = (char, float(conf))
    text, confidences = [], []
    for slot, is_filler in enumerate(filler):
        char, conf = (FILLER, 100.0) if is_filler else best.get(slot, ("?", 0.0))
        text.append(char)
        confidences.append(conf / 100)
    return MrzLine("".join(text), confidences, top)


def _mrz_from_glyphs(binary: Image.Image) -> list[MrzLine] | None:
    rows = [row for row in _text_rows(binary) if len(row) == TD3_LINE_LENGTH]
    if len(rows) < 2:
        return None
    return [_read_glyph_row(binary, row) for row in rows[-2:]]


def _mrz_from_text(binary: Image.Image) -> list[MrzLine] | None:
    """Fallback: plain line OCR with one confidence per line."""
    data = pytesseract.image_to_data(
        binary, config=MRZ_TEXT_CONFIG, output_type=pytesseract.Output.DICT
    )
    grouped: dict[tuple[int, int, int], list[tuple[str, float, int]]] = {}
    for text, conf, top, block, par, line in zip(
        data["text"],
        data["conf"],
        data["top"],
        data["block_num"],
        data["par_num"],
        data["line_num"],
        strict=True,
    ):
        if text.strip() and float(conf) >= 0:
            grouped.setdefault((block, par, line), []).append((text.strip(), float(conf), top))
    lines = []
    for words in grouped.values():
        text = "".join(word for word, _, _ in words)
        if abs(len(text) - TD3_LINE_LENGTH) > 4 or FILLER not in text:
            continue
        weight = sum(len(word) for word, _, _ in words)
        conf = sum(len(word) * c for word, c, _ in words) / weight / 100
        top = min(t for _, _, t in words)
        lines.append(MrzLine(normalize_line(text), [conf] * TD3_LINE_LENGTH, top))
    for first, second in pairwise(lines):
        if first.text.startswith("P"):
            return [first, second]
    return None


def _read_mrz(page: Image.Image, today: date | None) -> MrzRead | None:
    for band in MRZ_BANDS:
        band_top = round(page.height * band)
        crop = page.crop((0, band_top, page.width, page.height))
        binary, scale = _binarize(crop, TARGET_MRZ_WIDTH)
        lines = _mrz_from_glyphs(binary) or _mrz_from_text(binary)
        if lines is None:
            continue
        try:
            result = parse_td3([line.text for line in lines], today=today)
        except ValueError:
            continue
        top = band_top + max(0, round((lines[0].top - BORDER) / scale))
        return MrzRead(result, (lines[0].confidences, lines[1].confidences), top)
    return None


def _viz_words(page: Image.Image, mrz_top: int) -> list[tuple[str, float]]:
    zone = page.crop((0, 0, page.width, max(1, mrz_top)))
    binary, _ = _binarize(zone, page.width * 2)
    data = pytesseract.image_to_data(binary, config=VIZ_CONFIG, output_type=pytesseract.Output.DICT)
    return [
        (text.strip().upper(), float(conf) / 100)
        for text, conf in zip(data["text"], data["conf"], strict=True)
        if text.strip() and float(conf) >= 0
    ]


def _viz_agreement(value: str, words: list[tuple[str, float]]) -> tuple[bool, float]:
    """Whether every token of an MRZ value appears in the visual zone, plus mean word confidence."""
    texts = [text.translate(_FOLD_CONFUSIONS) for text, _ in words]
    confidences = []
    for token in value.split():
        match = process.extractOne(token.translate(_FOLD_CONFUSIONS), texts, scorer=fuzz.ratio)
        if match is None or match[1] < VIZ_MATCH_SCORE:
            return False, 0.0
        confidences.append(words[match[2]][1])
    return True, sum(confidences) / len(confidences)


def _span_confidence(line: str, confidences: list[float], span: slice) -> float:
    """Median character confidence over the span, ignoring fillers.

    The median absorbs the occasional zero-confidence character that Tesseract's LSTM
    reports for a correctly read glyph at a word boundary.
    """
    values = [c for char, c in zip(line[span], confidences[span], strict=True) if char != FILLER]
    return median(values or confidences[span])


def field_confidence(ocr: float, check_valid: bool | None, viz: tuple[bool, float] | None) -> float:
    """Combine OCR confidence with visual-zone and check-digit evidence into 0..1.

    Visual-zone agreement closes half the remaining gap to 1 (weighted by its own OCR
    confidence) and disagreement costs a quarter. The check digit is applied last so that a
    failed check always caps the field at 0.2, whatever else agrees.
    """
    confidence = ocr
    if viz is not None:
        agrees, viz_confidence = viz
        if agrees:
            confidence = 1 - (1 - confidence) * (1 - 0.5 * viz_confidence)
        else:
            confidence *= 0.75
    if check_valid is True:
        confidence = 0.6 + 0.4 * confidence
    elif check_valid is False:
        confidence = 0.2 * confidence
    return round(min(1.0, max(0.0, confidence)), 3)


def _missing_mrz() -> PassportExtraction:
    fields = {
        name: FieldReading(name=name, value=None, confidence=0.0, source="mrz")
        for name in FIELD_NAMES
    }
    return PassportExtraction(
        provider="tesseract",
        fields=fields,
        mrz=None,
        overall_confidence=0.0,
        warnings=["MRZ not found; enter passport details manually"],
    )


def read_passport_tesseract(image: bytes, *, today: date | None = None) -> PassportExtraction:
    page = ImageOps.exif_transpose(Image.open(BytesIO(image))).convert("L")
    mrz = _read_mrz(page, today)
    if mrz is None:
        return _missing_mrz()

    result = mrz.result
    words = _viz_words(page, mrz.top)
    warnings = [
        f"MRZ check digit failed for {check}" for check, ok in result.checks.items() if not ok
    ]
    fields: dict[str, FieldReading] = {}
    for name in FIELD_NAMES:
        value = result.fields.get(name)
        line_index, span = FIELD_SPAN[name]
        ocr = _span_confidence(result.lines[line_index], mrz.confidences[line_index], span)
        check_valid = result.checks[name] if name in CHECKED_FIELDS else None
        viz = None
        if value is not None and name in VIZ_FIELDS and words:
            viz = _viz_agreement(value, words)
            if not viz[0]:
                warnings.append(f"Visual zone does not confirm MRZ for {name}")
        confidence = field_confidence(ocr, check_valid, viz)
        if line_index == 1 and not result.checks["composite"]:
            confidence = round(confidence * 0.8, 3)
        if value is None:
            confidence = 0.0
            warnings.append(f"Unreadable field: {name}")
        fields[name] = FieldReading(
            name=name,
            value=value,
            confidence=confidence,
            source="mrz",
            check_digit_valid=check_valid,
        )
    warnings += [
        f"Low confidence: {name}"
        for name in CORE_FIELDS
        if fields[name].value is not None and fields[name].confidence < LOW_CONFIDENCE
    ]
    return PassportExtraction(
        provider="tesseract",
        fields=fields,
        mrz=result,
        overall_confidence=min(fields[name].confidence for name in CORE_FIELDS),
        warnings=warnings,
    )
