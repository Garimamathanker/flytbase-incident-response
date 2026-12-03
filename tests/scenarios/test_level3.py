"""Level 3: several people, bad networks, the record, and privacy."""
import re

from harness import settings
from harness.incident_page import (
    add_marker, api, chat_rows, events, failed_count, history, incident_id, join, marker_labels, messages, names, say,
    seqs, start, stored, wait_connected,
)


def test_marker_reaches_the_other_once(page, open_page, case):
    """A marker appears live on the other person's screen, exactly once"""
    case.requirement = 'PDF §7.3 and "Inject bugs and catch them": markers reach every participant, once'
    start(page, case)
    join(page, case, "Asha")
    ravi = open_page(page.url, "Ravi")
    join(ravi, case, "Ravi")
    add_marker(page, case, "Smoke")
    case.check_eventually("markers on Ravi's screen", ["Smoke"], lambda: marker_labels(ravi))
    say(page, case, "Did you get it?")  # later than the marker, so a second copy would be here by now
    case.check_eventually("Ravi's messages", ["Did you get it?"], lambda: messages(ravi))
    for label, p in (("Asha", page), ("Ravi", ravi)):
        case.check(f"markers on {label}'s screen at the end", ["Smoke"], marker_labels(p))
    case.check("markers stored", ["Smoke"], stored(page, "marker"))


def check_arrived(page, ravi, case, chats, markers):
    """Everything is confirmed, on both screens and on the server, once and without gaps."""
    case.check_eventually("items still failed", 0, lambda: failed_count(page), timeout=25)
    case.check_eventually("items still being sent", 0, lambda: page.get_by_text("Sending…").count())
    say(ravi, case, "Last word")  # later than any retry, so a duplicate would be here by now
    chats = [*chats, "Last word"]
    for label, p in (("Asha", page), ("Ravi", ravi)):
        case.check_eventually(f"{label}'s chat", chats, lambda: messages(p))
        case.check_eventually(f"{label}'s markers", markers, lambda: marker_labels(p))
        numbers = list(range(1, 2 + len(chats) + len(markers) + 1))  # 2 joins first
        case.check_eventually(f"{label}'s history numbers", numbers, lambda: seqs(p))
    case.check("chats stored", chats, stored(page, "chat"))
    case.check("markers stored", markers, stored(page, "marker"))


def test_offline_sends_arrive_once(page, open_page, case):
    """Chat and marker sent while offline arrive once each, and what was missed is caught up"""
    case.requirement = "PDF §8 (network); task request: after offline nothing is lost and nothing is duplicated"
    sockets, state = [], {"down": False}

    def on_socket(ws):
        sockets.append(ws)
        if state["down"]:
            ws.close(code=1012)
        else:
            ws.connect_to_server()

    page.route_web_socket(re.compile(r"/ws/incidents/"), on_socket)
    start(page, case)
    join(page, case, "Asha")
    ravi = open_page(page.url, "Ravi")
    join(ravi, case, "Ravi")
    case.check_eventually("names on Asha's screen", ["Asha", "Ravi"], lambda: names(page))

    case.step("Asha goes offline: no requests, and the live socket is closed")
    state["down"] = True
    page.context.set_offline(True)  # Chromium leaves open sockets alone, so close it too
    sockets[-1].close(code=1012)
    say(page, case, "Sent offline")
    add_marker(page, case, "Offline marker")
    case.check_eventually("items marked as failed", 2, lambda: failed_count(page))
    case.check("wrongly shown as Sent", False, any("· Sent" in r for r in chat_rows(page)))
    say(ravi, case, "Missed by Asha")
    # Not Ravi's screen: it also shows a message that is still being sent.
    case.check_eventually("Ravi's message is stored", ["Missed by Asha"], lambda: stored(page, "chat"))

    case.step("Asha comes back online; press nothing")
    state["down"] = False
    page.context.set_offline(False)
    check_arrived(page, ravi, case, ["Missed by Asha", "Sent offline"], ["Offline marker"])


def test_lost_answer_is_not_sent_twice(page, open_page, case):
    """The server stores a chat and a marker but the network drops before the answer: still one of each"""
    case.requirement = 'PDF §8 (network) and "Inject bugs and catch them": recovery must not create duplicates'
    start(page, case)
    join(page, case, "Asha")
    ravi = open_page(page.url, "Ravi")
    join(ravi, case, "Ravi")
    case.check_eventually("names on Asha's screen", ["Asha", "Ravi"], lambda: names(page))

    def answer_lost(route):
        if route.request.method == "POST":
            route.fetch()  # reaches the server
        route.abort()  # the page never hears back

    where = re.compile(r"/incidents/\w+/(chat|markers)$")
    page.route(where, answer_lost)
    case.step("Lose the answers of the next two requests")
    say(page, case, "Only one of me")
    add_marker(page, case, "Only one marker")
    case.check_eventually("items marked as failed", 2, lambda: failed_count(page))
    case.step("Asha goes offline, then online again; press nothing")
    page.context.set_offline(True)
    page.unroute(where)
    page.wait_for_timeout(1000)
    page.context.set_offline(False)
    check_arrived(page, ravi, case, ["Only one of me"], ["Only one marker"])


