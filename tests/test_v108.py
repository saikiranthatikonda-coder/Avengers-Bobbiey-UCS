"""v10.8: all devices as one system (together.py), and things that go from one to the other (tray.py). Everything here works on made-up devices and temporary folders."""
import asyncio
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import devices  # noqa: E402
import fleet  # noqa: E402
import phonecard  # noqa: E402
import rights  # noqa: E402
import together  # noqa: E402
import tray  # noqa: E402

PEERS = {"ok": True, "peers": [
    {"id": "n1", "name": "office", "kind": "computer", "os": "windows", "online": True, "ips": ["100.64.0.9"]},
    {"id": "n2", "name": "blue-phone", "kind": "phone", "os": "android", "online": True, "ips": ["100.64.0.7", "fd7a::7"]},
    {"id": "n3", "name": "attic", "kind": "computer", "os": "linux", "online": False, "ips": ["100.64.0.11"]}]}


class World:
    def __init__(self, test, peers=PEERS):
        self.dir = Path(tempfile.mkdtemp())
        test.addCleanup(__import__("shutil").rmtree, self.dir, True)
        fl, cards = fleet.Fleet(local_id="me"), phonecard.Cards()
        fl.ingest({"node_id": "me", "name": "DESK", "cpu": 12, "mem": 40, "disk": 45, "platform": "Windows 11", "ollama": {"available": True, "models": ["llama3.2:3b"]}, "ip": "127.0.0.1"})
        fl.ingest({"node_id": "b", "name": "OFFICE", "cpu": 70, "mem": 60, "disk": 93, "platform": "Windows 10", "power": {"present": True, "percent": 64, "plugged": True}, "ip": "100.64.0.9", "ts": 5})
        self.phones = [{"id": "p1", "name": "Blue phone", "control": True, "seen_min": 0}, {"id": "p2", "name": "Tablet", "control": False, "seen_min": 300}]
        cards.line("p1", True)
        cards.beat("p1", 12, False, "Wi-Fi", True, "10.8.0", 88, 51)
        self.auth = mock.Mock(phone_list=lambda: self.phones)
        self.sent = []

        async def cast(m):
            self.sent.append(m)
        self.st = {"fleet": fl, "phone_cards": cards, "talk_ctx": {"auth": self.auth}, "hub": mock.Mock(broadcast=cast)}
        self.t = self.st["together"] = together.Together(self.st, self.dir / "together.json")
        self.t.tail, self.t.tail_ts = peers, time.time() + 1e6
        self.t.where["p1"] = "100.64.0.7"
        for name, v in (("_devices", {}), ("_discovery", {"items": [{"host": "192.168.1.77", "name": ""}]})):
            x = mock.patch.object(devices, name, v)
            x.start()
            test.addCleanup(x.stop)


