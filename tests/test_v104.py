"""v10.4 · AUTOPILOT, a FOLLOW ME that lets itself be clicked, hands inside every section, app links, WATCHTOWER, SIGNAL SCOUT, SKILL DECK.
Nothing here touches a real window, a real account or the operator's files: services are played by stand-ins."""

import asyncio
import json
import math
import re
import subprocess
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import autopilot                                             # noqa: E402
import computeruse_core as core                              # noqa: E402
import dashhands                                             # noqa: E402
import intents                                               # noqa: E402
import links                                                 # noqa: E402
import scout                                                 # noqa: E402
import skills                                                # noqa: E402
import watchtower                                            # noqa: E402
from harness import IsolatedServer                           # noqa: E402

run = asyncio.run


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class Autopilot(unittest.TestCase):
    def setUp(self):
        self.st = {}

    def test_off_means_ask(self):
        self.assertFalse(autopilot.skips(self.st, "send", "send it", "dashboard"))
        self.assertEqual(autopilot.public(self.st)["mode"], "off")

    def test_on_skips_the_usual_questions_and_nothing_of_the_system(self):
        autopilot.switch(self.st, "time")
        for cat in ("send", "delete", "install", "irreversible", "settings", "button", "tool"):
            self.assertTrue(autopilot.skips(self.st, cat, "do it", "dashboard"), cat)
        self.assertFalse(autopilot.skips(self.st, "system", "UAC", "dashboard", system=True))
        self.assertFalse(autopilot.skips(self.st, "send", "x", "agentos"))           # nobody watches a scheduled agent
        self.assertFalse(autopilot.skips(self.st, "send", "x", "workflow"))

    def test_money_and_doors_need_their_own_switch(self):
        autopilot.switch(self.st, "task")
        for cat, what in (("payment", "x"), ("home", "x"), ("declared", "pay 40 euros to the shop"), ("tool", "unlock the front door"), ("send", "confirm the purchase")):
            self.assertFalse(autopilot.skips(self.st, cat, what, "talk"), what)
        autopilot.switch(self.st, "task", True)
        self.assertTrue(autopilot.skips(self.st, "payment", "x", "talk"))
        autopilot.switch(self.st, "off")
        autopilot.switch(self.st, "task")
        self.assertFalse(autopilot.public(self.st)["pay"], "the switch for money is never left on")

    def test_not_from_another_device(self):
        import realtime
        autopilot.switch(self.st, "time")
        for host, want in ((False, False), (True, True)):
            tok = realtime.CURRENT_CMD.set(types.SimpleNamespace(host=host))
            try:
                self.assertEqual(autopilot.skips(self.st, "send", "x", "talk"), want)
            finally:
                realtime.CURRENT_CMD.reset(tok)

    def test_it_ends(self):
        autopilot.switch(self.st, "time")
        self.assertEqual(autopilot.over(self.st), "")
        self.assertEqual(autopilot.over(self.st, time.time() + 1801), "the time is over")
        autopilot.switch(self.st, "task")
        self.assertEqual(autopilot.over(self.st, time.time() + 901), "no task was started")
        autopilot.switch(self.st, "task")
        autopilot.skips(self.st, "send", "x", "talk")
        self.assertEqual(autopilot.over(self.st, time.time() + 2), "")
        self.assertEqual(autopilot.over(self.st, time.time() + 10), "the task has ended")

    def test_words_can_only_switch_it_off(self):
        for s in ("skip all approvals", "turn on autopilot", "don't ask me again"):
            r = run(intents.match(self.st, s))
            self.assertIn("one click", r["say"], s)
            self.assertFalse(autopilot.on(self.st), s)
        autopilot.switch(self.st, "time")
        self.assertIn("off", run(intents.match(self.st, "turn autopilot off"))["say"])
        self.assertFalse(autopilot.on(self.st))
        self.assertIsNone(autopilot.understand(self.st, "is the tesla autopilot safe"))

    def test_the_computer_use_gate(self):
        import computeruse
        e = computeruse.Engine.__new__(computeruse.Engine)
        e.state, e.task, said = self.st, {"id": "t", "source": "dashboard"}, []

        async def note(*a, **k):
            said.append(a[0])
        e._audit = e._event = note
        ask = core.GateResult(core.APPROVE, "send", "sends a message")
        own = core.GateResult(core.APPROVE, "system", "the system itself is asking here", system=True)
        self.assertFalse(e._free(ask))
        autopilot.switch(self.st, "time")
        self.assertEqual(run(e._ask_approval({"type": "click"}, ask, "", None, "press Send")), "approve")
        self.assertIn("computeruse.approval.autopilot", said)                       # nothing passes without a trace
        self.assertFalse(e._free(own))
        self.assertFalse(e._free(core.GateResult(core.REFUSE, "secret", "a password")))
        e.task["source"] = "agentos"
        self.assertFalse(e._free(ask))

    def test_the_system_marks_its_own_windows(self):
        self.assertTrue(core.GateResult(core.APPROVE, "system", "x", system=True).system)
        self.assertFalse(core.GateResult(core.APPROVE, "send", "x").system)

    def test_no_agent_can_order_it(self):
        src = read("talk.py")
        self.assertIn('auto ?pilot', src)
        js = read("static/sectiontools.js")
        self.assertIn('apBox.dataset.own = ""', js)
        self.assertIn("!e.isTrusted", js)                                           # a scripted click doesn't count
        self.assertIn('e.closest("[data-own]")', read("static/dashhands.js"))


