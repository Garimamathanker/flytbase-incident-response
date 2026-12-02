"""Shared fixtures. `case` and `report_dir` come from harness/report.py."""
import re
from pathlib import Path
from typing import Iterator

import pytest
from playwright.sync_api import Browser, Error, Page, sync_playwright

from harness import settings
from harness.control import ControlClient
from harness.report import Case
from harness.telemetry import TelemetryListener


@pytest.fixture
def control() -> Iterator[ControlClient]:
    """Control API client. Undoes its own changes after the test."""
    client = ControlClient()
    yield client
    client.cleanup()


@pytest.fixture
def telemetry() -> Iterator[TelemetryListener]:
    listener = TelemetryListener().start()
    yield listener
    listener.stop()


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        b = p.chromium.launch(headless=settings.HEADLESS)
        yield b
        b.close()


@pytest.fixture
def page(browser: Browser, case: Case, report_dir: Path) -> Iterator[Page]:
    """A fresh page. Always saves a screenshot and a trace into the report folder."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.tracing.start(screenshots=True, snapshots=True)
    page = context.new_page()
    yield page

    name = re.sub(r"[^\w.-]+", "_", case.test)[-100:]
    problems = []
    try:
        page.screenshot(path=report_dir / f"{name}.png", timeout=30_000)
        case.screenshot = f"{name}.png"
    except Error as e:
        problems.append(f"screenshot not saved: {e}")
    try:
        context.tracing.stop(path=report_dir / f"{name}.trace.zip")
        case.trace = f"{name}.trace.zip"
    except Error as e:
        problems.append(f"trace not saved: {e}")
    context.close()
    if problems:
        pytest.fail("; ".join(problems), pytrace=False)
