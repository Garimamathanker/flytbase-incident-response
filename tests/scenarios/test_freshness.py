"""Freshness: does the page say how old the drone data is?"""
import time

from harness import settings
from harness.incident_page import freshness, start, wait_connected


def test_old_data_never_looks_live(page, open_page, control, case):
    """Every drone is Live while the simulator runs, becomes Stale when it goes offline, and is never Live until it is back"""
    case.requirement = "Product Requirements §8.1: old or disconnected data must never look live"
    drones = control.drone_ids()
    case.check("drones", settings.EXPECTED_DRONES, len(drones))
    all_live, all_stale = dict.fromkeys(drones, "Live"), dict.fromkeys(drones, "Stale")
    start(page, case)
    case.check_eventually("labels while the simulator runs", all_live, lambda: freshness(page))

    case.step("Take the simulator offline (sim-offline) and wait")
    control.apply_fault("sim-offline", seconds=180)
    case.check_eventually("labels after the simulator went offline", all_stale, lambda: freshness(page), timeout=40)

    case.step("A second person opens the incident now")
    ravi = open_page(page.url, "Ravi")
    wait_connected(ravi)
    case.step("Watch both screens for 10 seconds")
    seen = set()
    until = time.monotonic() + 10
    while time.monotonic() < until:
        for p in (page, ravi):
            seen |= set(freshness(p).values())
        page.wait_for_timeout(100)
    case.check("labels seen on both screens", ["Stale"], sorted(seen))

    case.step("Bring the simulator back")
    control.clear_fault("sim-offline")
    control.wait_simulator()
    for label, p in (("first person", page), ("Ravi", ravi)):
        case.check_eventually(f"labels of {label} with the simulator back", all_live, lambda: freshness(p))
