"""Live connections per incident: every client gets the same text, in the same order."""
import asyncio
import logging

from fastapi import WebSocket, WebSocketDisconnect

log = logging.getLogger("incident.live")

# A client this many snapshots behind is disconnected, so it cannot use up memory.
MAX_PENDING = 100


class _Client:
    def __init__(self) -> None:
        self.pending: asyncio.Queue[str] = asyncio.Queue(maxsize=MAX_PENDING)
        self.too_slow = asyncio.Event()


class LiveHub:
    def __init__(self) -> None:
        self._clients: dict[str, set[_Client]] = {}

    def has_clients(self, incident_id: str) -> bool:
        return incident_id in self._clients

    def broadcast(self, incident_id: str, text: str) -> None:
        """Only queues, never waits: one slow client cannot delay the others or reorder messages."""
        for client in list(self._clients.get(incident_id, ())):
            try:
                client.pending.put_nowait(text)
            except asyncio.QueueFull:
                client.too_slow.set()

    async def serve(self, ws: WebSocket, incident_id: str, first_text: str) -> None:
        """Run one accepted connection until it closes. There must be no await between building
        first_text and registering below, or a change in between would be missed."""
        client = _Client()
        client.pending.put_nowait(first_text)
        self._clients.setdefault(incident_id, set()).add(client)
        tasks = [
            asyncio.create_task(self._send(ws, client)),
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
            log.warning("closing a client that fell %d snapshots behind", MAX_PENDING)
            try:
                await ws.close(code=1013)
            except RuntimeError:
                pass  # already closed

    @staticmethod
    async def _send(ws: WebSocket, client: _Client) -> None:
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
