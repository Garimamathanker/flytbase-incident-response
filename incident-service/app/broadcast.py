"""Builds snapshots and decides when to send them."""
import asyncio
import json
import logging
from typing import Any

from .incidents import Event, Incident, IncidentStore
from .live import LiveHub
from .telemetry import TelemetryClient, now_iso

log = logging.getLogger("incident.broadcast")

# Telemetry arrives about 36 times a second; clients get it at most once per this many seconds.
TELEMETRY_INTERVAL_SECONDS = 1.0


class Broadcaster:
    def __init__(self, store: IncidentStore, hub: LiveHub, telemetry: TelemetryClient) -> None:
        self._store = store
        self._hub = hub
        self._telemetry = telemetry
        # Telemetry revision in the last snapshot sent, per incident.
        self._sent: dict[str, int] = {}

    def _drones(self) -> dict[str, Any]:
        # The device list is only used to leave docks out. Each drone's telemetry is passed on
        # untouched: attribute -> {"received_at", "payload"}.
        docks = {d.get("id") for d in self._telemetry.devices if isinstance(d, dict) and d.get("type") == "dock"}
        # A drone that has sent nothing yet is listed without attributes, so the page can say so.
        silent = {d["id"]: {} for d in self._telemetry.devices
                  if isinstance(d, dict) and d.get("type") == "drone" and isinstance(d.get("id"), str)}
        return silent | {i: attrs for i, attrs in self._telemetry.latest.items() if i not in docks}

    def snapshot(self, incident: Incident) -> dict[str, Any]:
        return {
            # Same clock as received_at, so clients can work out ages without trusting their own clock.
            "server_time": now_iso(),
            "incident": incident.public(),
            "participants": [p.public() for p in incident.participants.values()],
            "drones": self._drones(),
        }

    def send(self, incident: Incident) -> dict[str, Any]:
        """Send one snapshot to everyone and return it."""
        snap = self.snapshot(incident)
        self._hub.broadcast(incident.id, json.dumps(snap))
        self._sent[incident.id] = self._telemetry.revision
        return snap

    @staticmethod
    def event_text(event: Event) -> str:
        return json.dumps({"event": event.public()})

    def send_event(self, incident: Incident, event: Event) -> None:
        self._hub.broadcast_event(incident.id, self.event_text(event), event.visible_to)

    def send_change(self, incident: Incident) -> dict[str, Any]:
        """For join, leave and end, right after the change: its event, then the snapshot."""
        self.send_event(incident, incident.events[-1])
        return self.send(incident)

    async def run(self) -> None:
        """Send telemetry changes. Many messages within one interval become one snapshot."""
        while True:
            await asyncio.sleep(TELEMETRY_INTERVAL_SECONDS)
            try:
                for incident in self._store.all():
                    if (
                        incident.status == "active"
                        and self._hub.has_clients(incident.id)
                        and self._sent.get(incident.id) != self._telemetry.revision
                    ):
                        self.send(incident)
            except Exception:
                log.exception("telemetry broadcast failed, trying again next time")
