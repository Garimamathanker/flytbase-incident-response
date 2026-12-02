"""Proof script: a flying drone's data reaches every client of an incident, at most once per second.
Takes off one docked drone, then resets the simulator. Refuses to run if any drone is flying.

From the repo root (Git Bash):
    docker compose exec -T incident python - < tests/incident/check_telemetry.py
"""
import asyncio
import json
import os
import time
import urllib.request

from websockets.asyncio.client import connect

SERVICE = "localhost:8000"
BACKEND = os.environ["BACKEND_URL"]
DRONE = "drone-1"
failures = 0


def check(label, ok, detail=""):
    global failures
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"  [{detail}]" if detail else ""), flush=True)


def http(method, url, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data, {"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


async def api(method, path, body=None):
    return await asyncio.to_thread(http, method, f"http://{SERVICE}{path}", body)


async def control(method, path, body=None):
    return await asyncio.to_thread(http, method, f"{BACKEND}/api/control{path}", body)


async def collect(ws, out):
    async for text in ws:
        out.append((time.monotonic(), text))


def look(text):
    d = json.loads(text)["drones"][DRONE]
    return d["global_position"]["payload"]["position"]["height"], d["flight_status"]["payload"]["flight_status"]


async def main():
    state = await control("GET", "/state")
    busy = {k: v["status"] for k, v in state["drones"].items() if v["status"] != "standby"}
    if busy or not state["running"]:
        raise SystemExit(f"refusing to run: simulator running={state['running']}, busy drones={busy}")

    iid = (await api("POST", "/incidents", {"name": "Asha", "title": "Telemetry check"}))["incident"]["id"]
    url = f"ws://{SERVICE}/ws/incidents/{iid}"
    a_out, b_out = [], []
    async with connect(url) as a, connect(url) as b:
        # The first message is each client's own snapshot from when it joined, so skip it.
        first_a, first_b = await a.recv(), await b.recv()
        tasks = [asyncio.create_task(collect(a, a_out)), asyncio.create_task(collect(b, b_out))]
        try:
            before = (await api("GET", "/health"))["messages_received"]
            t0 = time.monotonic()
            ack = await control("POST", "/command", {"deviceId": DRONE, "type": "takeoff"})
            check("takeoff accepted", ack.get("ok") is True, str(ack))
            await asyncio.sleep(12)
            secs = time.monotonic() - t0
            msgs = (await api("GET", "/health"))["messages_received"] - before
            await asyncio.sleep(0.3)
            a_run, b_run = list(a_out), list(b_out)
            n = min(len(a_run), len(b_run))

            check("telemetry was busy", msgs > secs * 10, f"{msgs} messages in {secs:.1f}s = {msgs / secs:.0f}/s")
            check("snapshots keep coming", n >= 9, f"{n} snapshots in {secs:.1f}s")
            check("at most one per second", len(a_run) <= secs + 1.3, f"{len(a_run)} snapshots")
            gaps = [y[0] - x[0] for x, y in zip(a_run, a_run[1:])]
            # One late arrival makes the next gap look short, so judge the average; the shortest is only shown.
            average = sum(gaps) / len(gaps)
            check("average gap is about 1s or more", average > 0.95, f"average {average:.3f}s, shortest {min(gaps):.3f}s")
            check("both clients got the same snapshots in the same order",
                  n > 0 and abs(len(a_run) - len(b_run)) <= 1 and [t for _, t in a_run[:n]] == [t for _, t in b_run[:n]], f"compared {n}")

            h0, s0 = look(first_a)
            print("      drone-1 before: height", h0, s0)
            for at, text in a_run[:n]:
                print(f"      +{at - t0:4.1f}s  height {look(text)[0]}  {look(text)[1]}")
            h1, s1 = look(b_run[n - 1][1])
            check("height went up", h1 > h0, f"{h0} -> {h1}")
            check("state changed", s1 != s0, f"{s0} -> {s1}")

            attrs = [v for _, t in a_run for d in json.loads(t)["drones"].values() for v in d.values()]
            check("every attribute has received_at", attrs and all(v.get("received_at") for v in attrs), f"{len(attrs)} checked")
            stamps = [json.loads(t)["drones"][DRONE]["global_position"]["received_at"] for _, t in a_run]
            check("received_at moves forward each time", stamps == sorted(set(stamps)))

            # A join is sent at once, not held back by the one-per-second limit.
            t = time.monotonic()
            await api("POST", f"/incidents/{iid}/join", {"session_id": "s", "name": "Asha"})
            await asyncio.sleep(0.3)
            got = [x for x, text in a_out if x >= t and json.loads(text)["participants"]]
            check("join still arrives at once", bool(got) and got[0] - t < 0.3, f"{got[0] - t:.3f}s" if got else "")

            # No telemetry, no snapshots.
            await control("POST", "/sim", {"action": "stop"})
            await asyncio.sleep(2.5)
            quiet_from, msgs = len(a_out), (await api("GET", "/health"))["messages_received"]
            await asyncio.sleep(3)
            msgs = (await api("GET", "/health"))["messages_received"] - msgs
            check("no telemetry: no snapshots", msgs == 0 and len(a_out) == quiet_from, f"{msgs} messages, {len(a_out) - quiet_from} snapshots in 3s")
            await control("POST", "/sim", {"action": "start"})
            await asyncio.sleep(2.5)
            check("telemetry back: snapshots are back", len(a_out) > quiet_from)

            await api("POST", f"/incidents/{iid}/end")
            await asyncio.sleep(0.3)
            ended_at = len(a_out)
            await asyncio.sleep(3)
            check("ended incident: no more snapshots", len(a_out) == ended_at and json.loads(a_out[-1][1])["incident"]["status"] == "ended")
            check("both clients got everything the same, start to end", [t for _, t in a_out] == [t for _, t in b_out], f"{len(a_out)} snapshots")
        finally:
            for task in tasks:
                task.cancel()
            await control("POST", "/sim", {"action": "reset"})
            await control("POST", "/sim", {"action": "start"})

    print("\nALL CHECKS PASSED" if not failures else f"\n{failures} CHECK(S) FAILED")
    raise SystemExit(bool(failures))


asyncio.run(main())
