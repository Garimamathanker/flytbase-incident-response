"""Incident state, in memory only. No HTTP or sockets here.

All methods are plain (non-async) functions, so on the single event loop two requests
can never interleave inside one change.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, TypeVar
from uuid import uuid4

T = TypeVar("T")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class IncidentNotFound(Exception):
    pass


class IncidentEnded(Exception):
    pass


class NotParticipant(Exception):
    pass


class RecipientNotFound(Exception):
    pass


class ClientEventConflict(Exception):
    """A client_event_id was used again for a different request."""


@dataclass
class Participant:
    id: str
    name: str

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name}


@dataclass(frozen=True)
class Event:
    seq: int
    incident_id: str
    type: str
    actor: dict[str, Any] | None
    at: str
    data: dict[str, Any]
    # Session ids that may see this event; None means everyone. Never sent out.
    audience: frozenset[str] | None = None

    def visible_to(self, session_id: str | None) -> bool:
        return self.audience is None or session_id in self.audience

    def public(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "incident_id": self.incident_id,
            "type": self.type,
            "actor": self.actor,
            "at": self.at,
            "data": self.data,
        }


@dataclass
class Incident:
    id: str
    title: str
    started_by: str
    status: str = "active"
    started_at: str = field(default_factory=_now_iso)
    ended_at: str | None = None
    # Goes up by one on every change, so clients can tell snapshots apart.
    version: int = 1
    # Keyed by session id. The key is never sent out: whoever knows it could act as that participant.
    participants: dict[str, Participant] = field(default_factory=dict)
    # Append-only. The event with seq N is at index N - 1.
    events: list[Event] = field(default_factory=list)

    def log(
        self, type: str, actor: Participant | None, data: dict[str, Any], audience: frozenset[str] | None = None
    ) -> Event:
        event = Event(
            seq=len(self.events) + 1,
            incident_id=self.id,
            type=type,
            actor=actor.public() if actor else None,
            at=_now_iso(),
            data=data,
            audience=audience,
        )
        self.events.append(event)
        return event

    def events_for(self, session_id: str | None, after_seq: int = 0) -> list[Event]:
        """The only way to read the log: leaves out direct messages of other people."""
        return [e for e in self.events[after_seq:] if e.visible_to(session_id)]

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "started_by": self.started_by,
            "status": self.status,
            "version": self.version,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
        }


class IncidentStore:
    """The bool returned by every write says whether it changed anything. A repeated
    client_event_id gives back the first result with False."""

    def __init__(self) -> None:
        self._incidents: dict[str, Incident] = {}
        # (incident id, session id, client_event_id) -> (request, result). The session is part of
        # the key, so nobody can get someone else's result by sending their client_event_id.
        self._done: dict[tuple[str | None, str | None, str], tuple[tuple, Any]] = {}

    def start(self, name: str, title: str, client_event_id: str | None = None) -> tuple[Incident, bool]:
        def action() -> tuple[Incident, bool]:
            incident = Incident(id=uuid4().hex, title=title, started_by=name)
            self._incidents[incident.id] = incident
            return incident, True

        return self._once(None, None, client_event_id, ("start", name, title), action)

    def all(self) -> list[Incident]:
        return list(self._incidents.values())

    def get(self, incident_id: str) -> Incident:
        try:
            return self._incidents[incident_id]
        except KeyError:
            raise IncidentNotFound(incident_id) from None

    def join(
        self, incident_id: str, session_id: str, name: str, client_event_id: str | None = None
    ) -> tuple[Incident, Participant, bool]:
        def action() -> tuple[Participant, bool]:
            incident = self._get_active(incident_id)
            existing = incident.participants.get(session_id)
            if existing:
                return existing, False
            participant = Participant(id=uuid4().hex, name=name)
            incident.participants[session_id] = participant
            incident.version += 1
            incident.log("join", participant, {})
            return participant, True

        incident = self.get(incident_id)
        participant, changed = self._once(incident_id, session_id, client_event_id, ("join", name), action)
        return incident, participant, changed

    def leave(self, incident_id: str, session_id: str, client_event_id: str | None = None) -> tuple[Incident, bool]:
        def action() -> tuple[None, bool]:
            incident = self._get_active(incident_id)
            participant = incident.participants.pop(session_id, None)
            if participant is None:
                return None, False
            incident.version += 1
            incident.log("leave", participant, {})
            return None, True

        incident = self.get(incident_id)
        _, changed = self._once(incident_id, session_id, client_event_id, ("leave",), action)
        return incident, changed

    def end(
        self, incident_id: str, session_id: str | None = None, client_event_id: str | None = None
    ) -> tuple[Incident, bool]:
        incident = self.get(incident_id)

        def action() -> tuple[None, bool]:
            if incident.status == "ended":
                return None, False
            incident.status = "ended"
            incident.version += 1
            event = incident.log("end", incident.participants.get(session_id) if session_id else None, {})
            incident.ended_at = event.at
            return None, True

        _, changed = self._once(incident_id, session_id, client_event_id, ("end",), action)
        return incident, changed

    def chat(
        self, incident_id: str, session_id: str, text: str, to: str | None, client_event_id: str
    ) -> tuple[Incident, Event, bool]:
        def action() -> tuple[Event, bool]:
            incident, sender = self._get_sender(incident_id, session_id)
            audience = None
            if to is not None:
                recipient = next((s for s, p in incident.participants.items() if p.id == to), None)
                if recipient is None:
                    raise RecipientNotFound(to)
                audience = frozenset((session_id, recipient))
            return incident.log("chat", sender, {"text": text, "to": to}, audience), True

        incident = self.get(incident_id)
        event, changed = self._once(incident_id, session_id, client_event_id, ("chat", text, to), action)
        return incident, event, changed

    def add_marker(
        self, incident_id: str, session_id: str, lat: float, lon: float, label: str, client_event_id: str
    ) -> tuple[Incident, Event, bool]:
        def action() -> tuple[Event, bool]:
            incident, sender = self._get_sender(incident_id, session_id)
            data = {"id": uuid4().hex, "lat": lat, "lon": lon, "label": label, "created_by": sender.public()}
            return incident.log("marker", sender, data), True

        incident = self.get(incident_id)
        event, changed = self._once(incident_id, session_id, client_event_id, ("marker", lat, lon, label), action)
        return incident, event, changed

    def _once(
        self,
        incident_id: str | None,
        session_id: str | None,
        client_event_id: str | None,
        request: tuple,
        action: Callable[[], tuple[T, bool]],
    ) -> tuple[T, bool]:
        """Run action unless this client_event_id already succeeded. Failures are not remembered."""
        if client_event_id is None:
            return action()
        key = (incident_id, session_id, client_event_id)
        if key in self._done:
            first_request, result = self._done[key]
            if first_request != request:
                raise ClientEventConflict(client_event_id)
            return result, False
        result, changed = action()
        self._done[key] = (request, result)
        return result, changed

    def _get_sender(self, incident_id: str, session_id: str) -> tuple[Incident, Participant]:
        incident = self._get_active(incident_id)
        sender = incident.participants.get(session_id)
        if sender is None:
            raise NotParticipant(incident_id)
        return incident, sender

    def _get_active(self, incident_id: str) -> Incident:
        incident = self.get(incident_id)
        if incident.status == "ended":
            raise IncidentEnded(incident_id)
        return incident
