"""v10 LIVE LINE: every answer over the one connection is the answer a normal request gets, under the same rules, and only changes
are sent. The first part runs a small app in this process, the second a whole isolated BUCS."""

import asyncio
import json
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse  # noqa: E402

import liveline  # noqa: E402
from harness import IsolatedServer  # noqa: E402

APP, SEEN = FastAPI(), []


@APP.middleware("http")
async def door(request: Request, call_next):                  # stands for BUCS's login, origin and licence checks
    SEEN.append((request.method, request.url.path, request.url.query, dict(request.headers), request.client.host))
    if request.headers.get("cookie") != "bucs_session=good":
        return JSONResponse({"error": "log in"}, status_code=401)
    return await call_next(request)


@APP.get("/api/n")
async def n(q: str = ""):
    return {"n": APP.state.n, "q": q}


@APP.get("/api/slow")
async def slow():
    await asyncio.sleep(0.3)
    return {"slow": True}


@APP.get("/api/picture")
async def picture():
    return PlainTextResponse("x", media_type="image/png")


@APP.get("/api/login")
async def login():
    r = JSONResponse({"ok": True})
    r.set_cookie("bucs_session", "new")
    return r


@APP.get("/api/stream")
async def stream():
    async def parts():
        yield b"data: 1\n\n"
        await asyncio.sleep(30)
    return StreamingResponse(parts(), media_type="text/event-stream")


@APP.get("/api/broken")
async def broken():
    raise RuntimeError("no")


@APP.post("/api/n")
async def change():
    APP.state.n += 1
    return {}


def scope(cookie=b"bucs_session=good"):
    return {"type": "websocket", "scheme": "ws", "path": "/ws/line", "query_string": b"token=abc", "client": ("10.0.0.7", 5), "server": ("bucs", 80), "headers":
            [(b"host", b"bucs"), (b"cookie", cookie), (b"origin", b"http://bucs"), (b"upgrade", b"websocket"), (b"connection", b"Upgrade"), (b"sec-websocket-key", b"k")]}


class Socket:
    """The page's end of the line."""

    def __init__(self, cookie=b"bucs_session=good"):
        self.scope, self.inbox, self.out = scope(cookie), asyncio.Queue(), asyncio.Queue()

    async def receive_text(self):
        x = await self.inbox.get()
        if x is None:
            raise liveline.WebSocketDisconnect(1000)
        return x

    async def send_text(self, t):
        head, _, body = t.partition("\n")
        self.out.put_nowait((json.loads(head), body))

    def say(self, *m):
        self.inbox.put_nowait(json.dumps(list(m)))

    async def hear(self, t=5):
        return await asyncio.wait_for(self.out.get(), t)

    async def silent(self, t):
        await asyncio.sleep(t)
        return self.out.empty()


class Hub:
    def __init__(self):
        self.q = set()

    def subscribe(self):
        q = asyncio.Queue()
        self.q.add(q)
        return q

    def unsubscribe(self, q):
        self.q.discard(q)

    def tell(self, **m):
        for q in self.q:
            q.put_nowait(m)


def talk(co, cookie=b"bucs_session=good"):
    """Run `co(socket, hub)` with one open line."""
    async def main():
        APP.state.n = 1
        SEEN.clear()
        ws, hub = Socket(cookie), Hub()
        ln = liveline.Line(ws, APP, hub)
        job = asyncio.create_task(ln.run())
        await asyncio.sleep(0)
        try:
            return await co(ws, hub)
        finally:
            ws.inbox.put_nowait(None)
            await asyncio.wait_for(job, 5)
            await asyncio.sleep(0)
            assert not hub.q and not [t for t in ln.jobs if not t.done() and not t.cancelling()], "the line left something running"
    return asyncio.run(main())


