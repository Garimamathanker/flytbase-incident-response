"""Incident HTTP API and WebSocket."""
import json
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Response, WebSocket
from pydantic import BaseModel, Field, StringConstraints

from .broadcast import Broadcaster
from .incidents import (
    ClientEventConflict,
    IncidentEnded,
    IncidentNotFound,
    IncidentStore,
    NotParticipant,
    RecipientNotFound,
)
from .live import LiveHub

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ChatText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Seq = Annotated[int, Query(ge=0)]
SessionQuery = Annotated[Text | None, Query()]


class StartBody(BaseModel):
    name: Text
    title: Text
    client_event_id: Text | None = None


class JoinBody(BaseModel):
    session_id: Text
    name: Text
    client_event_id: Text | None = None


class LeaveBody(BaseModel):
    session_id: Text
    client_event_id: Text | None = None


class EndBody(BaseModel):
    session_id: Text | None = None
    client_event_id: Text | None = None


class ChatBody(BaseModel):
    session_id: Text
    client_event_id: Text
    text: ChatText
    to: Text | None = None


class MarkerBody(BaseModel):
    session_id: Text
    client_event_id: Text
    lat: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
    lon: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
    label: Text


def build_router(store: IncidentStore, hub: LiveHub, broadcaster: Broadcaster) -> APIRouter:
    router = APIRouter()

    snapshot, broadcast = broadcaster.snapshot, broadcaster.send_change

    @router.post("/incidents", status_code=201)
    async def start(body: StartBody, response: Response) -> dict:
        incident, changed = _or_http_error(store.start, body.name, body.title, body.client_event_id)
        if not changed:
            response.status_code = 200
        return snapshot(incident)

    @router.get("/incidents")
    async def list_incidents() -> list[dict]:
        return [i.public() | {"participant_count": len(i.participants)} for i in store.all()]

    @router.get("/incidents/{incident_id}")
    async def get_incident(incident_id: str) -> dict:
        return snapshot(_or_http_error(store.get, incident_id))

    @router.post("/incidents/{incident_id}/join", status_code=201)
    async def join(incident_id: str, body: JoinBody, response: Response) -> dict:
        incident, participant, changed = _or_http_error(
            store.join, incident_id, body.session_id, body.name, body.client_event_id
        )
        if not changed:
            response.status_code = 200
        snap = broadcast(incident) if changed else snapshot(incident)
        return {"participant": participant.public(), "snapshot": snap}

    @router.post("/incidents/{incident_id}/leave")
    async def leave(incident_id: str, body: LeaveBody) -> dict:
        incident, changed = _or_http_error(store.leave, incident_id, body.session_id, body.client_event_id)
        return broadcast(incident) if changed else snapshot(incident)

    @router.post("/incidents/{incident_id}/end")
    async def end(incident_id: str, body: EndBody | None = None) -> dict:
        body = body or EndBody()
        incident, changed = _or_http_error(store.end, incident_id, body.session_id, body.client_event_id)
        return broadcast(incident) if changed else snapshot(incident)

    def event_response(result: tuple, response: Response) -> dict:
        incident, event, changed = result
        if changed:
            broadcaster.send_event(incident, event)
        else:
            response.status_code = 200
        return event.public()

    @router.post("/incidents/{incident_id}/chat", status_code=201)
    async def chat(incident_id: str, body: ChatBody, response: Response) -> dict:
        result = _or_http_error(
            store.chat, incident_id, body.session_id, body.text, body.to, body.client_event_id
        )
        return event_response(result, response)

    @router.post("/incidents/{incident_id}/markers", status_code=201)
    async def add_marker(incident_id: str, body: MarkerBody, response: Response) -> dict:
        result = _or_http_error(
            store.add_marker, incident_id, body.session_id, body.lat, body.lon, body.label, body.client_event_id
        )
        return event_response(result, response)

    @router.get("/incidents/{incident_id}/markers")
    async def list_markers(incident_id: str) -> list[dict]:
        incident = _or_http_error(store.get, incident_id)
        return [e.data | {"at": e.at, "seq": e.seq} for e in incident.events_for(None) if e.type == "marker"]

    @router.get("/incidents/{incident_id}/events")
    async def list_events(incident_id: str, after_seq: Seq = 0, session_id: SessionQuery = None) -> list[dict]:
        incident = _or_http_error(store.get, incident_id)
        return [e.public() for e in incident.events_for(session_id, after_seq)]

    @router.websocket("/ws/incidents/{incident_id}")
    async def live(ws: WebSocket, incident_id: str, session_id: SessionQuery = None, last_seq: Seq = 0) -> None:
        await ws.accept()
        try:
            incident = store.get(incident_id)
        except IncidentNotFound:
            await ws.close(code=4404, reason="incident not found")
            return
        first = [json.dumps(snapshot(incident))]
        if session_id is not None:
            first += [broadcaster.event_text(e) for e in incident.events_for(session_id, last_seq)]
        await hub.serve(ws, incident_id, session_id, first)

    return router


def _or_http_error(action: Any, *args: Any) -> Any:
    try:
        return action(*args)
    except IncidentNotFound:
        raise HTTPException(404, "incident not found") from None
    except IncidentEnded:
        raise HTTPException(409, "incident has ended") from None
    except NotParticipant:
        raise HTTPException(403, "only a current participant can do this") from None
    except RecipientNotFound:
        raise HTTPException(404, "recipient is not a current participant") from None
    except ClientEventConflict:
        raise HTTPException(409, "client_event_id was already used for a different request") from None