class Machines(unittest.TestCase):
    def setUp(self):
        self.w = World(self)

    def test_each_machine_is_there_once(self):
        ms, ask = self.w.t.machines()
        self.assertEqual([m["name"] for m in ms], ["DESK", "OFFICE", "attic", "Blue phone", "Tablet"])
        self.assertEqual(ms[1]["parts"], ["fleet", "tailscale"])                    # the same Tailscale address
        self.assertEqual(ms[3]["parts"], ["phone", "tailscale"])
        self.assertEqual(ask, [])
        self.assertEqual((ms[4]["state"], ms[4]["battery"], ms[1]["state"]), ("away", None, "on"))      # a wrong clock on the node changes nothing

    def test_the_same_name_is_a_question_and_the_answer_is_kept(self):
        self.w.st["fleet"].ingest({"node_id": "c", "name": "Attic", "ip": "192.168.1.5"})
        ms, ask = self.w.t.machines()
        self.assertEqual((len(ms), len(ask)), (6, 1))
        self.assertTrue(self.w.t.answer(ask[0]["a"], ask[0]["b"], False)["ok"])
        self.assertEqual((len(self.w.t.machines()[0]), self.w.t.machines()[1]), (6, []))
        self.assertTrue(self.w.t.answer(ask[0]["a"], ask[0]["b"], True)["ok"])
        self.assertEqual(len(self.w.t.machines()[0]), 5)
        again = together.Together(self.w.st, self.w.dir / "together.json")
        again.tail, again.tail_ts = PEERS, time.time() + 1e6
        self.assertEqual(len(again.machines()[0]), 5)
        self.assertNotRegex((self.w.dir / "together.json").read_text(), r"\d+\.\d+\.\d+")

    def test_no_address_leaves(self):
        for full in (True, False):
            s = json.dumps(self.w.t.public(full))
            self.assertNotRegex(s, r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d|fd7a|192\.168")
            self.assertEqual(json.loads(s)["found"], 1)

    def test_a_guest_sees_no_names_and_figures_of_phones(self):
        d = self.w.t.public(False)
        phones = [x for x in d["devices"] if x["kind"] == "phone"]
        self.assertEqual([(x["name"], x["battery"], x["can"], x["id"]) for x in phones], [("a phone", None, [], "phone:1"), ("phone 2", None, [], "phone:2")])
        self.assertNotIn("Tablet", json.dumps(d))
        self.assertNotIn("p1", json.dumps(d))

    def test_what_needs_a_look(self):
        d = {x["name"]: x for x in self.w.t.public(True)["devices"]}
        self.assertEqual((d["Blue phone"]["look"], d["OFFICE"]["look"], d["DESK"]["look"], d["attic"]["look"]), (["battery low"], ["disk nearly full"], [], []))

    def test_every_button_leads_somewhere(self):
        import intents
        src = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        for x in self.w.t.public(True)["devices"]:
            for c in x["can"]:
                if "say" in c:
                    r = asyncio.run(intents._match({"rbac": {"role": "commander"}}, c["say"]))
                    self.assertTrue(r, c)
                else:
                    self.assertIn(c["do"], ("ring", "hush", "send", "go"))
                    if c["do"] == "go":
                        self.assertIn(f"{c['id']}: \"#", src)

    def test_without_tailscale_and_phones_it_still_works(self):
        w = World(self, {})
        w.phones.clear()
        self.assertEqual([m["name"] for m in w.t.machines()[0]], ["DESK", "OFFICE"])


ASKS = {
    "which of my devices is low on battery?": "battery", "which device has the lowest battery": "battery", "what phone needs charging": "battery", "which device needs to be charged": "battery",
    "how is the battery of all my devices": "batteries", "what are the battery levels of my devices": "batteries",
    "which computer has the most free space?": "space", "which laptop has the least storage left": "space", "what device has the most space": "space",
    "is the disk of any computer nearly full?": "full", "which computers are almost full": "full",
    "which computer is the busiest right now": "load", "which pc is idle": "load",
    "what is offline?": "off", "which devices are offline": "off", "which of my computers is not connected": "off", "is any device offline?": "off",
    "which devices are online?": "on", "which devices are in the mesh?": "on", "how many devices do i have": "on", "which phones are connected now": "on",
    "where does llama run?": "model", "which computer runs qwen2.5": "model",
    "how are all my devices?": "all", "how are my computers?": "all", "status of all my devices": "all", "Jarvis, how are my devices doing": "all"}
NOT = ["which phone should i buy?", "is the battery industry growing?", "which device was used in the study?", "what is offline first design", "which laptop is best for students", "how are you", "how is my phone's battery",
       "which computer has the most ram in 2026", "where does the llama live", "what are my tasks", "which countries are offline", "how are my parents", "turn off all devices", "which devices support matter", "is my computer slow",
       "how are computers made", "what computer did turing use", "which phone is on the way", "how many devices does apple sell", "what phones are popular in india", "show me my devices", "which device is my alarm on"]


class Asked(unittest.TestCase):
    def test_the_sentences(self):
        for q, what in ASKS.items():
            self.assertEqual((together.understand(q) or {}).get("what"), what, q)
        for q in NOT:
            self.assertIsNone(together.understand(q), q)

    def test_the_answers(self):
        ms = World(self).t.machines()[0]

        def say(q, xs=ms):
            return together.tell(together.understand(q), xs)["say"]
        self.assertEqual(say("which of my devices is low on battery?"), "Blue phone has the lowest: 12 percent. Tablet has not told me.")
        self.assertEqual(say("which computer has the most free space?"), "DESK: 55 percent of its disk is free. I compared 2 computers.")
        self.assertEqual(say("which computer has the least free space?"), "OFFICE: 7 percent of its disk is free. I compared 2 computers.")
        self.assertEqual(say("which computers are almost full"), "OFFICE is 93 percent full.")
        self.assertEqual(say("which computer is the busiest right now"), "OFFICE: its processor is at 70 percent.")
        self.assertEqual(say("which pc is idle"), "DESK: its processor is at 12 percent.")
        self.assertEqual(say("where does llama run?"), "Llama is on DESK.")
        self.assertIn("Tablet (5 hours ago) is not connected now.", say("which devices are offline"))
        self.assertIn("3 of 5 devices are connected.", say("how are all my devices?"))
        self.assertIn("Blue phone is low on battery with 12 percent", say("how are all my devices?"))
        self.assertEqual(say("which phones are connected now", []), "I know no phone yet.")
        hidden = " ".join(say(q, together.veiled(ms)) for q in ASKS)
        self.assertNotIn("Blue", hidden)
        self.assertNotIn("12 percent and", hidden)

    def test_it_is_answered_without_any_ai(self):
        import intents
        w = World(self)
        r = asyncio.run(intents.match(w.st, "which of my devices is low on battery?"))
        self.assertEqual((r["intent"], r["say"][:10]), ("devices", "Blue phone"))


class Tasks(unittest.TestCase):
    def state(self):
        from realtime import Command
        now = time.time()
        a, b = Command(text="summarise the news", dev=("p1", "Blue phone")), Command(text="what is new")
        old = Command(text="how is my computer", dev=("p1", "Blue phone"))
        old.stage, old.reply = "done", "Fine."
        gone = []

        async def cancel(i, reason=""):
            gone.append(i)
            return 1
        cu = mock.Mock(task={"id": "t1", "task": "tidy the desktop", "started": now, "ended": None, "steps": [], "reasoning": "", "n": 2, "max_steps": 20, "dev": ("p1", "Blue phone"), "hands": None}, ctl=None)
        cu.status.return_value, cu.control.return_value = "running", {"ok": True}
        return {"engine": mock.Mock(active={a.id: a, b.id: b}, recent=[old], cancel=cancel), "computeruse": cu, "swarm": mock.Mock(busy=False, runs=[]), "agentos": None}, a, b, gone

    def test_one_list_with_who_started_it(self):
        st, a, b, _ = self.state()
        d = together.tasks(st, "pc", True)
        self.assertEqual({r["id"]: r["from"]["name"] for r in d["running"]}, {"cu:t1": "Blue phone", a.id: "Blue phone", b.id: "THIS PC"})
        self.assertEqual([(x["title"], x["ok"]) for x in d["done"]], [("how is my computer", True)])
        g = together.tasks(st, "p2", False)
        self.assertEqual((g["running"], g["waiting"], g["done"], g["others"]), ([], [], [], 3))
        self.assertNotIn("desktop", json.dumps(g))

    def test_stop_means_this_one(self):
        st, a, b, gone = self.state()
        self.assertFalse(asyncio.run(together.stop(st, "cu:old"))["ok"])
        self.assertFalse(st["computeruse"].control.called)
        self.assertTrue(asyncio.run(together.stop(st, "cu:t1"))["ok"])
        self.assertTrue(asyncio.run(together.stop(st, a.id))["ok"])
        self.assertEqual(gone, [a.id])
        self.assertFalse(asyncio.run(together.stop(st, "nothing"))["ok"])

    def test_autopilot_never_covers_another_device(self):
        import autopilot
        st = {}
        autopilot.switch(st, "time")
        self.assertTrue(autopilot.skips(st, "send", "send it", "chat"))
        t = rights.ORIGIN.set(("p1", "Blue phone", True))
        try:
            self.assertFalse(autopilot.skips(st, "send", "send it", "chat"))
            self.assertFalse(autopilot.skips(st, "send", "send it", ""))
        finally:
            rights.ORIGIN.reset(t)


class Far(unittest.TestCase):
    def test_the_list_for_the_phone(self):
        got = together.buttons([{"name": n, "kind": k} for n, k in (("SATELLITE", "button"), ("ASK", "button"), ("satellite", "button"), ("LAYERS ⓘ", "switch"), ("NYC 08:42 LA 05:42 LON 13:42", "button"), ("↻", "button"), ("RAIN SOON?", "button"),
                                                                             ("GLOBAL ACTIVITY MAP · LIVE PLANETARY OVERVIEW", "button"), ("Goal", "field"), ("x y", "picture"))])
        self.assertEqual([(x["label"], x["name"]) for x in got], [("SATELLITE", "SATELLITE"), ("LAYERS", "LAYERS ⓘ"), ("RAIN SOON?", "RAIN SOON?"), ("Goal", "Goal")])

    def test_no_order_from_far_for_keys_and_rights(self):
        import dashhands
        t = rights.ORIGIN.set(("p1", "Blue phone", True))
        try:
            h = dashhands.Hands({"hub": mock.Mock(subscribers=[1])})
            for sec, name in (("mobile", "RING IT"), ("connections", "SAVE"), ("models", "SAVE API KEY"), ("system", "UPDATE NOW"), ("core", "AUTOPILOT 30 MIN"), ("network", "Pair a node")):
                self.assertEqual(asyncio.run(h.ask("press", sec, name))["error"], dashhands.AT_PC, (sec, name))
        finally:
            rights.ORIGIN.reset(t)

    def test_the_phones_own_page_never_takes_the_job(self):
        import dashhands

        async def go():
            h = dashhands.Hands({})
            loop = asyncio.get_running_loop()
            for far in (True, False):
                h.jobs["j"] = {"taken": loop.create_future(), "done": loop.create_future(), "far": far}
                yield h.claim("j", False), h.claim("j", True)

        async def all_():
            return [x async for x in go()]
        self.assertEqual(asyncio.run(all_()), [(False, True), (True, False)])


class AfterTheReview(unittest.TestCase):
    """29 Dec 2026: 36 findings of the review before the release. One line per way that was open."""
    def phone(self, full=True):
        t = rights.ORIGIN.set(("p1", "Blue phone", full))
        self.addCleanup(rights.ORIGIN.reset, t)

    def test_a_tool_call_of_the_cli_belongs_to_the_device_that_asked(self):
        import autopilot
        import talk
        seen, st = {}, {}
        autopilot.get(st).update(mode="always", until=time.time() + 99)
        self.assertTrue(autopilot.skips(st, "button", "press x", "voice"))                # at the PC itself it does skip

        async def go(host):
            cmd = mock.Mock(dev=("p1", "Blue phone"), host=host, id="c1")
            t = mock.Mock(cmd=cmd, host=host, asked=True, state={}, used=[])
            await talk.call(t, "bucs_command", {"command": "lock the computer"})
            seen[host] = (rights.ORIGIN.get(), rights.guest(), rights.asker() is cmd, bool(autopilot.skips(st, "button", "press x", "voice")))
        for host in (True, False):
            asyncio.run(go(host))
        self.assertEqual(seen, {True: (("p1", "Blue phone", True), False, True, False), False: (("p1", "Blue phone", False), True, True, False)})

    def test_what_the_page_sends_for_a_phone_is_the_phones_order(self):
        import dashhands
        self.phone()
        sent = []

        async def cast(m):
            sent.append(m)

        async def go():
            h = dashhands.Hands({"hub": mock.Mock(subscribers=[1], broadcast=cast)})
            with mock.patch.object(dashhands, "CLAIM_S", 0.01):
                await h.ask("press", "network", "LATENCY TEST")
            return h
        h = asyncio.run(go())
        self.assertTrue(sent[0]["far"])
        self.assertEqual(set(sent[0]["shut"]), dashhands.PC_ONLY)
        self.assertEqual(h.whose(sent[0]["id"]), ("p1", "Blue phone", True))
        self.assertIsNone(h.whose("") or h.whose("made-up"))
        h.origins[sent[0]["id"]] = (h.origins[sent[0]["id"]][0], time.time() - 61)
        self.assertIsNone(h.whose(sent[0]["id"]))
        self.assertIn("x-bucs-for", (ROOT / "main.py").read_text(encoding="utf-8"))
        self.assertIn("x-bucs-for", (ROOT / "static/app.js").read_text(encoding="utf-8"))

    def test_choosing_is_pressing(self):
        import dashhands
        self.phone()
        h = dashhands.Hands({"hub": mock.Mock(subscribers=[1])})
        self.assertEqual(asyncio.run(h.ask("choose", "system", "", "update now"))["error"], dashhands.AT_PC)
        do = {x.name: x for x in dashhands.tools({})}["dashboard_do"]
        self.assertEqual([do.tier_fn({"do": d, "name": "", "text": x}) for d, x in (("choose", "delete all"), ("choose", "2 h"))], ["destructive", "action"])

    def test_page_and_server_know_the_same_limits(self):
        import dashhands
        far, js = ((ROOT / "static" / n).read_text(encoding="utf-8") for n in ("farhands.js", "dashhands.js"))
        self.assertEqual(set(re.findall(r'"(\w+)"', re.search(r"SHUT = new Set\(\[(.*?)\]", far)[1])), dashhands.PC_ONLY)
        for src in (js, far):
            self.assertEqual(re.search(r"FAR = /(.*?)/i", src)[1], dashhands.FAR.pattern)
        self.assertIn(f'AT_PC = "{dashhands.AT_PC}"', js)
        self.assertRegex((ROOT / "static/connection.js").read_text(encoding="utf-8"), r'id="hc-ask" data-own')

    def test_a_button_without_its_section_is_not_pressed_for_a_phone(self):
        import acts
        self.phone()
        with mock.patch("dashhands.allowed", lambda: True):
            res = acts.native({}, "press the mint button") if hasattr(acts, "native") else None
        self.assertTrue(res is None or not res.get("ui"))

    def test_a_late_yes_does_nothing(self):
        src = (ROOT / "sidekick.py").read_text(encoding="utf-8")
        self.assertLess(src.index('p["ts"] > talk.PENDING_S'), src.index("answer=(p, d.yes)"))

    def test_batteries(self):
        m = lambda n, b, c: {"id": n, "name": n, "kind": "phone", "state": "on", "seen_s": 1, "battery": b, "charging": c, "disk": None, "mem": None, "cpu": None, "models": [], "agent": True}      # noqa: E731
        want = {"what": "battery", "kind": "", "how": "low", "model": ""}
        say = lambda *ms: together.tell(want, list(ms))["say"]      # noqa: E731
        self.assertEqual(say(m("A", 5, True), m("B", 12, False), m("C", 80, False)), "A has the lowest: 5 percent, and it is charging. B with 12 percent needs the charger.")
        self.assertEqual(say(m("B", 9, False), m("C", 12, False), m("D", 80, False)), "B has the lowest: 9 percent. Also low: C with 12 percent.")
        self.assertEqual(say(m("A", 5, True), m("C", 80, False)), "A has the lowest: 5 percent, and it is charging.")
        self.assertEqual(say(m("A", 50, False), m("C", 80, False)), "A has the lowest: 50 percent. That is not low.")
        ms = together.veiled([m("A", 5, False), m("B", 9, False)])
        self.assertEqual([(x["id"], x["name"], x["battery"]) for x in ms], [("phone:1", "a phone", None), ("phone:2", "phone 2", None)])
        self.assertEqual(together.tell(want, ms)["say"], "What your phones told is shown only to a device with FULL CONTROL.")

    def test_offline_is_not_guessed(self):
        m = lambda n, s, a=True: {"id": n, "name": n, "kind": "camera", "state": s, "seen_s": None, "battery": None, "charging": None, "disk": None, "mem": None, "cpu": None, "models": [], "agent": a}      # noqa: E731
        want = {"what": "off", "kind": "camera", "how": "", "model": ""}
        say = lambda *ms: together.tell(want, list(ms))["say"]      # noqa: E731
        self.assertEqual(say(m("Door", "unknown"), m("Yard", "on")), "I have not reached Door yet, so I can't tell. The other one is connected.")
        self.assertIn("can't tell", say(m("Door", "off", False)))
        self.assertEqual(say(m("Door", "on")), "All your cameras that BUCS works with are connected.")

    def test_old_news_of_tailscale_is_no_news(self):
        w = World(self)
        w.t.tail_ts = time.time() - 600
        with mock.patch.object(w.t, "fresh"):
            self.assertEqual([m["state"] for m in w.t.machines()[0] if m["name"] == "attic"], ["unknown"])

    def test_a_camera_without_a_name_shows_no_address(self):
        w = World(self)
        w.st["mesh"] = mock.Mock(cams={"a": {"id": "a", "name": "192.168.1.50", "url": "rtsp://192.168.1.50:554/s"}, "b": {"id": "b", "name": "Door", "url": "rtsp://192.168.1.51/s"}}, cam_status={})
        self.assertEqual([m["name"] for m in w.t.machines()[0] if m["kind"] == "camera"], ["camera", "Door"])

    def test_traffic_to_one_leaves_the_others_alone(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        t = tray.Tray({}, d / "t", d / "dl")
        first = t.add("p1", "x", kind="text", text="stay")
        for i in range(tray.MOST + 5):
            t.add("pc", "x", kind="text", text=str(i))
        self.assertEqual([x["id"] for x in t.of("p1")], [first["id"]])
        self.assertEqual(len(t.of("pc")), tray.MOST)
        self.assertEqual([t.place("a.txt").name for _ in range(3)], ["a.txt", "a (2).txt", "a (3).txt"])

    def test_the_swarm_keeps_who_asked_to_itself(self):
        import swarm
        s = swarm.get({})
        s.runs = [{"id": "r", "goal": "plan", "dev": ("p1", "Blue phone"), "status": "done", "started": 1, "finished": 5}]
        self.assertNotIn("Blue phone", json.dumps(s.public()))
        self.assertIn('"dev": rights.device()', (ROOT / "swarm.py").read_text(encoding="utf-8"))
        d = together.tasks({"swarm": s}, "pc", True)["done"][0]
        self.assertEqual((d["from"]["name"], d["ended"]), ("Blue phone", 5))

    def test_a_mission_of_routine_forge_gets_its_answer(self):
        """It waits on the run that start() gave back: that must be the live one."""
        import swarm

        async def go():
            s = swarm.Swarm({})
            with mock.patch.object(s, "_run", mock.AsyncMock()):
                r = s.start("plan my day", None)
            return r["run"] is s.runs[0]
        self.assertTrue(asyncio.run(go()))

    def test_the_stored_block_of_the_agents_is_not_for_a_guest(self):
        import dashboard_context as dc
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()
        app.include_router(dc.build_router({"commander": lambda: True, "state": {}, "host_only": lambda r: True}))
        with mock.patch.dict(dc.LAST, {"block": "secret"}, clear=True), TestClient(app) as c:
            self.assertIn("secret", c.get("/api/dashboard/context/last").text)
            with mock.patch.object(rights, "origin", lambda: {"id": "p2", "name": "x", "full": False}):
                self.assertNotIn("secret", c.get("/api/dashboard/context/last").text)

    def test_nobody_is_named_who_is_not_known(self):
        import connection
        with mock.patch.object(connection, "work", lambda st: [{"id": "studio-1", "kind": "WORKFLOW", "title": "t", "state": "runs", "line": "", "started": 1}]):
            self.assertEqual(together.tasks({}, "pc", True)["running"][0]["from"], {"id": "", "name": ""})

    def test_the_app(self):
        src = {n: (ROOT / "android/src/app/bucs" / (n + ".java")).read_text(encoding="utf-8") for n in ("Tray", "Give", "Main", "Fetch", "Stay")}
        self.assertNotRegex(src["Give"] + src["Tray"], r"Net\.BG\.execute")                     # STOP never waits behind a file
        self.assertIn("Tray.FILES.execute(() -> { String s = Tray.take", src["Main"])
        codes = {n: set(re.findall(r"getActivity\(\w+, (\d+)", s)) for n, s in src.items()}
        self.assertFalse(codes["Tray"] & (codes["Fetch"] | codes["Stay"]), codes)


class SameNames(unittest.TestCase):
    @unittest.skipUnless(__import__("shutil").which("node"), "needs node")
    def test_none_of_several_is_guessed_for_a_phone(self):
        import subprocess
        js = (Path(__file__).resolve().parent.parent / "static/dashhands.js").read_text(encoding="utf-8")
        cut = lambda a, b: js[js.index(a):js.index(b)]
        code = cut("  const words = ", "  const place =") + cut("  const shown = ", "  const kindOf") + cut("  function several(", "  function find(box")
        out = subprocess.run(["node", "-e", "const labelOf = () => '';" + code + """
          const el = (text, label, title) => ({ innerText: text, title: title || "", matches: () => false, querySelector: () => null, getAttribute: a => a === "aria-label" ? label || "" : "" });
          const zoom = [el("+", "Zoom in"), el("−", "Zoom out"), el("⟲", "", "Reset view")], voice = [el("🔊 VOICE"), el("🔔 ALERT"), el("🔊 VOICE"), el("🔔 ALERT")], run = [el("RUN", "Run the backup"), el("RUN", "Run the report")];
          console.log(JSON.stringify([zoom.map(called), several(zoom, zoom[0], "zoom in"), several(zoom, zoom[2], "reset view"), several(voice, voice[1], "ALERT"), several(run, run[1], "run the report"), several(run, run[0], "run"),
            several([el("Pause"), el("Pause")], null || el("Pause"), "Pause"), several([voice[0], voice[1]], voice[1], "alert")]))"""], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(json.loads(out.stdout or "0"), [["Zoom in", "Zoom out", "Reset view"], False, False, True, False, True, True, False], out.stderr[-400:])
        self.assertIn("/^(press|on|off|choose)$/.test(m.do) && several(", js)

    def test_what_one_phone_asked_is_not_the_answer_for_another(self):
        import dashboard_context as dc
        seen = []

        async def read(state, secs, q, cmd):
            seen.append(rights.device()[0])
            return []

        async def ask(who, full):
            tok = rights.ORIGIN.set((who, who, full))
            try:
                await dc.context_for({"x": 1}, "what is running on the shared tasks?", False)
            finally:
                rights.ORIGIN.reset(tok)

        async def go():
            for who, full in (("a", False), ("b", False), ("a", False), ("c", True), ("d", True)):
                await ask(who, full)
        with mock.patch.object(dc, "read_sections", read), mock.patch.object(dc, "render_block", lambda e: "x"), mock.patch.object(dc, "_cache", {}):
            asyncio.run(go())
        self.assertEqual(seen, ["a", "b", "c"])                                    # those with every right see the same


class Ends(unittest.TestCase):
    def test_a_stop_never_waits_for_tailscale(self):
        """BUCS ends in the very moment in which Tailscale is asked: it once waited for ever."""
        code = ("import asyncio, sys; sys.path.insert(0, '.'); import devices_link, pairing, subprocess\n"
                "real = subprocess.run; devices_link.find_bin = lambda n: sys.executable\n"
                "pairing.subprocess.run = lambda a, **k: real([a[0], '-c', 'print(1)'], **k)\n"
                "async def main():\n    t = asyncio.create_task(pairing.look())\n    for _ in range(int(sys.argv[1])): await asyncio.sleep(0)\n"
                "asyncio.run(main()); print('ended')")
        import subprocess
        for turns in ("1", "2", "3"):
            r = subprocess.run([sys.executable, "-c", code, turns], cwd=str(Path(__file__).resolve().parent.parent), capture_output=True, text=True, timeout=40, stdin=subprocess.DEVNULL)
            self.assertIn("ended", r.stdout, r.stderr[-400:])


class Things(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.dir, True)
        self.t = tray.Tray({}, self.dir / "tray", self.dir / "in")

    def put(self, parts, name, to="pc", may=lambda: True):
        async def body():
            for p in parts:
                if isinstance(p, Exception):
                    raise p
                yield p
        return asyncio.run(self.t.take_in(body(), name, to, "Blue phone", "p1", may))

    def test_names(self):
        for a, b in {"photo.jpg": "photo.jpg", "../../evil.pdf": "evil.pdf", "C:\\x\\a.png": "a.png", "run.exe": "run.exe.file", "x.lnk": "x.lnk.file", "desktop.ini": "desktop.ini.file", "con.txt": "_con.txt", "a:b.pdf": "a_b.pdf",
                     "cod\u202egpj.exe": "codgpj.exe.file", "": "file.file", "cookies recipe.pdf": "cookies recipe.pdf", "x.pdf.": "x.pdf", "a.html": "a.html.file", "b.svg": "b.svg.file", "c.docm": "c.docm.file"}.items():
            self.assertEqual(tray.clean(a), b, a)

    def test_links(self):
        for u in ("https://example.com/a?b=1", "https://en.wikipedia.org/wiki/Pune"):
            self.assertEqual(tray.link(u), u)
        for u in ("http://example.com", "javascript:alert(1)", "file:///c:/x", "https://127.0.0.1:8765/", "https://192.168.1.1/", "https://10.0.0.1/", "https://[::1]/", "https://localhost/", "https://router.local/", "https://a:b@example.com/",
                  "https://example.com:8443/", "https://2130706433/", "https://0x7f.1/", "https://box.tail1.ts.net/", "ms-settings:x", "", "https://exa mple.com/", "https://169.254.169.254/x"):
            self.assertEqual(tray.link(u), "", u)

    def test_a_file_arrives_byte_by_byte(self):
        data = os.urandom(1_300_000)
        r = self.put([data[:700_000], data[700_000:]], "a.pdf")
        self.assertTrue(r["ok"] and r["saved"], r)
        self.assertEqual((self.dir / "in" / "a.pdf").read_bytes(), data)
        self.assertEqual(self.put([b"2"], "a.pdf")["name"], "a (2).pdf")             # never over an old one
        self.assertEqual((self.dir / "in" / "a.pdf").read_bytes(), data)
        self.assertEqual(self.t.of("pc")[0]["name"], "a (2).pdf")
        self.assertNotIn(str(self.dir.name), json.dumps(self.t.of("pc")))

    def test_nothing_is_left_of_a_broken_one(self):
        with self.assertRaises(RuntimeError):
            self.put([b"x" * 10, RuntimeError("gone")], "a.pdf")
        for r in (self.put([], "a.pdf"), self.put([b"KEY"], ".env"), self.put([b"KEY"], "server.pem"), self.put([b"x"], "a.pdf", may=lambda: False)):
            self.assertFalse(r["ok"])
        with mock.patch.object(tray, "ONE_MB", 1):
            self.assertIn("at most", self.put([b"x" * 700_000, b"x" * 700_000], "a.pdf")["error"])
        self.assertEqual(list((self.dir / "tray").iterdir()), [])
        self.assertFalse((self.dir / "in").exists() and list((self.dir / "in").iterdir()))
        self.assertEqual((self.t.items, self.t.runs), ([], {"p1": 0}))

    def test_only_the_right_device_gets_it_and_it_ends(self):
        r = self.put([b"hello"], "a.txt", to="p2")
        self.assertEqual((len(self.t.of("p2")), self.t.of("p1"), self.t.of("pc"), self.t.of("web")), (1, [], [], []))
        self.assertIsNone(self.t.one(r["id"], "p1"))
        x = self.t.one(r["id"], "p2")
        self.assertTrue(Path(x["path"]).exists())
        self.t.now = lambda: time.time() + tray.KEEP_S + 5
        self.assertEqual(self.t.of("p2"), [])
        self.assertFalse(Path(x["path"]).exists())

    def test_leftovers_go_at_the_start(self):
        (self.dir / "tray").mkdir()
        (self.dir / "tray" / "x.bin").write_bytes(b"1")
        tray.Tray({}, self.dir / "tray", self.dir / "in")
        self.assertEqual(list((self.dir / "tray").iterdir()), [])

    def test_the_spoken_way(self):
        import intents
        w, got = World(self), []

        async def send(d, frm):
            got.append((d, frm))
            return {"ok": True, "to": "Blue phone"}
        w.st["tray_send"] = send

        async def go(q):
            r = await intents.i_tray(w.st, q, q.lower())
            return await r["run"]() if r else None
        self.assertEqual(asyncio.run(go("show the news on my phone")), "It is on Blue phone.")
        self.assertEqual(asyncio.run(go("Send milk and bread to my phone")), "It is on Blue phone.")
        self.assertEqual([d for d, _ in got], [{"to": "p1", "kind": "section", "go": "news"}, {"to": "p1", "kind": "text", "text": "milk and bread"}])
        for q in ("send this to my phone", "send it to my phone", "show me the way", "put the kettle on my phone", "send my location to my phone"):
            self.assertIsNone(asyncio.run(go(q)), q)
        w.phones.clear()
        self.assertIsNone(asyncio.run(go("show the news on my phone")))


class Live(unittest.TestCase):
    """The real addresses: this PC, a phone with FULL CONTROL, one that may only see and ask, and a stranger."""
    @classmethod
    def setUpClass(cls):
        import test_v107 as old
        cls.old = old
        old.OverTheAir.setUpClass.__func__(cls)
        cls.home = Path(cls.s.dir) / "received"
        cls.pc, cls.full, cls.view, cls.guest = ({}, ""), ({}, old.PHONE), ({}, old.OTHER), ({}, old.STRANGER)
        cls.me = cls()
        for who, right, name in ((cls.full, "control", "Blue phone"), (cls.view, "view", "Tablet")):
            code = old.OverTheAir.read_code(cls.me, cls.me.ask(cls.pc, "/api/mobile/pair", {"right": right})[1]["qr"])
            assert cls.me.ask(who, "/api/pair", {"token": code, "key": name[0] * 40, "name": name})[1]["ok"]
        cls.ids = {p["name"]: p["id"] for p in cls.me.ask(cls.pc, "/api/mobile")[1]["phones"]}

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    @classmethod
    def say(cls, st, serve):
        cls.old.OverTheAir.say.__func__(cls, st, serve)

    def ask(self, *a, **k):
        return self.old.OverTheAir.ask(self, *a, **k)

    def reply(self, *a):
        return self.old.OverTheAir.reply(self, *a)

    def runTest(self):
        pass

    def file(self, who, data, name, to="pc", scheme="https"):
        import urllib.error
        import urllib.request
        jar, ip = who
        q = urllib.request.Request(self.s.base + "/api/tray/file", data=data, headers={"content-type": "application/octet-stream", "X-To": to, "X-Name": name, "X-Forwarded-For": ip, "X-Forwarded-Proto": scheme,
                                                                                    "Cookie": "; ".join(f"{k}={v}" for k, v in jar.items())} if ip else {"X-To": to, "X-Name": name, "content-type": "application/octet-stream"})
        try:
            r = urllib.request.urlopen(q, timeout=30)
        except urllib.error.HTTPError as e:
            r = e
        return r.status, json.loads(r.read())

    def test_the_devices(self):
        self.ask(self.full, "/api/mobile/beat", {"battery": 63, "net": "Wi-Fi", "ring": True, "app": "10.8.0", "storage": 71, "mem": 40})
        for _ in range(40):
            d = self.ask(self.pc, "/api/together/devices")[1]
            if d["tailscale"]:
                break
            time.sleep(.25)
        by = {x["name"]: x for x in d["devices"]}
        self.assertEqual((by["Blue phone"]["battery"], by["Blue phone"]["disk"], by["Blue phone"]["parts"]), (63, 71, ["phone", "tailscale"]))
        self.assertNotIn("test-phone", by)
        v = self.ask(self.view, "/api/together/devices")[1]
        self.assertFalse(v["full"])
        self.assertNotIn("Blue", json.dumps(v))
        self.assertEqual(self.ask(self.guest, "/api/together/devices")[0], 403)
        self.assertEqual(self.ask(self.full, "/api/together/same", {"a": "x", "b": "y", "yes": True})[0], 403)
        self.assertIn("63 percent", self.ask(self.full, "/api/together/ask", {"q": "which of my phones is low on battery?"})[1]["say"])
        self.assertNotIn("63", self.ask(self.view, "/api/together/ask", {"q": "which of my phones is low on battery?"})[1]["say"])
        self.assertIn("63 percent", self.reply(self.full, "what are the battery levels of my phones"))
        self.assertNotIn("63", self.reply(self.view, "what are the battery levels of my phones"))
        for who in (self.view, self.full):
            n = json.dumps(self.ask(who, "/api/fleet")[1]["nodes"])
            self.assertEqual('"ip"' in n, who is self.full)

    def test_the_tasks(self):
        self.reply(self.full, "what time is it")
        self.reply(self.view, "what day is it")
        d = self.ask(self.pc, "/api/together/tasks")[1]
        who = {x["title"]: x["from"]["name"] for x in d["done"]}
        self.assertEqual((who["what time is it"], who["what day is it"]), ("Blue phone", "Tablet"))
        v = self.ask(self.view, "/api/together/tasks")[1]
        self.assertEqual({x["from"]["name"] for x in v["done"]}, {"Tablet"})
        self.assertFalse(self.ask(self.view, "/api/together/tasks/stop", {"id": "old"})[1]["ok"])
        for key in ("together", "shared"):
            for w in (self.full, self.view):
                self.assertTrue(self.ask(w, "/api/mobile/section/" + key)[1]["blocks"], key)

    def test_the_pc_does_it_for_the_phone(self):
        """No page is open in this test: what comes back must say so, and what belongs to the PC alone is refused before anybody is asked."""
        import dashhands
        import mobilesections
        for key, v in mobilesections.BY.items():
            if v[3] in dashhands.PC_ONLY:
                self.assertEqual(self.ask(self.full, "/api/together/press", {"section": key, "name": "REMOVE"})[0], 403, key)
                self.assertEqual(self.ask(self.full, "/api/together/controls/" + key)[0], 403, key)
        self.assertIn("at the PC itself", self.ask(self.full, "/api/together/press", {"section": "models", "name": "SAVE API KEY"})[1]["error"])
        self.assertIn("isn't open", self.ask(self.full, "/api/together/press", {"section": "network", "name": "LATENCY TEST"})[1]["error"])
        for p, b in (("/api/together/press", {"section": "network", "name": "x"}), ("/api/together/show", {"section": "news"}), ("/api/together/controls/network", None)):
            self.assertEqual(self.ask(self.view, p, b)[0], 403, p)
            self.assertEqual(self.ask(self.guest, p, b)[0], 403, p)
        self.assertRegex(self.reply(self.full, "in the mobile command section press remove"), "at the PC itself|isn't open")

    def test_a_guest_reads_nothing_of_the_others(self):
        self.reply(self.full, "how are all my devices")
        d = self.ask(self.view, "/api/mobile/section/shared")[1]
        self.assertNotIn("how are all my devices", json.dumps(d))
        self.assertNotIn("how are all my devices", json.dumps(self.ask(self.view, "/api/dashboard/context/read/shared")[1]))
        self.assertIn("how are all my devices", json.dumps(self.ask(self.full, "/api/mobile/section/shared")[1]))
        self.assertFalse(self.ask(self.view, "/api/tray")[1]["to"])
        self.assertEqual(self.ask(self.full, "/api/tray")[1]["to"][0]["id"], "pc")

    def test_things_go_there(self):
        tab, blue = self.ids["Tablet"], self.ids["Blue phone"]
        page = {"to": "pc", "kind": "page", "url": "https://example.com/a", "title": "A page"}
        self.assertEqual(self.ask(self.full, "/api/tray", page)[1]["to"], "THIS PC")
        self.assertEqual(self.ask(self.view, "/api/tray", page)[0], 403)
        self.assertEqual(self.ask(self.full, "/api/tray", page, scheme="http")[0], 403)
        self.assertEqual(self.ask(self.guest, "/api/tray", page)[0], 403)
        self.assertFalse(self.ask(self.full, "/api/tray", {**page, "url": "https://127.0.0.1:8765/"})[1]["ok"])
        x = self.ask(self.pc, "/api/tray")[1]["items"][0]
        self.assertEqual((x["from"], x["host"], x["title"]), ("Blue phone", "example.com", "A page"))
        # a text is shown there, and that is all: it is never an order
        self.assertTrue(self.ask(self.pc, "/api/tray", {"to": tab, "kind": "text", "text": "lock the computer"})[1]["ok"])
        got = self.ask(self.view, "/api/tray")[1]
        self.assertEqual((got["items"][0]["text"], got["to"]), ("lock the computer", []))
        self.assertEqual([i for i in self.ask(self.full, "/api/tray")[1]["items"] if i["kind"] == "text"], [])
        self.assertFalse(self.ask(self.full, f"/api/tray/{got['items'][0]['id']}/drop", {})[1]["ok"])                    # not its own
        self.assertTrue(self.ask(self.view, f"/api/tray/{got['items'][0]['id']}/drop", {})[1]["ok"])
        # files, both ways
        data = os.urandom(300_000)
        self.assertEqual(self.file(self.full, data, "My%20photo.jpg")[1]["name"], "My photo.jpg")
        self.assertEqual((self.home / "My photo.jpg").read_bytes(), data)
        self.assertEqual(self.file(self.view, b"x", "a.jpg")[0], 403)      # refused before the body is read, so a small one
        self.assertEqual(self.file(self.guest, b"x", "a.jpg")[0], 403)
        self.assertFalse(self.file(self.full, data, ".env")[1]["ok"])
        self.assertTrue(self.file(self.pc, b"for the phone", "note.txt", blue)[1]["ok"])
        i = next(x for x in self.ask(self.full, "/api/tray")[1]["items"] if x["kind"] == "file")
        s, h, t = self.ask(self.full, f"/api/tray/{i['id']}/file", raw=True)
        self.assertEqual((s, t, h["X-Content-Type-Options"], i["sha256"]), (200, "for the phone", "nosniff", __import__("hashlib").sha256(b"for the phone").hexdigest()))
        self.assertIn("attachment", h["Content-Disposition"])
        for w in (self.view, self.pc):
            self.assertEqual(self.ask(w, f"/api/tray/{i['id']}/file")[0], 404)
        self.assertIn("Tablet", self.reply(self.full, "show the weather on my phone"))


if __name__ == "__main__":
    unittest.main()