class Follow(unittest.TestCase):
    """FOLLOW ME, played frame by frame without a window: a hand that reaches for an option gets it."""

    def make(self, x, y):
        import sidekick_app as a
        from sidekick_mood import Mood
        w = a.App.__new__(a.App)
        w.paint, w.k, w.n, w.label, w.mood = a.Painter(1.0), 1, 0, None, Mood(self.clock[0])
        w.press = w.fly = w.rect = w.seen = None
        w.focused = w.pin = w.drift = w.moved = w.button = w.brisk = False
        w.typed = w.hold = w.wave_t = w.ptr_t = w.awake_until = w.menu_t = 0.0
        w.face, w.at, w.view, w.prefs, w.trail, w.ptr, w.was, w.last, w.card = 0, (x, y), {"voice": "idle"}, {"sounds": False, "size": 0}, [], (0, 0), "", self.clock[0], (0, 0, 0, 0)
        w.ui = {"t": 0.0, "level": 0.0, "wave": [0.0] * 26, "gaze": (0.0, 0.0), "open": 0.0, "tray": False, "hover": "", "right": True, "up": True, "wide": 0.0, "near": 0.0, "poke": 9.0, "tap": 9.0, "jump": 0.0, "turn": 0.0,
                "pull": (0.0, 0.0), "slide": 0.0, "fade": 0.0, "down": "", "mood": "", "mt": 0.0, "blush": 0.0, "shift": (0.0, 0.0), "page": "", "to": "", "flags": ("follow",)}
        w.area = lambda: (0, 0, 1536, 824)
        w.pos = [700, 400]
        w.root = types.SimpleNamespace(winfo_pointerxy=lambda: tuple(w.pos), geometry=lambda g: None)
        w.u = types.SimpleNamespace(GetAsyncKeyState=lambda k: 0)
        w.present = lambda *q, **k: None
        w.chirps = types.SimpleNamespace(play=lambda *q: None, on=False)
        w.settle()
        return w

    def go(self, w, seconds, to, speed):
        for _ in range(int(seconds * 60)):
            self.clock[0] += 1 / 60
            tx, ty = to() if callable(to) else to
            dx, dy = tx - w.pos[0], ty - w.pos[1]
            d = math.hypot(dx, dy)
            if d:
                s = min(d, speed / 60)
                w.pos = [w.pos[0] + dx / d * s, w.pos[1] + dy / d * s]
            w.draw()

    @staticmethod
    def spot(w, name):
        def at():
            h = next((h for h in w.hits if h[4] == name), None)
            return ((h[0] + h[2]) / 2 + w.org[0], (h[1] + h[3]) / 2 + w.org[1]) if h else w.at
        return at

    def test_every_option_can_be_reached_while_it_follows(self):
        import sidekick_app as a
        self.clock = [1000.0]
        with mock.patch.object(a.time, "time", lambda: self.clock[0]):
            for start, speed in (((700, 400), 700), ((120, 120), 250), ((1400, 700), 1600)):
                w = self.make(1300, 600)
                self.go(w, 2.5, start, 1200)
                self.assertLess(math.dist(w.at, w.pos), 175)                      # it came along
                self.assertGreater(w.clear(*w.pos), 20)                           # and doesn't lie under the pointer
                self.go(w, 1.6, lambda: w.at, speed)
                for name in [x[0] for x in a.ICONS]:
                    here = w.at
                    self.go(w, 1.6, self.spot(w, name), speed)
                    self.assertEqual((w.ui["hover"], w.at), (name, here), (start, speed))
                away = (300, 300) if w.at[0] > 768 else (1250, 500)
                self.go(w, 5, away, 900)
                self.assertLess(math.dist(w.at, away), 175, "it follows again")

    def test_the_page_auto_is_the_operators_switch(self):
        import sidekick_app as a
        self.clock = [1000.0]
        sent = []
        w = self.make(700, 400)
        w.post = lambda path, body=None, done="": sent.append((path, body))
        w.mood = types.SimpleNamespace(sound=lambda n: None)
        for i, t in enumerate(a.PAGES["AUTO"]):
            if t[0] in ("task", "time", "ask", "pay", "pause"):
                w.act(f"tile:AUTO.{i}")
        self.assertEqual(sent, [("auto", {"mode": "task", "pay": False}), ("auto", {"mode": "time", "pay": False}), ("auto", {"mode": "off", "pay": False}), ("auto", {"mode": "task", "pay": True}), ("pause", None)])

    def test_every_go_tile_opens_its_section(self):
        import sidekick_app as a
        for _ic, label, say in a.PAGES["GO"]:
            r = run(intents.match({}, say))
            self.assertEqual((r or {}).get("ui", [{}])[0].get("type"), "dash-cmd", label)


