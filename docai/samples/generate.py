"""Generate synthetic passport data pages for demos and OCR tests.

Every person, state and number here is invented. Run from the repo root:

    uv run python -m docai.samples.generate
"""

import json
import math
import random
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from docai.mrz import check_digit, compose_td3

SAMPLES_DIR = Path(__file__).parent
WIDTH, HEIGHT = 1000, 700
MRZ_TOP = 572
MRZ_PITCH = 21

MONO_FONTS = (
    "/usr/share/fonts/truetype/ocr-b/OCRB.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
    "/Library/Fonts/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
)
SANS_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)
BOLD_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)

STATES = {
    "UTO": ("REPUBLIC OF UTOPIA", "UTOPIAN", (24, 70, 110)),
    "ZZE": ("KINGDOM OF ELDORIA", "ELDORIAN", (110, 40, 52)),
    "ZZM": ("FREE STATE OF MERIDIA", "MERIDIAN", (30, 92, 62)),
}


@dataclass(frozen=True)
class Specimen:
    file: str
    scenario: str
    issuing_country: str
    surname: str
    given_names: str
    passport_number: str
    nationality: str
    date_of_birth: date
    sex: str
    expiry_date: date
    place_of_birth: str
    personal_number: str = ""
    validity_years: int = 10


SPECIMENS = (
    Specimen(
        file="passport_01_clean.png",
        scenario="clean",
        issuing_country="UTO",
        surname="HADDAD",
        given_names="AMIRA NOUR",
        passport_number="X1234567",
        nationality="UTO",
        date_of_birth=date(1990, 4, 12),
        sex="F",
        expiry_date=date(2031, 2, 1),
        place_of_birth="NEW HARBOR",
    ),
    Specimen(
        file="passport_02_clean.png",
        scenario="clean",
        issuing_country="ZZE",
        surname="EL MANSOURI",
        given_names="YOUSSEF KARIM",
        passport_number="ZE7046183",
        nationality="ZZE",
        date_of_birth=date(1985, 11, 3),
        sex="M",
        expiry_date=date(2029, 8, 19),
        place_of_birth="CASTELMAR",
    ),
    Specimen(
        file="passport_03_clean.png",
        scenario="clean",
        issuing_country="ZZM",
        surname="LINDQVIST",
        given_names="SOFIA MEI",
        passport_number="M58214906",
        nationality="ZZM",
        date_of_birth=date(1978, 6, 27),
        sex="F",
        expiry_date=date(2033, 12, 5),
        place_of_birth="PORT VALE",
        personal_number="MR7781204A",
    ),
    Specimen(
        file="passport_04_expiring_soon.png",
        scenario="expiring_soon",
        issuing_country="UTO",
        surname="BENALI",
        given_names="OMAR FAROUK",
        passport_number="X7731052",
        nationality="UTO",
        date_of_birth=date(1972, 1, 30),
        sex="M",
        expiry_date=date(2027, 2, 15),
        place_of_birth="AMBERFORD",
    ),
    Specimen(
        file="passport_05_minor.png",
        scenario="minor",
        issuing_country="UTO",
        surname="OSEI",
        given_names="ZAINAB AMA",
        passport_number="X9045528",
        nationality="UTO",
        date_of_birth=date(2010, 3, 9),
        sex="F",
        expiry_date=date(2029, 5, 20),
        place_of_birth="NEW HARBOR",
        validity_years=5,
    ),
    Specimen(
        file="passport_06_bad_check_digit.png",
        scenario="bad_check_digit",
        issuing_country="ZZE",
        surname="KHALIL",
        given_names="TARIQ SAMI",
        passport_number="ZE3316794",
        nationality="ZZE",
        date_of_birth=date(1995, 9, 14),
        sex="M",
        expiry_date=date(2030, 10, 1),
        place_of_birth="LUMEN BAY",
    ),
)


