"""The decision. Plain, deterministic Python: no AI call happens in this module.

FAIL means the document cannot be used for this application. REVIEW means a person should look,
because the evidence is incomplete or contradicts itself.
"""

import re
from datetime import date, timedelta

from id_checker import driver_number, mrz
from id_checker.models import Application, Check, CheckReport, Decision, DocumentReading, Status
from id_checker.text import address_words, compact, edit_distance, letters_only, name_words

DOCUMENT_NAMES = {"uk_passport": "UK passport", "uk_driving_licence": "UK driving licence"}
POSTCODE = re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})\b")
MINIMUM_AGE = 18


def evaluate(
    application: Application, reading: DocumentReading, today: date, read_by: str
) -> CheckReport:
    accepted_type = _document_type(reading)
    checks = [accepted_type]
    if accepted_type.status is not Status.FAIL:
        checks += [
            _expiry(reading, today),
            _first_names(application, reading),
            _last_name(application, reading),
            _date_of_birth(application, reading, today),
        ]
        if reading.document_type == "uk_passport":
            checks.append(_passport_mrz(reading, today))
        else:
            checks += [_address(application, reading), _driver_number(reading)]
        checks.append(_image(reading))

    decision = _decide(checks)
    return CheckReport(
        decision=decision,
        summary=_summarise(decision, checks),
        document_type=DOCUMENT_NAMES.get(reading.document_type, "Not accepted"),
        document_number_masked=_mask(reading.document_number),
        read_by=read_by,
        checks=checks,
    )


def _decide(checks: list[Check]) -> Decision:
    statuses = {check.status for check in checks}
    if Status.FAIL in statuses:
        return Decision.REJECTED
    return Decision.NEEDS_REVIEW if Status.REVIEW in statuses else Decision.ACCEPTED


def _summarise(decision: Decision, checks: list[Check]) -> str:
    if decision is Decision.ACCEPTED:
        return "The ID is an accepted type, in date, and matches the application."
    wanted = Status.FAIL if decision is Decision.REJECTED else Status.REVIEW
    return " ".join(check.detail for check in checks if check.status is wanted)


def _document_type(reading: DocumentReading) -> Check:
    name = "Document type"
    if reading.document_type == "other":
        return Check(
            name=name,
            status=Status.FAIL,
            detail="Only a UK passport or UK driving licence is accepted.",
            document_value=reading.document_description,
        )
    label = DOCUMENT_NAMES[reading.document_type]
    if reading.document_type == "uk_passport":
        # Do not rely on the model's label alone: the issuing state must also say GBR.
        states = {compact(reading.issuing_country_code or "")} - {""}
        if reading.mrz_lines:
            states.add(reading.mrz_lines[0].replace(" ", "")[2:5].upper())
        if not states:
            return Check(
                name=name,
                status=Status.REVIEW,
                detail="The passport's issuing country could not be read.",
                document_value=label,
            )
        if states != {"GBR"}:
            return Check(
                name=name,
                status=Status.FAIL,
                detail="The passport was not issued by the United Kingdom.",
                document_value=", ".join(sorted(states)),
            )
    return Check(
        name=name,
        status=Status.PASS,
        detail=f"{label} is an accepted document.",
        document_value=label,
    )


def _expiry(reading: DocumentReading, today: date) -> Check:
    name, expiry = "In date", reading.expiry_date
    if expiry is None:
        return _unreadable(name, "expiry date")
    shown = _show(expiry)
    if expiry < today:
        status, detail = Status.FAIL, f"The document expired on {shown}."
    elif (expiry - timedelta(days=90)) < today:
        status, detail = Status.REVIEW, f"The document expires in under 3 months on {shown}."
    else:
        status, detail = Status.PASS, f"The document is valid until {shown}."
    return Check(name=name, status=status, detail=detail, document_value=shown)


def _first_names(application: Application, reading: DocumentReading) -> Check:
    name = "First names"
    if not reading.first_names or not name_words(reading.first_names):
        return _unreadable(name, "first names", application.first_names)
    given, printed = name_words(application.first_names), name_words(reading.first_names)

    if given == printed:
        status, detail = Status.PASS, "First names match."
    elif given and given[0] == printed[0]:
        # People often leave out a middle name or give an initial. A different one is a conflict.
        fits = all(
            a == b or (len(a) == 1 and b.startswith(a)) or (len(b) == 1 and a.startswith(b))
            for a, b in zip(given[1:], printed[1:], strict=False)
        )
        if fits and len(given) <= len(printed):
            status, detail = Status.PASS, "First name matches; the ID shows fuller middle names."
        else:
            status, detail = Status.REVIEW, "The first name matches but the middle names differ."
    elif given and _nearly(given[0], printed[0]):
        status, detail = Status.REVIEW, "The first names are spelled slightly differently."
    else:
        status, detail = Status.FAIL, "The first names do not match."
    return Check(
        name=name,
        status=status,
        detail=detail,
        application_value=application.first_names,
        document_value=reading.first_names,
    )


def _last_name(application: Application, reading: DocumentReading) -> Check:
    name = "Last name"
    if not reading.last_name or not letters_only(reading.last_name):
        return _unreadable(name, "last name", application.last_name)
    given, printed = letters_only(application.last_name), letters_only(reading.last_name)
    if given == printed:
        status, detail = Status.PASS, "Last name matches."
    elif _nearly(given, printed):
        status, detail = Status.REVIEW, "The last names are spelled slightly differently."
    else:
        status, detail = Status.FAIL, "The last names do not match."
    return Check(
        name=name,
        status=status,
        detail=detail,
        application_value=application.last_name,
        document_value=reading.last_name,
    )


