"""Where the starter runs. Every value can be changed with an environment variable."""
import os

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:4000").rstrip("/")
COCKPIT_URL = os.getenv("COCKPIT_URL", "http://localhost:4010").rstrip("/")
ORG_ID = os.getenv("ORG_ID", "flytbase")
EXPECTED_DRONES = int(os.getenv("EXPECTED_DRONES", "4"))
# Only for opening a page: the dev server sometimes hangs for over 30 s when memory is short.
PAGE_LOAD_MS = 120_000
HEADLESS = os.getenv("HEADLESS", "true").lower() != "false"
INCIDENT_URL = os.getenv("INCIDENT_URL", "http://localhost:4020").rstrip("/")
