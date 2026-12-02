"""Incident HTTP API and WebSocket."""
import json
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Response, WebSocket
from pydantic import BaseModel, StringConstraints

from .incidents import Incident, IncidentEnded, IncidentNotFound, IncidentStore
from .live import LiveHub
from .telemetry import TelemetryClient

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class StartBody(BaseModel):
    name: Text
    title: Text


class JoinBody(BaseModel):
    session_id: Text
    name: Text


class LeaveBody(BaseModel):
    session_id: Text


def build_router(store: IncidentStore, hub: LiveHub, telemetry: TelemetryClient) -> APIRouter:
    router = APIRouter()

    def drones() -> dict[str, Any]:
        # The device list is only used to leave docks out. Each drone's telemetry is passed on untouched.
        docks = {d.get("id") for d in telemetry.devices if isinstance(d, dict) and d.get("type") == "dock"}
        return {device_id: attrs for device_id, attrs in telemetry.latest.items() if device_id not in docks}

    def snapshot(incident: Incident) -> dict[str, Any]:
        return {
            "incident": incident.public(),
            "participants": [p.public() for p in incident.participants.values()],
            "drones": drones(),
        }

    def broadcast(incident: Incident) -> dict[str, Any]:
        """Send one snapshot to everyone and return it."""
        snap = snapshot(incident)
        hub.broadcast(incident.id, json.dumps(snap))
        return snap

    @router.post("/incidents", status_code=201)
    async def start(body: StartBody) -> dict:
        return snapshot(store.start(body.name, body.title))

    @router.get("/incidents")
    async def list_incidents() -> list[dict]:
        return [i.public() | {"participant_count": len(i.participants)} for i in store.all()]

    @router.get("/incidents/{incident_id}")
    async def get_incident(incident_id: str) -> dict:
        return snapshot(_or_http_error(store.get, incident_id))

    @router.post("/incidents/{incident_id}/join", status_code=201)
    async def join(incident_id: str, body: JoinBody, response: Response) -> dict:
        incident, participant, changed = _or_http_error(store.join, incident_id, body.session_id, body.name)
        if not changed:
            response.status_code = 200
        snap = broadcast(incident) if changed else snapshot(incident)
        return {"participant": participant.public(), "snapshot": snap}

    @router.post("/incidents/{incident_id}/leave")
    async def leave(incident_id: str, body: LeaveBody) -> dict:
        incident, changed = _or_http_error(store.leave, incident_id, body.session_id)
        return broadcast(incident) if changed else snapshot(incident)

    @router.post("/incidents/{incident_id}/end")
    async def end(incident_id: str) -> dict:
        incident, changed = _or_http_error(store.end, incident_id)
        return broadcast(incident) if changed else snapshot(incident)

    @router.websocket("/ws/incidents/{incident_id}")
    async def live(ws: WebSocket, incident_id: str) -> None:
        await ws.accept()
        try:
            incident = store.get(incident_id)
        except IncidentNotFound:
            await ws.close(code=4404, reason="incident not found")
            return
        await hub.serve(ws, incident_id, json.dumps(snapshot(incident)))

    return router


def _or_http_error(action: Any, *args: Any) -> Any:
    try:
        return action(*args)
    except IncidentNotFound:
        raise HTTPException(404, "incident not found") from None
    except IncidentEnded:
        raise HTTPException(409, "incident has ended") from None
