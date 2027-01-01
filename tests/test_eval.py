from evals.run_eval import grade, run
from id_checker.readers import ReadingError


def test_grade_separates_missing_from_wrong(licence):
    actual = licence.model_copy(update={"address": None, "document_number": "NAIR9911021PA9XY"})
    grades = grade(licence, actual)
    assert grades["address"] == "missing"
    assert grades["document_number"] == "wrong"
    assert grades["last_name"] == "correct"


def test_run_counts_failed_readings():
    class Broken:
        label = "broken"

        def read(self, image):
            raise ReadingError("no")

    totals, notes = run(Broken())
    assert totals["whole document", "missing"] == 24 == len(notes)
