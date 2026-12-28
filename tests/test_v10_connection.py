"""v10 HOMOSAPIEN × SUPER INTELLIGENCE: every sense says honestly what it is, words stay with the commander, EMERGENCY STOP reaches everything,
AI CORE approvals are answered in the same place, and the page works with an older BUCS too."""

import asyncio
import json
import re
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import agentos_workflows  # noqa: E402
import connection  # noqa: E402
import intents  # noqa: E402
import mouth  # noqa: E402
import sidekick  # noqa: E402
import swarm  # noqa: E402
import talk  # noqa: E402
from harness import IsolatedServer  # noqa: E402

DIRECT = {"available": True, "why": "", "on": True, "ready": True, "web": False, "web_why": "", "tasks": 0, "steps": 0, "ms_per_step": 21}


def eyes(screen=False, camera=False, text=True, objects=True, **kw):
    return NS(allow={"screen": screen, "camera": camera}, text_part=lambda: "ocr-fast" if text else None, object_part=lambda: "objects" if objects else None,
              screen={"ms": 290}, camera={"ms": 60}, notes=[], **kw)


def voice(**kw):
    d = {"status": "listening", "model": "small", "vad": "silero", "noises_ignored": 4, "utterances": [{"stt_ms": 700}, {"stt_ms": 900}, {"stt_ms": None}], **kw}
    return NS(diagnostics=lambda: d, hf_enabled=True, hf_asleep=False, hf_agent="jarvis")


def engine(**kw):
    return NS(task=None, runner=None, ctl=None, direct_info=lambda: {**DIRECT, **kw}, status=lambda: "idle")


class Senses(unittest.TestCase):
    def test_with_nothing_there_every_sense_says_so(self):
        s = connection.senses({})
        self.assertEqual(list(s), ["listen", "see", "think", "speak", "act", "home"])
        self.assertEqual({k: v["state"] for k, v in s.items()}, {"listen": "off", "see": "off", "think": "need", "speak": "off", "act": "off", "home": "off"})
        for k, v in s.items():
            self.assertTrue(v["line"].endswith("."), (k, v["line"]))
            self.assertIsNone(v["ms"], "no measured time may be made up")

    def test_listening_names_its_parts_and_its_measured_time(self):
        s = connection.listen({"voice": voice()})
        self.assertEqual((s["state"], s["ms"], s["vad"]), ("on", 800, "Silero"))
        self.assertIn("Whisper small", s["line"])
        self.assertIn("Loudness", connection.listen({"voice": voice(vad="energy")})["line"])
        self.assertEqual(connection.listen({"voice": voice(status="error: no input device")})["state"], "need")
        v = voice()
        v.hf_asleep = True
        self.assertEqual(connection.listen({"voice": v})["state"], "wait")

    def test_seeing_needs_a_permission_and_the_part_that_reads(self):
        self.assertEqual(connection.see({"eyes": eyes()})["state"], "off")
        on = connection.see({"eyes": eyes(screen=True)})
        self.assertEqual((on["state"], on["line"]), ("on", "Reads the window in front. Pictures never leave this computer."))
        self.assertIn("watches the camera", connection.see({"eyes": eyes(True, True)})["line"])
        self.assertEqual(connection.see({"eyes": eyes(screen=True, text=False)})["state"], "need")
        self.assertEqual(connection.see({"eyes": eyes(camera=True, objects=False)})["state"], "need")

    def test_acting_without_direct_control_still_works_and_says_how(self):
        self.assertIn("real buttons", connection.act({"computeruse": engine()})["line"])
        mac = connection.act({"computeruse": engine(available=False, ready=False, why="direct control works on Windows")})
        self.assertEqual(mac["state"], "on")
        self.assertIn("looks at pictures and clicks step by step", mac["line"])

    def test_a_broken_sense_does_not_hide_the_others(self):
        def boom():
            raise RuntimeError("secret path C:\\Users\\someone")
        s = connection.senses({"voice": NS(diagnostics=boom), "eyes": eyes(screen=True)})
        self.assertEqual((s["listen"]["state"], s["see"]["state"]), ("need", "on"))
        self.assertNotIn("someone", s["listen"]["line"])

    def test_the_agents_and_the_spoken_answer_use_the_same_lines(self):
        st = {"eyes": eyes(screen=True), "computeruse": engine()}
        got = "\n".join(connection.lines(st))
        self.assertEqual(len(connection.lines(st)), 6)
        self.assertIn("see: Reads the window in front.", got)
        import awareness
        self.assertIn("Reads the window in front", awareness._senses(st))
        self.assertIn("I can't hear you", connection.spoken(st))


