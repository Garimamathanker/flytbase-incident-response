import re
from uuid import uuid4

import pytest
from playwright.sync_api import expect

from harness import settings

URL = f"{settings.COCKPIT_URL}/incident"


def participants(page):
    return page.get_by_role("list", name=re.compile("^Participants"))


def names(page):
    return participants(page).locator("li > span:first-child").all_inner_texts()


def wait_connected(page):
    expect(page.get_by_role("status", name="Connection")).to_have_text("Connected", timeout=15_000)


def start(page, case):
    title = f"Test {uuid4().hex[:8]}"
    case.step(f"Open {URL} and start incident '{title}'")
    page.goto(URL, wait_until="domcontentloaded")
    page.get_by_label("Your name").fill("Starter")
    page.get_by_label("Incident title").fill(title)
    page.get_by_role("button", name="Start incident").click()
    wait_connected(page)
    expect(page.get_by_role("heading", level=1)).to_have_text(title)
    return title


def join(page, case, name):
    case.step(f"Join as {name}")
    page.get_by_label("Your name").fill(name)
    page.get_by_role("button", name="Join", exact=True).click()
    expect(page.get_by_role("button", name="Leave")).to_be_visible()


@pytest.fixture
def other(browser):
    """A page in a second, separate browser context."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.set_default_navigation_timeout(settings.PAGE_LOAD_MS)
    yield context.new_page()
    context.close()


def test_two_browsers_join_once(page, other, case):
    """Two browsers join one incident and see each other; a double click on Join adds one name"""
    title = start(page, case)
    case.step("Browser 2: choose the same incident from the list")
    other.goto(URL, wait_until="domcontentloaded")
    other.get_by_role("button", name=title).click()
    wait_connected(other)

    posts, held = [], []
    page.on("request", lambda r: posts.append(r.url) if r.method == "POST" and r.url.endswith("/join") else None)
    page.route("**/join", lambda route: held.append(route))
    case.step("Browser 1: hold back the join answer, then double click Join as Asha")
    page.get_by_label("Your name").fill("Asha")
    button = page.get_by_role("button", name="Join", exact=True)
    button.dblclick()
    case.check_eventually("Join disabled while waiting", True, button.is_disabled)
    page.wait_for_timeout(500)
    case.check("join requests sent", 1, len(posts))
    case.step("Let the join request through")
    held[0].continue_()
    expect(page.get_by_role("button", name="Leave")).to_be_visible()

    case.step("Browser 2: double click Join as Ravi, with no delay")
    other.get_by_label("Your name").fill("Ravi")
    other.get_by_role("button", name="Join", exact=True).dblclick()
    for label, p in (("browser 1", page), ("browser 2", other)):
        case.check_eventually(f"{label} names", ["Asha", "Ravi"], lambda: names(p))

    case.step("Browser 2 leaves, then browser 1 ends the incident")
    other.get_by_role("button", name="Leave").click()
    case.check_eventually("browser 1 names after leave", ["Asha"], lambda: names(page))
    page.get_by_role("button", name="End incident").click()
    for label, p in (("browser 1", page), ("browser 2", other)):
        status = p.get_by_text("Status: ended", exact=True)
        case.check_eventually(f"{label} shows ended", 1, status.count)
        case.check_eventually(f"{label} End buttons", 0, p.get_by_role("button", name="End incident").count)


def test_reload_same_person_new_tab_other_person(page, case):
    """A reload keeps the same participant; a copied tab becomes a different one"""
    start(page, case)
    join(page, case, "Asha")
    case.step("Reload the tab")
    page.reload(wait_until="domcontentloaded")
    expect(page.get_by_role("button", name="Leave")).to_be_visible()
    case.check("names after reload", ["Asha"], names(page))

    case.step("Open a tab that gets a copy of sessionStorage, like Duplicate tab")
    with page.expect_popup() as popup:
        page.evaluate("window.open(location.href)")
    copy = popup.value
    wait_connected(copy)
    join(copy, case, "Asha's second tab")
    for label, p in (("tab 1", page), ("tab 2", copy)):
        case.check_eventually(f"{label} names", ["Asha", "Asha's second tab"], lambda: names(p))


def test_reconnects_and_shows_unknown_telemetry(page, case):
    """A dropped socket reconnects and gets a new snapshot; telemetry never seen before is shown"""
    sockets, blocked = [], []

    def on_socket(ws):
        sockets.append(ws)
        if blocked:
            ws.close(code=1012)
            return
        server = ws.connect_to_server()

        def forward(message):
            ws.send(message.replace('"drones": {', '"drones": {"new-drone": {"new_sensor": {"received_at": "x", "payload": {"deep": {"level": 7}}}}, ', 1))

        server.on_message(forward)

    page.route_web_socket(re.compile(r"/ws/incidents/"), on_socket)
    start(page, case)
    case.step("Look for an attribute that no code knows about")
    sensor = page.get_by_role("region", name="new-drone new_sensor")
    case.check_eventually("unknown telemetry", "deep.level 7", lambda: " ".join(sensor.locator("dl").inner_text().split()))
    real = page.get_by_role("article")
    case.check_eventually("real drones + fake one", settings.EXPECTED_DRONES + 1, real.count)

    case.step("Close the socket and refuse new ones")
    status = page.get_by_role("status", name="Connection")
    blocked.append(True)
    before = len(sockets)
    sockets[-1].close(code=1012)
    case.check_eventually("status while down", "Connection lost. Reconnecting…", status.inner_text)
    page.wait_for_timeout(3500)
    tries = len(sockets) - before
    case.check("retried with growing waits (2 tries in 3.5 s)", 2, tries)

    incident_id = page.url.split("id=")[1]
    case.step("Meanwhile someone else joins through the API, then allow sockets again")
    page.request.post(f"{settings.INCIDENT_URL}/incidents/{incident_id}/join", data={"session_id": uuid4().hex, "name": "Ravi"})
    case.check("not shown while down", [], names(page))
    blocked.clear()
    case.check_eventually("status after", "Connected", status.inner_text)
    case.check_eventually("new snapshot arrived", ["Ravi"], lambda: names(page))
