# Assumptions

We do not have the Product Requirements document. Where the assignment PDF does not decide something, we made a choice and listed it here.

§ numbers are the ones the assignment PDF uses. They point to the missing requirements document, so we only know their topic. Names in quotes are headings in the PDF itself.

| ID | Assignment PDF section | What we assumed | Where to change it |
|---|---|---|---|
| A1 | §7.1; "Building it" (name-only join) | Joining needs only a name, with no account or password. Names may repeat. | `JoinBody` in `incident-service/app/routes.py` |
| A2 | §7.1; "Inject bugs and catch them" (join exactly once) | The client makes a session id and sends it with join and leave. One session id is one participant. Joining again returns the same participant and keeps the first name. Whoever knows a session id can act as that participant, so it is never shown to others. | `IncidentStore.join` in `incident-service/app/incidents.py` |
| A3 | §7.1 | Starting an incident does not join it. The starter's name is saved as `started_by`, and they call join like everyone else. | `start` in `incidents.py` and `routes.py` |
| A4 | §7.1 | Leaving removes the person from the list. Joining later makes a new participant id. Leaving twice is harmless. | `IncidentStore.leave` in `incidents.py` |
| A5 | §7.1, §8 (access) | Anyone who can reach the service can list, open and end any incident. There are no roles yet. | `end` and the GET routes in `routes.py` |
| A6 | §7.1 | An ended incident cannot be reopened. Join and leave return 409, even for someone already in it, so the list stays as it was at the end. Ending twice is harmless. | `_get_active` and `end` in `incidents.py` |
| A7 | §7.1, §7.2 | Ended incidents can still be opened. Open sockets stay open and new ones are allowed. | `live` in `routes.py` |
| A8 | §7.2 | Opening a socket is not joining, and losing it is not leaving. Someone who closes the tab stays listed until they call leave. | `LiveHub.serve` in `incident-service/app/live.py` |
| A9 | §7.2 | Every join, leave or end sends the full snapshot, not just the difference. A repeat that changes nothing sends nothing. | `broadcast` in `routes.py` |
| A10 | §7.2, §7.3, "Building it" (live drone telemetry) | A telemetry change alone does not send a snapshot yet, so drone data on the socket is only as new as the last join, leave or end. | `broadcast` in `routes.py`, called from `telemetry.py` |
| A11 | §7.2, FR-3.1, FR-3.3, §9 | `drones` holds every stored telemetry key for each drone, unchanged. Docks are left out. A drone appears after its first message. | `drones` in `routes.py` |
| A12 | §7.2, §7.3 | All incidents show all drones. Drones are not assigned to incidents. | `drones` in `routes.py` |
| A13 | §7.5, §8 (record) | Everything is in memory: a restart erases all incidents. No times or history are stored. | `IncidentStore` in `incidents.py` |
| A14 | §7.1 | Names, titles and session ids must be 1 to 200 characters after trimming spaces. | `Text` in `routes.py` |
| A15 | §8 (network) | A client 100 snapshots behind is disconnected. When it reconnects it gets the current snapshot. | `MAX_PENDING` in `live.py` |

Deliberately not built yet: freshness thresholds, roles and permissions, history fields.
