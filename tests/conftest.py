"""Shared fixtures. `case` and `report_dir` come from harness/report.py."""
import re
import time
from pathlib import Path
from typing import Callable, Iterator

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
        _wait_until_fast(b)
        yield b
        b.close()


def _wait_until_fast(browser: Browser) -> None:
    """A freshly started dev server can hang for over a minute. Wait for that to pass, so it is not
    mistaken for a failing test. Only page loading is looked at, nothing the tests check."""
    deadline = time.monotonic() + 300
    fast_in_a_row = 0
    last = "nothing loaded"
    while fast_in_a_row < 3:
        if time.monotonic() > deadline:
            pytest.exit(f"The app is not ready for testing: {last}", returncode=3)
        context = browser.new_context()
        page = context.new_page()
        began = time.monotonic()
        try:
            # Both pages every time: the cockpit's large map files are what slows the server down.
            page.goto(settings.COCKPIT_URL, wait_until="domcontentloaded", timeout=60_000)
            page.get_by_test_id("socket-status").wait_for(timeout=60_000)
            page.goto(f"{settings.COCKPIT_URL}/incident", wait_until="domcontentloaded", timeout=60_000)
            page.get_by_role("button", name="Start incident").wait_for(timeout=60_000)
            took = time.monotonic() - began
            last = f"cockpit and incident page together took {took:.1f} s"
            fast_in_a_row = fast_in_a_row + 1 if took < 15 else 0
        except Error as e:
            fast_in_a_row, last = 0, str(e).splitlines()[0]
        finally:
            context.close()


@pytest.fixture
def open_page(browser: Browser, case: Case, report_dir: Path) -> Iterator[Callable[..., Page]]:
    """Open a separate browser context for another person. Each one gets a screenshot in the report.

    `before(page)` runs before the address is opened, for example to record its network traffic.
    """
    opened: list[tuple[str, Page]] = []

    def open_one(url: str, label: str, before: Callable[[Page], None] | None = None) -> Page:
        new = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
        new.set_default_navigation_timeout(settings.PAGE_LOAD_MS)
        opened.append((label, new))
        if before:
            before(new)
        case.step(f"{label}: open {url} in a separate browser")
        new.goto(url, wait_until="domcontentloaded")
        return new

    yield open_one
    name = re.sub(r"[^\w.-]+", "_", case.test)[-100:]
    problems = []
    for label, other in opened:
        file = f"{name}-{label}.png"
        try:
            other.screenshot(path=report_dir / file, timeout=30_000)
            case.more_screenshots.append(file)
        except Error as e:
            problems.append(f"screenshot of {label} not saved: {e}")
        other.context.close()
    if problems:
        pytest.fail("; ".join(problems), pytrace=False)


@pytest.fixture
def page(browser: Browser, case: Case, report_dir: Path) -> Iterator[Page]:
    """A fresh page. Always saves a screenshot and a trace into the report folder."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.set_default_navigation_timeout(settings.PAGE_LOAD_MS)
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
