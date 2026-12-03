"""Telemetry client: subscribes to the starter backend and keeps the latest raw messages in memory."""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

import socketio

from . import config

log = logging.getLogger("incident.telemetry")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class TelemetryClient:
    def __init__(self) -> None:
        self.connected = False
        self.connect_count = 0
        self.message_count = 0
        # Goes up whenever `devices` or `latest` changes.
        self.revision = 0
        self.last_message_at: str | None = None
        self.devices: Any = []
        # latest[device_id][attribute] = {"received_at": ..., "payload": <as received>}
        # plus "replayed": True on the first message of a topic after subscribing (see _store).
        self.latest: dict[str, dict[str, dict[str, Any]]] = {}
        self.subscribed: set[str] = set()
        # Topics that already sent something since we subscribed on this connection.
        self._heard: set[str] = set()

    async def run(self) -> None:
        """Connect forever. A fresh client per attempt means every reconnect starts with no
        subscriptions, and also covers server kicks and refused handshakes."""
        while True:
            sio = self._make_client()
            try:
                await sio.connect(
                    config.BACKEND_URL,
                    auth={"org-id": config.ORG_ID},
                    transports=["websocket"],
                    wait_timeout=5,
                )
                await sio.wait()
                log.warning("connection ended, retrying")
            except asyncio.CancelledError:
                raise
            except socketio.exceptions.ConnectionError as e:
                log.warning("connect failed: %s, retrying", e)
            except Exception:
                log.exception("unexpected telemetry error, retrying")
            finally:
                self.connected = False
                try:
                    await sio.disconnect()
                except Exception:
                    log.debug("disconnect cleanup failed", exc_info=True)
            await asyncio.sleep(config.RECONNECT_SECONDS)

    def _make_client(self) -> socketio.AsyncClient:
        sio = socketio.AsyncClient(reconnection=False)
        self.subscribed = set()
        self._heard = set()
        lock = asyncio.Lock()

        @sio.event
        async def connect() -> None:
            self.connected = True
            self.connect_count += 1
            log.info("connected to %s (connection #%d)", config.BACKEND_URL, self.connect_count)
            await sio.emit("Subscribe", {"topic": "devices"})

        @sio.event
        async def disconnect(*_args: Any) -> None:
            self.connected = False
            log.warning("disconnected")

        @sio.on("*")
        async def on_any(topic: str, payload: Any = None, *_extra: Any) -> None:
            received_at = now_iso()
            if topic == "devices":
                async with lock:
                    await self._sync_devices(sio, payload)
                return
            self._store(topic, payload, received_at)

        return sio

    async def _sync_devices(self, sio: socketio.AsyncClient, devices: Any) -> None:
        if not isinstance(devices, list):
            return
        if devices != self.devices:
            self.revision += 1
        self.devices = devices
        wanted: set[str] = set()
        ids: set[str] = set()
        for d in devices:
            if not isinstance(d, dict) or not isinstance(d.get("id"), str):
                continue
            ids.add(d["id"])
            for attr in config.ATTRIBUTES.get(d.get("type"), []):
                wanted.add(f"{config.ORG_ID}/{d['id']}/telemetry/{attr}")

        for topic in sorted(wanted - self.subscribed):
            await sio.emit("Subscribe", {"topic": topic})
        for topic in self.subscribed - wanted:
            await sio.emit("Unsubscribe", {"topic": topic})
        self.subscribed = wanted
        self._heard &= wanted
        for gone in set(self.latest) - ids:
            del self.latest[gone]
            self.revision += 1
        log.info("%d devices, %d telemetry topics subscribed", len(ids), len(wanted))

    def _store(self, topic: str, payload: Any, received_at: str) -> None:
        # The membership check also discards messages in flight for a device just removed.
        if topic not in self.subscribed:
            return
        _, device_id, _, attribute = topic.split("/")
        message = {"received_at": received_at, "payload": payload}
        if topic not in self._heard:
            # The backend answers a subscription with its last kept value, however old that is.
            self._heard.add(topic)
            message["replayed"] = True
        self.latest.setdefault(device_id, {})[attribute] = message
        self.message_count += 1
        self.revision += 1
        self.last_message_at = received_at