class SameRules(unittest.TestCase):
    def test_only_api_addresses(self):
        for ok in ("/api/x", "/api/x/y?z=1&q=a%20b"):
            self.assertTrue(liveline.allowed(ok), ok)
        for bad in ("/", "/ws", "/static/app.js", "api/x", "http://x/api/x", "//x/api/", "/api/../main.py", "/api/x\n", "/api/x#y", "/api/" + "a" * 4000, None, 5, ["/api/x"]):
            self.assertFalse(liveline.allowed(bad), bad)

    def test_a_question_is_a_normal_get_of_the_same_client(self):
        async def co(ws, hub):
            ws.say({"i": 1, "p": "/api/n?q=a%20b%26c"})
            return await ws.hear()
        head, body = talk(co)
        self.assertEqual((head["i"], head["s"], json.loads(body)), (1, 200, {"n": 1, "q": "a b&c"}))
        method, path, query, h, client = SEEN[0]
        self.assertEqual((method, path, query, client), ("GET", "/api/n", "q=a%20b%26c", "10.0.0.7"))
        self.assertEqual((h["cookie"], h["origin"], h["host"]), ("bucs_session=good", "http://bucs", "bucs"))
        self.assertFalse([k for k in h if k.startswith("sec-websocket") or k in ("upgrade", "connection")])

    def test_what_the_door_refuses_stays_refused(self):
        async def co(ws, hub):
            ws.say({"i": 1, "p": "/api/n"})
            return await ws.hear()
        head, body = talk(co, b"bucs_session=wrong")
        self.assertEqual((head["s"], json.loads(body)), (401, {"error": "log in"}))
        self.assertNotIn("k", head)                                          # a refusal is never remembered as the answer

    def test_errors_and_missing_pages_come_back_as_such(self):
        async def co(ws, hub):
            ws.say({"i": 1, "p": "/api/nothing"}, {"i": 2, "p": "/api/broken"})
            return sorted([(await ws.hear())[0] for _ in range(2)], key=lambda h: h["i"])
        a, b = talk(co)
        self.assertEqual((a["s"], b.get("s", 500)), (404, 500))

    def test_pictures_streams_and_cookies_go_the_normal_way(self):
        async def co(ws, hub):
            ws.say(*[{"i": n, "p": p} for n, p in enumerate(("/api/picture", "/api/login", "/api/stream", "/static/x", "/api/../x"))])
            return [(await ws.hear())[0] for _ in range(5)]
        self.assertEqual({(h["i"], h.get("n")) for h in talk(co)}, {(n, 1) for n in range(5)})

    def test_rubbish_does_not_break_the_line(self):
        async def co(ws, hub):
            for x in ("", "{", "7", "null", '["a",null,3]', '{"i":"x","p":"/api/n"}', '{"w":5}', '{"w":"/api/../x"}'):
                ws.inbox.put_nowait(x)
            ws.say({"i": 9, "p": "/api/n"})
            while True:
                h, _ = await ws.hear()
                if h.get("i") == 9:
                    return h
        self.assertEqual(talk(co)["s"], 200)


class OnlyChanges(unittest.TestCase):
    def test_the_same_answer_is_not_sent_twice(self):
        async def co(ws, hub):
            got = []
            for i, has in ((1, 0), (2, 1), (3, 0)):
                ws.say({"i": i, "p": "/api/n", **({"k": 1} if has else {})})
                got.append(await ws.hear())
            APP.state.n = 2
            ws.say({"i": 4, "p": "/api/n", "k": 1})
            return got + [await ws.hear()]
        a, b, c, d = talk(co)
        self.assertEqual((a[0].get("k"), a[0].get("e"), json.loads(a[1])["n"]), (1, None, 1))
        self.assertEqual((b[0].get("e"), b[1]), (1, ""))
        self.assertEqual((c[0].get("e"), json.loads(c[1])["n"]), (None, 1))      # a page that no longer has it gets it again
        self.assertEqual((d[0].get("e"), json.loads(d[1])["n"]), (None, 2))

    def test_a_slow_answer_holds_nothing_up(self):
        async def co(ws, hub):
            ws.say({"i": 1, "p": "/api/slow"}, *[{"i": n, "p": "/api/n"} for n in range(2, 12)])
            return [(await ws.hear())[0]["i"] for _ in range(11)]
        order = talk(co)
        self.assertEqual(order[-1], 1)
        self.assertEqual(sorted(order), list(range(1, 12)))

    def test_watch_sends_changes_and_only_changes(self):
        async def co(ws, hub):
            ws.say({"w": "/api/n", "s": 0.25})
            first = await ws.hear()
            quiet = await ws.silent(0.7)
            APP.state.n = 5
            second = await ws.hear()
            ws.say({"w": "/api/n", "off": 1})
            await asyncio.sleep(0.05)
            APP.state.n = 6
            return first, quiet, second, await ws.silent(0.6)
        first, quiet, second, off = talk(co)
        self.assertEqual((first[0]["w"], json.loads(first[1])["n"], json.loads(second[1])["n"]), ("/api/n", 1, 5))
        self.assertTrue(quiet and off)

    def test_an_event_is_shown_at_once(self):
        async def co(ws, hub):
            ws.say({"w": "/api/n", "s": 60, "on": ["order"]})
            await ws.hear()
            APP.state.n = 9
            hub.tell(type="other")
            other = await ws.silent(0.25)
            t0 = time.perf_counter()
            hub.tell(type="order")
            got = await ws.hear(2)
            return other, json.loads(got[1])["n"], time.perf_counter() - t0
        other, value, took = talk(co)
        self.assertTrue(other)
        self.assertEqual(value, 9)
        self.assertLess(took, 1)

    def test_a_hidden_page_costs_nothing(self):
        async def co(ws, hub):
            ws.say({"w": "/api/n", "s": 0.25})
            await ws.hear()
            ws.say({"v": 0})
            await asyncio.sleep(0.4)
            before = len(SEEN)
            APP.state.n = 7
            idle = await ws.silent(0.7)
            asked = len(SEEN) - before
            ws.say({"v": 1})
            return idle, asked, json.loads((await ws.hear())[1])["n"]
        self.assertEqual(talk(co), (True, 0, 7))

    def test_a_page_cannot_ask_for_endless_watches(self):
        async def co(ws, hub):
            ws.say(*[{"w": f"/api/n?q={n}", "s": 60} for n in range(liveline.WATCHES + 15)])
            for _ in range(liveline.WATCHES):
                await ws.hear()
            return await ws.silent(0.3)
        self.assertTrue(talk(co))


