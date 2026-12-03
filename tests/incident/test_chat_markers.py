"""Chat, direct messages, markers and history in real browsers."""
import re
from uuid import uuid4

import pytest
from playwright.sync_api import expect

from harness import settings
from test_incident_page import join, start, wait_connected


@pytest.fixture
def open_browser(browser):
    """Open the given address in a new, separate browser context."""
    contexts = []

    def open_one(url):
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.set_default_navigation_timeout(settings.PAGE_LOAD_MS)
        contexts.append(context)
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded")
        wait_connected(page)
        return page

    yield open_one
    for context in contexts:
        context.close()


def chat_log(page):
    return page.get_by_role("log", name="Chat messages")


def messages(page):
    return chat_log(page).locator("li p.incident-text").all_inner_texts()


def markers(page):
    return [" ".join(t.split()) for t in page.get_by_role("list", name=re.compile("^Markers \\(")).locator("li").all_inner_texts()]


def history(page):
    return page.get_by_role("list", name="History").locator("li p").all_inner_texts()


def seqs(page):
    items = page.get_by_role("list", name="History").locator("li")
    return items.evaluate_all("els => els.map(e => Number(e.dataset.seq))")


def say(page, text, to="Everyone"):
    page.get_by_label("Send to").select_option(label=to)
    page.get_by_role("textbox", name="Message", exact=True).fill(text)
    page.get_by_role("button", name="Send", exact=True).click()


def fill_marker(page, lat, lon, label):
    page.get_by_label("Latitude").fill(lat)
    page.get_by_label("Longitude").fill(lon)
    page.get_by_label("Marker label").fill(label)


def add_marker(page, lat, lon, label):
    fill_marker(page, lat, lon, label)
    page.get_by_role("button", name="Add marker").click()


def server_texts(page):
    """Public chat texts and marker labels the server really stored."""
    incident_id = page.url.split("id=")[1]
    events = page.request.get(f"{settings.INCIDENT_URL}/incidents/{incident_id}/events").json()
    return [e["data"].get("text") or e["data"]["label"] for e in events if e["type"] in ("chat", "marker")]


class Network:
    """Lets a test cut one page's live socket and its chat/marker requests."""

    def __init__(self, page):
        self.sockets, self.urls, self.sent, self.down = [], [], [], False
        page.route_web_socket(re.compile(r"/ws/incidents/"), self._socket)
        page.route(re.compile(r"/incidents/\w+/(chat|markers)$"), self._request)

    def _socket(self, ws):
        self.urls.append(ws.url)
        if self.down:
            ws.close(code=1012)
            return
        self.sockets.append(ws)
        ws.connect_to_server()

    def _request(self, route):
        if route.request.method == "POST":
            self.sent.append(route.request.post_data_json)
        route.abort() if self.down else route.continue_()

    def cut(self):
        self.down = True
        self.sockets[-1].close(code=1012)