class Hub:
    """The dashboard's page, played."""

    def __init__(self, st, answer):
        self.st, self.answer, self.subscribers, self.asked = st, answer, [1], []

    async def broadcast(self, m):
        if m["type"] != "dash-do":
            return
        self.asked.append((m["do"], m["target"], m["name"], m["text"], m["sure"]))
        h = dashhands.get(self.st)
        assert h.claim(m["id"]) and not h.claim(m["id"])                            # one page only
        h.answer(m["id"], self.answer(m))


class Hands(unittest.TestCase):
    def ask(self, s, answer=lambda m: {"ok": True, "name": m["name"], "say": f"{m['do']} {m['name'] or m['text']}."}):
        st = {}
        st["hub"] = hub = Hub(st, answer)

        async def go():
            r = await intents.match(st, s)
            return r, await r["run"]() if r and r.get("run") else None
        r, said = run(go())
        return st, hub, r, said

    def test_sentences(self):
        want = {"go to the model library and press speed test": ("models", [("press", "speed test", "")]),
                "in the signal scout section choose 7 days": ("scout", [("choose", "", "7 days")]),
                "open the signal scout and search for home assistant and press scout": ("scout", [("type", "search", "home assistant"), ("press", "scout", "")]),
                "press fly to mars in the global map section": ("globalmap", [("press", "fly to mars", "")]),
                "in the watchtower section press a page and type example.com and press enter": ("watch", [("press", "a page", ""), ("type", "", "example.com"), ("enter", "", "")]),
                "open the watch zones and incidents and press refresh": ("incidents", [("press", "refresh", "")]),
                "type tokyo in the search box of the global map section": ("globalmap", [("type", "search", "tokyo")]),
                "turn on tour in the global map": ("globalmap", [("on", "tour", "")])}
        for s, (sec, steps) in want.items():
            j = dashhands.parse(s, intents.section_named, intents.section_guess)
            self.assertIsNotNone(j, s)
            self.assertEqual((j["section"], [(x["do"], x["name"], x["text"]) for x in j["steps"]]), (sec, steps), s)
        for s in ("find good hotels in india", "ask doom about threats in india", "what is the best phone in india", "open youtube and play lofi", "is it raining in telangana", "play music in the car", "send a mail to ravi and then open notepad"):
            self.assertIsNone(dashhands.parse(s, intents.section_named, intents.section_guess), s)

    def test_it_says_what_the_page_did(self):
        _st, hub, r, said = self.ask("go to the skill deck and press code review")
        self.assertEqual(said, "press code review.")
        self.assertEqual(hub.asked, [("find", "skills", "code review", "press", False), ("press", "skills", "code review", "", False)])
        self.assertTrue(r["slow"])

    def test_a_missing_control_is_said_and_stops_the_rest(self):
        _st, hub, r, said = self.ask("in the watchtower section press fly and press again", lambda m: {"ok": m["do"] == "find", "error": "There is no “fly” in that section."})
        self.assertEqual(said, "There is no “fly” in that section.")
        self.assertEqual(len(hub.asked), 2)
        self.assertIs(r["action"]["ok"], False)

    def test_something_weighty_is_asked_first_and_autopilot_may_answer(self):
        page = lambda m: {"ok": True, "name": "Delete all", "say": "Pressed Delete all."} if m["sure"] or m["do"] == "find" else {"ok": False, "needs": "Delete all"}
        st, _hub, _r, said = self.ask("press delete all in the watchtower section", page)
        self.assertIn("Shall I press Delete all?", said)
        self.assertEqual(run(st["acts_ask"]["res"]["run"](None)), "Pressed Delete all.")
        st = {}
        st["hub"] = Hub(st, page)
        autopilot.switch(st, "time")

        async def go():
            return await (await intents.match(st, "press delete all in the watchtower section"))["run"]()
        self.assertEqual(run(go()), "Pressed Delete all.")

    def test_without_a_page_and_for_strangers(self):
        r = run(intents.match({"hub": types.SimpleNamespace(subscribers=[])}, "in the watchtower section press look"))
        self.assertIn("isn't open", r["say"])
        import realtime
        tok = realtime.CURRENT_CMD.set(types.SimpleNamespace(host=False))
        try:
            self.assertFalse(dashhands.allowed())
        finally:
            realtime.CURRENT_CMD.reset(tok)
        t = {x.name: x for x in dashhands.tools({})}
        self.assertEqual(t["dashboard_do"].tier_for({"do": "press", "name": "Delete all"}), "destructive")
        self.assertEqual(t["dashboard_do"].tier_for({"do": "press", "name": "7 DAYS"}), "action")

    def test_names_that_were_nearly_right(self):
        for said, key in {"mission swam": "swarm", "conections hub": "connections", "wotch tower": "watch", "modal library": "models", "skill desk": "skills", "self heeling": "selfheal"}.items():
            self.assertEqual(intents.section_guess(said), key, said)
        for said in ("tokyo", "my files", "spotify", "email", "holiday photos"):
            self.assertIsNone(intents.section_guess(said), said)
        self.assertEqual(run(intents.match({}, "go to mission swam"))["ui"][0]["target"], "swarm")
        self.assertIsNone(run(intents.match({}, "show me my notes")))

    def test_open_the_weather_shows_the_weather(self):
        self.assertIn('weather: "#weather-card"', read("static/app.js"))            # it used to open the forecast of the processor
        self.assertIn('id="weather-card"', read("static/index.html"))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_page_picks_the_meant_control(self):
        js = read("static/dashhands.js")
        fn = js[js.index("  function near("):js.index("  function find(box")]
        words = re.search(r"  const words = .*", js)[0]
        out = subprocess.run(["node", "-e", words + fn + """
          const best=(w,n)=>n.map(x=>[score(w,x),x]).sort((a,b)=>b[0]-a[0])[0];
          console.log(JSON.stringify([best('speed test',['TEST','SPEED TEST','SPEED']),best('7 days',['24 HOURS','7 DAYS','30 DAYS']),best('whatever',['COPY','Copy what this shows']),best('lattency test',['LATENCY TEST','LOG'])]))"""], capture_output=True, text=True, encoding="utf-8", timeout=30)
        r = json.loads(out.stdout)
        self.assertEqual([x[1] for x in r[:2]] + [r[3][1]], ["SPEED TEST", "7 DAYS", "LATENCY TEST"])
        self.assertEqual(r[2][0], 0)


