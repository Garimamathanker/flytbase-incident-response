"""Proof script for the incident backend. It runs inside the incident container, against the live server.

From the repo root:
    docker compose exec -T incident python - < tests/incident/check_backend.py
"""
import asyncio
import json
import urllib.error
import urllib.request

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

HOST = "localhost:8000"
failures = 0


def check(label, ok, detail=""):
    global failures
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"  [{detail}]" if detail else ""), flush=True)


def http(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(f"http://{HOST}{path}", data, {"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


async def call(method, path, body=None):
    return await asyncio.to_thread(http, method, path, body)


seen = {}  # socket -> last incident version it got


async def recv(ws):
    """Next join/leave/end snapshot. Telemetry snapshots repeat a version and are skipped here;
    check_telemetry.py covers them."""
    async with asyncio.timeout(5):
        while True:
            text = await ws.recv()
            version = json.loads(text)["incident"]["version"]
            if version != seen.get(ws):
                seen[ws] = version
                return text


async def silent(ws):
    try:
        await asyncio.wait_for(recv(ws), 1.5)
        return False
    except asyncio.TimeoutError:
        return True


async def both(a, b, label):
    ta, tb = await recv(a), await recv(b)
    snap = json.loads(ta)
    check(f"{label}: both clients got the same text", ta == tb,
          f"v{snap['incident']['version']}, {snap['incident']['status']}, people={[p['name'] for p in snap['participants']]}, drones={len(snap['drones'])}")
    check(f"{label}: has server_time, incident, participants, drones", set(snap) == {"server_time", "incident", "participants", "drones"})
    return snap


async def main():
    status, snap = await call("POST", "/incidents", {"name": "Asha", "title": "Fire at plant 4"})
    iid = snap["incident"]["id"]
    path = f"/incidents/{iid}"
    check("start returns 201", status == 201)
    _, other = await call("POST", "/incidents", {"name": "Z", "title": "Other incident"})
    ws_url = f"ws://{HOST}/ws/incidents/"

    async with connect(ws_url + iid) as a, connect(ws_url + iid) as b, connect(ws_url + other["incident"]["id"]) as c:
        fa, fb, _ = json.loads(await recv(a)), json.loads(await recv(b)), await recv(c)
        check("new clients get the current snapshot at once", fa["incident"] == fb["incident"] == snap["incident"])

        asha = {"session_id": "sess-asha", "name": "Asha"}
        status, joined = await call("POST", path + "/join", asha)
        check("join returns 201", status == 201)
        s = await both(a, b, "join")
        check("join: participant is listed", [p["name"] for p in s["participants"]] == ["Asha"])
        check("session id is not sent out", "sess-asha" not in json.dumps(s))

        status, again = await call("POST", path + "/join", asha)
        check("double join returns 200 and the same participant", status == 200 and again["participant"] == joined["participant"])
        check("double join: still one participant", len(again["snapshot"]["participants"]) == 1)
        check("double join: nothing is sent", await silent(a) and await silent(b))

        results = await asyncio.gather(*[call("POST", path + "/join", {"session_id": "sess-ravi", "name": "Ravi"}) for _ in range(10)])
        check("10 joins at once, same session: one 201 and nine 200", sorted(r[0] for r in results) == [200] * 9 + [201])
        s = await both(a, b, "joins at once")
        check("joins at once: exactly two participants", len(s["participants"]) == 2)
        check("joins at once: only one snapshot sent", await silent(a) and await silent(b))

        await call("POST", path + "/join", {"session_id": "sess-ravi-2", "name": "Ravi"})
        s = await both(a, b, "same name, other session")
        check("same name, other session: a separate participant", len(s["participants"]) == 3)
        await call("POST", path + "/leave", {"session_id": "sess-ravi-2"})
        await both(a, b, "its leave")

        # A burst: every snapshot must arrive, in the same order, to both.
        await asyncio.gather(*[call("POST", path + "/join", {"session_id": f"x{i}", "name": f"P{i}"}) for i in range(20)])
        ta, tb = [await recv(a) for _ in range(20)], [await recv(b) for _ in range(20)]
        versions = [json.loads(t)["incident"]["version"] for t in ta]
        check("20 joins at once: same 20 snapshots, in order", ta == tb and versions == list(range(versions[0], versions[0] + 20)))

        async with connect(ws_url + iid) as late:
            check("late client gets the current snapshot", len(json.loads(await recv(late))["participants"]) == 22)

        # Leave, and the second leave that must change nothing.
        await call("POST", path + "/leave", {"session_id": "sess-asha"})
        s = await both(a, b, "leave")
        check("leave: participant is gone", "Asha" not in [p["name"] for p in s["participants"]])
        status, _ = await call("POST", path + "/leave", {"session_id": "sess-asha"})
        check("second leave: 200, nothing is sent", status == 200 and await silent(a) and await silent(b))

        await call("POST", path + "/end")
        s = await both(a, b, "end")
        check("end: status is ended", s["incident"]["status"] == "ended")
        status, err = await call("POST", path + "/join", {"session_id": "new", "name": "New"})
        check("join after end is rejected with 409", status == 409, str(err))
        _, now = await call("GET", path)
        check("rejected join changed nothing", now["incident"] == s["incident"] and now["participants"] == s["participants"])
        status, _ = await call("POST", path + "/end")
        check("second end: 200, nothing is sent", status == 200 and await silent(a) and await silent(b))
        check("the other incident's client heard nothing", await silent(c))

        _, latest = await call("GET", "/debug/latest")
        docks = {d["id"] for d in latest["devices"] if d["type"] == "dock"}
        drones = s["drones"]
        check("every drone is in the snapshot, no docks", len(drones) > 0 and set(drones) == set(latest["latest"]) - docks, str(sorted(drones)))
        same_keys = all(set(drones[d]) == set(latest["latest"][d]) and
                        all(set(drones[d][k]["payload"]) == set(latest["latest"][d][k]["payload"])
                            for k in drones[d] if isinstance(drones[d][k]["payload"], dict)) for d in drones)
        check("drone keys match the raw telemetry store", same_keys)

    status, rows = await call("GET", "/incidents")
    check("list has the incident", status == 200 and any(r["id"] == iid for r in rows))
    check("unknown incident: 404", (await call("GET", "/incidents/nope"))[0] == 404)
    check("blank name: 422", (await call("POST", path + "/join", {"session_id": "s", "name": "  "}))[0] == 422)
    try:
        async with connect(ws_url + "nope") as ws:
            await recv(ws)
        check("unknown incident socket is closed with 4404", False)
    except ConnectionClosed as e:
        check("unknown incident socket is closed with 4404", e.rcvd is not None and e.rcvd.code == 4404)

    print("\nALL CHECKS PASSED" if not failures else f"\n{failures} CHECK(S) FAILED")
    raise SystemExit(bool(failures))


asyncio.run(main())
