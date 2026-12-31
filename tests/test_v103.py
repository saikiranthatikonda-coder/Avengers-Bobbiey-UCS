"""v10.3 · Small spoken orders without a model, no agent talks unasked, the model library, the whole army in MISSION SWARM, and BUCS on the phone.
Nothing here touches a real window, a real model or the operator's files."""

import asyncio
import json
import os
import re
import sys
import types
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import acts                                                  # noqa: E402
import frontwin                                              # noqa: E402
import intents                                               # noqa: E402
import offlineai                                             # noqa: E402
import orders                                                # noqa: E402
import qr                                                    # noqa: E402
import swarm                                                 # noqa: E402
from harness import IsolatedServer                           # noqa: E402
from voice import VoiceLoop                                  # noqa: E402


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class SmallOrders(unittest.TestCase):
    """What the operator's log of 28 December showed: "close it" went to an AI model, which was not there."""

    def setUp(self):
        self.ctx = {}
        for p in (mock.patch.object(acts, "window_of", lambda n: {"hwnd": 7, "title": n, "app": n} if n in ("notepad", "chrome") else None),
                  mock.patch.object(acts.win_actions, "IS_MAC", False),
                  mock.patch.object(acts.win_actions, "close_window", lambda h, n: {"ok": True, "say": f"Closed {n}."})):
            p.start()
            self.addCleanup(p.stop)

    def say(self, s):
        r = acts.understand(self.ctx, s)
        if r and not r.get("do"):
            acts.note(self.ctx, r.get("action"))
        return r or {}

    def ui(self, s):
        return [(u.get("action") or u["type"], u.get("target")) for u in self.say(s).get("ui", [])]

    def test_it_is_what_was_opened_last(self):
        acts.note(self.ctx, {"name": "dashboard.open", "target": "agenda"})
        self.assertEqual(self.ui("Okay, close it."), [("close-section", "agenda")])
        self.assertEqual(self.ui("open it again"), [("dash-cmd", "agenda")])
        self.assertEqual(self.ui("make it full screen"), [("fullscreen", "agenda")])

    def test_the_camera_of_the_dashboard(self):
        self.assertEqual(self.ui("turn on the camera"), [("camera", None)])
        self.assertEqual(self.ui("close it"), [("camera", None)])
        self.assertEqual(self.say("turn off the camera")["say"], "Camera off.")

    def test_a_window_bucs_did_not_open_needs_a_yes(self):
        r = self.say("close notepad")
        self.assertEqual((r["say"], r.get("do")), ("Shall I close notepad?", None))
        self.assertEqual(self.say("yes")["do"]()["say"], "Closed notepad.")
        self.say("close chrome")
        self.assertEqual(self.say("no")["say"], "Okay, I leave it.")
        self.assertIsNone(self.ctx["acts_ask"])

    def test_a_yes_that_comes_late_does_nothing(self):
        self.say("close notepad")
        self.ctx["acts_ask"]["t"] -= acts.ASK_S + 1
        self.assertEqual(self.say("yes"), {})

    def test_a_weighty_button_needs_a_yes_and_an_approval_is_never_pressed(self):
        self.assertEqual(self.ui("press scan in the network section")[0][0], "press")
        self.assertNotIn("ui", self.say("press delete all"))
        self.assertTrue(self.say("yes")["ui"][0]["sure"])
        for s in ("press approve", "click allow", "press the accept button"):
            r = self.say(s)
            self.assertNotIn("ui", r, s)
            self.assertIn("your own click", r["say"], s)

    def test_a_sentence_that_only_begins_like_an_order_stays_a_question(self):
        for s in ("close the deal with Priya", "close friends of mine are coming", "press release about the launch", "refresh my memory about Rome", "back in 2019 what happened", "open question about physics", "hit songs of the nineties please", "tap water in my city is brown"):
            self.assertEqual(self.say(s), {}, s)

    def test_a_name_and_a_clear_order_need_no_hey(self):
        for s in ("Jarvis, open calendar.", "Jarvis, close it.", "Doom, open threats"):
            self.assertTrue(VoiceLoop._named_order(s), s)
        for s in ("Jarvis was funny in that film", "I told Jarvis, he is nice", "open calendar"):
            self.assertFalse(VoiceLoop._named_order(s), s)