def test_chat_marker_direct_message_and_late_join(page, open_browser, case):
    """Chat and markers reach the other browser, a direct message stays private, a late joiner sees history"""
    start(page, case)
    join(page, case, "Asha")
    ravi, third = open_browser(page.url), open_browser(page.url)
    join(ravi, case, "Ravi")
    join(third, case, "Meera")

    case.step("Asha sends a chat to everyone and adds a marker")
    say(page, "Hello all")
    add_marker(page, "18.5204", "73.8567", "Smoke seen")
    for label, p in (("Asha", page), ("Ravi", ravi), ("Meera", third)):
        case.check_eventually(f"{label} chat", ["Hello all"], lambda: messages(p))
        case.check_eventually(f"{label} markers", ["Smoke seen 18.5204, 73.8567 · by Asha"], lambda: markers(p))

    case.step("Asha sends Ravi a direct message, then one more to everyone")
    say(page, "Only for Ravi", to="Ravi")
    say(page, "After the secret")
    everything = ["Hello all", "Only for Ravi", "After the secret"]
    for label, p in (("Asha", page), ("Ravi", ravi)):
        case.check_eventually(f"{label} chat", everything, lambda: messages(p))
    # The later message has arrived, so the direct one is not just slow.
    case.check_eventually("Meera chat", ["Hello all", "After the secret"], lambda: messages(third))
    case.check("secret anywhere on Meera's page", 0, third.get_by_text("Only for Ravi").count())
    expect(chat_log(ravi)).to_contain_text("Asha to you (direct)")

    case.step("A late joiner opens the incident")
    late = open_browser(page.url)
    join(late, case, "Zoya")
    expected = [
        "Asha joined", "Ravi joined", "Meera joined", "Asha said to everyone: Hello all",
        "Asha added marker Smoke seen at 18.5204, 73.8567", "Asha said to everyone: After the secret", "Zoya joined",
    ]
    case.check_eventually("late joiner's history", expected, lambda: history(late))
    case.check("late joiner's chat", ["Hello all", "After the secret"], messages(late))
    case.check("late joiner's markers", ["Smoke seen 18.5204, 73.8567 · by Asha"], markers(late))
    case.check("seq numbers (6 is the hidden direct message)", [1, 2, 3, 4, 5, 7, 8], seqs(late))
    case.check("events without a time", 0, late.locator("ol li:not(:has(time[datetime]))").count())

    case.step("Meera reloads: the direct message must not come back through history")
    third.reload(wait_until="domcontentloaded")
    case.check_eventually("Meera chat after reload", ["Hello all", "After the secret"], lambda: messages(third))
    case.check("secret on Meera's page after reload", 0, third.get_by_text("Only for Ravi").count())


def test_not_sent_until_confirmed_then_retry(page, open_browser, case):
    """No Sent before the server answers; a lost answer shows Failed and Retry does not duplicate"""
    start(page, case)
    join(page, case, "Asha")
    ravi = open_browser(page.url)
    held, ids = [], []

    def hold(route):
        ids.append(route.request.post_data_json["client_event_id"])
        held.append(route)

    page.route("**/chat", hold)
    case.step("Asha sends a message; its request is held back")
    say(page, "Are you there?")
    expect(chat_log(page)).to_contain_text("Sending…")
    case.check("sent shown", 0, chat_log(page).get_by_text("· Sent").count())

    case.step("The server stores it, but the answer is lost")
    held[0].fetch()
    case.check_eventually("Ravi chat", ["Are you there?"], lambda: messages(ravi))
    page.wait_for_timeout(500)
    case.check("copies while waiting", ["Are you there?"], messages(page))
    case.check("sent shown while waiting", 0, chat_log(page).get_by_text("· Sent").count())
    held[0].abort()
    expect(chat_log(page)).to_contain_text("Failed:")
    case.check("sent shown after failure", 0, chat_log(page).get_by_text("· Sent").count())

    case.step("Press Retry")
    page.get_by_role("button", name="Retry").click()
    case.check_eventually("requests", 2, lambda: page.wait_for_timeout(50) or len(held))
    held[1].continue_()
    expect(chat_log(page)).to_contain_text("· Sent")
    case.check("same client_event_id", 1, len(set(ids)))
    case.check("Asha chat", ["Are you there?"], messages(page))
    case.check("Ravi chat", ["Are you there?"], messages(ravi))
    case.check("stored on server", ["Are you there?"], server_texts(page))