class Words(unittest.TestCase):
    def state(self):
        c = NS(id="c1", text="what is my next meeting", reply="The review at 11.", handled_by="Captain", agent=None, stage="done", error="", source="voice", path="fast",
               marks={"total_ms": 212.4}, wall=time.time(), tools=[])
        run = {"id": "r1", "kind": "workflow", "ref": "w", "name": "Morning report", "status": "running", "pc": 1, "started": time.time(), "log": [{"msg": "read the news"}]}
        return {"engine": NS(recent=[c], active={}), "eyes": eyes(), "computeruse": engine(),
                "swarm": NS(busy=True, runs=[{"goal": "prepare my day", "status": "gathering", "started": 5.0}]),
                "agentos": NS(studio=NS(runs=[run], workflows={"w": {"steps": [1, 2, 3, 4]}}), tools=NS(pending=lambda: []))}

    def test_words_are_for_the_commander_on_this_computer_only(self):
        st = self.state()
        self.assertEqual(set(connection.snapshot(st, False)), {"ok", "full", "senses"})
        self.assertNotIn("review", json.dumps(connection.snapshot(st, False)))
        full = connection.snapshot(st, True)
        t = full["turns"][0]
        self.assertEqual((t["you"], t["reply"], t["agent"], t["voice"], t["ms"]), ("what is my next meeting", "The review at 11.", "captain", True, 212))

    def test_the_work_list_shows_missions_and_workflows_with_their_progress(self):
        w = {x["kind"]: x for x in connection.work(self.state())}
        self.assertEqual((w["SWARM"]["title"], w["SWARM"]["started"], w["SWARM"]["line"]), ("prepare my day", 5.0, "gathering"))
        self.assertEqual((w["WORKFLOW"]["n"], w["WORKFLOW"]["max"], w["WORKFLOW"]["line"]), (1, 4, "read the news"))


class Stop(unittest.IsolatedAsyncioTestCase):
    async def test_the_words(self):
        for t in ("stop everything", "Emergency stop!", "jarvis, stop all agents", "abort everything now", "kill all of it", "cancel all tasks please"):
            self.assertTrue(intents.is_emergency(t) and intents.is_cancel(t), t)
        for t in ("stop", "be quiet"):
            self.assertTrue(intents.is_cancel(t) and not intents.is_emergency(t), t)
        for t in ("cancel all my meetings", "stop everything on spotify", "how do I stop everything", "stop the music", "emergency stop button in the app"):
            self.assertFalse(intents.is_cancel(t), t)

    async def test_a_running_mission_really_ends(self):
        said = []

        async def cast(m):
            said.append(m)
        brain = NS(mode="llm", think=lambda *a, **k: asyncio.sleep(60))
        st = {"hub": NS(broadcast=cast), "brain": brain, "team": {}}
        sw = st["swarm"] = swarm.Swarm(st)

        async def app(scope, receive, send):                  # an empty BUCS: every section answers 404
            await send({"type": "http.response.start", "status": 404, "headers": []})
            await send({"type": "http.response.body", "body": b"{}"})
        self.assertTrue(sw.start("check that everything is ready for tomorrow", app)["ok"])
        await asyncio.sleep(0.05)
        self.assertTrue(sw.busy)
        self.assertEqual(talk.stop_everything(st), ["the agent mission"])
        await asyncio.sleep(0.05)
        self.assertFalse(sw.busy)
        self.assertEqual((sw.runs[0]["status"], sw.runs[0]["error"]), ("failed", "stopped by you"))
        self.assertEqual([m for m in said if m["type"] == "swarm"][-1]["phase"], "failed")
        self.assertEqual(talk.stop_everything(st), [])

    async def test_a_running_agent_ends_and_one_that_waits_for_a_yes_stays(self):
        with tempfile.TemporaryDirectory() as d:
            async def ask(*a):
                await asyncio.sleep(60)
            s = agentos_workflows.Studio(Path(d), ask=ask, run_tool=None, request_approval=None)
            s.agents["a"] = {"id": "a", "name": "Reader"}
            run = (await s.run_agent("a", "read"))["run"]
            s.runs.append({"id": "w", "status": "waiting_approval", "log": []})
            await asyncio.sleep(0.02)
            self.assertEqual(talk.stop_everything({"agentos": NS(studio=s)}), ["1 agent run"])
            await asyncio.sleep(0.02)
            self.assertEqual((run["status"], run["log"][-1]["msg"]), ("interrupted", "stopped by the operator"))
            self.assertFalse(s._tasks)
            self.assertEqual(s.runs[-1]["status"], "waiting_approval")


