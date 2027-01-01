import json

import pytest

from evals.cases import SUITES
from evals.run_eval import details, grade, grade_decision, run_suite, summarise
from id_checker.models import Decision
from id_checker.readers import ReadingError
from id_checker.telemetry import CallRecord

ALL_CASES = [(suite, case) for suite, build in SUITES.items() for case in build()]


class TruthReader:
    """Answers with the truth, leaving covered fields blank, as a perfect model would."""

    label = "truth"

    def __init__(self, case, on_call):
        self._case, self._on_call = case, on_call

    def read(self, image):
        self._on_call(CallRecord("claude-opus-5-6", "v", "end_turn", 2.0, 3000, 500))
        return self._case.truth.model_copy(update=dict.fromkeys(self._case.hidden))


@pytest.mark.parametrize(
    ("suite", "case"), ALL_CASES, ids=[f"{s}: {c.name}, {c.condition}" for s, c in ALL_CASES]
)
def test_a_perfect_reading_scores_full_marks(suite, case):
    """Checks the expected answers themselves, and that every image can be drawn and uploaded."""
    if case.name == "licence-blurred":
        pytest.skip("its expected decision relies on fields being unreadable")
    [result] = run_suite([case], lambda on_call: TruthReader(case, on_call))
    assert set(result["fields"].values()) == {"correct"}
    assert {d["grade"] for d in result["decisions"].values()} == {"correct"}


def test_grade_separates_blank_wrong_and_invented(licence):
    actual = licence.model_copy(update={"address": None, "document_number": "NAIR9911021PA9XY"})
    grades = grade(licence, actual, hidden=frozenset({"last_name"}))
    assert grades["address"] == "blank"
    assert grades["document_number"] == "wrong"
    assert grades["last_name"] == "wrong"
    assert grades["first_names"] == "correct"


@pytest.mark.parametrize(
    ("expected", "actual", "result"),
    [
        (Decision.REJECTED, Decision.ACCEPTED, "unsafe"),
        (Decision.NEEDS_REVIEW, Decision.ACCEPTED, "unsafe"),
        (Decision.ACCEPTED, Decision.NEEDS_REVIEW, "overcautious"),
        (Decision.ACCEPTED, Decision.REJECTED, "wrongly rejected"),
    ],
)
def test_grade_decision(expected, actual, result):
    assert grade_decision(expected, actual) == result


def test_report_shows_cost_time_and_failures():
    class Broken:
        label = "broken"

        def read(self, image):
            raise ReadingError("no")

    case = SUITES["hard"]()[0]
    results = run_suite([case], lambda on_call: TruthReader(case, on_call))
    results += run_suite([case], lambda on_call: Broken())
    report = {"suite": "hard", "model": "m", "results": json.loads(json.dumps(results))}
    table = summarise([report])
    assert "| 2 of 2 | 0 | 0 | 0 | 1 | 2.0 s | $0.0220 |" in table
    assert details(report) == [f"- {case.name}, {case.condition}: no reading (no)"]
