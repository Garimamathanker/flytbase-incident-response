import os

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:4000")
ORG_ID = os.getenv("ORG_ID", "flytbase")
# Off unless explicitly enabled; docker-compose.override.yml (dev) turns it on.
DEBUG_ENDPOINTS = os.getenv("INCIDENT_DEBUG", "false").lower() == "true"
RECONNECT_SECONDS = 2
# Comma separated. The default is the cockpit in Docker.
CORS_ORIGINS = [o.strip() for o in os.getenv("INCIDENT_CORS_ORIGINS", "http://localhost:4010").split(",") if o.strip()]

# Mirrors DRONE_ATTRIBUTES / DOCK_ATTRIBUTES in protocol/src/index.ts.
# Only the names are known here; payload fields are never inspected.
ATTRIBUTES = {
    "drone": ["heartbeat", "global_position", "attitude", "battery", "flight_status", "alerts", "video"],
    "dock": ["heartbeat", "dock"],
}
