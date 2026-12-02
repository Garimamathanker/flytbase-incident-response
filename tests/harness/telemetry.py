"""Listens to the starter's socket.io and keeps the latest values, as the truth to check the UI against."""
import logging
import threading
import time
from collections import deque
from copy import deepcopy
from typing import Any, Callable

import socketio

from . import settings

log = logging.getLogger("harness.telemetry")

ATTRIBUTES = {
    "drone": ["heartbeat", "global_position", "attitude", "battery", "flight_status", "alerts", "video"],
    "dock": ["heartbeat", "dock"],
}
HISTORY = 200  # messages kept per device attribute


class TelemetryListener:
    """Usage: start(), wait_for(...), latest(...), stop(). Reconnects after kicks and refused handshakes."""

    def __init__(self, url: str = settings.BACKEND_URL, org_id: str = settings.ORG_ID) -> None:
        self.url, self.org_id = url, org_id
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sio: socketio.Client | None = None
        self._connected = False
        self._connect_count = 0
        self._devices: list[dict[str, Any]] = []
        self._subscribed: set[str] = set()
        # (device_id, attribute) -> (time.monotonic() when received, payload)
        self._history: dict[tuple[str, str], deque[tuple[float, Any]]] = {}

    # --- lifecycle ---
    def start(self, timeout: float = 15) -> "TelemetryListener":
        self._thread = threading.Thread(target=self._run, daemon=True, name="telemetry-listener")
        self._thread.start()
        try:
            self.wait_for(lambda: self.connected and bool(self.devices), timeout, "socket connection and device list")
        except TimeoutError:
            self.stop()
            raise
        return self

    def stop(self) -> None:
        self._stop.set()
        sio = self._sio
        if sio is not None:
            sio.disconnect()
        if self._thread is not None:
            self._thread.join(timeout=10)

    # --- read ---
    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def connect_count(self) -> int:
        return self._connect_count

    @property
    def devices(self) -> list[dict[str, Any]]:
        with self._cond:
            return deepcopy(self._devices)

    def latest(self, device_id: str, attribute: str) -> Any:
        """Last payload, or None if nothing has arrived."""
        with self._cond:
            h = self._history.get((device_id, attribute))
            return deepcopy(h[-1][1]) if h else None

    def age(self, device_id: str, attribute: str) -> float | None:
        """Seconds since the last message."""
        with self._cond:
            h = self._history.get((device_id, attribute))
            return time.monotonic() - h[-1][0] if h else None

    def recent(self, device_id: str, attribute: str, seconds: float) -> list[Any]:
        """Payloads from the last `seconds`. Values move while the UI is read, so compare against all of these."""
        since = time.monotonic() - seconds
        with self._cond:
            return [deepcopy(p) for t, p in self._history.get((device_id, attribute), ()) if t >= since]

    def wait_for(self, condition: Callable[[], bool], timeout: float = 10, what: str = "condition") -> None:
        deadline = time.monotonic() + timeout
        with self._cond:
            while not condition():
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError(f"telemetry: {what} not met in {timeout}s (connected={self._connected})")
                self._cond.wait(min(left, 0.5))

    # --- socket ---
    def _run(self) -> None:
        # A fresh client per attempt, so each connection starts with no subscriptions.
        while not self._stop.is_set():
            sio = self._sio = self._make_client()
            try:
                sio.connect(self.url, auth={"org-id": self.org_id}, transports=["websocket"], wait_timeout=5)
                if not self._stop.is_set():
                    sio.wait()
            except socketio.exceptions.ConnectionError as e:
                log.info("connect failed: %s", e)
            except Exception:
                log.exception("telemetry listener error, retrying")
            finally:
                self._connected = False
                try:
                    sio.disconnect()
                except Exception:
                    log.debug("disconnect cleanup failed", exc_info=True)
            self._stop.wait(1)

    def _make_client(self) -> socketio.Client:
        sio = socketio.Client(reconnection=False, handle_sigint=False)
        with self._cond:
            self._subscribed = set()

        def on_connect() -> None:
            with self._cond:
                self._connected = True
                self._connect_count += 1
                self._cond.notify_all()
            sio.emit("Subscribe", {"topic": "devices"})

        def on_disconnect(*_args: Any) -> None:
            with self._cond:
                self._connected = False
                self._cond.notify_all()

        def on_any(topic: str, payload: Any = None, *_extra: Any) -> None:
            if topic == "devices":
                self._sync_devices(sio, payload)
            else:
                self._store(topic, payload)

        sio.on("connect", on_connect)
        sio.on("disconnect", on_disconnect)
        sio.on("*", on_any)
        return sio

    def _sync_devices(self, sio: socketio.Client, devices: Any) -> None:
        if not isinstance(devices, list):
            return
        wanted = {
            f"{self.org_id}/{d['id']}/telemetry/{attr}"
            for d in devices
            for attr in ATTRIBUTES.get(d.get("type"), [])
        }
        ids = {d["id"] for d in devices}
        with self._cond:
            new, gone = wanted - self._subscribed, self._subscribed - wanted
            self._subscribed = wanted
            self._devices = devices
            for key in [k for k in self._history if k[0] not in ids]:
                del self._history[key]
            self._cond.notify_all()
        for topic in sorted(new):
            sio.emit("Subscribe", {"topic": topic})
        for topic in gone:
            sio.emit("Unsubscribe", {"topic": topic})

    def _store(self, topic: str, payload: Any) -> None:
        with self._cond:
            if topic not in self._subscribed:
                return  # late message for a device that was just removed
            _, device_id, _, attribute = topic.split("/")
            self._history.setdefault((device_id, attribute), deque(maxlen=HISTORY)).append((time.monotonic(), payload))
            self._cond.notify_all()