def test_history_order_and_actors(page, open_page, case):
    """History has no missing numbers and the right person on every line, also for a late visitor"""
    case.requirement = "PDF §7.5: the record says who did what, in order"
    start(page, case)
    join(page, case, "Asha")
    ravi, meera = open_page(page.url, "Ravi"), open_page(page.url, "Meera")
    join(ravi, case, "Ravi")
    join(meera, case, "Meera")
    say(ravi, case, "one")
    case.check_eventually("Asha's messages", ["one"], lambda: messages(page))
    add_marker(meera, case, "two")
    case.check_eventually("markers stored", ["two"], lambda: stored(page, "marker"))
    say(page, case, "three")
    case.check_eventually("Ravi's messages", ["one", "three"], lambda: messages(ravi))
    case.step("Ravi leaves")
    ravi.get_by_role("button", name="Leave").click()
    case.check_eventually("names on Asha's screen", ["Asha", "Meera"], lambda: names(page))

    kinds = ["join", "join", "join", "chat", "marker", "chat", "leave"]
    actors = ["Asha", "Ravi", "Meera", "Ravi", "Meera", "Asha", "Ravi"]
    numbers = [1, 2, 3, 4, 5, 6, 7]
    lines = [
        "Asha joined", "Ravi joined", "Meera joined", "Ravi said to everyone: one",
        "Meera added marker two at 18.52, 73.85", "Asha said to everyone: three", "Ravi left",
    ]
    log = events(page)
    case.check("API order", numbers, [e["seq"] for e in log])
    case.check("API types", kinds, [e["type"] for e in log])
    case.check("API actors", actors, [e["actor"]["name"] for e in log])
    case.check("API times never go back", sorted(e["at"] for e in log), [e["at"] for e in log])
    late = open_page(page.url, "late")
    for label, p in (("Asha", page), ("late visitor", late)):
        case.check_eventually(f"history of {label}", lines, lambda: history(p))
        case.check(f"numbers of {label}", numbers, seqs(p))


def test_direct_message_stays_private(page, open_page, case):
    """A direct message is nowhere a third person could find it: screen, socket, API, reload"""
    case.requirement = "PDF §8 (access); task request: a third user must not see a direct message in any way"
    secret = "ZEBRA-7731"
    frames, answers = [], []  # everything the third person's browser received

    def record(p):
        p.on("requestfinished", lambda r: answers.append(r) if r.url.startswith(settings.INCIDENT_URL) else None)
        p.on("websocket", lambda ws: ws.on("framereceived", lambda data: frames.append(str(data))))

    def secret_in_answers():
        bodies = []
        for request in answers:
            if request.method != "OPTIONS":
                bodies.append(request.response().text())
        answers.clear()
        return len(bodies), any(secret in b for b in bodies)

    start(page, case)
    join(page, case, "Asha")
    ravi = open_page(page.url, "Ravi")
    join(ravi, case, "Ravi")
    meera = open_page(page.url, "Meera", record)
    join(meera, case, "Meera")
    case.check_eventually("names on Asha's screen", ["Asha", "Ravi", "Meera"], lambda: names(page))
    say(page, case, secret, to="Ravi")
    case.check_eventually("Ravi's messages", [secret], lambda: messages(ravi))
    say(page, case, "public after")  # later than the secret
    case.check_eventually("Meera's messages", ["public after"], lambda: messages(meera))
    case.check("secret on Meera's page", False, secret in meera.content())
    answers.clear()  # bodies from before a reload can no longer be read

    case.step("Meera reloads the page")
    meera.reload(wait_until="domcontentloaded")
    wait_connected(meera)
    case.check_eventually("Meera's messages after reload", ["public after"], lambda: messages(meera))
    case.check("secret on Meera's page after reload", False, secret in meera.content())

    case.step("Look at everything Meera's browser received")
    count, found = secret_in_answers()
    case.check("history answer was recorded", True, count > 0)
    case.check("secret in an HTTP answer", False, found)
    case.check("live events were recorded", True, any("public after" in t for t in frames))
    case.check("secret in a socket message", False, any(secret in t for t in frames))

    case.step("Ask the API as Meera and as a stranger")
    iid = incident_id(page)
    session = meera.evaluate("sessionStorage.getItem('incident-session-id')")
    for label, params in (("Meera", {"session_id": session}), ("a stranger", {})):
        for path in (f"/incidents/{iid}", f"/incidents/{iid}/events", f"/incidents/{iid}/markers", "/incidents"):
            case.check(f"secret in {path.replace(iid, 'ID')} for {label}", False, secret in str(api(path, **params)))
    case.step("A late visitor opens the incident")
    late = open_page(page.url, "late")
    case.check_eventually("late visitor's messages", ["public after"], lambda: messages(late))
    case.check("secret on the late visitor's page", False, secret in late.content())
    case.check("Ravi can still read it", [secret, "public after"], messages(ravi))
