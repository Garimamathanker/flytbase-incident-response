from harness import settings


def test_cockpit_opens(page, case):
    """Starter Cockpit opens, the socket is connected and all drones are listed"""
    case.step(f"Open {settings.COCKPIT_URL}")
    page.goto(settings.COCKPIT_URL, wait_until="domcontentloaded")

    badge = page.get_by_test_id("socket-status")
    badge.wait_for(timeout=30_000)
    case.step("Look at the badge in the top bar")
    case.check_eventually("socket badge", "socket connected", lambda: badge.inner_text().strip())

    rows = page.locator('[data-testid^="device-row-"]').locator("visible=true")
    case.step("Count the drones in the Devices list")
    case.check_eventually("drones shown", settings.EXPECTED_DRONES, rows.count)