def answers(table):
    """A stand-in for the internet: [(method, piece of the address, status, body)]. Remembers what was asked."""
    asked = []

    async def fetch(method, url, **kw):
        asked.append((method, url, kw))
        for m, part, code, body in table:
            if m == method and part in url:
                return code, body if isinstance(body, str) else json.dumps(body), {"content-type": "application/json"}
        return 404, "", {}
    fetch.asked = asked
    return fetch


class Links(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def make(self, table, state=None):
        self.f = answers(table)
        return links.Links(state if state is not None else {}, self.tmp / "links.json", self.f)

    def test_the_table_is_complete(self):
        self.assertEqual(len(links.SERVICES), len(links.BY))
        for s in links.SERVICES:
            self.assertTrue(s["name"] and s["reads"] and s["where"] and s["fields"], s["key"])
            self.assertTrue("check" in s or "read" in s, s["key"])                  # each one is asked before it is saved
            self.assertTrue("send" in s or "read" in s, s["key"])

    def test_messages_go_out_in_each_service_shape(self):
        ok = {"ok": True}
        cases = {"discord": ({"url": "https://discord.com/api/webhooks/1/x"}, "json", lambda b: "hello" in b["content"] and b["allowed_mentions"] == {"parse": []}),
                 "slack": ({"url": "https://hooks.slack.com/services/x"}, "json", lambda b: "hello" in b["text"]),
                 "teams": ({"url": "https://a.logic.azure.com/w"}, "json", lambda b: b["attachments"][0]["content"]["type"] == "AdaptiveCard"),
                 "ntfy": ({"topic": "my-bucs-7f3k9"}, "json", lambda b: b["topic"] == "my-bucs-7f3k9" and b["message"] == "hello"),
                 "gotify": ({"url": "https://g.example", "token": "K3Y"}, "json", lambda b: b["message"] == "hello"),
                 "n8n": ({"url": "http://192.168.1.5:5678/webhook/x"}, "json", lambda b: b["source"] == "BUCS" and b["text"] == "hello"),
                 "todoist": ({"token": "K3Y"}, "json", lambda b: b["content"] == "hello")}
        for key, (body, part, right) in cases.items():
            ln = self.make([("GET", "", 200, ok), ("POST", "", 200, ok)])
            r = run(ln.connect(key, body))
            self.assertTrue(r["ok"], (key, r))
            r = run(ln.send("T", "hello", to=r["id"]))
            self.assertTrue(r["ok"], (key, r))
            m = [a for a in self.f.asked if a[0] == "POST"][-1]
            self.assertTrue(right(m[2][part]), (key, m))
            ln.drop(next(iter(ln.data)))

    def test_reading_becomes_the_same_feed(self):
        today = time.strftime("%Y-%m-%d")
        cases = {"todoist": ({"token": "K"}, [("GET", "tasks", 200, {"results": [{"id": "1", "content": "Buy milk", "due": {"date": today}}]})], "Buy milk", "due today", 1),
                 "gitlab": ({"token": "K"}, [("GET", "todos", 200, [{"id": 1, "action_name": "review_requested", "target": {"title": "Fix"}, "target_url": "https://gitlab.com/x"}]), ("GET", "user", 200, {"username": "me"})], "Fix", "to do", 1),
                 "kuma": ({"url": "http://10.0.0.2:3001", "slug": "home"}, [("GET", "heartbeat", 200, {"heartbeatList": {"1": [{"status": 0}], "2": [{"status": 1}]}}), ("GET", "status-page", 200, {"publicGroupList": [{"monitorList": [{"id": 1, "name": "NAS"}, {"id": 2, "name": "Web"}]}]})], "NAS does not answer", "down", 1),
                 "jellyfin": ({"url": "http://10.0.0.2:8096", "token": "K"}, [("GET", "Info", 200, {"ServerName": "Home"}), ("GET", "Sessions", 200, [{"Id": "a", "NowPlayingItem": {"Name": "Dune"}, "DeviceName": "TV"}])], "Dune", "playing now", 1),
                 "pihole": ({"url": "http://pi.hole", "password": "P"}, [("POST", "auth", 200, {"session": {"valid": True, "sid": "s"}}), ("GET", "summary", 200, {"queries": {"total": 100, "blocked": 12, "percent_blocked": 12.04}}), ("DELETE", "auth", 204, "")], None, "blocked %", 12.0)}
        for key, (body, table, title, fact, value) in cases.items():
            st = {"connectors": types.SimpleNamespace(feed={})}
            ln = self.make(table, st)
            r = run(ln.connect(key, body))
            self.assertTrue(r["ok"], (key, r))
            row = ln.public()["links"][0]
            self.assertEqual(row["facts"][fact], value, key)
            if title:
                self.assertEqual(st["connectors"].feed["link:" + r["id"]][0]["title"], title, key)
            ln.drop(r["id"])
            self.assertEqual(st["connectors"].feed, {})

    def test_a_key_is_never_shown_and_a_wrong_one_never_saved(self):
        ln = self.make([("GET", "tasks", 401, "")])
        r = run(ln.connect("todoist", {"token": "SECRET-KEY"}))
        self.assertEqual((r["ok"], r["error"]), (False, "Todoist: it refused the key"))
        self.assertEqual(ln.data, {})
        ln = self.make([("GET", "tasks", 200, {"results": []})])
        self.assertTrue(run(ln.connect("todoist", {"token": "SECRET-KEY"}))["ok"])
        self.assertNotIn("SECRET-KEY", json.dumps(ln.public()))
        self.assertIn("SECRET-KEY", (self.tmp / "links.json").read_text())           # on this PC only

    def test_addresses_are_checked(self):
        for key, url in (("slack", "https://evil.example/x"), ("discord", "http://discord.com/api"), ("slack", "https://hooks.slack.com.evil.example/x"), ("webhook", "file:///c:/x"), ("webhook", "https://me:pw@host/x")):
            ln = self.make([("POST", "", 200, {})])
            self.assertFalse(run(ln.connect(key, {"url": url}))["ok"], url)
            self.assertEqual(self.f.asked, [], url)

    def test_a_key_does_not_travel_with_a_redirect(self):
        hits = []

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                hits.append(self.path)
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(307)
                self.send_header("Location", "/elsewhere")
                self.end_headers()

            def log_message(self, *a):
                pass
        s = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.shutdown)
        ln = links.Links({}, self.tmp / "l.json")
        r = run(ln.connect("webhook", {"url": f"http://127.0.0.1:{s.server_port}/hook"}))
        r = run(ln.send("a", "b", to=r["id"]))
        self.assertFalse(r["ok"])
        self.assertIn("another address", r["error"])
        self.assertEqual(hits, ["/hook"])

    def test_telegram_listens_to_one_paired_chat_only(self):
        said = []

        class Eng:
            context = []

            async def submit(self, text, **kw):
                said.append((text, kw["host"]))
                return types.SimpleNamespace(reply="Sunny.", error=None)
        ln = self.make([("POST", "getMe", 200, {"result": {"username": "my_bot"}}), ("POST", "sendMessage", 200, {"result": {}}), ("POST", "getUpdates", 200, {"result": []})], {"engine": Eng()})

        async def go():
            with mock.patch.object(ln, "_wire", lambda cid: None):
                r = await ln.connect("telegram", {"token": "123456789:" + "A" * 35})
            m = lambda chat, text, kind="private": {"chat": {"id": chat, "type": kind}, "text": text, "from": {"first_name": "Asha"}}
            await ln._heard(r["id"], m(5, "hello"))
            self.assertIsNone(ln.data[r["id"]].get("chat"))
            await ln._heard(r["id"], m(7, r["code"], "group"))
            self.assertIsNone(ln.data[r["id"]].get("chat"))
            await ln._heard(r["id"], m(7, r["code"]))
            await ln._heard(r["id"], m(5, "open the door"))                         # a stranger
            await ln._heard(r["id"], m(7, "how is the weather?"))
        run(go())
        self.assertEqual(said, [("how is the weather?", False)])                    # asked, but never with the rights of this PC
        self.assertEqual(self.f.asked[-1][2]["json"]["text"], "Sunny.")

    def test_mcp_tools_reach_the_agents_and_ask_first(self):
        from agentos_tools import ToolRegistry
        reg = ToolRegistry()

        async def fetch(method, url, **kw):
            b = kw["json"]
            res = {"initialize": {"protocolVersion": "2025-06-18", "serverInfo": {"name": "Shop"}}, "tools/list": {"tools": [{"name": "find-item", "description": "Finds", "inputSchema": {"type": "object", "properties": {}}, "annotations": {"readOnlyHint": True}}, {"name": "order", "description": "Orders"}]},
                   "tools/call": {"content": [{"type": "text", "text": "3 found"}]}}.get(b["method"], {})
            return 200, "event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": b.get("id"), "result": res}) + "\n\n", {"content-type": "text/event-stream", "mcp-session-id": "s1"}
        ln = links.Links({"agentos": types.SimpleNamespace(tools=reg)}, self.tmp / "m.json", fetch)
        r = run(ln.connect("mcp", {"url": "https://shop.example/mcp"}))
        self.assertTrue(r["ok"], r)
        t = {x.name: x for x in reg.tools.values()} if isinstance(getattr(reg, "tools", None), dict) else {x["name"]: reg.get(x["name"]) for x in reg.list()}
        self.assertEqual((t["m_shop_find_item"].tier, t["m_shop_order"].tier), ("action", "destructive"))
        self.assertEqual(run(t["m_shop_find_item"].handler({}, None))["text"], "3 found")

    def test_spoken(self):
        ln = self.make([("GET", "tasks", 200, {"results": []}), ("POST", "tasks", 200, {})])
        st = {"links": ln}
        run(ln.connect("todoist", {"token": "K"}))
        r = run(links.intent(st, "add buy oat milk to todoist", ""))
        self.assertEqual(run(r["run"]()), "Sent to Todoist.")
        self.assertEqual(self.f.asked[-1][2]["json"]["content"], "buy oat milk")
        self.assertIsNone(run(links.intent(st, "send dinner is ready to telegram", "")))           # not connected: the agent explains
        run(ln.connect("webhook", {"url": "https://x.example/h"}))
        r = run(links.intent(st, "run my webhook", ""))
        self.assertIn("Shall I send", r["say"])                                     # a message leaves only after a yes

    def test_feeds(self):
        name, rows = links.parse_feed('<rss><channel><title>Blog</title><item><title>A &amp; B</title><link>https://x.example/1</link><guid>1</guid><pubDate>Mon, 28 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>')
        self.assertEqual((name, rows[0]["title"], rows[0]["url"]), ("Blog", "A & B", "https://x.example/1"))
        self.assertGreater(rows[0]["ts"], 1.7e9)
        self.assertEqual(links.feed_of({"url": "microsoft/vscode"}), "https://github.com/microsoft/vscode/releases.atom")
        for bad in ("http://localhost/feed", "http://192.168.1.1/f"):
            self.assertRaises(links.Bad, links.feed_of, {"url": bad})
        self.assertRaises(links.Bad, links.parse_feed, '<!DOCTYPE x [<!ENTITY a "b">]><rss/>')


