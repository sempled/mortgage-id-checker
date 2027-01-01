from datetime import date

import pytest

from id_checker import driver_number, mrz
from tests.conftest import TODAY

# The published example from ICAO Doc 9303 part 4, appendix A.
ICAO_EXAMPLE = [
    "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
    "L898902C36UTO7408122F1204159ZE184226B<<<<<10",
]


def test_icao_example_is_read_and_passes_every_check_digit():
    zone = mrz.parse(ICAO_EXAMPLE, TODAY)
    assert (zone.last_name, zone.first_names) == ("ERIKSSON", "ANNA MARIA")
    assert zone.document_number == "L898902C3"
    assert zone.date_of_birth == date(1974, 8, 12)
    assert zone.expiry_date == date(2012, 4, 15)
    assert zone.failed_check_digits == ()


def test_one_changed_digit_is_caught():
    altered = [ICAO_EXAMPLE[0], ICAO_EXAMPLE[1].replace("740812", "790812")]
    assert mrz.parse(altered, TODAY).failed_check_digits == ("date of birth", "whole line")


@pytest.mark.parametrize(
    "lines", [[], ICAO_EXAMPLE[:1], [ICAO_EXAMPLE[0][:-1], ICAO_EXAMPLE[1]], ["?" * 44, "?" * 44]]
)
def test_bad_layout_is_an_error(lines):
    with pytest.raises(mrz.MrzError):
        mrz.parse(lines, TODAY)


@pytest.mark.parametrize(
    ("number", "last", "first", "born"),
    [
        ("MORGA753116SM9IJ", "Morgan", "Sarah Meredyth", date(1976, 3, 11)),
        ("NAIR9911021PA9XX", "Nair", "Priya Anjali", date(1991, 11, 2)),
        ("ONEIL812253C99XX", "O'Neil", "Callum", date(1983, 12, 25)),
        ("MCDON701010A99XX", "MacDonald", "Ana", date(1970, 1, 1)),
    ],
)
def test_driver_number_agrees(number, last, first, born):
    assert driver_number.has_gb_format(number)
    assert driver_number.mismatches(number, last, first, born) == []


def test_driver_number_names_each_difference():
    found = driver_number.mismatches("MORGA753116SM9IJ", "Smith", "John", date(1980, 1, 1))
    assert found == ["surname", "date of birth", "initials"]