class LooseWords(unittest.TestCase):
    def test_only_orders_from_the_fixed_lists(self):
        self.assertEqual(orders.sentence({"order": "close", "section": "map"}), "close the map")
        self.assertEqual(orders.sentence({"order": "close", "section": "it"}), "close it")
        for d in ({"order": "none", "section": "map"}, {"order": "format", "section": "disk"}, {}, {"order": "open", "section": "it"}):
            self.assertIsNone(orders.sentence(d), d)
        for o in orders.SAY:
            for s in [orders.ANY, *orders.SECTIONS]:
                line = orders.sentence({"order": o, "section": s})

    def test_questions_are_not_even_asked_about(self):
        for s in ("what is on my calendar", "how hot is it outside", "write a mail to Priya", "is the map open?", "ok"):
            self.assertFalse(orders.worth_asking(s), s)
        self.assertTrue(orders.worth_asking("get rid of that map thing"))

    def test_every_chosen_model_was_measured_and_is_in_the_library(self):
        have = {m["name"] for m in offlineai.CATALOG}
        for m, (right, wrong, ms) in orders.MEASURED.items():
            self.assertIn(m, have)
            self.assertTrue(right >= 28 and wrong <= 1 and ms < 2000, m)
        self.assertNotIn("qwen2.5:3b", orders.GOOD)           # its licence does not allow commercial use

    def test_nothing_is_loaded_just_to_understand_an_order(self):
        async def empty():
            return []
        llm = types.SimpleNamespace(base_url="http://127.0.0.1:1", running=empty)
        with mock.patch.object(orders.nethttp, "listening", mock.AsyncMock(return_value=True)), mock.patch.object(orders, "choose", mock.AsyncMock(side_effect=AssertionError)):
            self.assertIsNone(asyncio.run(orders.understand({"local_llm": llm}, "get rid of that map thing")))


class ModelLibrary(unittest.TestCase):
    def test_every_model_says_whose_it_is(self):
        self.assertGreaterEqual(len(offlineai.CATALOG), 25)
        for m in offlineai.CATALOG:
            self.assertTrue(m["maker"] and m["licence"] and m["size_gb"] > 0 and m["min_ram_gb"] > 0, m["name"])
        self.assertIn("Research", next(m for m in offlineai.CATALOG if m["name"] == "qwen2.5:3b")["licence"])

    def model(self, do, free, loaded=()):
        o, calls = offlineai.OfflineAI({}), []

        async def api(method, path, **kw):
            calls.append((method, path, kw.get("json")))
            return types.SimpleNamespace(status_code=200, json=lambda: {})
        o._api = api
        o.models = mock.AsyncMock(return_value=[{"name": "a:1b", "size_gb": 2.0}])
        o.loaded = mock.AsyncMock(return_value=list(loaded))
        o._say = mock.AsyncMock()
        with mock.patch.object(offlineai, "free_gb", lambda: free):
            return asyncio.run(o.model("a:1b", do)), calls

    def test_a_model_is_not_loaded_into_memory_that_is_not_there(self):
        r, calls = self.model("load", 1.2)
        self.assertFalse(r["ok"])
        self.assertIn("only 1.2 GB", r["error"])
        self.assertEqual(calls, [])

    def test_load_unload_remove(self):
        self.assertEqual(self.model("load", 9)[1][0][:2], ("POST", "/api/generate"))
        self.assertEqual(self.model("unload", 9)[1][0][2]["keep_alive"], 0)
        self.assertEqual(self.model("remove", 9)[1][0][:2], ("DELETE", "/api/delete"))
        self.assertFalse(self.model("format", 9)[0]["ok"])


