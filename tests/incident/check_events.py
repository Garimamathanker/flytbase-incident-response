"""Proof script for the event log, chat, markers, retries and reconnects. Runs against the live server.

From the repo root (Git Bash):
    docker compose exec -T incident python - < tests/incident/check_events.py
"""
import asyncio
import json
import urllib.error
import urllib.request
from uuid import uuid4

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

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
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        try:
            return e.code, json.loads(text)
        except ValueError:
            return e.code, text


async def call(method, path, body=None):
    return await asyncio.to_thread(http, method, path, body)


class Client:
    """A person with a session, and (while connected) one socket. Keeps every raw message."""

    def __init__(self, path, name):
        self.path, self.name, self.session = path, name, f"sess-{name}-{uuid4().hex}"
        self.id, self.raw, self.events, self.ws, self.task = None, [], [], None, None

    async def join(self, cid=None):
        body = {"session_id": self.session, "name": self.name}
        status, r = await call("POST", self.path + "/join", body | ({"client_event_id": cid} if cid else {}))
        self.id = r["participant"]["id"]
        return status, r

    async def open(self, query=None):
        last = self.events[-1]["seq"] if self.events else 0
        query = f"?session_id={self.session}&last_seq={last}" if query is None else query
        self.ws = await connect(f"ws://{HOST}/ws{self.path}{query}")
        self.task = asyncio.create_task(self._read(self.ws))

    async def _read(self, ws):
        try:
            async for text in ws:
                self.raw.append(text)
                message = json.loads(text)
                if "event" in message:
                    self.events.append(message["event"])
        except ConnectionClosed:
            pass

    async def close(self, abort=False):
        if abort:
            self.ws.transport.abort()
        await self.ws.close()
        await self.task

    async def chat(self, text, to=None, cid=None):
        return await call("POST", self.path + "/chat", {"session_id": self.session, "text": text, "to": to,
                                                         "client_event_id": cid or uuid4().hex})

    async def marker(self, label, cid=None, lat=12.5, lon=77.25):
        return await call("POST", self.path + "/markers", {"session_id": self.session, "lat": lat, "lon": lon,
                                                            "label": label, "client_event_id": cid or uuid4().hex})

    async def api_events(self, after=0):
        return (await call("GET", f"{self.path}/events?after_seq={after}&session_id={self.session}"))[1]

    def texts(self):
        return [e["data"]["text"] for e in self.events if e["type"] == "chat"]


async def settle():
    await asyncio.sleep(0.6)