def test_connection_lost_keeps_drafts_and_catches_up(page, open_browser, case):
    """Offline: drafts stay, failed sends retry by themselves, missed events arrive once"""
    net = Network(page)
    start(page, case)
    join(page, case, "Asha")
    ravi = open_browser(page.url)
    join(ravi, case, "Ravi")
    case.check_eventually("Asha history", ["Asha joined", "Ravi joined"], lambda: history(page))

    case.step("Cut Asha's connection, then Asha sends a chat and a marker and types two drafts")
    net.cut()
    status = page.get_by_role("status", name="Connection")
    case.check_eventually("status while down", "Connection lost. Reconnecting…", status.inner_text)
    say(page, "Sent offline")
    add_marker(page, "10", "20", "Offline marker")
    case.check_eventually("Retry buttons", 2, page.get_by_role("button", name="Retry").count)
    page.get_by_role("textbox", name="Message", exact=True).fill("half a message")
    fill_marker(page, "1.5", "-2.5", "half a marker")
    say(ravi, "Missed by Asha")
    # Not Ravi's screen: it also shows a message that is still being sent.
    case.check_eventually("Ravi's message is stored", ["Missed by Asha"], lambda: server_texts(page))
    case.check("Asha has not seen it", ["Sent offline"], messages(page))

    case.step("Connection comes back")
    net.down = False
    before = len(net.urls)
    case.check_eventually("status after", "Connected", status.inner_text)
    chat = ["Missed by Asha", "Sent offline"]
    for label, p in (("Asha", page), ("Ravi", ravi)):
        case.check_eventually(f"{label} chat", chat, lambda: messages(p))
        case.check_eventually(f"{label} markers", ["Offline marker 10, 20 · by Asha"], lambda: markers(p))
        case.check_eventually(f"{label} seqs", [1, 2, 3, 4, 5], lambda: seqs(p))
    case.check("Retry buttons left", 0, page.get_by_role("button", name="Retry").count())
    case.check("reconnected from last_seq", True, net.urls[before].endswith("last_seq=2"))
    case.check("each item kept one client_event_id", 2, len({b["client_event_id"] for b in net.sent}))
    case.check("stored on server", ["Missed by Asha", "Sent offline", "Offline marker"], server_texts(page))
    case.check("chat draft", "half a message", page.get_by_role("textbox", name="Message", exact=True).input_value())
    draft = [page.get_by_label(n).input_value() for n in ("Latitude", "Longitude", "Marker label")]
    case.check("marker draft", ["1.5", "-2.5", "half a marker"], draft)


def test_recipient_who_left_never_becomes_everyone(page, open_browser, case):
    """If the chosen person leaves, sending is blocked instead of going to everyone"""
    start(page, case)
    join(page, case, "Asha")
    ravi = open_browser(page.url)
    join(ravi, case, "Ravi")
    page.get_by_label("Send to").select_option(label="Ravi")
    page.get_by_role("textbox", name="Message", exact=True).fill("private words")
    case.step("Ravi leaves while Asha is typing to Ravi")
    ravi.get_by_role("button", name="Leave").click()
    expect(page.get_by_text("This person has left")).to_be_visible()
    case.check("Send disabled", True, page.get_by_role("button", name="Send", exact=True).is_disabled())
    chosen = page.get_by_label("Send to").evaluate("s => s.selectedOptions[0].textContent")
    case.check("still chosen", "Ravi (left)", chosen)
    case.check("draft kept", "private words", page.get_by_role("textbox", name="Message", exact=True).input_value())


@pytest.mark.parametrize("width", [320, 390])
def test_phone_width(page, case, width):
    """Nothing is wider than a phone screen, even with long text"""
    start(page, case)
    join(page, case, "A" * 200)
    long = "x" * 300
    say(page, long)
    add_marker(page, "-12.345678901", "-123.456789012", "m" * 200)
    case.check_eventually("chat", [long], lambda: messages(page))
    case.step(f"Make the page {width} px wide")
    page.set_viewport_size({"width": width, "height": 800})
    main = page.get_by_role("main")
    case.check("page scrolls sideways", False, main.evaluate("e => e.scrollWidth > e.clientWidth"))
    for name in ("Send", "Add marker"):
        box = page.get_by_role("button", name=name, exact=True).bounding_box()
        case.check(f"{name} on screen", True, box["x"] >= 0 and box["x"] + box["width"] <= width)
