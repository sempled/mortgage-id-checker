"""Normalising names and addresses so that layout differences do not cause mismatches."""

import re
import unicodedata

TITLES = {"MR", "MRS", "MISS", "MS", "MX", "DR", "REV", "SIR", "LADY", "PROF"}
# Letters that do not split into a base letter plus an accent.
SPECIAL_LETTERS = str.maketrans({"Ø": "O", "Æ": "AE", "Œ": "OE", "Ł": "L", "Đ": "D", "Þ": "TH"})
ADDRESS_WORDS = {
    "ST": "STREET", "RD": "ROAD", "AVE": "AVENUE", "LN": "LANE", "DR": "DRIVE", "CT": "COURT",
    "CRES": "CRESCENT", "PL": "PLACE", "GDNS": "GARDENS", "TERR": "TERRACE", "SQ": "SQUARE",
    "APT": "FLAT", "APARTMENT": "FLAT",
}  # fmt: skip


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.upper().translate(SPECIAL_LETTERS))
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def letters_only(text: str) -> str:
    return re.sub(r"[^A-Z]", "", _plain(text))


def name_words(text: str) -> list[str]:
    """Split a name into words. Apostrophes join (O'NEIL), hyphens separate (ANNE-MARIE)."""
    joined = re.sub(r"['’`.]", "", _plain(text))
    words = re.findall(r"[A-Z]+", joined)
    return words[1:] if len(words) > 1 and words[0] in TITLES else words


def address_words(text: str) -> list[str]:
    words = re.findall(r"[A-Z0-9]+", re.sub(r"['’`.]", "", _plain(text)))
    return [ADDRESS_WORDS.get(word, word) for word in words]


def compact(text: str) -> str:
    """Upper-case letters and digits only, for postcodes and document numbers."""
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def edit_distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, char_b in enumerate(b, 1):
            previous, row[j] = (
                row[j],
                min(row[j] + 1, row[j - 1] + 1, previous + (char_a != char_b)),
            )
    return row[-1]