def _font(paths: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in paths:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def mrz_lines(spec: Specimen) -> list[str]:
    lines = compose_td3(
        issuing_country=spec.issuing_country,
        surname=spec.surname,
        given_names=spec.given_names,
        passport_number=spec.passport_number,
        nationality=spec.nationality,
        date_of_birth=spec.date_of_birth,
        sex=spec.sex,
        expiry_date=spec.expiry_date,
        personal_number=spec.personal_number,
    )
    if spec.scenario == "bad_check_digit":
        # Corrupt only the document number check digit and keep the composite consistent,
        # so exactly one check fails.
        line2 = lines[1]
        wrong = str((int(line2[9]) + 3) % 10)
        tampered = line2[:9] + wrong + line2[10:43]
        composite = check_digit(tampered[0:10] + tampered[13:20] + tampered[21:43])
        lines[1] = f"{tampered}{composite}"
    return lines


def _viz_date(value: date) -> str:
    return value.strftime("%d %b %Y").upper()


def _issue_date(spec: Specimen) -> date:
    expiry = spec.expiry_date
    return date(expiry.year - spec.validity_years, expiry.month, expiry.day)


def _background(draw: ImageDraw.ImageDraw, rng: random.Random, tint: tuple[int, int, int]) -> None:
    pale = tuple(235 + (c * 20) // 255 for c in tint)
    for k in range(18):
        amplitude = 12 + 6 * (k % 4)
        period = 160 + 20 * (k % 5)
        phase = rng.uniform(0, math.tau)
        base_y = 90 + k * 26
        points = [
            (x, base_y + amplitude * math.sin(phase + x * math.tau / period))
            for x in range(0, WIDTH + 1, 4)
        ]
        draw.line(points, fill=pale, width=1)


def _portrait(draw: ImageDraw.ImageDraw, rng: random.Random, tint: tuple[int, int, int]) -> None:
    left, top, right, bottom = 40, 120, 270, 420
    draw.rectangle((left, top, right, bottom), fill=(226, 232, 238), outline=(120, 130, 140))
    for _ in range(7):
        x = rng.randint(left + 10, right - 60)
        y = rng.randint(top + 10, bottom - 60)
        size = rng.randint(30, 90)
        shade = tuple(min(255, c + rng.randint(60, 140)) for c in tint)
        if rng.random() < 0.5:
            draw.ellipse((x, y, x + size, y + size), fill=shade)
        else:
            draw.rectangle((x, y, x + size, y + size // 2), fill=shade)
    label_font = _font(SANS_FONTS, 16)
    draw.text((left + 8, bottom - 26), "PHOTO PLACEHOLDER", fill=(90, 100, 110), font=label_font)


def _field(draw: ImageDraw.ImageDraw, x: int, y: int, label: str, value: str) -> None:
    draw.text((x, y), label, fill=(90, 98, 110), font=_font(SANS_FONTS, 14))
    draw.text((x, y + 17), value, fill=(10, 12, 16), font=_font(BOLD_FONTS, 24))


def _watermark(image: Image.Image) -> Image.Image:
    layer = Image.new("RGBA", (760, 200), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(
        (10, 20), "SPECIMEN", fill=(210, 40, 40, 80), font=_font(BOLD_FONTS, 140)
    )
    rotated = layer.rotate(18, expand=True)
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    overlay.paste(rotated, (150, 140), rotated)
    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def render(spec: Specimen, seed: int) -> Image.Image:
    rng = random.Random(seed)
    state_name, nationality_word, tint = STATES[spec.issuing_country]
    image = Image.new("RGB", (WIDTH, HEIGHT), (250, 248, 240))
    draw = ImageDraw.Draw(image)
    _background(draw, rng, tint)

    draw.rectangle((0, 0, WIDTH, 80), fill=tint)
    draw.text((40, 18), state_name, fill=(255, 255, 255), font=_font(BOLD_FONTS, 34))
    draw.text((WIDTH - 230, 16), "PASSPORT", fill=(255, 255, 255), font=_font(SANS_FONTS, 26))
    draw.text(
        (WIDTH - 230, 50),
        "SPECIMEN - NOT VALID",
        fill=(255, 220, 220),
        font=_font(SANS_FONTS, 14),
    )

    _portrait(draw, rng, tint)
    nationality_text = f"{STATES[spec.nationality][1]} ({spec.nationality})"
    _field(draw, 310, 104, "Type", "P")
    _field(draw, 420, 104, "Code", spec.issuing_country)
    _field(draw, 560, 104, "Passport No.", spec.passport_number)
    _field(draw, 310, 164, "Surname", spec.surname)
    _field(draw, 310, 224, "Given names", spec.given_names)
    _field(draw, 310, 284, "Nationality", nationality_text)
    _field(draw, 310, 344, "Date of birth", _viz_date(spec.date_of_birth))
    _field(draw, 620, 344, "Sex", spec.sex)
    _field(draw, 310, 404, "Place of birth", spec.place_of_birth)
    _field(draw, 310, 464, "Date of issue", _viz_date(_issue_date(spec)))
    _field(draw, 620, 464, "Date of expiry", _viz_date(spec.expiry_date))
    _field(draw, 620, 404, "Authority", f"{nationality_word} PASSPORTS")
    image = _watermark(image)

    draw = ImageDraw.Draw(image)
    draw.rectangle((0, MRZ_TOP - 22, WIDTH, HEIGHT), fill=(252, 252, 250))
    mono = _font(MONO_FONTS, 34)
    for row, line in enumerate(mrz_lines(spec)):
        y = MRZ_TOP + row * 52
        for col, char in enumerate(line):
            draw.text((38 + col * MRZ_PITCH, y), char, fill=(8, 8, 8), font=mono)
    return image


def manifest_entry(spec: Specimen) -> dict[str, str]:
    return {
        "file": spec.file,
        "scenario": spec.scenario,
        "surname": spec.surname,
        "given_names": spec.given_names,
        "passport_number": spec.passport_number,
        "nationality": spec.nationality,
        "issuing_country": spec.issuing_country,
        "date_of_birth": spec.date_of_birth.isoformat(),
        "sex": spec.sex,
        "expiry_date": spec.expiry_date.isoformat(),
    }


def main() -> None:
    entries = []
    for index, spec in enumerate(SPECIMENS):
        render(spec, seed=9303 + index).save(SAMPLES_DIR / spec.file, optimize=True)
        entries.append(manifest_entry(spec))
    manifest = SAMPLES_DIR / "manifest.json"
    manifest.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(entries)} samples and {manifest.name} to {SAMPLES_DIR}")


if __name__ == "__main__":
    main()
