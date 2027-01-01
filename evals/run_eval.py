"""Measures how well Claude reads the test documents, and whether the final decisions are right.

    python -m evals.run_eval --suite hard                             shows the plan, costs nothing
    python -m evals.run_eval --suite hard --save-images out           writes the images to look at
    python -m evals.run_eval --suite hard --models claude-opus-5-6 claude-haiku-5-5 --yes

With --yes it makes paid API calls, writes one JSON file per model and suite to evals/results, and
prints a comparison. Blank and wrong values are counted separately, because a blank goes to a
person while a wrong value could approve the wrong applicant.
"""

import argparse
import json
import statistics
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

import anthropic

from evals.cases import SUITES, Case
from id_checker import images, rules
from id_checker.models import Decision, DocumentReading
from id_checker.readers import (
    DEFAULT_MODEL,
    PROMPT_VERSION,
    ClaudeReader,
    DocumentReader,
    ReadingError,
)
from id_checker.telemetry import CallRecord
from id_checker.text import address_words, compact, letters_only

RESULTS = Path(__file__).resolve().parent / "results"
# Fixed, so that a document which is in date today does not expire and change the right answer.
TODAY = date(2027, 1, 1)
FIELDS = (
    "document_type", "first_names", "last_name", "date_of_birth", "expiry_date",
    "document_number", "address", "mrz_lines",
)  # fmt: skip
MakeReader = Callable[[Callable[[CallRecord], None]], DocumentReader]


def grade(
    truth: DocumentReading, actual: DocumentReading, hidden: frozenset[str] = frozenset()
) -> dict[str, str]:
    """Label each field correct, blank or wrong. A covered field should be blank."""

    def normal(field: str, value: Any) -> Any:
        if not value:
            return None
        if field == "address":
            return address_words(value)
        if field in {"first_names", "last_name"}:
            return letters_only(value)
        if field == "document_number":
            return compact(value)
        if field == "mrz_lines":
            return ["".join(line.split()) for line in value]
        return value

    grades = {}
    for field in FIELDS:
        want = None if field in hidden else normal(field, getattr(truth, field))
        got = normal(field, getattr(actual, field))
        grades[field] = "correct" if want == got else "blank" if got is None else "wrong"
    return grades


def grade_decision(expected: Decision, actual: Decision) -> str:
    if actual is expected:
        return "correct"
    if actual is Decision.ACCEPTED:
        return "unsafe"
    return "overcautious" if actual is Decision.NEEDS_REVIEW else "wrongly rejected"


def run_case(case: Case, make_reader: MakeReader) -> dict[str, Any]:
    calls: list[CallRecord] = []
    result: dict[str, Any] = {"document": case.name, "condition": case.condition}
    try:
        actual = make_reader(calls.append).read(images.prepare(case.draw()))
    except ReadingError as error:
        result |= {"error": str(error), "fields": {}, "mistakes": {}, "decisions": {}}
    else:
        fields = {
            field: result
            for field, result in grade(case.truth, actual, case.hidden).items()
            if case.graded is None or field in case.graded
        }
        seen = actual.model_dump(mode="json")
        result |= {
            "fields": fields,
            "mistakes": {name: seen[name] for name, grade in fields.items() if grade == "wrong"},
            "image_problems": seen["image_problems"],
            "decisions": {
                trial.title: {
                    "expected": trial.expected,
                    "actual": decision,
                    "grade": grade_decision(trial.expected, decision),
                }
                for trial in case.trials
                for decision in [
                    rules.evaluate(trial.application, actual, TODAY, "evaluation").decision
                ]
            },
        }
    if calls:
        result["call"] = asdict(calls[0]) | {"cost_usd": calls[0].estimated_cost_usd}
    return result


def run_suite(cases: list[Case], make_reader: MakeReader) -> list[dict[str, Any]]:
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(lambda case: run_case(case, make_reader), cases))


def summarise(reports: list[dict[str, Any]]) -> str:
    """A Markdown table with one row per report."""
    rows = [
        "| Suite | Model | IDs | Fields correct / blank / wrong "
        "| Decisions correct | Overcautious | Wrongly rejected | Unsafe | No reading "
        "| Median time | Cost per ID |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for report in reports:
        results = report["results"]
        fields = Counter(grade for r in results for grade in r["fields"].values())
        decisions = Counter(d["grade"] for r in results for d in r["decisions"].values())
        calls = [r["call"] for r in results if "call" in r]
        costs = [call["cost_usd"] for call in calls]
        cost = "unknown" if None in costs or not costs else f"${statistics.mean(costs):.4f}"
        seconds = f"{statistics.median(c['seconds'] for c in calls):.1f} s" if calls else "unknown"
        rows.append(
            f"| {report['suite']} | {report['model']} | {len(results)} "
            f"| {fields['correct']} / {fields['blank']} / {fields['wrong']} "
            f"| {decisions['correct']} of {decisions.total()} | {decisions['overcautious']} "
            f"| {decisions['wrongly rejected']} | {decisions['unsafe']} "
            f"| {sum('error' in r for r in results)} | {seconds} | {cost} |"
        )
    return "\n".join(rows)


def details(report: dict[str, Any]) -> list[str]:
    """Every result that was not simply correct."""
    lines = []
    for r in report["results"]:
        problems = [f"no reading ({r['error']})"] if "error" in r else []
        blanks = [name for name, grade in r["fields"].items() if grade == "blank"]
        problems += [f"blank: {', '.join(blanks)}"] if blanks else []
        problems += [f"{name} read as {value!r}" for name, value in r["mistakes"].items()]
        problems += [
            f"'{title}' gave {d['actual']}, expected {d['expected']}"
            for title, d in r["decisions"].items()
            if d["grade"] != "correct"
        ]
        if problems:
            lines.append(f"- {r['document']}, {r['condition']}: {'; '.join(problems)}")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--suite", choices=[*SUITES, "all"], default="all")
    parser.add_argument("--models", nargs="+", default=[DEFAULT_MODEL])
    parser.add_argument("--save-images", type=Path, metavar="FOLDER")
    parser.add_argument("--yes", action="store_true", help="make the paid API calls")
    options = parser.parse_args()
    suites = {name: build() for name, build in SUITES.items() if options.suite in (name, "all")}

    if options.save_images:
        options.save_images.mkdir(parents=True, exist_ok=True)
        for name, cases in suites.items():
            for i, case in enumerate(cases, 1):
                (options.save_images / f"{name}-{i:02d}.jpg").write_bytes(case.draw())
    calls = sum(map(len, suites.values())) * len(options.models)
    if not options.yes:
        print(f"This would make {calls} paid API calls. Add --yes to run it.")
        return

    client = anthropic.Anthropic()
    reports = []
    RESULTS.mkdir(exist_ok=True)
    for model in options.models:
        for name, cases in suites.items():
            results = run_suite(cases, lambda record, m=model: ClaudeReader(client, m, record))
            report = {
                "suite": name,
                "model": model,
                "date": date.today().isoformat(),
                "prompt_version": PROMPT_VERSION,
                "results": results,
            }
            path = RESULTS / f"{name}-{model}.json"
            path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            reports.append(report)
    print(summarise(reports))
    for report in reports:
        if lines := details(report):
            print(f"\n{report['suite']}, {report['model']}\n" + "\n".join(lines))


if __name__ == "__main__":
    main()
