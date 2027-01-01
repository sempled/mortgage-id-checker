import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from id_checker import images
from id_checker.readers import ClaudeReader, SampleReader
from id_checker.web import SAMPLES, create_app, reader_from_environment
from tests.conftest import TODAY

SCENARIOS = json.loads((SAMPLES / "scenarios.json").read_text())


@pytest.fixture
def client():
    return TestClient(create_app(SampleReader(SAMPLES / "readings.json"), lambda: TODAY))


def post(client, upload, application=None):
    return client.post(
        "/api/check",
        data={"application": json.dumps(application or SCENARIOS[0]["application"])},
        files={"document": ("id.png", upload)},
    )


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s["title"])
def test_every_sample_gives_its_expected_decision(client, scenario):
    upload = (SAMPLES / scenario["image"]).read_bytes()
    response = post(client, upload, scenario["application"])
    assert response.status_code == 200
    assert response.json()["decision"] == scenario["expected"]
    assert response.headers["cache-control"] == "no-store"


def picture(size=(800, 600)):
    output = io.BytesIO()
    Image.new("RGB", size).save(output, "PNG")
    return output.getvalue()


def test_sample_mode_refuses_other_images(client):
    response = post(client, picture())
    assert response.status_code == 502
    assert "sample IDs" in response.json()["detail"]


@pytest.mark.parametrize(
    "upload", [b"", b"%PDF-1.7", b"<svg/>", picture((100, 100)), picture()[:200]]
)
def test_unusable_uploads_are_refused(client, upload):
    assert post(client, upload).status_code == 400


def test_oversized_upload_is_refused(client):
    assert post(client, b"0" * (images.MAX_UPLOAD_BYTES + 200_000)).status_code == 413
    with pytest.raises(images.ImageError):
        images.prepare(b"0" * (images.MAX_UPLOAD_BYTES + 1))


@pytest.mark.parametrize(
    "change", [{"postcode": "nope"}, {"first_names": " "}, {"loan_amount": "999999"}]
)
def test_invalid_application_is_refused_without_echoing_it(client, change):
    application = SCENARIOS[0]["application"] | change
    response = post(client, picture(), application)
    assert response.status_code == 422
    assert "input" not in response.json()["detail"][0]


def test_prepared_image_has_no_metadata_and_is_scaled():
    exif = Image.Exif()
    exif[0x010F] = "CameraMaker"
    output = io.BytesIO()
    Image.new("RGB", (4000, 3000)).save(output, "JPEG", exif=exif)
    with Image.open(io.BytesIO(images.prepare(output.getvalue()).jpeg)) as result:
        assert max(result.size) == images.MAX_LONG_EDGE
        assert not result.getexif()


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        ("ANTHROPIC_API_KEY", "test", ClaudeReader),
        ("ID_CHECKER_LIVE", "1", ClaudeReader),
        ("ID_CHECKER_LIVE", "0", SampleReader),
    ],
)
def test_live_mode_is_chosen_by_the_environment(monkeypatch, name, value, expected):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ID_CHECKER_LIVE", raising=False)
    monkeypatch.setenv(name, value)
    assert isinstance(reader_from_environment(), expected)
