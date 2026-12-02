"""Live connections per incident. Every client gets the same snapshots, in the same order.
Clients that gave a session id also get the events that session may see."""
import asyncio
import logging
from collections.abc import Callable

from fastapi import WebSocket, WebSocketDisconnect

log = logging.getLogger("incident.live")

# A client this many messages behind is disconnected, so it cannot use up memory.
MAX_PENDING = 100


class _Client:
    def __init__(self, session_id: str | None) -> None:
        self.session_id = session_id
        self.pending: asyncio.Queue[str] = asyncio.Queue(maxsize=MAX_PENDING)
        self.too_slow = asyncio.Event()


class LiveHub:
    def __init__(self) -> None:
        self._clients: dict[str, set[_Client]] = {}

    def has_clients(self, incident_id: str) -> bool:
        return incident_id in self._clients

    def broadcast(self, incident_id: str, text: str) -> None:
        """Only queues, never waits: one slow client cannot delay the others or reorder messages."""
        for client in self._clients.get(incident_id, ()):
            self._queue(client, text)

    def broadcast_event(self, incident_id: str, text: str, visible_to: Callable[[str], bool]) -> None:
        """Clients without a session id get no events: they only expect snapshots."""
        for client in self._clients.get(incident_id, ()):
            if client.session_id is not None and visible_to(client.session_id):
                self._queue(client, text)

    @staticmethod
    def _queue(client: _Client, text: str) -> None:
        if client.too_slow.is_set():
            return  # It already missed one. Sending a later one would hide that gap from last_seq.
        try:
            client.pending.put_nowait(text)
        except asyncio.QueueFull:
            client.too_slow.set()

    async def serve(self, ws: WebSocket, incident_id: str, session_id: str | None, first_texts: list[str]) -> None:
        """Run one accepted connection until it closes. There must be no await between building
        first_texts and registering below, or a change in between would be missed."""
        client = _Client(session_id)
        self._clients.setdefault(incident_id, set()).add(client)
        tasks = [
            asyncio.create_task(self._send(ws, client, first_texts)),
            asyncio.create_task(self._receive(ws)),
            asyncio.create_task(client.too_slow.wait()),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            clients = self._clients[incident_id]
            clients.discard(client)
            if not clients:
                del self._clients[incident_id]
        if client.too_slow.is_set():
            log.warning("closing a client that fell %d messages behind", MAX_PENDING)
            try:
                await ws.close(code=1013)
            except RuntimeError:
                pass  # already closed

    @staticmethod
    async def _send(ws: WebSocket, client: _Client, first_texts: list[str]) -> None:
        for text in first_texts:  # not queued: missed events may be more than MAX_PENDING
            await ws.send_text(text)
        while True:
            await ws.send_text(await client.pending.get())

    @staticmethod
    async def _receive(ws: WebSocket) -> None:
        # Clients have nothing to say here; reading is how we notice they left.
        try:
            while (await ws.receive())["type"] != "websocket.disconnect":
                pass
        except WebSocketDisconnect:
            pass
