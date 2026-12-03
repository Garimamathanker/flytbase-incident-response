"""Client for the starter control API: drones, flights and faults."""
import time
from typing import Any
from urllib.parse import quote

import requests

from . import settings


class ControlError(RuntimeError):
    """The API answered with an error, or refused a command."""


class ControlClient:
    def __init__(self, base_url: str = settings.BACKEND_URL, timeout: float = 15) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        # What this client changed, so cleanup() undoes only that.
        self._added: list[str] = []
        self._faults: set[tuple[str, str | None]] = set()
        self._flew = False

    def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        res = requests.request(method, f"{self.base_url}/api{path}", timeout=self.timeout, **kwargs)
        if not res.ok:
            raise ControlError(f"{method} {path} -> HTTP {res.status_code}: {res.text[:300]}")
        return res.json()

    # --- read ---
    def health(self) -> dict[str, Any]:
        return self._call("GET", "/health")

    def devices(self) -> list[dict[str, Any]]:
        return self._call("GET", "/devices")["devices"]

    def drone_ids(self) -> list[str]:
        return [d["id"] for d in self.devices() if d["type"] == "drone"]

    def state(self) -> dict[str, Any]:
        return self._call("GET", "/control/state")

    # --- simulator ---
    def sim(self, action: str, speed: float | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"action": action}
        if speed is not None:
            body["speed"] = speed
        return self._call("POST", "/control/sim", json=body)

    # --- drones ---
    def add_drone(self, name: str | None = None, latitude: float | None = None, longitude: float | None = None) -> dict[str, Any]:
        """Returns {"drone": {...}, "dock": {...}}."""
        body = {"name": name, "latitude": latitude, "longitude": longitude}
        out = self._call("POST", "/control/drones", json={k: v for k, v in body.items() if v is not None})
        self._added.append(out["drone"]["id"])
        return out

    def remove_drone(self, drone_id: str) -> None:
        """Removing a boot-time drone cannot be undone: the simulator never reuses ids."""
        self._call("DELETE", f"/control/drones/{quote(drone_id, safe='')}")
        if drone_id in self._added:
            self._added.remove(drone_id)

    # --- flight ---
    def _command(self, drone_id: str, kind: str) -> None:
        ack = self._call("POST", "/control/command", json={"deviceId": drone_id, "type": kind})
        # A refused command comes back as HTTP 200 with ok=false.
        if ack.get("ok") is not True:
            raise ControlError(f"{kind} {drone_id} refused: {ack.get('error')}")

    def takeoff(self, drone_id: str) -> None:
        self._command(drone_id, "takeoff")
        self._flew = True

    def land(self, drone_id: str) -> None:
        self._command(drone_id, "land")

    def wait_status(self, drone_id: str, status: str, timeout: float = 60) -> None:
        deadline = time.monotonic() + timeout
        seen = None
        while time.monotonic() < deadline:
            seen = self.state()["drones"].get(drone_id, {}).get("status")
            if seen == status:
                return
            time.sleep(0.3)
        raise TimeoutError(f"{drone_id}: wanted status {status}, last saw {seen} after {timeout}s")

    # --- faults ---
    def faults(self) -> list[dict[str, Any]]:
        return self._call("GET", "/control/fault")["faults"]

    def apply_fault(self, kind: str, device_id: str | None = None, seconds: float | None = None, value: float | None = None) -> list[dict[str, Any]]:
        body = {"kind": kind, "deviceId": device_id, "seconds": seconds, "value": value}
        # Remember it first: a request that fails halfway may still have applied the fault.
        self._faults.add((kind, device_id))
        return self._call("POST", "/control/fault", json={k: v for k, v in body.items() if v is not None})["faults"]

    def clear_fault(self, kind: str, device_id: str | None = None) -> list[dict[str, Any]]:
        out = self._call("DELETE", f"/control/fault/{quote(kind, safe='')}", params={"deviceId": device_id} if device_id else None)["faults"]
        self._faults = {f for f in self._faults if not (f[0] == kind and device_id in (None, f[1]))}
        return out

    def clear_all_faults(self) -> list[dict[str, Any]]:
        out = self._call("DELETE", "/control/fault")["faults"]
        self._faults.clear()
        return out

    def wait_simulator(self, timeout: float = 30) -> None:
        """After sim-offline the simulator needs a few seconds to connect again."""
        deadline = time.monotonic() + timeout
        while self.health()["simulator"] != "connected":
            if time.monotonic() > deadline:
                raise ControlError(f"simulator not connected again after {timeout}s")
            time.sleep(0.3)

    # --- cleanup ---
    def cleanup(self) -> None:
        """Undo this client's changes. Tries every step, then raises if any failed.

        If it flew a drone, the simulator is reset: that docks EVERY drone.
        """
        errors: list[str] = []

        def attempt(fn: Any, *args: Any) -> None:
            try:
                fn(*args)
            except (requests.RequestException, ControlError) as e:
                errors.append(str(e))

        was_offline = any(kind == "sim-offline" for kind, _ in self._faults)
        for kind, device_id in list(self._faults):
            attempt(self.clear_fault, kind, device_id)
        if was_offline:
            attempt(self.wait_simulator)
        for drone_id in list(self._added):
            attempt(self.remove_drone, drone_id)
        if self._flew:
            attempt(self._dock_all)
        if errors:
            raise ControlError("cleanup failed: " + "; ".join(errors))

    def _dock_all(self) -> None:
        was_running = self.state()["running"]
        self.sim("reset")
        if was_running:
            self.sim("start")
        self._flew = False