class Tower(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.page = (200, "<html><body><p>Price ₹ 1,499.00 today only, while stocks last</p></body></html>")

        async def fetch(url):
            if isinstance(self.page, Exception):
                raise self.page
            return self.page
        self.t = watchtower.Tower({}, self.tmp / "w.json", fetch)

    def look(self, w):
        return [n["text"] for n in run(self.t.check(self.t.find(w["id"])))["news"]]

    def test_a_page(self):
        w = self.t.add("page", "example.com")
        self.assertEqual(self.look(w), [])                                         # the first look only learns
        self.assertEqual(self.look(w), [])
        self.page = (200, "<p>Price ₹ 1,499.00 today only, while stocks last</p><p>Sold out in Pune</p><script>1</script><p>10:42</p>")
        self.assertEqual(self.look(w), ["new: Sold out in Pune"])
        self.assertEqual(self.t.log[0]["text"], "new: Sold out in Pune")
        self.assertEqual(len(watchtower.Tower({}, self.tmp / "w.json").watches), 1)

    def test_a_price(self):
        w = self.t.add("number", "shop.example.com/x", words="price", op="below", limit=1000)
        self.assertEqual(self.look(w), [])
        self.assertEqual(self.t.watches[0]["now"], "1,499")
        self.page = (200, "<p>Price: ₹ 949.50 while stocks last again</p>")
        self.assertEqual(self.look(w), ["price is now 949.5 (below 1000)"])
        self.assertEqual(self.look(w), [])                                         # said once, not at every look
        for s, n in (("1,499.00", 1499), ("1.499,00", 1499), ("12 345", 12345), ("0,99", .99), ("3.5", 3.5), ("1,499", 1499)):
            self.assertEqual(watchtower.to_number(s), n, s)

    def test_a_site_is_down_after_two_looks(self):
        w = self.t.add("site", "http://10.0.0.5:8080")
        self.assertEqual(self.look(w), [])
        self.page = OSError("no route")
        self.assertEqual(self.look(w), [])
        self.assertEqual(self.look(w), ["is down: it does not answer"])
        self.assertEqual(self.look(w), [])
        self.page = (200, "ok")
        self.assertEqual(self.look(w), ["is back"])

    def test_releases_and_this_pc(self):
        feed = lambda *v: (200, "<feed><title>r</title>" + "".join(f'<entry><id>{x}</id><title>{x}</title><link href="https://github.com/a/b/{x}"/></entry>' for x in v) + "</feed>")
        self.page = feed("v1")
        w = self.t.add("release", "https://github.com/a/b.git")
        self.assertEqual(self.t.watches[0]["target"], "a/b")
        self.assertEqual(self.look(w), [])
        self.page = feed("v2", "v1")
        self.assertEqual(self.look(w), ["v2"])
        self.t.state["sysmon"] = types.SimpleNamespace(latest={"cpu": 97.0})
        p = self.t.add("pc", "cpu", op="above", limit=90)
        self.assertEqual([self.look(p) for _ in range(4)], [[], [], ["CPU is at 97%"], []])

    def test_what_can_not_be_watched(self):
        for a in (("page", "nonsense"), ("page", "file:///etc/passwd"), ("release", "nope"), ("pc", "fan"), ("number", "example.com")):
            self.assertFalse(self.t.add(*a)["ok"], a)
        self.assertFalse(self.t.add("page", "http://192.168.1.1", by="agent")["ok"])
        self.assertTrue(self.t.add("page", "http://192.168.1.1")["ok"])              # the operator's own router

    def test_sentences(self):
        st = {"watchtower": self.t}
        for s, kind, target in (("tell me when example.com changes", "page", "https://example.com"), ("let me know", None, None), ("notify me when microsoft/vscode has a new release", "release", "microsoft/vscode"),
                                ("tell me when my disk is above 90 percent", "pc", "disk"), ("alert me if example.com goes down", "site", "https://example.com"), ("keep an eye on the news about solar panels", "topic", "solar panels"), ("watch a movie", None, None)):
            before = len(self.t.watches)
            r = run(watchtower.intent(st, s, s))
            self.assertEqual(len(self.t.watches), before, "understanding alone changes nothing")
            if kind is None:
                self.assertIsNone(r, s)
                continue
            with mock.patch.object(self.t, "check", mock.AsyncMock(return_value={"ok": True, "news": []})):
                self.assertIn("I'm watching", run(r["run"]()))
            self.assertEqual((self.t.watches[-1]["kind"], self.t.watches[-1]["target"]), (kind, target), s)


class Scout(unittest.TestCase):
    def test_a_silent_source_is_said_and_the_rest_counts(self):
        now = 1_800_000_000

        async def get(url, text=False):
            if "algolia" in url:
                return {"hits": [{"title": "Solid state battery ships in cars", "url": "https://a.example/1", "created_at_i": now - 3600, "points": 400, "objectID": "1"}, {"title": "Old chat", "objectID": "2", "created_at_i": now - 90 * 86400, "points": 9}]}
            if "news.google" in url:
                return '<rss><channel><item><title>Solid state battery ships in first cars - Daily</title><link>https://b.example/2</link></item></channel></rss>'
            raise OSError("offline")
        with tempfile.TemporaryDirectory() as d:
            s = scout.Scout({}, Path(d) / "s.json", get, lambda: now)
            r = run(s.run("battery", 7))
        self.assertTrue(r["ok"])
        self.assertEqual(r["items"][0]["places"], ["Hacker News", "News"])            # the same story, once
        self.assertEqual(len(r["items"]), 1)                                       # nothing from before the time asked for
        self.assertEqual({x["name"]: x["error"] for x in r["sources"]}["GitHub"], "did not answer")
        self.assertEqual(sum(r["per"]), 1)

    def test_nothing_is_made_up_offline(self):
        async def get(url, text=False):
            raise OSError
        r = run(scout.Scout({}, Path("nowhere.json"), get).run("battery"))
        self.assertFalse(r["ok"])
        d = run(scout.Scout({}, Path("nowhere.json"), get).digest("battery"))
        self.assertFalse(d["ok"])

    def test_sentences(self):
        for s, want in (("scout solar panels for the last week", True), ("what's new about rust in the last month", True), ("what's new?", False), ("research my essay", False), ("scout this", False)):
            self.assertEqual(run(scout.intent({}, s, s)) is not None, want, s)


class Skills(unittest.TestCase):
    def test_what_ships_is_sound(self):
        with tempfile.TemporaryDirectory() as d:
            a = skills.Deck({}, own=Path(d)).all()
        self.assertGreaterEqual(len(a), 12)
        team = set(re.findall(r'"(jarvis|captain|stark|widow|hawkeye|hulk|thor|vision|doom|bob)"', read("agents.py")))
        for n, s in a.items():
            self.assertEqual(n, s["path"].parent.name)
            self.assertIn(s["agent"], team, n)
            self.assertNotIn("—", s["text"])

    def test_own_skills_and_the_note_for_the_agent(self):
        with tempfile.TemporaryDirectory() as d:
            k = skills.Deck({}, own=Path(d) / "own")
            self.assertRaises(ValueError, k.save, "just text")
            self.assertRaises(ValueError, k.save, "---\nname: ../../x\n---\nhi")
            s = k.save("---\nname: ../../Haiku Maker\ndescription: Writes a haiku\n---\n\nFive, seven, five.")
            self.assertEqual(s["name"], "haiku-maker")
            self.assertTrue((Path(d) / "own" / "haiku-maker" / "SKILL.md").exists())
            n = k.note("Use the haiku maker skill: autumn")
            self.assertIn("Five, seven, five.", n)
            self.assertIn("no new rights", n)
            self.assertEqual(k.note("what skills do I need for a job?"), "")
            self.assertEqual(k.note("use the unknown skill: x"), "")


class Page(unittest.TestCase):
    def test_no_doomsday_text_under_doom(self):
        self.assertNotIn("ARRIVED", read("static/doom.js"))
        self.assertNotIn("doom-eta", read("static/doom.js") + read("static/style.css"))

    def test_every_section_has_its_actions(self):
        app, js = read("static/app.js"), read("static/sectiontools.js")
        at = dict(re.findall(r'(\w+): "([^"]+)"', re.search(r"const DASH_TARGETS = \{(.*?)\n\};", app, re.S)[1]))
        more = set(re.findall(r"(?:^|[ {])(\w+): \[\[", js[js.index("const MORE"):js.index("const at =")], re.M))
        self.assertEqual(sorted(more - set(at)), [])
        self.assertGreaterEqual(len(more), 45)

    def test_the_pages_own_answers_wait_for_nobody(self):
        self.assertIn(r"dash\/(?:claim|answer)", read("static/app.js"))


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = IsolatedServer(owner=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def req(self, path, body=None):
        r = urllib.request.Request(self.s.base + path, None if body is None else json.dumps(body).encode(), {"content-type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=30) as f:
                return f.status, json.loads(f.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_the_routes(self):
        self.assertEqual(self.req("/api/autopilot")[1]["mode"], "off")
        self.assertEqual(self.req("/api/sidekick/auto", {"mode": "task"})[0], 409)       # the window isn't open, so nobody pressed it there
        c, r = self.req("/api/autopilot", {"mode": "task"})
        self.assertEqual((c, r["mode"]), (200, "task"))
        self.assertEqual(self.req("/api/autopilot", {"mode": "off"})[1]["mode"], "off")
        self.assertEqual(len(self.req("/api/links")[1]["services"]), len(links.SERVICES))
        self.assertGreaterEqual(len(self.req("/api/skills")[1]["skills"]), 12)
        self.assertFalse(self.req("/api/dash/claim", {"id": "x"})[1]["yours"])
        c, r = self.req("/api/watch", {"kind": "pc", "target": "cpu", "limit": 99})
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.req("/api/watch")[1]["watches"][0]["name"], "CPU above 99%")
        self.assertTrue(self.req(f"/api/watch/{r['id']}/remove", {})[1]["ok"])
        self.assertFalse(self.req("/api/links/slack/connect", {"url": "https://evil.example"})[1]["ok"])

    def test_an_observer_changes_nothing(self):
        self.req("/api/role", {"role": "observer"})
        try:
            for path, body in (("/api/autopilot", {"mode": "task"}), ("/api/watch", {"kind": "pc", "target": "cpu", "limit": 9}), ("/api/links/webhook/connect", {"url": "https://x.example"}), ("/api/skills/save", {"md": "x"})):
                self.assertEqual(self.req(path, body)[0], 403, path)
        finally:
            self.req("/api/role", {"role": "commander"})


if __name__ == "__main__":
    unittest.main()
