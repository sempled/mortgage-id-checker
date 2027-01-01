"""Driver numbers on licences issued in Great Britain.

A GB driver number encodes the holder's surname, date of birth and initials, so it can be
compared with the details printed beside it. Example: Morgan, Sarah Meredyth, 11 March 1976
gives MORGA 753116 SM 9IJ, where 5 is added to the first month digit for women.

The last three characters are check characters whose method is not published, so they are not
verified here. Northern Ireland licences use a plain 8-digit number that encodes nothing.
"""

import re
from datetime import date

from id_checker.text import letters_only, name_words

GB_NUMBER = re.compile(r"[A-Z]{1,5}9{0,4}\d{6}[A-Z][A-Z9][A-Z0-9]{3}")
NI_NUMBER = re.compile(r"\d{8}")


def is_northern_ireland(number: str) -> bool:
    return NI_NUMBER.fullmatch(number) is not None


def has_gb_format(number: str) -> bool:
    return len(number) == 16 and GB_NUMBER.fullmatch(number) is not None


def mismatches(number: str, last_name: str, first_names: str, born: date) -> list[str]:
    """Name the parts of a GB driver number that disagree with the printed details."""
    found = []
    surname = letters_only(last_name)
    # DVLA shortens a leading MAC to MC.
    variants = {surname, re.sub(r"^MAC", "MC", surname)}
    if number[:5] not in {v[:5].ljust(5, "9") for v in variants}:
        found.append("surname")

    year, month = f"{born.year % 100:02d}", f"{born.month:02d}"
    female_month = f"{born.month + 50:02d}"
    if number[5:11] not in {f"{year[0]}{m}{born.day:02d}{year[1]}" for m in (month, female_month)}:
        found.append("date of birth")

    initials = "".join(word[0] for word in name_words(first_names))
    if number[11:13] != initials[:2].ljust(2, "9"):
        found.append("initials")
    return found
