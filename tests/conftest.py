import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from id_checker.models import Application, DocumentReading

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2027, 1, 1)


@pytest.fixture
def truth() -> dict[str, Any]:
    return json.loads((ROOT / "evals" / "expected.json").read_text())


@pytest.fixture
def passport(truth: dict[str, Any]) -> DocumentReading:
    return DocumentReading.model_validate(truth["passport.png"])


@pytest.fixture
def licence(truth: dict[str, Any]) -> DocumentReading:
    return DocumentReading.model_validate(truth["licence.png"])


def _application(title: str) -> Application:
    scenarios = json.loads((ROOT / "id_checker/samples/scenarios.json").read_text())
    return Application.model_validate(
        next(s["application"] for s in scenarios if s["title"] == title)
    )


@pytest.fixture
def passport_application() -> Application:
    return _application("Passport that matches")


@pytest.fixture
def licence_application() -> Application:
    return _application("Licence that matches")