class Waiting(unittest.TestCase):
    def state(self, *aps):
        return {"agentos": NS(tools=NS(pending=lambda: list(aps)))}

    def test_an_ai_core_approval_waits_in_the_same_place(self):
        now = time.time()
        new = {"id": "n", "kind": "tool", "tool": "write_file", "args": {"path": "notes.txt"}, "requester": "Reader", "message": "", "created": now}
        old = {"id": "o", "kind": "workflow", "tool": "workflow", "args": {"workflow": "Report"}, "requester": "workflow", "message": "Send the report?", "created": now - 60}
        self.assertEqual(sidekick.pending(self.state(new, old)), {"id": "core:o", "kind": "approval", "text": "Send the report?"})
        self.assertEqual(sidekick.pending(self.state(new))["text"], "write file · path: notes.txt · asked by Reader")
        self.assertIsNone(sidekick.pending(self.state()))
        self.assertIsNone(sidekick.pending({}))

    def test_the_small_window_does_not_stay_open_for_an_old_one(self):
        old = {"id": "o", "kind": "tool", "tool": "write_file", "args": {}, "requester": "", "message": "", "created": time.time() - 3600}
        self.assertIsNone(sidekick.pending(self.state(old)))
        self.assertEqual(sidekick.pending(self.state(old), 86400)["id"], "core:o")


class Answers(unittest.IsolatedAsyncioTestCase):
    async def ask(self, text, st=None):
        return await intents.i_connection(st if st is not None else {}, text, text.lower())

    async def test_questions_about_the_senses_get_an_honest_answer(self):
        r = await self.ask("are you listening?")
        self.assertIn("I can't hear you", r["say"])
        self.assertIn("my eyes are closed", (await self.ask("can you see my screen", {"eyes": eyes()}))["say"])
        self.assertIn("I can't hear you", (await self.ask("what can you do right now"))["say"])
        for t in ("what can you see?", "Jarvis, what can you see right now", "can you see anything", "can you see?", "are your eyes open"):
            self.assertIn("my eyes are closed", (await self.ask(t, {"eyes": eyes()}))["say"], t)
            self.assertEqual((await self.ask(t, {"eyes": eyes(screen=True, camera=True)}))["say"],
                             "I can see the window in front of you and what is in front of the camera, but no AI is connected to describe it.", t)
            self.assertIn("add PaddleOCR", (await self.ask(t, {"eyes": eyes(screen=True, text=False)}))["say"], t)
            self.assertIsNone(await self.ask(t, {"eyes": eyes(screen=True), "brain": NS(mode="llm")}), t)      # the agent looks for itself
        for t in ("can you see if it will rain", "what can you see in this report", "can you see me tomorrow", "are you listening to spotify", "can you read my screen and summarise it", "what can you do with python"):
            self.assertIsNone(await self.ask(t), t)

    async def test_a_sentence_is_the_same_with_two_small_mistakes(self):
        self.assertTrue(mouth.same("Good evening, all systems are ready", connection.SENTENCE))
        self.assertTrue(mouth.same("Good evening all system are ready", connection.SENTENCE))
        self.assertFalse(mouth.same("thank you for watching", connection.SENTENCE))


class Names(unittest.IsolatedAsyncioTestCase):
    """v10: a section opens when a sentence names it as a whole, at once and the right one; a sentence that only contains such a word stays a question."""

    async def go(self, text):
        r = await intents.match({}, text)
        return [u.get("target") for u in (r or {}).get("ui") or []]

    async def test_every_section_opens_by_its_name(self):
        page = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        known = set(re.findall(r"(\w+): \"", page[page.index("const DASH_TARGETS"):page.index("function execDashCmd")]))
        for name, key in {**intents.VOICE_SECTIONS, **intents.ALONE_SECTIONS}.items():
            if key in ("top", "bottom"):
                continue
            self.assertIn(key, known, name)
            self.assertEqual(intents.section_named(f"{'' if name.startswith('my ') else 'the '}{name} section please"), key, name)
        for text, want in {"open the india map": "india", "open the mission swarm": "swarm", "show the agent mind panel": "mind", "open devices": "devices",
                           "open the command centre": "core", "open weather": "weather", "open the screen link page": "screens", "show me the radar": "radar",
                           "open human x ai connection": "core", "open sidekick core": "core", "open the phone section": "phone", "show threats": "threats",
                           "scroll down to the global activity map": "globalmap", "take me to osint": "osint", "explain the threat matrix": "threats"}.items():
            self.assertEqual(await self.go(text), [want], text)

    async def test_every_jump_on_the_page_is_the_quick_one(self):
        page = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("scrollIntoView", page)              # goSee: near at once, the last bit gliding, the title in view, never against the operator's hand
        self.assertIn("if (goSee.hand > t0) return;", page)

    async def test_a_sentence_that_only_contains_the_word_is_not_a_command(self):
        for text in ("explain the truth about vaccines", "explain the core of the earth", "show me the camera prices", "go to the news website of the bbc", "explain phone tapping laws",
                     "show me flights to delhi", "explain the map of the london underground", "bring up the calendar of my boss", "walk me through the evolution of birds",
                     "explain radar physics", "pull up the brief for the acme project", "explain privacy law in india", "show me the devices sold last year", "show me earth from space"):
            self.assertEqual(await self.go(text), [], text)