class TheWholeArmy(unittest.TestCase):
    ALL = {"jarvis", "captain", "stark", "widow", "hawkeye", "hulk", "thor", "vision", "doom", "bob"}

    def test_all_ten_take_part_and_you_choose(self):
        self.assertEqual(set(swarm.SPECIALISTS), self.ALL)
        self.assertEqual(set(swarm.SHORT), self.ALL)
        self.assertEqual({p["agent"] for p in swarm.plan("hello", self.ALL)}, self.ALL)
        self.assertEqual([p["agent"] for p in swarm.plan("what is the weather", ["doom", "nobody"])], ["doom"])
        self.assertGreaterEqual(len(swarm.plan("hello")), 3)

    def test_the_page_has_names_and_one_face(self):
        js = read("static/swarm.js")
        for n in ("JARVIS", "CAPTAIN", "STARK", "HULK", "THOR", "BLACK WIDOW", "HAWKEYE", "DOOM", "BOB", "VISION"):
            self.assertIn(f'"{n}"', js)
        self.assertNotIn("BucsOrb.mount(", js)                # names only: SIDEKICK is the one face
        at = {k: (float(x), float(y)) for k, x, y in re.findall(r"(\w+): \[([\d.]+), ([\d.]+)\]", re.search(r"const AT = \{(.*?)\};", js, re.S)[1])}
        self.assertEqual({(100 - x, y) for x, y in at.values()}, set(at.values()))             # a mirror image, left and right
        self.assertNotIn("Math.random", js)


class TheQrCode(unittest.TestCase):
    def test_the_example_of_the_standard(self):
        self.assertEqual(qr.reed_solomon([32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17], 10), [196, 35, 39, 119, 235, 215, 231, 226, 93, 23])

    def test_the_shape(self):
        big = [[1] * 7, [1, 0, 0, 0, 0, 0, 1], [1, 0, 1, 1, 1, 0, 1], [1, 0, 1, 1, 1, 0, 1], [1, 0, 1, 1, 1, 0, 1], [1, 0, 0, 0, 0, 0, 1], [1] * 7]
        for n in (12, 40, 90, 213):
            m = qr.matrix("x" * n)
            self.assertEqual((len(m) - 17) % 4, 0)
            for r, c in ((0, 0), (0, len(m) - 7), (len(m) - 7, 0)):
                self.assertEqual([row[c:c + 7] for row in m[r:r + 7]], big)
        self.assertRaises(ValueError, qr.matrix, "x" * 214)


class LettersTaken(unittest.TestCase):
    """frontwin.taken: nothing is sent ahead of a program."""

    def run_with(self, left, marks=True, ms=4000):
        calls = []

        class U:
            def InvalidateRect(self, h, r, e):
                assert h, "without a window this would repaint the whole desktop"
                calls.append("mark")

            def GetUpdateRect(self, h, r, e):
                if not marks:
                    return False
                left[0] -= 1
                return left[0] > 0
        with mock.patch.object(frontwin, "WIN", True), mock.patch.object(frontwin, "u", U(), create=True), mock.patch.object(frontwin, "calm", lambda h, ms=0: calls.append("calm") or True), \
                mock.patch.object(frontwin, "wt", types.SimpleNamespace(RECT=lambda *a: a), create=True), mock.patch.object(frontwin, "ctypes", types.SimpleNamespace(byref=lambda x: x), create=True):
            return frontwin.taken(5, 2, ms), calls

    def test_it_waits_until_the_window_was_painted(self):
        self.assertEqual(self.run_with([30]), (True, ["mark"]))

    def test_a_window_that_cannot_show_it_gets_the_old_pace(self):
        self.assertEqual(self.run_with([0], marks=False)[1], ["mark"] * 5 + ["calm"])

    def test_a_program_that_hangs_ends_the_wait(self):
        self.assertEqual(self.run_with([10 ** 9], ms=40)[1], ["mark", "calm"])

    def test_no_window(self):
        with mock.patch.object(frontwin, "WIN", True):
            self.assertFalse(frontwin.taken(0))


