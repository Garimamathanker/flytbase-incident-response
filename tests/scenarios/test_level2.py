"""Level 2: does the screen agree with the API and the socket?"""
import json

from harness import settings
from harness.incident_page import join, names, snapshot, start, telemetry_values

# Alerts are left out: they are one-off messages that the socket does not repeat to a new listener.
STEADY = ["heartbeat", "global_position", "attitude", "battery", "flight_status", "video"]


def test_participants_match_the_api(page, open_page, case):
    """The participant list on every screen equals the API snapshot, after every join and leave"""
    case.requirement = "PDF §7.2: everyone sees the same shared state"
    start(page, case)
    ravi, meera = open_page(page.url, "Ravi"), open_page(page.url, "Meera")
    screens = {"Asha": page, "Ravi": ravi, "Meera": meera}

    def compare(expected):
        case.check_eventually("API", expected, lambda: [p["name"] for p in snapshot(page)["participants"]])
        for label, p in screens.items():
            case.check_eventually(f"{label}'s screen", expected, lambda: names(p))
            heading = p.get_by_role("heading", name="Participants")
            case.check_eventually(f"count on {label}'s screen", f"Participants ({len(expected)})", heading.text_content)

    joined = []
    for label, p in screens.items():
        join(p, case, label)
        joined.append(label)
        compare(joined)
    case.step("Ravi leaves")
    ravi.get_by_role("button", name="Leave").click()
    compare(["Asha", "Meera"])


def comparable(text):
    """Numbers as numbers, so 1 on screen equals 1.0 on the socket."""
    try:
        return float(text)
    except ValueError:
        return text


def flat(value, path=""):
    """Every field of a payload and its value, with dots for nesting."""
    if isinstance(value, (dict, list)) and value:
        items = value.items() if isinstance(value, dict) else enumerate(value)
        return {f: x for k, v in items for f, x in flat(v, f"{path}.{k}" if path else str(k)).items()}
    return {path or "value": comparable(value if isinstance(value, str) else json.dumps(value))}


def test_drone_telemetry_matches_the_socket(page, telemetry, case):
    """Every drone shows its own socket data: the same fields, and values that this drone really sent"""
    case.requirement = "PDF §7.2, FR-3.1 and FR-3.3: show all live telemetry of every drone"
    drones = [d["id"] for d in telemetry.devices if d["type"] == "drone"]
    case.check("drones on the socket", settings.EXPECTED_DRONES, len(drones))
    for drone in drones:
        telemetry.wait_for(
            lambda: all(telemetry.latest(drone, a) is not None for a in STEADY), 20, f"data of {drone}"
        )
    case.step("Listen to the starter socket for all drones, then open an incident")
    start(page, case)

    def socket():
        return {f"{d}/{a}/{f}" for d in drones for a in STEADY for f in flat(telemetry.latest(d, a))}

    def screen():
        shown = telemetry_values(page)
        return {f"{d}/{a}/{f}" for d, attrs in shown.items() for a, names in attrs.items() if a != "alerts" for f in names}

    case.step("Compare the field names on screen with the socket")
    case.check_eventually("drones on screen", sorted(drones), lambda: sorted(telemetry_values(page)))

    def difference():
        on_screen, on_socket = screen(), socket()
        return {"only on screen": sorted(on_screen - on_socket), "only on socket": sorted(on_socket - on_screen)}

    # Field names can change while a drone works, so both sides are read again until they agree.
    case.check_eventually("differences", {"only on screen": [], "only on socket": []}, difference)
    case.check("at least one field per drone attribute", True, len(screen()) >= len(drones) * len(STEADY))

    case.step("For every drone, compare the values on screen with the messages of that drone on the socket")
    for drone in drones:

        def not_sent_by_this_drone():
            shown = telemetry_values(page)[drone]
            out = []
            for a in STEADY:
                on_screen = {f: comparable(text) for f, text in shown.get(a, {}).items()}
                # The page is up to a second behind, so any recent message of this drone will do.
                # An attribute that is rarely sent may have only its latest value.
                sent = [flat(p) for p in [*telemetry.recent(drone, a, 30), telemetry.latest(drone, a)]]
                if on_screen not in sent:
                    out.append(f"{a}: screen {on_screen}, last sent {sent[-1]}")
            return out

        case.check_eventually(f"{drone}: values this drone did not send", [], not_sent_by_this_drone)
    places = [json.dumps(telemetry.latest(d, "global_position"), sort_keys=True) for d in drones]
    case.check("drones whose position data is different (otherwise a mix-up could not be seen)", len(drones), len(set(places)))
