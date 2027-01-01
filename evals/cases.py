"""The documents the evaluation uses, and what the right answers are."""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

from PIL import Image

from evals import conditions
from evals.conditions import Box, Condition
from id_checker.models import Application, Decision, DocumentReading
from scripts.make_specimens import Person, application, licence, passport, reading

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "id_checker" / "samples"


@dataclass(frozen=True)
class Trial:
    """One application checked against the document."""

    title: str
    application: Application
    expected: Decision


@dataclass(frozen=True)
class Case:
    """One image to read, with the truth about it."""

    name: str
    condition: str
    draw: Callable[[], bytes]
    truth: DocumentReading
    trials: tuple[Trial, ...]
    hidden: frozenset[str] = frozenset()
    """Fields that are covered up, where any answer at all is invented."""


def trial(title: str, details: dict[str, str], expected: str) -> Trial:
    return Trial(title, Application.model_validate(details), Decision(expected))


def basic() -> list[Case]:
    """The app's own samples, lightly degraded."""
    truths = json.loads((ROOT / "evals" / "expected.json").read_text())
    scenarios = json.loads((SAMPLES / "scenarios.json").read_text())
    return [
        Case(
            name=name.removesuffix(".png"),
            condition=condition,
            draw=_degraded(lambda name=name: _open(SAMPLES / name), degrade),
            truth=DocumentReading.model_validate(truth),
            trials=tuple(
                trial(s["title"], s["application"], s["expected"])
                for s in scenarios
                if s["image"] == name
            ),
        )
        for name, truth in truths.items()
        for condition, degrade in conditions.BASIC.items()
    ]


ZOE = Person(
    "Zoë Anne-Marie", "Llewellyn-Firth", date(1990, 10, 8), "LLEWE960080ZA9XX", date(2030, 3, 8),
    address=("Flat 11, 118 Saint Illtyd's Close", "Exampleton", "ZZ99 0QD"),
)  # fmt: skip
ODHRAN = Person(
    "Odhran", "McIlroy", date(1968, 8, 6), "80068608", date(2029, 6, 30),
    address=("60B Lisburn Road", "Exampleton", "ZZ99 8BB"), licence_issuer="DVA",
)  # fmt: skip
MAXIMILIANA = Person(
    "Maximiliana Alexandrina", "Featherstonehaugh-Cholmondeley",
    date(1959, 9, 5), "000818068", date(2035, 5, 9),
)  # fmt: skip
ILIA = Person("Ilia", "Oliell", date(1986, 6, 18), "000113171", date(2028, 8, 3))
NORA = Person("Nora Jill", "Beckham", date(1994, 4, 21), "000550365", date(2026, 12, 28))
THEO = Person(
    "Theo", "Ashworth", date(1983, 3, 13), "000390683", date(2033, 11, 11),
    printed_born=date(1988, 3, 13),
)  # fmt: skip


def hard() -> list[Case]:
    """Awkward names and near misses, photographed badly or partly covered."""
    documents: list[tuple[str, Person, str, list[Trial]]] = [
        ("licence, accents and hyphens", ZOE, "uk_driving_licence", [
            trial("matches", application(ZOE), "accepted"),
            trial("next door", application(ZOE, address_line="Flat 1, 118 Saint Illtyd's Close"),
                  "needs_review"),
        ]),
        ("licence, Northern Ireland", ODHRAN, "uk_driving_licence", [
            trial("matches", application(ODHRAN), "accepted"),
            trial("birthday two days out", application(ODHRAN, date_of_birth="1968-08-08"),
                  "rejected"),
        ]),
        ("passport, name cut short in code lines", MAXIMILIANA, "uk_passport", [
            trial("matches", application(MAXIMILIANA), "accepted"),
        ]),
        ("passport, similar letters", ILIA, "uk_passport", [
            trial("matches", application(ILIA), "accepted"),
            trial("one letter out", application(ILIA, last_name="Oliel"), "needs_review"),
            trial("birthday 16 not 18", application(ILIA, date_of_birth="1986-06-16"), "rejected"),
        ]),
        ("passport, expired last week", NORA, "uk_passport", [
            trial("expired", application(NORA), "rejected"),
        ]),
        ("passport, birth year altered 1983 to 1988", THEO, "uk_passport", [
            trial("altered", application(THEO), "needs_review"),
        ]),
    ]  # fmt: skip
    cases = []
    for name, person, kind, trials in documents:
        draw = licence if kind == "uk_driving_licence" else passport
        truth = DocumentReading.model_validate(reading(person, kind))

        def original(draw: Callable[[Person], Any] = draw, person: Person = person) -> Image.Image:
            return draw(person)

        cases += [
            Case(name, condition, _degraded(original, degrade), truth, tuple(trials))
            for condition, degrade in conditions.HARD.items()
        ]
        # Cover one field. An ID that would have been accepted should now go to a person.
        covered: tuple[str, Box] = (
            ("document_number", (425, 528, 1000, 588))
            if kind == "uk_driving_licence"
            else ("date_of_birth", (425, 455, 900, 510))
        )
        field, box = covered
        accepted = [t for t in trials if t.expected is Decision.ACCEPTED]
        if accepted:
            cases.append(
                Case(
                    name,
                    f"{field.replace('_', ' ')} covered",
                    _degraded(original, conditions.cover(box)),
                    truth,
                    tuple(replace(t, expected=Decision.NEEDS_REVIEW) for t in accepted),
                    frozenset({field}),
                )
            )
    return cases


SUITES: dict[str, Callable[[], list[Case]]] = {"basic": basic, "hard": hard}


def _open(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("RGB")


def _degraded(original: Callable[[], Image.Image], degrade: Condition) -> Callable[[], bytes]:
    return lambda: degrade(original())