class Page(unittest.TestCase):
    JS = (ROOT / "static" / "connection.js").read_text(encoding="utf-8")
    CSS = (ROOT / "static" / "connection.css").read_text(encoding="utf-8")

    def test_it_is_part_of_the_dashboard(self):
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("/static/core.js"), html.index("/static/connection.js"))
        self.assertIn("/static/connection.css", html)
        self.assertIn('connection: "#core-mount"', (ROOT / "static" / "app.js").read_text(encoding="utf-8"))
        self.assertIn("senses", (ROOT / "dashboard_context.py").read_text(encoding="utf-8"))

    def test_an_older_bucs_keeps_its_section(self):
        self.assertIn("if (!x || !x.ok) { begun = false; return; }", self.JS)
        self.assertLess(self.JS.index("if (!x || !x.ok)"), self.JS.index("draw(x); wave();"))

    def test_nothing_is_made_up_and_nothing_moves_under_the_pointer(self):
        self.assertNotIn("Math.random", self.JS)
        for rule in re.findall(r"([^{}]*:hover[^{}]*)\{([^}]*)\}", self.CSS):
            self.assertNotRegex(rule[1], r"transform|translate|margin|padding|scale", rule[0])

    def test_every_text_from_outside_is_escaped(self):
        body = self.JS[self.JS.index("const h = ts.map"):self.JS.index("function clock")]
        for bad in ("${t.you}", "${t.reply}", "${w.title}", "${w.line}", "${n.text}", "${w.text}"):
            self.assertNotIn(bad, body)
        self.assertNotIn("innerHTML = w.text", self.JS)

    def test_every_route_it_calls_exists(self):
        src = "\n".join(p.read_text(encoding="utf-8") for p in ROOT.glob("*.py"))
        for path in sorted(set(re.findall(r'"(/api/[a-z\-/]+)', self.JS))):
            self.assertIn(f'"{path}"', src, path)


class Live(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = IsolatedServer(owner=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def call(self, path, body=None, **head):
        r = urllib.request.Request(self.s.base + path, data=None if body is None else json.dumps(body).encode(), headers={"content-type": "application/json", **head})
        try:
            with urllib.request.urlopen(r, timeout=60) as f:
                return f.status, json.load(f)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_the_whole_way(self):
        code, d = self.call("/api/connection")
        self.assertEqual((code, d["ok"], d["full"]), (200, True, True))
        self.assertEqual({k: v["state"] for k, v in d["senses"].items() if k in ("listen", "speak", "see")}, {"listen": "off", "speak": "off", "see": "off"})
        self.call("/api/command", {"text": "what time is it", "source": "ui", "speak": False})
        for _ in range(40):
            d = self.call("/api/connection")[1]
            if d["turns"]:
                break
            time.sleep(0.1)
        self.assertEqual(d["turns"][-1]["you"], "what time is it")
        self.assertTrue(d["turns"][-1]["reply"])
        code, r = self.call("/api/connection/test", {"sense": "listen"})
        import addons
        have = addons.installed("voice")                       # a fresh install has no Silero yet: then it says what to add
        self.assertEqual((code, r["passed"]), (200, have), r)
        self.assertIn("speech probability" if have else "add “Listening” first", r["detail"])
        self.assertEqual(self.call("/api/connection/test", {"sense": "smell"})[0], 400)
        self.assertEqual(self.call("/api/connection/explain", {"id": "nope"})[0], 404)
        self.assertEqual(self.call("/api/connection/stop", {}), (200, {"ok": True, "stopped": []}))
        t = [self.timed() for _ in range(5)]
        self.assertLess(sorted(t)[2], 400, t)

    def timed(self):
        a = time.perf_counter()
        self.call("/api/connection")
        return round((time.perf_counter() - a) * 1000)

    def test_an_ai_core_approval_is_answered_in_the_centre(self):
        code, r = self.call("/api/agentos/tools/no_such_tool/run", {"args": {}})
        self.assertFalse(r.get("ok"))
        code, r = self.call("/api/sidekick/decide", {"id": "core:nope", "yes": True})
        self.assertEqual((r["ok"], r["error"]), (False, "no such pending approval"))


if __name__ == "__main__":
    unittest.main()
