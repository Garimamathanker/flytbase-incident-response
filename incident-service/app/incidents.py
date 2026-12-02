"""Incident state, in memory only. No HTTP or sockets here.

All methods are plain (non-async) functions, so on the single event loop two requests
can never interleave inside one change.
"""
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4


class IncidentNotFound(Exception):
    pass


class IncidentEnded(Exception):
    pass


@dataclass
class Participant:
    id: str
    name: str

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name}


@dataclass
class Incident:
    id: str
    title: str
    started_by: str
    status: str = "active"
    # Goes up by one on every change, so clients can tell snapshots apart.
    version: int = 1
    # Keyed by session id. The key is never sent out: whoever knows it could act as that participant.
    participants: dict[str, Participant] = field(default_factory=dict)

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "started_by": self.started_by,
            "status": self.status,
            "version": self.version,
        }


class IncidentStore:
    def __init__(self) -> None:
        self._incidents: dict[str, Incident] = {}

    def start(self, name: str, title: str) -> Incident:
        incident = Incident(id=uuid4().hex, title=title, started_by=name)
        self._incidents[incident.id] = incident
        return incident

    def all(self) -> list[Incident]:
        return list(self._incidents.values())

    def get(self, incident_id: str) -> Incident:
        try:
            return self._incidents[incident_id]
        except KeyError:
            raise IncidentNotFound(incident_id) from None

    def join(self, incident_id: str, session_id: str, name: str) -> tuple[Incident, Participant, bool]:
        """The bool says whether anything changed (here and in leave/end)."""
        incident = self._get_active(incident_id)
        existing = incident.participants.get(session_id)
        if existing:
            return incident, existing, False
        participant = Participant(id=uuid4().hex, name=name)
        incident.participants[session_id] = participant
        incident.version += 1
        return incident, participant, True

    def leave(self, incident_id: str, session_id: str) -> tuple[Incident, bool]:
        incident = self._get_active(incident_id)
        if incident.participants.pop(session_id, None) is None:
            return incident, False
        incident.version += 1
        return incident, True

    def end(self, incident_id: str) -> tuple[Incident, bool]:
        incident = self.get(incident_id)
        if incident.status == "ended":
            return incident, False
        incident.status = "ended"
        incident.version += 1
        return incident, True

    def _get_active(self, incident_id: str) -> Incident:
        incident = self.get(incident_id)
        if incident.status == "ended":
            raise IncidentEnded(incident_id)
        return incident