def _date_of_birth(application: Application, reading: DocumentReading, today: date) -> Check:
    name, given, printed = "Date of birth", application.date_of_birth, reading.date_of_birth
    if printed is None:
        return _unreadable(name, "date of birth", _show(given))
    birthday_passed = (today.month, today.day) >= (printed.month, printed.day)
    age = today.year - printed.year - (not birthday_passed)
    if given != printed:
        status, detail = Status.FAIL, "The dates of birth do not match."
    elif age < MINIMUM_AGE:
        status, detail = Status.FAIL, f"The applicant must be at least {MINIMUM_AGE}."
    else:
        status, detail = Status.PASS, "Date of birth matches."
    return Check(
        name=name,
        status=status,
        detail=detail,
        application_value=_show(given),
        document_value=_show(printed),
    )


def _address(application: Application, reading: DocumentReading) -> Check:
    name = "Address"
    given = f"{application.address_line}, {application.town}, {application.postcode.upper()}"
    if not reading.address:
        return _unreadable(name, "address", given)
    found = POSTCODE.search(reading.address.upper())
    printed_words = address_words(reading.address)
    line_words = address_words(application.address_line)
    if not found:
        status, detail = Status.REVIEW, "No postcode could be read on the licence."
    elif compact("".join(found.groups())) != compact(application.postcode):
        status, detail = Status.FAIL, "The address on the licence has a different postcode."
    elif _contains_run(printed_words, line_words):
        status, detail = Status.PASS, "Address matches."
    else:
        status = Status.REVIEW
        detail = "The postcode matches but the first line of the address is different."
    return Check(
        name=name,
        status=status,
        detail=detail,
        application_value=given,
        document_value=reading.address,
    )


def _passport_mrz(reading: DocumentReading, today: date) -> Check:
    name = "Passport code lines"
    try:
        zone = mrz.parse(reading.mrz_lines, today)
    except mrz.MrzError:
        return Check(
            name=name,
            status=Status.REVIEW,
            detail="The code lines at the foot of the passport could not be read.",
        )
    if zone.failed_check_digits:
        return Check(
            name=name,
            status=Status.REVIEW,
            detail="Check digits failed in the passport code lines for: "
            f"{', '.join(zone.failed_check_digits)}.",
        )
    differs = []
    if reading.document_number and zone.document_number != compact(reading.document_number):
        differs.append("passport number")
    if reading.date_of_birth and zone.date_of_birth != reading.date_of_birth:
        differs.append("date of birth")
    if reading.expiry_date and zone.expiry_date != reading.expiry_date:
        differs.append("expiry date")
    if reading.last_name and not _same_mrz_name(zone, zone.last_name, reading.last_name):
        differs.append("last name")
    if reading.first_names and not _same_mrz_name(zone, zone.first_names, reading.first_names):
        differs.append("first names")
    if differs:
        return Check(
            name=name,
            status=Status.REVIEW,
            detail=f"The passport code lines disagree with the printed {' and '.join(differs)}.",
        )
    return Check(
        name=name,
        status=Status.PASS,
        detail="Check digits are correct and agree with the printed details.",
    )


def _driver_number(reading: DocumentReading) -> Check:
    name = "Driver number"
    number = compact(reading.document_number or "")
    if not number:
        return _unreadable(name, "driver number")
    if driver_number.is_northern_ireland(number):
        return Check(
            name=name,
            status=Status.PASS,
            detail="Northern Ireland number, which has no details to compare.",
        )
    if not driver_number.has_gb_format(number):
        return Check(
            name=name, status=Status.REVIEW, detail="The driver number has an unexpected format."
        )
    if not (reading.last_name and reading.first_names and reading.date_of_birth):
        return Check(
            name=name,
            status=Status.REVIEW,
            detail="The driver number could not be compared with the printed details.",
        )
    differs = driver_number.mismatches(
        number, reading.last_name, reading.first_names, reading.date_of_birth
    )
    if differs:
        return Check(
            name=name,
            status=Status.REVIEW,
            detail=f"The driver number disagrees with the printed {' and '.join(differs)}.",
        )
    return Check(
        name=name,
        status=Status.PASS,
        detail="The driver number agrees with the printed name and date of birth.",
    )


def _image(reading: DocumentReading) -> Check:
    name = "Image quality"
    if not reading.image_problems:
        return Check(name=name, status=Status.PASS, detail="The image is clear.")
    problems = ", ".join(problem.replace("_", " ") for problem in reading.image_problems)
    return Check(name=name, status=Status.REVIEW, detail=f"Problem with the image: {problems}.")


def _unreadable(name: str, field: str, application_value: str | None = None) -> Check:
    return Check(
        name=name,
        status=Status.REVIEW,
        detail=f"The {field} could not be read.",
        application_value=application_value,
    )


def _nearly(a: str, b: str) -> bool:
    return min(len(a), len(b)) >= 4 and edit_distance(a, b) == 1


def _same_mrz_name(zone: mrz.Mrz, in_mrz: str, printed: str) -> bool:
    """The MRZ may cut long names short, and spells some accented letters with two letters."""
    short, full = letters_only(in_mrz), letters_only(printed)
    expanded = printed.upper().translate(
        str.maketrans({"Ä": "AE", "Ö": "OE", "Ü": "UE", "Ø": "OE", "Å": "AA"})
    )
    options = (full, letters_only(expanded))
    return any(short == o or (zone.names_cut_short and o.startswith(short)) for o in options)


def _contains_run(words: list[str], run: list[str]) -> bool:
    return bool(run) and any(
        words[i : i + len(run)] == run for i in range(len(words) - len(run) + 1)
    )


def _mask(number: str | None) -> str | None:
    if not number:
        return None
    return "•" * max(len(compact(number)) - 3, 0) + compact(number)[-3:]


def _show(value: date) -> str:
    return f"{value.day} {value:%B %Y}"
