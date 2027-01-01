from datetime import date

import pytest

from id_checker.models import Decision, Status
from id_checker.rules import evaluate
from tests.conftest import TODAY


def run(application, reading, **changes):
    return evaluate(application, reading.model_copy(update=changes), TODAY, "test")


def status(report, name):
    return next(check.status for check in report.checks if check.name == name)


def test_matching_documents_are_accepted(
    passport_application, passport, licence_application, licence
):
    assert run(passport_application, passport).decision is Decision.ACCEPTED
    assert run(licence_application, licence).decision is Decision.ACCEPTED


def test_other_document_types_are_rejected_without_comparing_details(
    passport_application, passport
):
    report = run(passport_application, passport, document_type="other")
    assert report.decision is Decision.REJECTED
    assert len(report.checks) == 1


def test_foreign_passport_is_rejected_even_if_the_model_calls_it_british(
    passport_application, passport
):
    lines = [passport.mrz_lines[0].replace("GBR", "FRA", 1), passport.mrz_lines[1]]
    report = run(passport_application, passport, mrz_lines=lines)
    assert report.decision is Decision.REJECTED


@pytest.mark.parametrize(
    ("expiry", "expected"),
    [
        (date(2026, 12, 31), Status.FAIL),
        (TODAY, Status.REVIEW),
        (None, Status.REVIEW),
        (date(2027, 3, 31), Status.REVIEW),
        (date(2027, 4, 1), Status.PASS),
    ],
)
def test_expiry(licence_application, licence, expiry, expected):
    report = run(licence_application, licence, expiry_date=expiry)
    assert status(report, "In date") is expected


@pytest.mark.parametrize(
    ("given", "printed", "expected"),
    [
        ("Priya", "PRIYA ANJALI", Status.PASS),
        ("Priya A", "MISS PRIYA ANJALI", Status.PASS),
        ("Zoë", "ZOE", Status.PASS),
        ("Anne-Marie", "ANNE MARIE", Status.PASS),
        ("Priya Rose", "PRIYA ANJALI", Status.REVIEW),
        ("Priya Anjali", "PRIYA", Status.REVIEW),
        ("Prija", "PRIYA", Status.REVIEW),
        ("Martin", "PRIYA", Status.FAIL),
        ("Priya", None, Status.REVIEW),
    ],
)
def test_first_names(licence_application, licence, given, printed, expected):
    application = licence_application.model_copy(update={"first_names": given})
    assert status(run(application, licence, first_names=printed), "First names") is expected


@pytest.mark.parametrize(
    ("given", "printed", "expected"),
    [
        ("O'Neil", "O’NEIL", Status.PASS),
        ("Smith Jones", "SMITH-JONES", Status.PASS),
        ("Hartly", "HARTLEY", Status.REVIEW),
        ("Lee", "LEA", Status.FAIL),
        ("Hughes", "HARTLEY", Status.FAIL),
    ],
)
def test_last_name(licence_application, licence, given, printed, expected):
    application = licence_application.model_copy(update={"last_name": given})
    assert status(run(application, licence, last_name=printed), "Last name") is expected


def test_wrong_date_of_birth_is_rejected(licence_application, licence):
    application = licence_application.model_copy(update={"date_of_birth": date(1991, 2, 11)})
    assert run(application, licence).decision is Decision.REJECTED


@pytest.mark.parametrize(("born", "expected"), [((2009, 1, 1), "pass"), ((2009, 1, 2), "fail")])
def test_applicant_must_be_eighteen(licence_application, licence, born, expected):
    application = licence_application.model_copy(update={"date_of_birth": date(*born)})
    report = run(application, licence, date_of_birth=date(*born))
    assert status(report, "Date of birth") == expected


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("7 SYCAMORE RD, EXAMPLETON, ZZ993VZ", Status.PASS),
        ("17 SYCAMORE ROAD, EXAMPLETON, ZZ99 3VZ", Status.REVIEW),
        ("7 SYCAMORE ROAD, EXAMPLETON", Status.REVIEW),
        ("7 SYCAMORE ROAD, EXAMPLETON, ZZ99 3VX", Status.FAIL),
        (None, Status.REVIEW),
    ],
)
def test_address(licence_application, licence, address, expected):
    assert status(run(licence_application, licence, address=address), "Address") is expected


def test_passport_has_no_address_check(passport_application, passport):
    assert "Address" not in [c.name for c in run(passport_application, passport).checks]


def test_printed_details_that_disagree_with_the_code_lines_go_to_review(
    passport_application, passport
):
    report = run(passport_application, passport, document_number="999999999")
    assert report.decision is Decision.NEEDS_REVIEW
    assert "passport number" in report.summary


def test_missing_code_lines_go_to_review(passport_application, passport):
    assert run(passport_application, passport, mrz_lines=[]).decision is Decision.NEEDS_REVIEW


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        ("12345678", Status.PASS),
        ("SMITH911021PA9XX", Status.REVIEW),
        ("NAIR", Status.REVIEW),
        (None, Status.REVIEW),
    ],
)
def test_driver_number(licence_application, licence, number, expected):
    report = run(licence_application, licence, document_number=number)
    assert status(report, "Driver number") is expected


def test_image_problems_go_to_review(passport_application, passport):
    report = run(passport_application, passport, image_problems=["appears_edited"])
    assert report.decision is Decision.NEEDS_REVIEW


def test_document_number_is_masked(passport_application, passport):
    assert run(passport_application, passport).document_number_masked == "••••••345"


def test_names_cut_short_in_the_code_lines_still_agree(passport_application, passport):
    line = "P<GBRFEATHERSTONEHAUGH<CHOLMONDELEY<<MAXIMIL"
    names = {"last_name": "FEATHERSTONEHAUGH-CHOLMONDELEY", "first_names": "MAXIMILIANA"}
    lines = [line, passport.mrz_lines[1]]
    report = run(passport_application, passport, mrz_lines=lines, **names)
    assert status(report, "Passport code lines") is Status.PASS


def test_a_shorter_name_in_an_unfilled_code_line_is_a_difference(passport_application, passport):
    lines = ["P<GBRHARTLEY<<ROWAN".ljust(44, "<"), passport.mrz_lines[1]]
    report = run(passport_application, passport, mrz_lines=lines)
    assert status(report, "Passport code lines") is Status.REVIEW
