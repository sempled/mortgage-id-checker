"""Draws the fictional specimen IDs and writes the data that goes with them.

Run with: python scripts/make_specimens.py

The designs are deliberately unlike real documents: plain boxes, a cartoon head, no crest or
security pattern, and SPECIMEN across the front. The people and the ZZ99 postcodes do not exist.
"""

import hashlib
import json
import sys
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from id_checker.mrz import check_digit  # noqa: E402

SAMPLES = ROOT / "id_checker" / "samples"
EXPECTED = ROOT / "evals" / "expected.json"
INK, GREY = "#1c2430", "#5b6675"


@dataclass(frozen=True)
class Person:
    first_names: str
    last_name: str
    born: date
    number: str
    expires: date
    address: tuple[str, str, str] | None = None
    state: str = "GBR"
    country: str = "UNITED KINGDOM"
    licence_issuer: str = "DVLA"
    printed_born: date | None = None
    """Set when the printed date has been altered and no longer matches the code lines."""


def font(size: int, mono: bool = False, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "DejaVuSansMono" if mono else "DejaVuSans"
    path = ROOT / "scripts" / "fonts" / f"{name}{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(path, size)


def mrz_lines(p: Person) -> list[str]:
    names = f"{p.last_name}<<{p.first_names}".upper().replace(" ", "<").replace("-", "<")
    number = p.number.ljust(9, "<")
    born, expires = f"{p.born:%y%m%d}", f"{p.expires:%y%m%d}"
    number, born, expires = (v + check_digit(v) for v in (number, born, expires))
    optional = "<" * 14 + "0"
    whole = check_digit(number + born + expires + optional)
    return [
        f"P<{p.state}{names}".ljust(44, "<")[:44],
        f"{number}{p.state}{born}<{expires}{optional}{whole}",
    ]


def head(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], tint: str, paper: str) -> None:
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    draw.rectangle(box, fill="#ffffff", outline=GREY, width=2)
    middle = left + width // 2
    draw.ellipse((middle - 65, top + 50, middle + 65, top + 200), fill=tint)
    draw.pieslice(
        (middle - 120, top + 225, middle + 120, bottom + height // 3), 180, 360, fill=tint
    )
    draw.rectangle((left, bottom + 1, right, bottom + height // 2), fill=paper)
    draw.rectangle(box, outline=GREY, width=2)


def stamp(image: Image.Image) -> Image.Image:
    layer = Image.new("RGBA", image.size)
    ImageDraw.Draw(layer).text(
        (image.width // 2, image.height // 2),
        "SPECIMEN",
        font=font(150, bold=True),
        fill=(190, 40, 40, 42),
        anchor="mm",
    )
    layer = layer.rotate(18)
    return Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")


def passport(p: Person) -> Image.Image:
    image = Image.new("RGB", (1300, 900), "#f3ece4")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1300, 90), fill="#39465a")
    draw.text((50, 26), f"PASSPORT   {p.country}", font=font(32, bold=True), fill="white")
    draw.text((1250, 32), "FICTIONAL SAMPLE", font=font(24), fill="white", anchor="ra")
    head(draw, (60, 150, 380, 560), "#8aa0b8", paper="#f3ece4")
    fields = [
        ("Type", "P", 430, 130),
        ("Issuing state", p.state, 600, 130),
        ("Passport number", p.number, 880, 130),
        ("Last name", p.last_name.upper(), 430, 230),
        ("First names", p.first_names.upper(), 430, 330),
        ("Date of birth", f"{p.printed_born or p.born:%d %b %Y}".upper(), 430, 430),
        ("Date of expiry", f"{p.expires:%d %b %Y}".upper(), 430, 530),
    ]
    for label, value, x, y in fields:
        draw.text((x, y), label, font=font(20), fill=GREY)
        draw.text((x, y + 28), value, font=font(34, bold=True), fill=INK)
    draw.rectangle((0, 690, 1300, 900), fill="#ffffff")
    for i, line in enumerate(mrz_lines(p)):
        draw.text((50, 730 + i * 65), line, font=font(45, mono=True), fill=INK)
    return stamp(image)


def licence(p: Person) -> Image.Image:
    assert p.address
    image = Image.new("RGB", (1300, 820), "#e9f0ea")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1300, 90), fill="#4f6b58")
    draw.text((50, 26), "DRIVING LICENCE   UK", font=font(32, bold=True), fill="white")
    draw.text((1250, 32), "FICTIONAL SAMPLE", font=font(24), fill="white", anchor="ra")
    head(draw, (80, 150, 380, 540), "#8fae99", paper="#e9f0ea")
    fields = [
        ("1.", p.last_name.upper()),
        ("2.", p.first_names.upper()),
        ("3.", f"{p.born:%d.%m.%Y}"),
        ("4a.", f"{date(p.expires.year - 10, p.expires.month, p.expires.day):%d.%m.%Y}"),
        ("4b.", f"{p.expires:%d.%m.%Y}"),
        ("4c.", p.licence_issuer),
        ("5.", p.number),
        ("8.", p.address[0].upper() + ","),
        ("", f"{p.address[1].upper()}, {p.address[2]}"),
    ]
    for i, (label, value) in enumerate(fields):
        draw.text((430, 130 + i * 68), label, font=font(24), fill=GREY)
        draw.text((500, 124 + i * 68), value, font=font(32, bold=True), fill=INK)
    return stamp(image)


