"""The normal incident service, plus the bugs whose environment flag is on."""
import asyncio
import os
from dataclasses import replace

from app.incidents import Incident
from app.main import app, broadcaster, store, telemetry  # noqa: F401  (uvicorn loads `app` from here)
from app.telemetry import now_iso


def on(flag: str) -> bool:
    return os.getenv(flag, "").strip().lower() in ("1", "true", "yes", "on")


if on("BUG_MARKER_NOT_BROADCAST"):
    real_send_event = broadcaster.send_event

    def send_event(incident, event):
        if event.type != "marker":  # the marker is stored, but nobody is told
            real_send_event(incident, event)

    broadcaster.send_event = send_event


if on("BUG_HISTORY_WRONG"):
    real_events_for = Incident.events_for

    def events_for(self, session_id, after_seq=0):
        """Newest first, and every event carries the name of whoever acted before it."""
        events = real_events_for(self, session_id, after_seq)
        shifted = [replace(e, actor=events[i - 1].actor) for i, e in enumerate(events)]
        return shifted[::-1]

    Incident.events_for = events_for


if on("BUG_DUPLICATE_ON_RECOVERY"):
    real_once = store._once

    def once(incident_id, session_id, client_event_id, request, action):
        if request[0] in ("chat", "marker"):
            return action()
        return real_once(incident_id, session_id, client_event_id, request, action)

    store._once = once


if on("BUG_TELEMETRY_WRONG_DRONE"):
    real_drones = broadcaster._drones

    def drones():
        """The first two drones show each other's telemetry."""
        out = real_drones()
        if len(out) >= 2:
            first, second = sorted(out)[:2]
            out[first], out[second] = out[second], out[first]
        return out

    broadcaster._drones = drones


if on("BUG_STALE_SHOWS_LIVE"):
    real_run = telemetry.run

    async def refresh():
        """Every second, all stored values look as if they had just arrived."""
        while True:
            await asyncio.sleep(1)
            for attributes in telemetry.latest.values():
                for name, message in attributes.items():
                    attributes[name] = {"received_at": now_iso(), "payload": message["payload"]}
            telemetry.revision += 1

    async def run():
        task = asyncio.create_task(refresh())
        try:
            await real_run()
        finally:
            task.cancel()

    telemetry.run = run
