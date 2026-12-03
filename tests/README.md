# Testing harness

The starter must already be running (`docker compose up -d`). From this folder, on Windows:

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python -m pytest
```

On Mac/Linux use `.venv/bin/python`. Each run writes `reports/<time>-<pid>/report.json` and `report.html`.

| File | Job |
|---|---|
| `harness/control.py` | Add/remove drones, takeoff/land, apply/clear faults |
| `harness/telemetry.py` | Keep the latest socket.io values, to compare with the UI |
| `harness/report.py` | Write the report; gives tests the `case` fixture |
| `harness/settings.py` | URLs and other settings, changed with environment variables |
| `conftest.py` | Fixtures: `control`, `telemetry`, `browser`, `page` |
| `sanity/` | Checks that the starter Cockpit opens |
| `incident/test_*.py` | Browser tests for the `/incident` page (the incident service must be running) |
| `harness/incident_page.py` | What a person can do and see on the `/incident` page, and what the API says |
| `scenarios/test_level*.py` | Scenarios of levels 1 to 3. Each test names the requirement its expected result comes from |
| `scenarios/test_freshness.py` | Old drone data never looks live |

- `control` undoes its own changes after each test. If it flew a drone, it resets the simulator, which docks **every** drone.
- Removing one of the 4 boot drones cannot be undone without restarting the simulator.
- A drone command that the simulator refuses raises `ControlError`.
