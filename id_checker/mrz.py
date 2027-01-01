"""Passport machine-readable zone (MRZ), as defined in ICAO Doc 9303 parts 3 and 4.

The MRZ repeats the printed details and protects them with check digits, so it gives an
independent way to catch a misread or altered passport.
"""

import re
from dataclasses import dataclass
from datetime import date

LINE_LENGTH = 44
WEIGHTS = (7, 3, 1)


class MrzError(ValueError):
    """The lines do not have the layout of a passport MRZ."""


@dataclass(frozen=True)
class Mrz:
    issuing_state: str
    last_name: str
    first_names: str
    document_number: str
    date_of_birth: date
    expiry_date: date
    names_cut_short: bool
    """True when the names fill the whole line, so the end may be missing."""
    failed_check_digits: tuple[str, ...]


def check_digit(text: str) -> str:
    def value(char: str) -> int:
        if char == "<":
            return 0
        return int(char) if char.isdigit() else ord(char) - ord("A") + 10

    return str(sum(value(c) * WEIGHTS[i % 3] for i, c in enumerate(text)) % 10)


def parse(lines: list[str], today: date) -> Mrz:
    cleaned = [re.sub(r"\s", "", line).upper() for line in lines]
    if len(cleaned) != 2 or any(len(line) != LINE_LENGTH for line in cleaned):
        raise MrzError("expected two lines of 44 characters")
    if any(re.search(r"[^A-Z0-9<]", line) for line in cleaned):
        raise MrzError("unexpected characters")
    top, bottom = cleaned
    if top[0] != "P":
        raise MrzError("not a passport")

    last_name, _, first_names = top[5:].partition("<<")
    protected = {
        "passport number": (bottom[0:9], bottom[9]),
        "date of birth": (bottom[13:19], bottom[19]),
        "expiry date": (bottom[21:27], bottom[27]),
        "whole line": (bottom[0:10] + bottom[13:20] + bottom[21:43], bottom[43]),
    }
    optional, optional_digit = bottom[28:42], bottom[42]
    # An issuer may leave this digit as "<" when the optional field is empty.
    if not (optional.strip("<") == "" and optional_digit == "<"):
        protected["optional data"] = (optional, optional_digit)

    return Mrz(
        issuing_state=top[2:5],
        last_name=_words(last_name),
        first_names=_words(first_names),
        document_number=bottom[0:9].rstrip("<"),
        date_of_birth=_date(bottom[13:19], latest=today),
        expiry_date=_date(bottom[21:27], latest=None),
        names_cut_short=top[-1] != "<",
        failed_check_digits=tuple(
            name for name, (text, digit) in protected.items() if check_digit(text) != digit
        ),
    )


def _words(text: str) -> str:
    return " ".join(text.replace("<", " ").split())


def _date(text: str, latest: date | None) -> date:
    """Read YYMMDD. Years are 20xx, or 19xx when that would fall after `latest`."""
    try:
        year, month, day = int(text[:2]), int(text[2:4]), int(text[4:])
        value = date(2000 + year, month, day)
        return date(1900 + year, month, day) if latest and value > latest else value
    except ValueError as error:
        raise MrzError("unreadable date") from error
