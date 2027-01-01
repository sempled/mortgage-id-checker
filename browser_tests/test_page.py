"""Drives the real page in Chromium, in sample mode, so no key or AI call is needed.

Run with: playwright install chromium, then python -m pytest browser_tests
"""

import os
import threading
import time
from collections.abc import Iterator
from datetime import date

import pytest
import uvicorn
from playwright.sync_api import Page, expect, sync_playwright

from id_checker.readers import SampleReader
from id_checker.web import SAMPLES, create_app


@pytest.fixture(scope="module")
def address() -> Iterator[str]:
    app = create_app(SampleReader(SAMPLES / "readings.json"), lambda: date(2027, 1, 1))
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "the app did not start"
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def page(address: str) -> Iterator[Page]:
    with sync_playwright() as playwright:
        # BROWSER_PATH uses an installed Chrome or Chromium instead of Playwright's own.
        browser = playwright.chromium.launch(executable_path=os.environ.get("BROWSER_PATH"))
        page = browser.new_page()
        page.goto(address)
        yield page
        browser.close()


def choose(page: Page, sample: str) -> None:
    page.get_by_role("button", name=sample).click()
    expect(page.get_by_role("img")).to_be_visible()


@pytest.mark.parametrize(
    ("sample", "heading", "reason"),
    [
        ("Passport that matches", "ID accepted", "matches the application"),
        ("Someone else's passport", "ID rejected", "last names do not match"),
        ("Altered date of birth", "Needs a person to check", "disagree with the printed"),
    ],
)
def test_a_sample_shows_its_decision_and_reason(page, sample, heading, reason):
    choose(page, sample)
    page.get_by_role("button", name="Check ID").click()
    expect(page.get_by_role("heading", name=heading)).to_be_visible()
    expect(page.locator("#summary")).to_contain_text(reason)


def test_a_bad_postcode_is_pointed_out_and_can_be_corrected(page):
    choose(page, "Passport that matches")
    page.get_by_label("Postcode").fill("nope")
    page.get_by_role("button", name="Check ID").click()
    expect(page.get_by_role("alert")).to_have_text("Postcode: enter a full UK postcode.")
    expect(page.get_by_label("Postcode")).to_be_focused()

    page.get_by_label("Postcode").fill("ZZ99 1AB")
    page.get_by_role("button", name="Check ID").click()
    expect(page.get_by_role("heading", name="ID accepted")).to_be_visible()


def test_changing_the_application_clears_the_old_decision(page):
    choose(page, "Passport that matches")
    page.get_by_role("button", name="Check ID").click()
    expect(page.locator("#result")).to_be_visible()
    page.get_by_label("Last name").fill("Hughes")
    expect(page.locator("#result")).to_be_hidden()


def test_html_in_a_name_is_shown_as_text(page):
    choose(page, "Passport that matches")
    page.get_by_label("Last name").fill("<img src=x>")
    page.get_by_role("button", name="Check ID").click()
    expect(page.get_by_role("cell", name="<img src=x>")).to_be_visible()
    expect(page.locator("#result img")).to_have_count(0)
