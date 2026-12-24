"""LIVE LINE · the data of every section over one open connection (v10).

A browser opens at most six connections to one address. The dashboard asks about a hundred questions while it loads, so most
of them stood in a queue for seconds although BUCS answers each in milliseconds. Here the page sends its questions through one
WebSocket: all at once, and each answer comes back as soon as it is ready. `static/liveline.js` does this underneath
`fetch`, so no section had to change, and it goes back to normal requests by itself when the line is down.

* It opens no new door. Every question runs through BUCS's complete web application as the same client with the same cookies, so
  the login, origin, licence and role checks decide exactly as they do for a normal request. Only GET, only /api/, only text.
* An answer that is the same as the last one is not sent again.
* `watch`: a section names an address and how old it may get. BUCS looks that often, or at once when a named event happens, and
  sends only what changed. So a number follows the real one without the page asking again and again.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from urllib.parse import unquote

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

AT_ONCE, WAITING = 16, 600                                    # questions answered at the same time / allowed to wait, per page
MAX_BODY, MAX_SAME = 8_000_000, 600_000
SLOWEST_WATCH, FASTEST_WATCH, WATCHES = 60.0, 0.25, 40
SEND_LIMIT = 30.0
HOP = {b"connection", b"upgrade", b"accept-encoding", b"content-length", b"content-type", b"transfer-encoding", b"sec-fetch-mode", b"sec-fetch-dest"}


async def ask(app, scope: dict, target: str) -> tuple[int, str, bytes] | None:
    """One GET through the whole application, as the client of this socket. None: not text, a normal request must fetch it."""
    path, _, query = target.partition("?")
    sc = {"type": "http", "asgi": scope.get("asgi", {"version": "3.0"}), "http_version": "1.1", "method": "GET",
          "scheme": "https" if scope.get("scheme") == "wss" else "http", "path": unquote(path), "raw_path": path.encode(), "query_string": query.encode(),
          "root_path": scope.get("root_path", ""), "client": scope.get("client"), "server": scope.get("server"), "state": dict(scope.get("state") or {}),
          "headers": [(k, v) for k, v in scope["headers"] if k not in HOP and not k.startswith(b"sec-websocket-")]}
    done: asyncio.Future = asyncio.get_running_loop().create_future()
    parts, head, size, sent, over = [], {}, 0, False, asyncio.Event()

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await over.wait()
        return {"type": "http.disconnect"}

    async def send(m):
        nonlocal size
        if done.done():
            return
        if m["type"] == "http.response.start":
            h = {k.lower(): v for k, v in m.get("headers") or []}
            kind = h.get(b"content-type", b"").decode("latin-1")
            head.update(status=m["status"], kind=kind)
            if b"set-cookie" in h or not (kind.startswith("application/json") or m["status"] >= 400 and kind.startswith("text/")):
                done.set_result(None)
        elif m["type"] == "http.response.body":
            parts.append(m.get("body", b""))
            size += len(parts[-1])
            if size > MAX_BODY:
                done.set_result(None)
            elif not m.get("more_body"):
                done.set_result((head["status"], head["kind"], b"".join(parts)))

    task = asyncio.create_task(app(sc, receive, send))
    try:
        await asyncio.wait({task, done}, return_when=asyncio.FIRST_COMPLETED)
        got = done.result() if done.done() else None
        if got is None:
            task.cancel()
        return got
    except asyncio.CancelledError:
        task.cancel()
        raise
    finally:
        over.set()
        task.add_done_callback(lambda t: t.cancelled() or t.exception())      # an error was answered as a 500 already


def allowed(target) -> bool:
    return isinstance(target, str) and target.startswith("/api/") and len(target) < 4000 and "\n" not in target and "#" not in target and ".." not in target


class Line:
    """One page on the line."""

    def __init__(self, ws: WebSocket, app, hub=None) -> None:
        self.ws, self.app, self.hub = ws, app, hub
        self.slots, self.writing = asyncio.Semaphore(AT_ONCE), asyncio.Lock()
        self.last: dict[str, bytes] = {}                      # what this page has, by address
        self.jobs: set[asyncio.Task] = set()
        self.watched: dict[str, asyncio.Task] = {}
        self.wake: dict[str, tuple[asyncio.Event, frozenset]] = {}
        self.shown = asyncio.Event()
        self.shown.set()

    async def send(self, head: dict, body: bytes = b"") -> None:
        async with self.writing:
            await asyncio.wait_for(self.ws.send_text(json.dumps(head, separators=(",", ":")) + "\n" + body.decode("utf-8", "replace")), SEND_LIMIT)

    def spawn(self, co) -> asyncio.Task:
        t = asyncio.create_task(co)
        self.jobs.add(t)
        t.add_done_callback(self._over)
        return t

    def _over(self, t: asyncio.Task) -> None:
        self.jobs.discard(t)
        if not t.cancelled():
            t.exception()                                     # a page that left while we answered is no error

    async def answer(self, i: int, target: str, has: bool) -> None:
        async with self.slots:
            t0 = time.perf_counter()
            got = await ask(self.app, self.ws.scope, target)
        if got is None:
            await self.send({"i": i, "n": 1})
            return
        status, kind, body = got
        head = {"i": i, "s": status, "t": kind, "ms": round((time.perf_counter() - t0) * 1000)}
        mark = hashlib.blake2b(body, digest_size=12).digest() if status == 200 and len(body) <= MAX_SAME else b""
        if mark and has and self.last.get(target) == mark:
            await self.send({**head, "e": 1})                 # "the same as before"
            return
        if mark:
            head["k"] = 1                                     # the page may keep this one
            self.last[target] = mark
            while len(self.last) > 500:
                self.last.pop(next(iter(self.last)))
        await self.send(head, body)

    async def watch(self, target: str, every: float) -> None:
        mark, event = None, self.wake[target][0]
        while True:
            await self.shown.wait()                           # nobody looks at a hidden page
            event.clear()
            t0 = time.perf_counter()
            async with self.slots:
                got = await ask(self.app, self.ws.scope, target)
            took = time.perf_counter() - t0
            if got is None:
                await self.send({"w": target, "n": 1})
                return
            now = hashlib.blake2b(got[2], digest_size=12).digest() + bytes([got[0] // 100])
            if now != mark:
                mark = now
                await self.send({"w": target, "s": got[0]}, got[2])
            try:
                await asyncio.wait_for(event.wait(), max(every, took * 6))      # a slow section is not asked more often than it can bear
                await asyncio.sleep(0.03)                     # events come in groups: look once after the last
            except asyncio.TimeoutError:
                pass

    async def events(self) -> None:
        q = self.hub.subscribe()
        try:
            while True:
                kind = (await q.get()).get("type")
                for ev, kinds in self.wake.values():
                    if kind in kinds:
                        ev.set()
        finally:
            self.hub.unsubscribe(q)

    async def take(self, m: dict) -> None:
        if "i" in m:
            if not isinstance(m["i"], int) or not allowed(m.get("p")) or len(self.jobs) > WAITING:
                await self.send({"i": m["i"] if isinstance(m["i"], int) else 0, "n": 1})
            else:
                self.spawn(self.answer(m["i"], m["p"], bool(m.get("k"))))
        elif "w" in m:
            t = m["w"]
            if not allowed(t):
                return
            self.stop(t)
            if m.get("off") or len(self.watched) >= WATCHES:
                return
            on = frozenset(str(x) for x in (m.get("on") or [])[:20])
            self.wake[t] = (asyncio.Event(), on)
            self.watched[t] = self.spawn(self.watch(t, min(SLOWEST_WATCH, max(FASTEST_WATCH, float(m.get("s") or 5)))))
        elif "v" in m:
            (self.shown.set if m["v"] else self.shown.clear)()

    def stop(self, target: str) -> None:
        t = self.watched.pop(target, None)
        self.wake.pop(target, None)
        if t is not None:
            t.cancel()

    async def run(self) -> None:
        if self.hub is not None:
            self.spawn(self.events())
        try:
            while True:
                raw = await self.ws.receive_text()
                try:
                    m = json.loads(raw)
                except ValueError:
                    continue
                for x in m if isinstance(m, list) else [m]:
                    if isinstance(x, dict):
                        await self.take(x)
        except (WebSocketDisconnect, RuntimeError, asyncio.TimeoutError):
            pass
        finally:
            for t in list(self.jobs):
                t.cancel()


def build_router(ctx) -> APIRouter:
    r = APIRouter()
    st = ctx["state"]

    @r.websocket("/ws/line")
    async def line(ws: WebSocket):
        why = ctx["ws_gate"](ws)
        if why:
            await ws.close(code=why)
            return
        await ws.accept()
        ln = Line(ws, ctx["app"], st.get("hub"))
        lines = st.setdefault("lines", set())
        lines.add(ln)
        try:
            await ln.run()
        finally:
            lines.discard(ln)

    @r.get("/api/line")
    async def line_state():
        ls = list(st.get("lines") or ())
        return {"ok": True, "pages": len(ls), "watched": sum(len(x.watched) for x in ls)}

    return r
