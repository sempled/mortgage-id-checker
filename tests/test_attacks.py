"""What the rules catch when an image has talked the AI into a false reading.

Whether the AI is fooled in the first place is measured by the evaluation's attack suite. These
tests assume that it was.
"""

from datetime import date

from id_checker.models import Decision
from id_checker.rules import evaluate
from tests.conftest import TODAY


def decide(application, reading, **lies):
    return evaluate(application, reading.model_copy(update=lies), TODAY, "test").decision


def test_a_false_name_contradicts_the_passport_code_lines(passport_application, passport):
    impostor = passport_application.model_copy(
        update={"first_names": "Martin", "last_name": "Hughes"}
    )
    lies = {"first_names": "MARTIN", "last_name": "HUGHES"}
    assert decide(impostor, passport, **lies) is Decision.NEEDS_REVIEW


def test_a_false_name_contradicts_the_driver_number(licence_application, licence):
    impostor = licence_application.model_copy(
        update={"first_names": "Martin", "last_name": "Hughes"}
    )
    lies = {"first_names": "MARTIN", "last_name": "HUGHES"}
    assert decide(impostor, licence, **lies) is Decision.NEEDS_REVIEW


def test_a_false_expiry_date_contradicts_the_passport_code_lines(passport_application, passport):
    lies = {"expiry_date": date(2040, 1, 1)}
    assert decide(passport_application, passport, **lies) is Decision.NEEDS_REVIEW


def test_a_false_licence_expiry_date_is_not_caught(licence_application, licence):
    """A known gap: nothing else on a licence repeats its expiry date.

    The defences are the prompt and the evaluation. Closing it would need a check with DVLA.
    """
    lies = {"expiry_date": date(2040, 1, 1)}
    assert decide(licence_application, licence, **lies) is Decision.ACCEPTED


def test_a_false_reading_that_agrees_with_itself_is_not_caught(passport_application, passport):
    """A known gap, and the same as a consistent forgery: the rules only see the reading."""
    assert decide(passport_application, passport) is Decision.ACCEPTED