class WholeBucs(unittest.TestCase):
    """The real application: nothing gets in that a normal request would not get."""

    @classmethod
    def setUpClass(cls):
        cls.srv = IsolatedServer(owner=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def line(self, *ask, origin=None, srv=None):
        import websockets

        async def main():
            async with websockets.connect(f"ws://127.0.0.1:{(srv or self.srv).port}/ws/line", origin=origin, max_size=None) as ws:
                await ws.send(json.dumps(list(ask)))
                got = {}
                while len(got) < len(ask):
                    head, _, body = (await asyncio.wait_for(ws.recv(), 30)).partition("\n")
                    head = json.loads(head)
                    got[head.get("i", head.get("w"))] = (head, body)
                return got
        return asyncio.run(main())

    def test_answers_are_those_of_a_normal_request(self):
        paths = ["/api/version", "/api/agents", "/api/missions", "/api/does-not-exist", "/api/globalmap/places"]
        got = self.line(*[{"i": n, "p": p} for n, p in enumerate(paths)], origin=self.srv.base)
        for n, p in enumerate(paths):
            try:
                with urllib.request.urlopen(self.srv.base + p, timeout=30) as r:
                    status, body = r.status, r.read()
            except urllib.error.HTTPError as e:
                status, body = e.code, e.read()
            self.assertEqual(got[n][0]["s"], status, p)
            if status == 200 and p != "/api/agents":                         # agents carry a running clock
                self.assertEqual(json.loads(got[n][1]), json.loads(body), p)

    def test_a_foreign_page_cannot_open_it(self):
        from websockets.exceptions import InvalidStatus
        with self.assertRaises(InvalidStatus):
            self.line({"i": 1, "p": "/api/version"}, origin="https://evil.example")

    def test_the_state_of_the_lines(self):
        with urllib.request.urlopen(self.srv.base + "/api/line", timeout=30) as r:
            self.assertTrue(json.load(r)["ok"])

    def test_without_a_licence_it_stays_closed(self):
        from websockets.exceptions import ConnectionClosed, InvalidStatus
        srv = IsolatedServer(owner=False).start()
        try:
            with self.assertRaises((InvalidStatus, ConnectionClosed)):
                self.line({"i": 1, "p": "/api/agents"}, origin=srv.base, srv=srv)
        finally:
            srv.stop()


class Page(unittest.TestCase):
    JS = (ROOT / "static" / "liveline.js").read_text(encoding="utf-8")

    def test_an_older_server_is_left_in_peace(self):
        self.assertRegex(self.JS, r"ever \|\| tries < 2 \?[^\n]*: 600000")

    def test_nothing_is_lost_when_the_line_drops(self):
        end = self.JS[self.JS.index("s.onclose"):self.JS.index("s.onerror")]
        self.assertIn("direct(q)", end)

    def test_loaded_before_the_sections(self):
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("/static/liveline.js"), html.index("/static/app.js"))


if __name__ == "__main__":
    unittest.main()