async def main():
    _, snap = await call("POST", "/incidents", {"name": "Starter", "title": "Events check"})
    path = f"/incidents/{snap['incident']['id']}"
    a, b, c = (Client(path, n) for n in "ABC")
    everyone = (a, b, c)
    # C's socket opens before C joins: a page does this too.
    old_page, guest = Client(path, "old page"), Client(path, "guest")
    await c.open()
    await old_page.open("")
    await guest.open()
    for x in everyone:
        await x.join()
    for x in (a, b):
        await x.open()
    await settle()

    print("--- chat")
    status, event = await a.chat("hello all")
    await settle()
    check("chat to everyone: 201", status == 201)
    check("A, B and C each get it once, live", all(x.texts() == ["hello all"] for x in everyone))
    check("event has exactly the asked fields", set(event) == {"seq", "incident_id", "type", "actor", "at", "data"}, str(event))
    check("actor is A's id and name", event["actor"] == {"id": a.id, "name": "A"})

    print("--- direct message A -> B")
    # A second socket of B (another tab, same session) and one of C must also be told apart.
    b2, c2 = Client(path, "B2"), Client(path, "C2")
    b2.session, c2.session = b.session, c.session
    await b2.open()
    await c2.open()
    secret, cid = f"SECRET-{uuid4().hex}", uuid4().hex
    status, dm = await a.chat(secret, b.id, cid)
    check("direct message: 201", status == 201)
    await a.chat("after the secret")  # marker that later messages did arrive
    await settle()
    check("A and B get it once on their sockets", all(x.texts().count(secret) == 1 for x in (a, b, b2)))
    check("the others' sockets are working", c.texts()[-1] == c2.texts()[-1] == "after the secret")
    check("C, C's second socket and a guest never got it", all(secret not in "".join(x.raw) for x in (c, c2, guest, old_page)))
    reads = [f"{path}/events", f"{path}/events?session_id={c.session}", f"{path}/events?after_seq={dm['seq'] - 1}&session_id={c.session}",
             f"{path}/events?session_id={b.id}", f"{path}/events?session_id={guest.session}", path, f"{path}/markers", "/incidents", "/debug/latest"]
    leaks = [r for r in reads if secret in json.dumps((await call("GET", r))[1])]
    check("no GET shows it to C, a guest, or someone using B's public id", not leaks, f"{len(reads)} reads, leaks={leaks}")
    check("events API shows it to A and B", dm in await a.api_events() and dm in await b.api_events())
    status, r = await c.chat("x", None, cid)
    check("C using A's client_event_id gets no copy of it", status == 201 and secret not in json.dumps(r))
    _, r = await c.join()
    check("join answer does not show it", secret not in json.dumps(r))
    again = Client(path, "C again")
    again.session = c.session
    await again.open(f"?session_id={c.session}&last_seq=0")
    await settle()
    check("C reconnecting from 0 does not get it", len(again.events) > 3 and secret not in "".join(again.raw))
    status, _ = await a.chat("x", "not-a-person")
    check("unknown recipient: 404", status == 404)
    for x in (b2, c2, again):
        await x.close()

    print("--- markers")
    status, m = await b.marker("Gate 3")
    await settle()
    got = [[e for e in x.events if e["type"] == "marker"] for x in everyone]
    check("marker: 201, and A, B, C each get it once", status == 201 and all(g == [m] for g in got))
    _, rows = await call("GET", path + "/markers")
    check("GET list has it once, with its maker's name", len(rows) == 1 and rows[0]["created_by"] == {"id": b.id, "name": "B"}
          and (rows[0]["lat"], rows[0]["lon"], rows[0]["label"]) == (12.5, 77.25, "Gate 3"), str(rows))
    check("bad lat or lon: 422", [(await a.marker("x", lat=91))[0], (await a.marker("x", lon=-181))[0]] == [422, 422])

    print("--- same client_event_id twice")
    for kind, send in (("chat", lambda i: a.chat("retry", None, i)), ("direct", lambda i: a.chat("retry-dm", b.id, i)),
                       ("marker", lambda i: a.marker("retry", i))):
        cid, before = uuid4().hex, await a.api_events()
        results = await asyncio.gather(*[send(cid) for _ in range(10)])
        later = await send(cid)
        after = await a.api_events()
        check(f"{kind}: 11 sends (10 at once) = one entry, same answer every time",
              len(after) == len(before) + 1 and all(r[1] == later[1] for r in results)
              and sorted(r[0] for r in results) == [200] * 9 + [201] and later[0] == 200)
        await settle()
        check(f"{kind}: B's socket got it once", [e["seq"] for e in b.events].count(later[1]["seq"]) == 1)
    cid = uuid4().hex
    await a.chat("one", None, cid)
    status, _ = await a.chat("two", None, cid)
    check("same id, different text: 409, nothing added", status == 409 and "two" not in json.dumps(await a.api_events()))
    status, _ = await a.marker("two", cid)
    check("same id, different kind of write: 409", status == 409)

    d = Client(path, "D")
    _, j = await d.join("join-1")
    first_id = d.id
    leave = {"session_id": d.session, "client_event_id": "leave-1"}
    await call("POST", path + "/leave", leave)
    _, r = await d.join("join-1")
    check("late retry of join after leave: old answer, not joined again", d.id == first_id and
          "D" not in [p["name"] for p in r["snapshot"]["participants"]])
    await d.join("join-2")
    _, r = await call("POST", path + "/leave", leave)
    check("late retry of leave after rejoin: still joined", "D" in [p["name"] for p in r["participants"]])
    start = {"name": "S", "title": "Retry start", "client_event_id": uuid4().hex}
    s1, s2 = await call("POST", "/incidents", start), await call("POST", "/incidents", start)
    check("start twice: one incident", (s1[0], s2[0]) == (201, 200) and s1[1]["incident"]["id"] == s2[1]["incident"]["id"])

    print("--- reconnect")
    await c.close()
    n = len(c.events)
    for i in range(130):  # more than the 100 messages that may wait for one client
        await (a if i % 2 else b).chat(f"missed {i}", (b.id if i % 2 else a.id) if i % 10 == 0 else None)
    await c.open()
    await settle()
    check("C gets every missed event (over 100 of them)", len(c.events) - n == 117, f"{len(c.events) - n}")

    stop = asyncio.Event()

    async def drop_c():
        drops = 0
        while not stop.is_set():
            await asyncio.sleep(0.03)
            await c.close(abort=True)
            await c.open()
            drops += 1
        return drops

    dropping = asyncio.create_task(drop_c())
    for i in range(25):
        await asyncio.gather(*[x.chat(f"busy {i} {x.name}", a.id if x is b and i % 3 == 0 else None) for x in everyone for _ in range(2)])
    stop.set()
    drops = await dropping
    await settle()
    check("C's connection was cut many times during live traffic", drops >= 5, f"{drops} cuts")
    for x in everyone:
        seqs = [e["seq"] for e in x.events]
        check(f"{x.name}: socket events = events API, nothing missed, doubled or out of order",
              x.events == await x.api_events() and seqs == sorted(set(seqs)), f"{len(seqs)} events")
    mid = a.events[40]["seq"]
    check("after_seq=N gives only later events", await a.api_events(mid) == [e for e in a.events if e["seq"] > mid])

    print("--- who may send")
    await call("POST", path + "/leave", {"session_id": d.session})
    check("never joined: chat and marker 403", [(await guest.chat("x"))[0], (await guest.marker("x"))[0]] == [403, 403])
    check("after leave: chat and marker 403", [(await d.chat("x"))[0], (await d.marker("x"))[0]] == [403, 403])
    check("direct message to someone who left: 404", (await a.chat("x", d.id))[0] == 404)
    cid = uuid4().hex
    _, kept = await a.chat("last", None, cid)
    await call("POST", path + "/end", {"session_id": a.session, "client_event_id": "end-1"})
    status, _ = await call("POST", path + "/end", {"session_id": a.session, "client_event_id": "end-1"})
    check("end retry: 200", status == 200)
    check("after end: chat and marker 409", [(await a.chat("x"))[0], (await a.marker("x"))[0]] == [409, 409])
    check("after end: retry of an accepted chat gets its old answer", await a.chat("last", None, cid) == (200, kept))

    print("--- log")
    await settle()
    union = {e["seq"]: e for x in everyone for e in await x.api_events()}
    check("seq is 1..N with no gap (all people's views together)", sorted(union) == list(range(1, len(union) + 1)), f"N={len(union)}")
    types = [union[s]["type"] for s in sorted(union)]
    check("join, leave, end, chat, marker are all logged; end once and last",
          set(types) == {"join", "leave", "end", "chat", "marker"} and types.count("end") == 1 and types[-1] == "end")
    check("times never go back", (t := [union[s]["at"] for s in sorted(union)]) == sorted(t))
    sent = "".join("".join(x.raw) for x in (*everyone, old_page, guest)) + json.dumps(list(union.values()))
    check("no session id was ever sent out", not any(x.session in sent for x in (*everyone, d, guest)))
    check("guest saw no direct message", all(e["data"].get("to") is None for e in guest.events) and len(guest.events) > 100)
    check("socket without session id gets only snapshots, with the expected fields", old_page.raw and
          all(set(json.loads(t)) == {"server_time", "incident", "participants", "drones"} for t in old_page.raw), f"{len(old_page.raw)} messages")

    print("--- odd input")
    check("unknown incident: 404", [(await call("GET", "/incidents/nope/" + p))[0] for p in ("events", "markers")] == [404, 404])
    check("chat without client_event_id: 422", (await call("POST", path + "/chat", {"session_id": a.session, "text": "x"}))[0] == 422)
    check("blank text: 422", (await a.chat("  "))[0] == 422)
    check("after_seq below 0: 422", (await call("GET", path + "/events?after_seq=-1"))[0] == 422)
    odd = [(await a.marker("x", lat=float("nan")))[0], (await a.chat("\ud800"))[0]]
    check("NaN and broken unicode are rejected", odd == [422, 422], str(odd))
    check("the events API still works after that", (await call("GET", path + "/events"))[0] == 200)
    try:
        await connect(f"ws://{HOST}/ws{path}?session_id=x&last_seq=abc")
        check("bad last_seq: socket refused", False)
    except (InvalidStatus, ConnectionClosed) as e:
        check("bad last_seq: socket refused", True, type(e).__name__)
    for x in (*everyone, old_page, guest):
        await x.close()

    print("\nALL CHECKS PASSED" if not failures else f"\n{failures} CHECK(S) FAILED")
    raise SystemExit(bool(failures))


asyncio.run(main())