class NobodyTalksUnasked(unittest.TestCase):
    def test_no_round_of_reports(self):
        s = read("routines.py")
        self.assertIn('for key, delay_s in SPEECH_ROTATION if os.getenv("BUCS_AGENT_REPORTS") == "1" else ():', s)


class TheName(unittest.TestCase):
    def test_the_new_name_everywhere(self):
        for f in ("README.md", "FEATURES.md", "docs/index.html", "docs/assets/bucs-site.js", "static/index.html", "static/connection.js", "static/nexus.js", "intents.py", "dashboard_context.py"):
            s = read(f)
            self.assertNotRegex(s, r"(?i)human × ai", f)
        for f in ("README.md", "docs/index.html", "static/connection.js"):
            self.assertRegex(read(f), r"(?i)homosapien ×", f)
        self.assertNotRegex(read("docs/index.html"), r"(?i)qubit")
        self.assertIn('id="pocket"', read("docs/index.html"))


class OnThePhone(unittest.TestCase):
    """A phone's rights, asked from outside. The way in is the one of `tailscale serve`: from this computer, with the visitor's address in a header."""

    @classmethod
    def setUpClass(cls):
        cls.s = IsolatedServer(owner=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def ask(self, who, path, body=None, scheme="https"):
        jar, out = who
        head = {"content-type": "application/json", **({"X-Forwarded-For": "100.101.102.103", "X-Forwarded-Proto": scheme} if out else {})}
        if jar:
            head["Cookie"] = "; ".join(f"{k}={v}" for k, v in jar.items())
        q = urllib.request.Request(self.s.base + path, data=None if body is None else json.dumps(body).encode(), headers=head)

        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        try:
            r = urllib.request.build_opener(Stay).open(q, timeout=20)
        except urllib.error.HTTPError as e:
            r = e
        for c in r.headers.get_all("set-cookie") or []:
            k, v = c.split(";")[0].split("=", 1)
            jar[k] = v
        t = r.read().decode("utf-8", "replace")
        return r.status, json.loads(t) if t[:1] == "{" else t

    def test_a_first_visit_opens_nothing(self):
        pc, ph = ({}, False), ({}, True)
        self.assertEqual(self.ask(ph, "/api/mobile")[0], 403)                      # no password on the PC: nothing opens
        self.assertTrue(self.ask(pc, "/api/auth/password", {"password": "test-" + os.urandom(6).hex()})[1]["ok"])
        self.assertEqual(self.ask(ph, "/api/mobile")[0], 401)
        self.assertIn(self.ask(ph, "/m")[0], (302, 307))
        for u in ("/sw.js", "/static/bucs.webmanifest", "/static/icons/bucs-192.png"):
            self.assertEqual(self.ask(ph, u)[0], 200, u)
        self.assertFalse(self.ask(ph, "/api/auth/password", {"password": "from-outside-1"})[1].get("ok"))

    def test_control_needs_the_pc_and_an_encrypted_way(self):
        pc, ph, pw = ({}, False), ({}, True), "test-" + os.urandom(6).hex()
        self.ask(pc, "/api/auth/password", {"password": pw})
        self.assertTrue(self.ask(ph, "/api/auth/login", {"password": pw})[1]["ok"])
        me = self.ask(ph, "/api/mobile")[1]
        self.assertEqual((me["host"], me["hands"], "phones" in me, "links" in me), (False, False, False, False))
        self.assertFalse(self.ask(ph, "/api/connection")[1]["full"])
        for u, b in (("/api/computeruse/task", {"task": "x"}), ("/api/sidekick/decide", {"id": "x", "yes": True}), ("/api/mobile/decide", {"id": "x", "allow": "control"}), ("/api/mobile/forget", {"id": "x"})):
            c, d = self.ask(ph, u, b)
            self.assertTrue(c == 403 or d.get("ok") is False, u)
        q = self.ask(ph, "/api/mobile/ask", {"name": "Test phone"})[1]
        w = self.ask(pc, "/api/mobile")[1]["waiting"]
        self.assertEqual([(x["code"], "key" in x) for x in w], [(q["code"], False)])
        self.assertFalse(self.ask(ph, "/api/mobile/claim", {"id": q["id"], "key": "0" * 48})[1]["ok"])
        self.assertTrue(self.ask(ph, "/api/mobile/claim", {"id": q["id"], "key": q["key"]})[1]["waiting"])
        self.assertTrue(self.ask(pc, "/api/mobile/decide", {"id": q["id"], "allow": "control"})[1]["ok"])
        self.assertTrue(self.ask(ph, "/api/mobile/claim", {"id": q["id"], "key": q["key"]})[1]["control"])
        self.assertFalse(self.ask(ph, "/api/mobile/claim", {"id": q["id"], "key": q["key"]})[1]["ok"])       # once
        ph[0].pop("bucs_session")                                                  # the pass alone is enough now
        self.assertTrue(self.ask(ph, "/api/mobile")[1]["hands"])
        self.assertTrue(self.ask(ph, "/api/connection")[1]["full"])
        self.assertFalse(self.ask(ph, "/api/mobile", scheme="http")[1]["hands"])   # the same phone over an open Wi-Fi address
        self.assertEqual(self.ask(ph, "/api/sidekick/decide", {"id": "x", "yes": True}, scheme="http")[0], 403)
        self.assertEqual(self.ask(ph, "/api/sidekick/decide", {"id": "x", "yes": True})[1]["error"], "nothing is waiting")
        for u, b in (("/api/auth/password", {"password": "abcdefgh1"}), ("/api/auth/token", {}), ("/api/mobile/decide", {"id": "x", "allow": "control"}), ("/api/sidekick/open", {})):
            c, d = self.ask(ph, u, b)
            self.assertTrue(c == 403 or d.get("ok") is False, u)
        p = self.ask(pc, "/api/mobile")[1]["phones"]
        self.assertTrue(self.ask(pc, "/api/mobile/forget", {"id": p[0]["id"]})[1]["ok"])
        self.assertEqual(self.ask(ph, "/api/mobile")[0], 401)

    def test_one_agent_says_what_it_knows(self):
        c, d = self.ask(({}, False), "/api/swarm/facts/hulk")
        self.assertTrue(d["ok"] and d["facts"], d)
        self.assertEqual(self.ask(({}, False), "/api/swarm/facts/loki")[0], 404)

    def test_the_shell_keeps_no_data(self):
        s = read("static/sw.js")
        self.assertNotIn("/api", s.split("\n", 1)[1])
        self.assertEqual(re.findall(r"SHELL = \[(.*?)\]", s), ['"/static/icons/bucs-192.png"'])


class FreeInTheCloud(unittest.TestCase):
    """Today's free models: read live, used only with the operator's own key, never a name that is not on the list."""

    def engine(self, key):
        import types
        import offlineai
        self.calls = []
        prov = types.SimpleNamespace(active="auto", custom=[{"id": "openrouter", "api_key": key, "model": "old/one"}] if key else [],
                                     upsert=lambda *a, **k: self.calls.append((a, k)) or {"ok": True}, set_active=lambda p: self.calls.append(p) or {"ok": True})
        e = offlineai.OfflineAI({"providers": prov})
        e.cloud.update(t=e.now(), models=[{"id": "maker/good:free"}])
        return e

    def test_only_what_is_on_the_list_and_only_with_a_key(self):
        e = self.engine("")
        r = asyncio.run(e.connect("openrouter", "maker/good:free"))
        self.assertEqual((r["ok"], r["need_key"], self.calls), (False, True, []))
        e = self.engine("test-key")
        self.assertFalse(asyncio.run(e.connect("openrouter", "maker/paid"))["ok"])
        self.assertEqual(self.calls, [])
        self.assertTrue(asyncio.run(e.connect("openrouter", "maker/good:free"))["ok"])
        self.assertEqual(self.calls[1], "openrouter")
        self.assertNotIn("test-key", str(self.calls) + str(asyncio.run(e.cloud_free())))       # the key is neither passed on nor shown


class WholeArmy(unittest.TestCase):
    def test_the_page_knows_all_ten_before_any_data_arrives(self):
        """WHOLE ARMY pressed in the first second was sent as "nobody chosen", and JARVIS picked three."""
        import re
        import swarm
        js = (ROOT / "static" / "swarm.js").read_text(encoding="utf-8")
        at = re.search(r"const AT = \{(.*?)\};", js, re.S)[1]
        self.assertEqual(set(re.findall(r"(\w+): \[", at)), set(swarm.SPECIALISTS))
        self.assertEqual(len(swarm.SPECIALISTS), 10)
        self.assertIn('t.dataset.team === "all" ? Object.keys(AT) : []', js)
        self.assertEqual(len(swarm.plan("anything", list(swarm.SPECIALISTS))), 10)


class SidekickMoods(unittest.TestCase):
    """The popup's feelings, sounds and menu, without a window."""

    def setUp(self):
        import sidekick_mood
        self.m, self.mood = sidekick_mood, sidekick_mood.Mood(0.0)

    def go(self, path, view=None, held=False, t0=0.0, dt=1 / 60):
        """The pointer along these points, one a frame. → every mood it had"""
        seen = []
        for i, (x, y) in enumerate(path):
            seen.append(self.mood.feel(t0 + i * dt, dt, x, y, 38, held, view or {"voice": "idle"}))
        return seen

    def stroke(self, step, frames):
        out, x, way = [], 0, 1
        for _ in range(frames):
            x += way * step
            if abs(x) > 26:
                way = -way
            out.append((x, 0))
        return out

    def test_a_right_click_on_a_mac_is_never_missed_and_never_counted_twice(self):
        import types
        from unittest import mock
        import sidekick_app as sk
        n = [7]
        c = sk.MacClicks(lambda: n[0])
        self.assertFalse(c.new())                            # clicks from before SIDEKICK opened do not count
        n[0] += 1
        self.assertEqual([c.new(), c.new()], [True, False])
        app = sk.App.__new__(sk.App)
        app.ui, app.mood, app.press = {"page": ""}, self.mood, (1, 1)
        with mock.patch.object(sk.sys, "platform", "darwin"):
            app.down(types.SimpleNamespace(state=4, x_root=0, y_root=0))             # Control and a click
        self.assertEqual((app.ui["page"], app.press), ("ASK", None))
        app.flip()                                           # the same click, reported a second way (macOS does, once the window has been used)
        self.assertEqual(app.ui["page"], "ASK")
        app.flipped -= 1
        app.flip()
        self.assertEqual(app.ui["page"], "")

    def test_a_throw_counts_on_a_slow_computer_too_and_a_hand_at_rest_does_not_throw(self):
        import types
        from unittest import mock
        import sidekick_app as sk

        def throw(steps, rest, pace=0.017):
            """steps: (seconds since the last event, how far to the right). → does it fly?"""
            app, at = sk.App.__new__(sk.App), [100.0]
            app.ui, app.mood, app.focused, app.label = {"down": "", "right": True, "up": True, "poke": 9}, self.mood, False, True
            app.view, app.at, app.paint, app.pace = {}, (500, 500), types.SimpleNamespace(p=lambda v: v), pace
            app.at_point, app.settle = lambda x, y: "orb", lambda rest=True: None
            ev = lambda x: types.SimpleNamespace(state=0, x_root=x, y_root=300)
            with mock.patch.object(sk.time, "time", lambda: at[0]):
                x = 500
                app.down(ev(x))
                for dt, dx in steps:
                    at[0], x = at[0] + dt, x + dx
                    app.drag(ev(x))
                at[0] += rest
                app.up(ev(x))
            return app.fly is not None
        self.assertTrue(throw([(0.012, 26)] * 8, 0.0))
        self.assertTrue(throw([(0.1, 182)], 0.0))            # the whole movement in one piece
        self.assertTrue(throw([(0.1, 182)], 0.12, pace=0.06))         # and the release a picture later
        self.assertFalse(throw([(0.012, 26)] * 8, 0.12))     # moved quickly, then held still
        self.assertFalse(throw([(0.012, 26)] * 8, 0.3, pace=0.06))
        self.assertFalse(throw([(0.02, 2)] * 40, 0.0))       # carried slowly
        self.assertFalse(throw([(2.0, 60)], 0.0))            # held for long, then moved a little

    def test_a_stroking_hand_is_loved_and_a_quick_one_tickles(self):
        self.assertIn("love", self.go(self.stroke(4, 90)))
        self.assertIn("purr", self.mood.heard)
        self.assertGreater(self.mood.blush, 0.5)
        self.setUp()
        self.assertIn("giggle", self.go(self.stroke(30, 60)))
        self.setUp()
        self.assertNotIn("love", self.go([(x - 300, 0) for x in range(0, 600, 12)]))               # passing by is no stroke

    def test_it_falls_asleep_and_wakes(self):
        still = lambda a, b: self.go([(400, 0)] * int((b - a) / 0.5), t0=a, dt=0.5)
        self.assertEqual(set(still(0, 80)), {""})
        later = still(80, 200)
        self.assertEqual([m for i, m in enumerate(later) if i == 0 or later[i - 1] != m], ["", "yawn", "sleepy", "asleep"])
        self.assertEqual(self.go([(390, 0), (380, 0)], t0=201)[-1], "")                             # the pointer moves: awake
        self.mood.nap(300.0)
        self.assertEqual(self.go([(200 + i, 0) for i in range(30)], t0=300.1)[-1], "nap")           # a wanted nap lasts
        self.assertEqual(self.go([(0, 0)], {"voice": "listening"}, t0=302)[-1], "")                 # until there is something to do

    def test_it_feels_what_bucs_does(self):
        for before, after, mood, sound in (({"computer": {"status": "acting"}}, {"computer": {"status": "done"}}, "proud", "tada"),
                                           ({"computer": {"status": "acting"}}, {"computer": {"status": "failed"}}, "sad", "uhoh"),
                                           ({}, {"pending": {"id": "1"}}, "surprised", "ask"), ({}, {"lost": True}, "sad", "uhoh")):
            self.setUp()
            self.go([(300, 0)], before)
            self.assertEqual(self.go([(300, 0)], after, t0=0.1), [mood])
            self.assertEqual(self.mood.heard, [sound])
            self.go([(300, 0)], after, t0=0.2)
            self.assertEqual(self.mood.heard, [sound])                                               # said once

    def test_sounds_are_short_quiet_and_never_in_your_sentence(self):
        import struct
        c = self.m.Chirps(folder="unused")
        for name in self.m.SOUNDS:
            b = self.m.tone(name)
            v = struct.unpack(f"<{len(b) // 2}h", b)
            self.assertLess(len(v) / self.m.RATE, 1.0, name)
            self.assertLess(max(map(abs, v)), 32767 * 0.2, name)
            self.assertLess(max(abs(v[0]), abs(v[-1])), 400, name)                                   # no click at the ends
        for v, may in (({"voice": "idle"}, True), ({"voice": "listening"}, False), ({"voice": "waiting"}, False), ({"voice": "speaking"}, False), ({"voice": "idle", "muted": True}, False)):
            self.assertEqual(c.may(v), may, v)
        c.on = False
        self.assertFalse(c.may({"voice": "idle"}))

    def test_every_face_and_every_page_draws(self):
        import sidekick_app as a
        p, base = a.Painter(1.0), {"t": 1.0, "level": 0, "wave": [0] * 26, "gaze": (0.1, 0), "open": 1.0, "tray": True, "fade": 1.0, "hover": "", "right": True, "up": True}
        usual = p.orb({"voice": "idle"}, base).tobytes()
        faces = {m: p.orb({"voice": "idle"}, {**base, "mood": m, "mt": 0.5}).tobytes() for m in a.FACES}
        self.assertNotIn(usual, faces.values())
        self.assertGreaterEqual(len(set(faces.values())), len(faces) - 1)                             # nap and sleep are the same face
        for page in a.PAGES:
            for up in (True, False):
                im, box, hits, _c = p.frame({"voice": "idle", "now": {"cpu": 12}}, {**base, "up": up, "page": page, "flags": ("sounds",)})
                self.assertTrue(0 <= box[0] and 0 <= box[1] and box[2] <= im.width and box[3] <= im.height, box)
                n = sum(1 for h in hits if h[4].startswith(("tile:", "army:")))
                self.assertEqual(n, len(a.AGENTS) if page == "ARMY" else len(a.PAGES[page]))
                self.assertTrue(all(0 <= h[0] < h[2] <= im.width and 0 <= h[1] < h[3] <= im.height for h in hits))
        ask = {"id": "1", "kind": "approval", "text": "Send it?"}
        names = [h[4] for h in p.frame({"voice": "idle", "pending": ask}, {**base, "page": "PLAY"})[2]]
        self.assertIn("yes", names)
        self.assertFalse([n for n in names if n.startswith("tile:")])                                 # a question comes before the menu

    def test_a_tile_says_a_sentence_bucs_understands(self):
        """The menu has no way of its own into the PC: it speaks like you do."""
        import sidekick_app as a
        said, w = [], a.App.__new__(a.App)
        w.view, w.menu_t, w.mood, w.ui = {}, 0.0, self.mood, {"page": "DO", "to": "", "flags": ()}
        w.post = lambda path, body=None: said.append((path, (body or {}).get("text")))
        for page in ("ASK", "DO", "GO", "NOW"):
            for i in range(len(a.PAGES[page])):
                w.act(f"tile:{page}.{i}")
        self.assertEqual({p for p, _ in said}, {"say"})
        for _p, text in said[8:]:
            r = asyncio.run(intents.match({}, text)) if text not in ("how is my network?",) else {"intent": "network"}
            self.assertIsNotNone(r, text)
        before = len(said)
        for i, (ic, _l, say) in enumerate(a.PAGES["PLAY"]):
            self.assertEqual(say, "", ic)
        w.fun("hug")
        w.fun("dance")
        self.assertEqual(len(said), before)                                                           # play stays play

    def test_it_never_follows_the_pointer_of_a_working_agent(self):
        import sidekick_app as a
        w = a.App.__new__(a.App)
        w.paint, w.mood, w.press, w.fly, w.focused, w.typed, w.at = a.Painter(1.0), self.mood, None, None, False, 0.0, (100.0, 100.0)
        w.ui = {"flags": ("follow",), "page": "", "shift": (0, 0), "mood": "", "mt": 0, "blush": 0, "turn": 0, "pull": (0, 0)}
        w.settle = lambda rest=True: None
        w.hold, w.drift, w.pin, w.rect = 0.0, False, False, None
        w.chirps = type("Quiet", (), {"play": lambda *_a: None})()
        w.view = {"voice": "idle", "computer": {"status": "acting"}}
        for i in range(30):
            w.feel(i / 60, 1 / 60, 900, 100)
        self.assertEqual(w.at, (100.0, 100.0))
        w.view = {"voice": "idle"}
        for i in range(30, 400):
            w.feel(i / 60, 1 / 60, 900, 100)
        self.assertTrue(750 < w.at[0] < 790, w.at)                                                    # beside the pointer, not under it


if __name__ == "__main__":
    unittest.main()
