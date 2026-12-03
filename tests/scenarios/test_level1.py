"""Level 1: does each basic thing work for a person using the page?"""
from playwright.sync_api import expect

from harness.incident_page import (
    URL, add_marker, chat_rows, history, join, marker_labels, messages, names, say, seqs, snapshot, start,
    wait_connected,
)


def test_double_click_joins_once(page, open_page, case):
    """A double click on Join while the network is slow adds one participant, with one name"""
    case.requirement = 'PDF "Inject bugs and catch them": join exactly once; PDF §7.1'
    start(page, case)
    watcher = open_page(page.url, "watcher")
    wait_connected(watcher)

    held, answered = [], []
    page.route("**/join", lambda route: held.append(route))
    page.on("requestfinished", lambda r: answered.append(r) if r.url.endswith("/join") and r.method == "POST" else None)
    case.step("Slow network: hold every join request. Type Asha and double click Join")
    page.get_by_label("Your name").fill("Asha")
    page.get_by_role("button", name="Join", exact=True).dblclick()
    page.wait_for_timeout(1000)
    case.step("Let the join requests through and wait for all the answers")
    for route in held:
        route.continue_()
    expect(page.get_by_role("button", name="Leave")).to_be_visible()
    case.check_eventually("unanswered join requests", 0, lambda: page.wait_for_timeout(50) or len(held) - len(answered))
    page.wait_for_timeout(1000)  # a second participant would show up now

    for label, p in (("Asha's screen", page), ("the watcher's screen", watcher)):
        case.check(f"names on {label}", ["Asha"], names(p))
    case.check("participants on the server", ["Asha"], [p["name"] for p in snapshot(page)["participants"]])
    case.check("join requests sent", 1, len(held))


def test_chat_arrives_on_the_other_screen(page, open_page, case):
    """A chat message is shown on the other person's screen, not only as Sent on the sender's"""
    case.requirement = 'PDF §7.3 and "Inject bugs and catch them": a message marked sent must really be delivered'
    start(page, case)
    join(page, case, "Asha")
    ravi = open_page(page.url, "Ravi")
    join(ravi, case, "Ravi")

    say(page, case, "Smoke at gate 2")
    case.check_eventually("messages on Ravi's screen", ["Smoke at gate 2"], lambda: messages(ravi))
    case.check("Ravi sees who wrote it", True, chat_rows(ravi)[0].startswith("Asha to everyone"))
    case.check_eventually("Asha's screen says Sent", True, lambda: "· Sent" in chat_rows(page)[0])
    say(ravi, case, "On my way")
    case.check_eventually("messages on Asha's screen", ["Smoke at gate 2", "On my way"], lambda: messages(page))


def layout_problems(page, width):
    """Anything wider than the screen, outside it, or lying on top of something else."""
    return page.evaluate(
        """(width) => {
            const out = [];
            const name = e => e.tagName + ' ' + (e.ariaLabel || e.textContent || '').trim().slice(0, 30);
            for (const e of [document.documentElement, document.querySelector('main')])
                if (e.scrollWidth > e.clientWidth) out.push('scrolls sideways: ' + e.tagName);
            const boxes = [];
            for (const e of document.querySelectorAll('main button, main input, main select, main textarea, main h1, main h2, main .panel')) {
                const b = e.getBoundingClientRect();
                if (b.width === 0) { out.push('not visible: ' + name(e)); continue; }
                if (b.left < 0 || b.right > width + 0.5) out.push('outside the screen: ' + name(e));
                if (e.matches('button, input, select, textarea') && !e.closest('.incident-scroll')) boxes.push([e, b]);
            }
            for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
                const [a, x] = boxes[i], [c, y] = boxes[j];
                if (x.left < y.right - 1 && y.left < x.right - 1 && x.top < y.bottom - 1 && y.top < x.bottom - 1)
                    out.push('overlap: ' + name(a) + ' / ' + name(c));
            }
            return out;
        }""",
        width,
    )


def test_phone_375(page, case):
    """At 375 px nothing is cut off or overlapping, and every step still works"""
    case.requirement = "Task request: the layout must not break at 375 px"
    case.step("Make the window 375 x 667")
    page.set_viewport_size({"width": 375, "height": 667})
    page.goto(URL, wait_until="domcontentloaded")
    expect(page.get_by_role("button", name="Start incident")).to_be_visible()
    expect(page.get_by_text("Loading…")).to_have_count(0)
    case.check("layout problems on the list", [], layout_problems(page, 375))
    start(page, case)
    case.check("layout problems before joining", [], layout_problems(page, 375))
    join(page, case, "Asha with a rather long full name")
    say(page, case, "A long message without spaces: " + "x" * 200)
    add_marker(page, case, "A marker label long enough to need two lines", "-12.345678", "-123.456789")
    case.check_eventually("chat and marker arrived", (1, 1), lambda: (len(messages(page)), len(marker_labels(page))))
    case.check("layout problems with content", [], layout_problems(page, 375))


def test_whole_journey(page, open_page, case):
    """Start, join, chat, marker, leave, end, then review the history afterwards"""
    case.requirement = "PDF §7.1 (start, join, leave, end), §7.3 (chat, markers), §7.5 (record of who did what)"
    title = start(page, case)
    join(page, case, "Asha")
    ravi = open_page(URL, "Ravi")
    case.step("Ravi: choose the incident from the list")
    ravi.get_by_role("button", name=title).click()
    join(ravi, case, "Ravi")
    for label, p in (("Asha", page), ("Ravi", ravi)):
        case.check_eventually(f"names on {label}'s screen", ["Asha", "Ravi"], lambda: names(p))
    say(page, case, "Fire on the roof")
    case.check_eventually("Ravi's messages", ["Fire on the roof"], lambda: messages(ravi))
    add_marker(ravi, case, "Roof")
    case.check_eventually("Asha's markers", ["Roof"], lambda: marker_labels(page))

    case.step("Ravi leaves")
    ravi.get_by_role("button", name="Leave").click()
    case.check_eventually("names on Asha's screen", ["Asha"], lambda: names(page))
    case.step("Asha ends the incident")
    page.get_by_role("button", name="End incident").click()
    for label, p in (("Asha", page), ("Ravi", ravi)):
        case.check_eventually(f"{label} sees it ended", 1, p.get_by_text("Status: ended", exact=True).count)
        case.check_eventually(f"{label} cannot send", True, p.get_by_role("button", name="Send", exact=True).is_disabled)

    expected = [
        "Asha joined", "Ravi joined", "Asha said to everyone: Fire on the roof",
        "Ravi added marker Roof at 18.52, 73.85", "Ravi left", "Asha ended the incident",
    ]
    case.check_eventually("history on Asha's screen", expected, lambda: history(page))
    reviewer = open_page(URL, "reviewer")
    case.step("Someone new opens the ended incident from the list")
    reviewer.get_by_role("button", name=title).click()
    case.check_eventually("history for the reviewer", expected, lambda: history(reviewer))
    case.check("numbers in the history", [1, 2, 3, 4, 5, 6], seqs(reviewer))