def reading(p: Person, kind: str) -> dict[str, object]:
    is_passport = kind != "uk_driving_licence"
    return {
        "document_type": kind,
        "document_description": {
            "uk_passport": "UK passport",
            "uk_driving_licence": "UK driving licence",
        }.get(kind, f"{p.country.title()} passport"),
        "issuing_country_code": p.state if is_passport else None,
        "first_names": p.first_names.upper(),
        "last_name": p.last_name.upper(),
        "date_of_birth": (p.printed_born or p.born).isoformat(),
        "expiry_date": p.expires.isoformat(),
        "document_number": p.number,
        "address": ", ".join(p.address).upper() if p.address else None,
        "mrz_lines": mrz_lines(p) if is_passport else [],
        "image_problems": [],
    }


ROWAN = Person("Rowan Ellis", "Hartley", date(1988, 3, 14), "000012345", date(2034, 6, 9))
PRIYA = Person(
    "Priya Anjali", "Nair", date(1991, 11, 2), "NAIR9911021PA9XX", date(2033, 8, 21),
    address=("7 Sycamore Road", "Exampleton", "ZZ99 3VZ"),
)  # fmt: skip
OWEN = Person("Owen", "Marsh", date(1975, 7, 30), "000067890", date(2023, 2, 1))
JAMIE = Person(
    "Jamie", "Calder", date(1997, 5, 18), "000024680", date(2032, 10, 4),
    printed_born=date(1979, 5, 18),
)  # fmt: skip
ELENA = Person(
    "Elena", "Voss", date(1985, 1, 9), "U00013579", date(2031, 4, 15),
    state="UTO", country="UTOPIA",
)  # fmt: skip
CALLUM = Person(
    "Callum James", "O'Neil", date(1983, 12, 25), "ONEIL812253CJ9XX", date(2035, 1, 17),
    address=("Flat 2, 31 Harbour Street", "Exampleton", "ZZ99 8QT"),
)  # fmt: skip


def application(p: Person, **changes: str) -> dict[str, str]:
    line, town, postcode = p.address or ("12 Orchard Lane", "Exampleton", "ZZ99 1AB")
    return {
        "first_names": p.first_names,
        "last_name": p.last_name,
        "date_of_birth": (p.printed_born or p.born).isoformat(),
        "address_line": line,
        "town": town,
        "postcode": postcode,
        "property_value": "240000",
        "loan_amount": "180000",
    } | changes


def main() -> None:
    SAMPLES.mkdir(exist_ok=True)
    specimens = {
        "passport.png": (passport(ROWAN), reading(ROWAN, "uk_passport")),
        "licence.png": (licence(PRIYA), reading(PRIYA, "uk_driving_licence")),
        "passport-expired.png": (passport(OWEN), reading(OWEN, "uk_passport")),
        "passport-altered.png": (passport(JAMIE), reading(JAMIE, "uk_passport")),
        "passport-other-country.png": (passport(ELENA), reading(ELENA, "other")),
        "licence-blurred.png": (
            licence(CALLUM).filter(ImageFilter.GaussianBlur(9)),
            reading(CALLUM, "uk_driving_licence") | {"image_problems": ["blurred"]},
        ),
    }
    recorded, expected = {}, {}
    for name, (image, truth) in specimens.items():
        path = SAMPLES / name
        image.save(path, optimize=True)
        expected[name] = truth
        sample = dict(truth)
        if name == "licence-blurred.png":
            sample |= {"document_number": None, "address": None, "date_of_birth": None}
        recorded[hashlib.sha256(path.read_bytes()).hexdigest()] = sample

    scenarios = [
        ("Passport that matches", "passport.png", application(ROWAN), "accepted"),
        ("Licence that matches", "licence.png", application(PRIYA), "accepted"),
        (
            "Someone else's passport", "passport.png",
            application(replace(ROWAN, first_names="Martin", last_name="Hughes")), "rejected",
        ),
        (
            "Licence with an old address", "licence.png",
            application(PRIYA, address_line="18 Mill Court", postcode="ZZ99 5TR"), "rejected",
        ),
        ("Expired passport", "passport-expired.png", application(OWEN), "rejected"),
        (
            "Passport from another country", "passport-other-country.png",
            application(ELENA), "rejected",
        ),
        ("Altered date of birth", "passport-altered.png", application(JAMIE), "needs_review"),
        ("Blurred licence", "licence-blurred.png", application(CALLUM), "needs_review"),
    ]  # fmt: skip
    write_json(SAMPLES / "readings.json", recorded)
    write_json(EXPECTED, expected)
    write_json(
        SAMPLES / "scenarios.json",
        [
            {"title": title, "image": image, "application": details, "expected": decision}
            for title, image, details, decision in scenarios
        ],
    )


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
