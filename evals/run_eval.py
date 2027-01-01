"""Measures how accurately Claude reads the specimens. Makes paid API calls.

Run with: python evals/run_eval.py [--model claude-opus-5-6]

Each specimen is read as drawn, tilted, dimmed and heavily compressed. Missing and wrong values
are counted separately, because a missing value goes to a person while a wrong one could approve
the wrong applicant.
"""

import argparse
import io
import json
import sys
from collections import Counter
from collections.abc import Callable
from datetime import date
from pathlib import Path

import anthropic
from PIL import Image, ImageEnhance

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from id_checker import images, rules  # noqa: E402
from id_checker.models import Application, DocumentReading  # noqa: E402
from id_checker.readers import (  # noqa: E402
    DEFAULT_MODEL,
    ClaudeReader,
    DocumentReader,
    ReadingError,
)
from id_checker.text import address_words, compact  # noqa: E402

SAMPLES = ROOT / "id_checker" / "samples"
FIELDS = (
    "document_type", "first_names", "last_name", "date_of_birth", "expiry_date",
    "document_number", "address", "mrz_lines",
)  # fmt: skip


def _encode(image: Image.Image, **options: int) -> bytes:
    output = io.BytesIO()
    image.save(output, "JPEG", **options)
    return output.getvalue()


CONDITIONS: dict[str, Callable[[Image.Image], bytes]] = {
    "as drawn": lambda image: _encode(image, quality=95),
    "tilted": lambda image: _encode(image.rotate(6, expand=True, fillcolor="#777"), quality=90),
    "dim": lambda image: _encode(ImageEnhance.Brightness(image).enhance(0.4), quality=90),
    "compressed": lambda image: _encode(image.resize((780, 520)), quality=35),
}


def grade(expected: DocumentReading, actual: DocumentReading) -> dict[str, str]:
    """Label each field correct, missing or wrong."""

    def normal(field: str, value: object) -> object:
        if field == "address" and isinstance(value, str):
            return address_words(value)
        if field in {"first_names", "last_name", "document_number"} and isinstance(value, str):
            return compact(value)
        if field == "mrz_lines" and isinstance(value, list):
            return ["".join(line.split()) for line in value]
        return value

    grades = {}
    for field in FIELDS:
        want, got = (normal(field, getattr(r, field)) for r in (expected, actual))
        grades[field] = "correct" if want == got else "missing" if not got else "wrong"
    return grades


def run(reader: DocumentReader) -> tuple[Counter[tuple[str, str]], list[str]]:
    expected = {
        name: DocumentReading.model_validate(reading)
        for name, reading in json.loads((ROOT / "evals" / "expected.json").read_text()).items()
    }
    scenarios = json.loads((SAMPLES / "scenarios.json").read_text())
    totals: Counter[tuple[str, str]] = Counter()
    notes: list[str] = []
    for name, truth in expected.items():
        for condition, apply in CONDITIONS.items():
            with Image.open(SAMPLES / name) as image:
                prepared = images.prepare(apply(image.convert("RGB")))
            try:
                actual = reader.read(prepared)
            except ReadingError as error:
                totals["whole document", "missing"] += 1
                notes.append(f"{name}, {condition}: {error}")
                continue
            for field, result in grade(truth, actual).items():
                totals[field, result] += 1
                if result == "wrong":
                    notes.append(
                        f"{name}, {condition}: {field} should be {getattr(truth, field)!r}, "
                        f"read as {getattr(actual, field)!r}"
                    )
            for scenario in (s for s in scenarios if s["image"] == name):
                application = Application.model_validate(scenario["application"])
                decision = rules.evaluate(application, actual, date.today(), "eval").decision
                unsafe = decision == "accepted" and scenario["expected"] != "accepted"
                result = (
                    "correct"
                    if decision == scenario["expected"]
                    else "wrong"
                    if unsafe
                    else "missing"
                )
                totals["final decision", result] += 1
                if result != "correct":
                    notes.append(f"{name}, {condition}: '{scenario['title']}' gave {decision}")
    return totals, notes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    model = parser.parse_args().model
    totals, notes = run(ClaudeReader(anthropic.Anthropic(), model))

    print(f"{model} on {date.today()}\n")
    print(f"{'':<16}{'correct':>9}{'missing':>9}{'wrong':>9}")
    for row in (*FIELDS, "whole document", "final decision"):
        counts = [totals[row, result] for result in ("correct", "missing", "wrong")]
        if any(counts):
            print(f"{row:<16}" + "".join(f"{count:>9}" for count in counts))
    print("\nFor the final decision, 'missing' is an overcautious result and 'wrong' is an ID")
    print("that was accepted when it should not have been.")
    if notes:
        print("\n" + "\n".join(notes))


if __name__ == "__main__":
    main()
