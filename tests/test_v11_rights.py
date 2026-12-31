"""v11, who may see and do what: what a route refuses a device or a role, no sentence, reader, agent tool, live message, log line, timeline entry, push message or kept conversation gives it.
Made-up plans, readings and phones; phones are requests with another address, no real Tailscale, model or push service is asked."""
import asyncio
import json
import os
import re
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import httpx  # noqa: E402
from fastapi import FastAPI  # noqa: E402

import dashboard_context as dc  # noqa: E402
import healthlink as hl  # noqa: E402
import intelligence  # noqa: E402
import intents  # noqa: E402
import lens  # noqa: E402
import movement  # noqa: E402
import pairing  # noqa: E402
import rights  # noqa: E402
import smartgear as sg  # noqa: E402
import tactical  # noqa: E402
import talk  # noqa: E402
import tests.test_agentos as t_agentos  # noqa: E402
import tests.test_dumbthings as t_things  # noqa: E402
import tests.test_engine as t_engine  # noqa: E402
import tests.test_tripwires as t_wires  # noqa: E402
import tests.test_v107 as t_v107  # noqa: E402
import tests.test_webpush as t_push  # noqa: E402
import tripwires  # noqa: E402
from tests.harness import IsolatedServer  # noqa: E402

VIEW, FULL, PC = ("p1", "a phone", False), ("p2", "my phone", True), ("", "", True)      # may see and ask · FULL CONTROL over https · this PC


class As:
    """The code in this block runs for this device."""

    def __init__(self, who):
        self.who = who

    def __enter__(self):
        self.t = rights.ORIGIN.set(self.who)

    def __exit__(self, *a):
        rights.ORIGIN.reset(self.t)


def text(x):
    """What somebody could read in it. Clock times, ids and durations are left out: their digits can be anything, also "143"."""
    return re.sub(r'\b[0-9a-f]{10,}\b|\b\d{9,}(?:\.\d+)?\b|"\w+_ms": [\d.]+', "", json.dumps(x, ensure_ascii=False, default=str))


class Case(unittest.IsolatedAsyncioTestCase):
    """The engine with stand-ins for the agents, and one reading of a body: 143 beats per minute."""

    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.eng, self.hub, self.tts, self.team, self.audit = t_engine.make_engine()
        self.st = self.eng.state
        self.st.update(engine=self.eng, healthlink=hl.Health(self.dir / "h"), rbac={"role": "commander"})
        self.addCleanup(self.st["healthlink"].close)
        self.st["healthlink"].set["keep"] = True
        self.st["healthlink"].add([hl.sample("heart_rate", 143, "bpm", time.time())], "bluetooth", "Strap")

    async def order(self, words, who=PC, host=True):
        with As(who):
            return await self.eng.submit(words, source="api", host=host, wait=True, speak=False)

    def heard(self, who):
        """What this device's live line would have carried."""
        with As(who):
            return text([m for m in (rights.heard(self.st, m) for m in self.hub.msgs) if m])


class TheEngine(Case):
    async def test_a_body_reading_reaches_only_the_commander(self):                         # rights-0
        c = await self.order("what's my heart rate?")
        self.assertIn("143", c.reply)
        for who in (PC, FULL):
            self.assertIn("143", self.heard(who))
            with As(who):
                self.assertIn("143", text(self.eng.snapshot()["recent"]))
        self.assertNotIn("143", self.heard(VIEW))
        self.assertIn('"done"', self.heard(VIEW))                                          # that it is over, a page has to know
        with As(VIEW):
            self.assertNotIn("143", text(self.eng.snapshot()))
        self.st["rbac"]["role"] = "observer"
        self.assertNotIn("143", self.heard(PC))
        self.assertNotIn("143", text(self.eng.snapshot()))

    async def test_a_body_reading_is_in_no_later_prompt(self):                              # rights-1
        await self.order("what's my heart rate?")
        await self.order("tell me a joke about penguins")
        said = "\n".join(p for a in self.team.values() for p in a.prompts)
        self.assertIn("penguins", said)
        self.assertNotIn("143", said)

    async def test_an_ordinary_answer_stays_in_the_conversation(self):
        await self.order("tell me a joke about penguins")
        await self.order("tell me another one", VIEW, host=False)
        self.assertIn("penguins", "\n".join(self.team["jarvis"].prompts[1:]) or "\n".join(p for a in self.team.values() for p in a.prompts[1:]))

    async def test_no_agent_gets_a_reading_through_the_command_tool(self):
        r = await talk._bucs_command(self.st, "what's my heart rate?")
        self.assertIn("error", r)
        self.assertNotIn("143", text(r))

    async def test_the_answer_of_an_agent_that_read_a_plan_is_the_commanders(self):
        """An agent used a reader with private figures: its answer is held back from the others and from their later prompts."""
        async def told(prompt, on_delta=None):
            rights.mark(self.st)
            await on_delta("Plan Mango rests on dry weather. ")
            return "Plan Mango rests on dry weather. ", "local"
        old = self.team["jarvis"].handle_stream
        self.team["jarvis"].handle_stream = told
        await self.order("tell me something about tomorrow please")
        self.team["jarvis"].handle_stream = old
        self.assertIn("Mango", self.heard(PC))
        self.assertNotIn("Mango", self.heard(VIEW))
        await self.order("tell me a joke about penguins", VIEW, host=False)
        self.assertNotIn("Mango", "\n".join(p for a in self.team.values() for p in a.prompts))

    async def test_what_follows_from_a_private_answer_is_private_and_ends_there(self):
        """The question right after a private answer gets it as context, so its answer is private, too. The one after that starts free: otherwise nothing would ever be open again."""
        jarvis, seen = self.team["jarvis"], []

        async def told(prompt, on_delta=None):
            seen.append(prompt)
            if "about my plan" in prompt.rsplit("]", 1)[-1]:
                rights.mark(self.st)
                return "Plan Mango rests on dry weather. ", "local"
            return ("Mango again" if "Mango" in prompt else "nothing special"), "local"
        jarvis.handle_stream = told
        first = await self.order("tell me something about my plan please")
        after = await self.order("tell me more about it please")
        self.assertIn("Mango", after.reply)
        self.assertEqual((first.private, after.private), ("own", "own"))
        self.assertNotIn("Mango", self.heard(VIEW))
        third = await self.order("tell me a joke about penguins")
        self.assertEqual((third.reply, third.private), ("nothing special", ""))
        self.assertIn("nothing special", self.heard(VIEW))
        await self.order("tell me something about my plan please")
        await self.order("tell me a joke about penguins", VIEW, host=False)
        self.assertNotIn("Mango", seen[-1])

    async def test_the_audit_does_not_repeat_the_words_of_a_plan(self):
        self.st["tripwires"] = tripwires.Tripwires(self.st, store=self.dir / "w.json")
        self.st["net"] = types.SimpleNamespace(last_latency_ms=20.0, loss_pct=0, probed_at=time.time(), speed={})
        self.assertTrue((await self.st["tripwires"].arm("Plan Mango", [{"sense": "latency", "limit": 150}]))["ok"])
        self.assertIn("are off", (await self.order("end the tripwires for Plan Mango")).reply)
        self.assertTrue(self.audit.log.call_args_list)
        self.assertNotIn("Mango", text([c.args for c in self.audit.log.call_args_list]))
        self.assertNotIn("Mango", self.heard(VIEW))

    async def test_what_is_said_aloud_carries_its_mark(self):
        import tts
        p = tts.TTSPlayer.__new__(tts.TTSPlayer)
        p.enabled, p.muted, p.volume, p.conversation_mode, p.max_queue, p.mouth, p.loop = True, False, 50, False, 9, None, asyncio.get_running_loop()
        got = []
        p.q = types.SimpleNamespace(qsize=lambda: 0, put=lambda item: (got.append(item), item[1].set_result(None)))
        with rights.reading(rights.OWN):
            await p.say("Plan Mango no longer holds.")
        await p.say("Good morning.")
        self.assertEqual([x[5] for x in got], [{"private": "own"}, {}])
        self.hub.msgs.append({"type": "voice", "event": "speak", "text": got[0][0], **got[0][5]})
        self.assertNotIn("Mango", self.heard(VIEW))
        self.assertIn("Mango", self.heard(FULL))

    async def test_the_team_memory_keeps_nothing_of_the_commanders_own(self):
        import agents
        notes = []

        class Memory:
            async def write(self, *a):
                notes.append(a)
        a = agents.Avenger.__new__(agents.Avenger)
        a.name, a.history, a.team_memory = "jarvis", [], Memory()
        long = "Plan Mango rests on dry weather and on a quiet road into Pune."
        with rights.reading(rights.OWN):
            await a._keep("q", "q", long)
        self.assertEqual((notes, list(a.history)), ([], []))
        await a._keep("q", "q", long)
        self.assertEqual((len(notes), len(a.history)), (1, 1))

    async def test_a_question_about_a_plan_does_not_say_the_plan_to_others(self):
        """BUCS asks "shall I set a tripwire for Plan Mango?": the audit, AUTOPILOT's last line, the window of the PC and a NO from a phone do not repeat it."""
        import autopilot
        import sidekick
        lines = []

        async def audit(*a):
            lines.append(a)
        self.st["talk_ctx"] = {"audit": audit}
        t = types.SimpleNamespace(state=self.st, agent="jarvis", host=True, cmd=None, asked=False)
        for name, args in (("bucs_command", {"command": "set a tripwire for Plan Mango tomorrow 3 to 6 pm"}), ("tripwire_draft", {"plan": "Plan Mango"})):
            with rights.reading():
                await talk._ask(t, name, args, "this turn read outside text")
            p = self.st["talk_pending"]
            self.assertIn("Mango", text(sidekick.pending(self.st)))
            self.st["rbac"]["role"] = "observer"
            self.assertNotIn("Mango", text(sidekick.pending(self.st)), name)
            self.st["rbac"]["role"] = "commander"
            with As(VIEW):
                self.assertNotIn("Mango", text(await talk.settle(self.st, p, False)), name)
            autopilot.switch(self.st, "time")
            self.assertTrue(talk._free(t, name, args, "action"))
            self.assertNotIn("Mango", text(autopilot.public(self.st)), name)
            autopilot.switch(self.st, "off")
        self.assertEqual(len(lines), 2)
        self.assertNotIn("Mango", text(lines))
        self.assertNotIn("Mango", self.heard(VIEW))

    async def test_an_observer_reads_no_words_of_a_plan_in_shared_tasks(self):
        import connection
        import together
        await self.order("rival explanations for why Papaya does not call back")
        self.assertIn("Papaya", text(together.tasks(self.st, "pc", True)))
        self.assertTrue(connection.turns(self.st)[-1]["private"])                          # the page keeps it away from LENS
        with rights.reading() as read:
            self.assertIn("Papaya", text(await dc.r_shared(self.st, "", True)))
        self.assertEqual(read.private, "own")
        self.st["rbac"]["role"] = "observer"
        for out in (together.tasks(self.st, "pc", True), connection.turns(self.st), connection.work(self.st)):
            self.assertNotIn("Papaya", text(out))

    async def test_a_plan_in_the_middle_of_a_sentence_is_a_plan(self):
        for s in ("set a tripwire for Plan Mango tomorrow", "tell me the weather and then set a tripwire for Plan Mango", "I want a tripwire for Plan Mango tomorrow", "captain, end the tripwires for Plan Mango",
                  "find the solar invoice in my files please", "search my documents for the lease and read it to me"):
            self.assertTrue(rights.words(s, self.st), s)
        for s in ("what is a tripwire?", "how do tripwires work?", "find a cafe in Pune", "look up the weather", "open my files", "tell me a joke", ""):
            self.assertFalse(rights.words(s, self.st), s)
        for end in ("with 60% please", "with 60%, please.", "with 60 percent please"):              # a "please" at the end must not open it to everybody
            self.assertTrue(rights.words("I predict that the parcel arrives by Friday " + end, self.st), end)
        await self.order("tell me the weather and then set a tripwire for Plan Mango")
        self.assertNotIn("Mango", self.heard(VIEW))

    async def test_what_is_said_at_the_pc_is_marked_for_its_page(self):
        """The event stream of the PC's page goes into its screen report, which every device can read: the page leaves out what has a mark."""
        m = {"type": "voice", "event": "heard", "text": "set a tripwire for Plan Mango tomorrow 3 to 6 pm"}
        self.assertEqual(rights.heard(self.st, m)["private"], rights.OWN)
        self.assertNotIn("private", rights.heard(self.st, {**m, "text": "tell me a joke"}))
        with As(VIEW):
            self.assertEqual(rights.heard(self.st, m)["text"], "")
        js = {n: (ROOT / "static" / f"{n}.js").read_text(encoding="utf-8") for n in ("app", "agentlink", "sectiontools")}
        self.assertIn("if (logEvent.own) line.dataset.stays", js["app"])
        self.assertIn("logEvent.own = !!msg.private;", js["app"])
        self.assertEqual(js["agentlink"].split("function panels()")[1].split("async function report")[0].count("innerText"), 0)      # only through shown(), which leaves the marked lines out
        self.assertIn('closest("[data-stays], #smartgear-mount")', js["sectiontools"])      # a click on a reading offers no button that sends it to the AI or to the web


class Plans(t_wires.Base):
    def setUp(self):
        super().setUp()
        self.st["rbac"] = {"role": "commander"}
        self.net()

    async def arm(self):
        return (await self.t.arm("Plan Mango", [{"sense": "latency", "limit": 150}]))["plan"]

    async def test_a_break_tells_the_plan_only_to_the_commander(self):                       # rights-2
        kept, said = [], []
        self.st["timemachine"] = types.SimpleNamespace(record=lambda *a, **k: kept.append(a))

        async def say(x):
            said.append((x, rights.level()))
        self.st["tts"] = types.SimpleNamespace(enabled=True, say=say)
        p = await self.arm()
        self.clock.t += 100
        self.net(ms=900)
        await self.t.check(p)
        self.clock.t += 100
        self.net(ms=900)
        await self.t.check(p)
        self.assertEqual({m["type"] for m in self.hub.got} & {"alert", "log"}, {"alert", "log"})
        for who, sees in ((PC, True), (FULL, True), (VIEW, False)):
            with As(who):
                self.assertEqual("Mango" in text([rights.heard(self.st, m) for m in self.hub.got]), sees, who)
        self.assertTrue(kept)
        self.assertNotIn("Mango", text(kept))                                             # the TIME MACHINE is open to everybody who is signed in
        self.assertEqual([lv for _, lv in said], ["own"])

    async def test_an_observer_and_a_phone_change_no_plan_by_a_sentence(self):              # rights-5
        await self.arm()
        for role, who in (("observer", PC), ("commander", VIEW)):
            self.st["rbac"]["role"] = role
            with As(who):
                for s in ("end the tripwires for Plan Mango", "set tripwires for Plan Guava tomorrow 3 to 6 pm, as long as it stays dry", "arm the tripwires", "list my tripwires"):
                    r = await tripwires.intent(self.st, s, s.lower())
                    self.assertIsNotNone(r, s)
                    self.assertFalse(r.get("run") or r.get("do"), s)
                    self.assertNotIn("Mango", text(r["say"]), s)
        self.assertEqual([p["state"] for p in self.t.plans.values()] if isinstance(self.t.plans, dict) else [p["state"] for p in self.t.plans], ["armed"])
        self.st["rbac"]["role"] = "commander"
        for who in (PC, FULL):
            with As(who):
                r = await tripwires.intent(self.st, "end the tripwires for Plan Mango", "end the tripwires for plan mango")
                self.assertNotEqual(r["intent"], "rights")
                self.assertEqual(r["private"], rights.OWN)

    async def test_the_readers_give_a_plan_only_to_the_commander(self):                      # rights-3
        await self.arm()
        for who, sees in ((PC, True), (FULL, True), (VIEW, False)):
            with As(who), rights.reading() as read:
                self.assertEqual("Mango" in text(await dc.r_tripwires(self.st, "", True)), sees, who)
                self.assertEqual(read.private, "own" if sees else "")

    async def test_the_block_for_a_prompt_is_kept_apart_for_each_device(self):
        """The commander's block comes out of the cache with its mark, and never for a phone."""
        await self.arm()
        dc._cache.clear()
        self.addCleanup(dc._cache.clear)
        q = "do my tripwires hold?"
        for _ in range(2):
            with rights.reading() as read:
                self.assertIn("Mango", await dc.context_for(self.st, q, commander=True))
            self.assertEqual(read.private, "own")
        with As(VIEW):
            self.assertNotIn("Mango", await dc.context_for(self.st, q, commander=True))

    async def test_the_last_scan_of_the_commander_is_read_to_nobody_else(self):
        """SIDEKICK CORE tells the agents and the app what the last scan found. A phone reads only what a scan of its own kind found."""
        import connection
        import sidekick
        scan = {"ok": True, "ts": time.time(), "read": 3, "mode": "words", "items": [{"title": "Plan Mango", "why": "dry weather no longer holds"}]}
        l = lens.Lens(self.st)
        l.last = scan
        with mock.patch.object(lens, "get", lambda st: l), mock.patch.object(connection, "lines", lambda st: []), mock.patch.object(connection, "work", lambda st: []), mock.patch.object(sidekick, "is_open", lambda st: False):
            for who, sees in ((PC, True), (FULL, True), (VIEW, False)):
                with As(who), rights.reading() as read:
                    self.assertEqual("Mango" in text(await dc.r_core(self.st, "", True)), sees, who)
                    self.assertEqual(read.private, "own" if sees else "")

    async def test_tactical_gives_an_observer_only_what_its_page_shows(self):                # rights-5
        class Eng:
            async def fresh(self, *a):
                return {}

            def view(self, p, since="look", full=True):
                self.full = full
                return {"full": full, "answering": 0}

            def say(self, v):
                return "x"
        e = Eng()
        with mock.patch.object(tactical, "get", lambda st: e):
            for role, who, sees in (("commander", PC, True), ("commander", FULL, True), ("commander", VIEW, False), ("observer", PC, False)):
                self.st["rbac"]["role"] = role
                with As(who):
                    with self.assertRaises(dc.Unavailable):
                        await dc.r_tactical(self.st, "", role == "commander")
                    self.assertEqual(e.full, sees, (role, who))
                    s = "what matters right now"
                    r = await tactical.intent(self.st, s, s)
                    self.assertEqual(bool(r["no_ai"]), sees)


class Intelligence(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.st, self.role = {"rbac": {"role": "commander"}}, True

        async def audit(*a):
            pass
        app = FastAPI()
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        for m in (intelligence, intelligence.trackrecord):
            p = mock.patch.object(m, "STORE", Path(d.name) / (m.__name__ + ".json"))
            p.start()
            self.addCleanup(p.stop)
        self.look = mock.Mock(look=mock.Mock(return_value={"say": "unusual: 14 hours at the PC"}))
        p = mock.patch.object(intelligence.normal, "get", lambda st: self.look)
        p.start()
        self.addCleanup(p.stop)
        self.app = app
        app.include_router(intelligence.build_router({"state": self.st, "audit": audit, "commander": lambda: self.role, "host_only": lambda r: r.client.host == "127.0.0.1"}))

    async def ask(self, who, method, path, ip="100.64.0.9", **kw):
        with As(who):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app, client=(ip, 5)), base_url="https://pc.example.ts.net") as c:
                return await c.request(method, "/api/intelligence" + path, **kw)

    async def test_the_routes_ask_for_every_right(self):                                    # rights-4
        self.assertEqual((await self.ask(VIEW, "GET", "")).status_code, 403)
        self.assertEqual((await self.ask(VIEW, "GET", "/record")).status_code, 403)
        for who, ip in ((FULL, "100.64.0.9"), (PC, "127.0.0.1")):
            self.assertNotEqual((await self.ask(who, "GET", "/record", ip)).status_code, 403)

    async def test_what_answers_only_at_the_pc_answers_no_phone_through_its_page(self):
        """RUN IT ON MY PC presses in the PC's own page: the request comes from this computer, but a phone reads the result."""
        self.assertEqual((await self.ask(FULL, "GET", "/normal", "127.0.0.1")).status_code, 403)
        self.assertNotEqual((await self.ask(PC, "GET", "/normal", "127.0.0.1")).status_code, 403)

    async def test_find_and_normal_by_a_sentence_only_at_the_pc(self):                       # rights-7
        s = "what is my normal"
        for who, sees in ((PC, True), (FULL, False)):
            with As(who):
                r = await intelligence.intent(self.st, s, s)
                said = await r["run"](None)
                self.assertEqual("14 hours" in text(said), sees, who)
                self.assertEqual(r["private"], rights.HERE if sees else "")
        with As(VIEW):
            self.assertIsNone(await intelligence.intent(self.st, s, s))
        self.st["rbac"]["role"] = "observer"
        self.assertIsNone(await intelligence.intent(self.st, s, s))                      # rights-5

    async def test_what_is_for_the_pc_only_is_not_on_the_line_of_a_phone(self):
        m = {"type": "cmd", "stage": "done", "text": "find the lease", "reply": "lease.pdf", "private": rights.HERE}
        for who, sees in ((PC, True), (FULL, False), (VIEW, False)):
            with As(who):
                got = rights.heard(self.st, m)
                self.assertEqual((got["reply"], got["text"]), ("lease.pdf", "find the lease") if sees else ("", ""), who)

    async def test_rhythm_and_camera_are_read_only_at_the_pc(self):                          # rights-3
        class Move:
            async def facts(self, q, mine=False):
                return {"source": "x", **({"my_rhythm": {"today_min": 501}} if mine else {})}
        self.st["movement"] = Move()
        with mock.patch.object(movement, "of", lambda st: st["movement"]):
            for who, sees in ((PC, True), (FULL, False), (VIEW, False)):                     # GET /api/movement/private refuses a phone with FULL CONTROL, too
                with As(who):
                    self.assertEqual("501" in text(await dc.r_movement(self.st, "my rhythm", True)), sees, who)

    async def test_the_last_question_is_read_only_by_the_commander(self):                    # rights-3
        with mock.patch.object(intelligence, "told", lambda st, own, q="": {"last_question": "Mango"} if own else {}):
            for who, sees in ((PC, True), (FULL, True), (VIEW, False)):
                with As(who):
                    self.assertEqual("Mango" in text(await dc.r_intelligence(self.st, "", True)), sees, who)


class Doors(unittest.IsolatedAsyncioTestCase):
    async def test_a_phone_cannot_start_the_count_of_wrong_numbers_again(self):             # rights-6
        class Auth:
            is_locked = staticmethod(lambda d: False)
            record_failure = staticmethod(lambda d: None)

        async def seek():
            return {"ok": True, "ips": [], "phones": []}
        p = pairing.Pairing(Auth(), {}, lambda: True, seek, lambda: 1000.0)
        p.start("control")
        n = p.number()
        wrong = f"{(int(n) + 1) % 10 ** 8:08d}"
        for i in range(pairing.MISSES):
            p.hand("p1", "100.64.0.9", number=True)                                       # a paired phone asks for a number of its own between the tries
            await p.claim(wrong, "k" * 32, "x", f"100.64.1.{i}")
        self.assertFalse(p.live["num"], "the number on the PC ends after ten wrong tries, whatever a phone does")
        p.end()
        p.hand("p1", "100.64.0.9", number=True)
        self.assertEqual(p.missed, 0)                                                     # no code on the PC: the phone's own number starts fresh

    async def test_a_glance_key_with_other_letters_is_a_no_and_no_fault(self):              # rights-9
        with tempfile.TemporaryDirectory() as d:
            g = sg.Glance(Path(d) / "g.json")
            w = g.hello("Headset")
            self.assertTrue(g.claim(w["id"], "\u00e9")["over"])
            self.assertTrue(g.claim(w["id"], w["key"])["waiting"])

    async def test_a_watch_shows_no_heart_while_an_observer_has_the_pc(self):
        role = [True]
        with tempfile.TemporaryDirectory() as d:
            h = hl.Health(Path(d))
            self.addCleanup(h.close)
            asked = []

            async def read(section):
                asked.append(section)
                return {"ok": False}

            async def audit(*a):
                pass
            app = FastAPI()
            g = sg.Glance(Path(d) / "g.json")
            app.include_router(sg.build_router({"state": {"healthlink": h, "glance": g}, "audit": audit, "commander": lambda: role[0], "host_only": lambda r: True, "hands": lambda r: True, "links": None, "read": read, "home": lambda: None}))
            head = {"cookie": f"{sg.COOKIE}={g.let('Headset')}"}
            next(iter(g.items))["cards"] = ["heart"]
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("100.64.0.9", 5)), base_url="https://pc.example.ts.net", headers=head) as c:
                for on in (True, False):
                    role[0] = on
                    self.assertEqual(len((await c.get("/api/glance/feed")).json()["cards"]), int(on))
            h.close()


class LensLooks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.h = hl.Health(Path(d.name))
        self.addCleanup(self.h.close)
        self.h.set["keep"] = True
        self.h.add([hl.sample("heart_rate", 143, "bpm", time.time())], "garmin")
        self.brain = types.SimpleNamespace(mode="llm", provider=None)                      # a model that is not on this PC
        self.st = {"healthlink": self.h, "brain": self.brain, "rbac": {"role": "commander"}, "hub": t_wires.Hub()}
        self.sent = []

        async def explain(sid, title, words, question=""):
            self.sent.append(words)
            return {"ok": True, "answer": "x"}
        self.st["lens"] = lens.Lens(self.st)
        p = mock.patch.object(lens, "get", lambda st: self.st["lens"])
        p.start()
        self.addCleanup(p.stop)
        self.st["lens"].explain = explain
        app = FastAPI()
        app.include_router(lens.build_router({"state": self.st, "audit": lambda *a: None, "commander": lambda: True}))
        self.c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.c.aclose)

    async def look(self, **more):
        return (await self.c.post("/api/lens", json={"id": "smartgear-mount", "title": "SMART DEVICES", "text": "heart rate 143 bpm", **more})).json()

    async def test_a_body_reading_goes_to_no_cloud_model(self):                              # rights-8
        r = await self.look()
        self.assertFalse(r["ok"])
        self.assertIn("AGENTS MAY READ", r["error"])
        await self.look(id="")
        self.assertEqual(self.sent, [])
        self.h.set["agents"]["garmin"] = True                                             # the switch is on
        self.assertTrue((await self.look())["ok"])
        self.h.set["agents"]["garmin"] = False
        self.brain.mode, self.brain.provider = "offline", types.SimpleNamespace(base_url="http://127.0.0.1:11434")
        self.assertTrue((await self.look())["ok"])                                        # a model on this PC

    async def test_a_quiet_strap_and_a_damaged_store_count_as_readings(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            h = hl.Health(Path(d))
            self.assertFalse(h.withheld())                                                # nothing was ever read
            h.live["Strap"] = {"state": "gone", "values": {"heart_rate": {"v": 143, "t": 0}}}
            self.assertTrue(h.withheld())
            h.live.clear()
            h.db_path.write_bytes(b"this is no database " * 300)
            self.assertTrue(h.withheld())
            h.close()

    async def test_the_page_leaves_out_what_a_section_promises_to_keep_here(self):
        """MY RHYTHM, MY CAMERA, NORMAL, FIND, the meter and the private lines of TACTICAL: pressed in a browser, here only that the marks are there."""
        self.assertFalse((await self.c.get("/api/lens")).json()["here"])
        js = {n: (ROOT / "static" / f"{n}.js").read_text(encoding="utf-8") for n in ("forge", "movement", "intelligence", "dumbthings", "tactical", "agentlink")}
        self.assertIn('querySelectorAll("[data-stays]")', js["forge"])
        self.assertIn('id="mv-own" data-stays', js["movement"])
        self.assertIn('k === "normal" || k === "find" ? " data-stays"', js["intelligence"])
        self.assertIn('tab === "power" || tab === "meter" ? " data-stays"', js["dumbthings"])
        self.assertIn('x.private ? "data-stays "', js["tactical"])
        for m in ("smartgear", "tripwires", "intelligence", "things", "tactical", "movement", "skywindow"):      # the page's report of itself, which every device's agent may read
            self.assertIn(f"#{m}-mount", js["agentlink"])

    async def test_the_scan_of_the_commander_is_not_the_scan_of_a_phone(self):
        async def ran(state, l, own=True):
            await asyncio.sleep(0)
            return {"ok": True, "items": ["Plan Mango"] if own else []}
        with mock.patch.object(lens, "_scan", ran):
            with As(VIEW):
                b = asyncio.create_task(lens.scan(self.st))
            a = await lens.scan(self.st)
            self.assertIn("Mango", text(a))
            self.assertNotIn("Mango", text(await b))
        self.st["lens"].last = {"ok": True, "items": ["Plan Mango"]}
        self.assertIn("Mango", (await self.c.get("/api/lens")).text)
        with As(VIEW):
            self.assertNotIn("Mango", (await self.c.get("/api/lens")).text)
        m = {"type": "sweep", "stage": "done", "items": ["Plan Mango"], "private": "own", "others": {"type": "sweep", "stage": "done", "ok": False, "error": "over"}}
        with As(VIEW):
            self.assertEqual(rights.heard(self.st, m)["error"], "over")                   # its button does not wait for ever


class Push(t_push.Sending):
    """Only the one new test: the others of Sending belong to test_webpush."""

    async def test_a_private_warning_goes_only_to_a_phone_with_full_control(self):          # rights-2
        for pid in ("one", "two"):
            await self.p.put(pid, t_push.sub(t_push.APPLE if pid == "one" else t_push.GOOGLE), "https://test-pc.tail0000.ts.net", {})
            self.p.wish(pid, {"warn": True})
        self.out.clear()
        await self.p.alert({"severity": "warning", "title": "Tripwire: Plan Mango", "detail": "x", "private": "own"})
        self.assertEqual([u for u, _, _ in self.out], [t_push.APPLE])
        self.out.clear()
        await self.p.alert({"severity": "critical", "title": "Quake", "detail": "M5"})
        self.assertEqual({u for u, _, _ in self.out}, {t_push.APPLE, t_push.GOOGLE})


for _n in [n for n in dir(t_push.Sending) if n.startswith("test_")]:
    setattr(Push, _n, None)


class Things(t_things.Case):
    async def test_notes_and_readings_are_the_commanders(self):
        t = self.thing("Kitchen meter")
        t["notes"] = "The key is under the mat"
        self.th.meter(t["id"], "electricity", "kWh")
        self.th.reading(t["id"], "1000")
        self.th.state["rbac"] = {"role": "commander"}
        mine, theirs = text(self.th.snapshot(True)), text(self.th.snapshot(False))
        self.assertIn("under the mat", mine)
        self.assertIn("1000", mine)
        self.assertNotIn("under the mat", theirs)
        got = next(x for x in self.th.snapshot(False)["things"] if x["id"] == t["id"])
        self.assertEqual((got["meter"]["readings"], got["veiled"]), ([], True))
        self.assertNotIn("1000", text(got))
        import labels
        self.assertNotIn("under the mat", text(labels.card(t, self.th.today(), False)))

    async def test_what_its_routes_refuse_no_sentence_does(self):                            # rights-5
        import dumbthings as du
        t = self.thing("Kitchen meter")
        self.th.meter(t["id"], "electricity", "kWh")
        self.th.state["things"] = self.th
        s = "the kitchen meter shows 1234"
        if (du.understand(s, self.th) or {}).get("do") != "reading":
            s = "kitchen meter reading 1234"
        self.assertEqual(du.understand(s, self.th)["do"], "reading")
        for role, who in (("observer", PC), ("commander", VIEW)):
            self.th.state["rbac"] = {"role": role}
            with As(who):
                r = await du.intent(self.th.state, s, s)
                self.assertEqual(r["intent"], "rights")
                self.assertNotIn("run", r)
        self.assertNotIn("1234", text(self.th.snapshot(True)))
        self.th.state["rbac"] = {"role": "commander"}
        with As(FULL):
            self.assertEqual((await du.intent(self.th.state, s, s))["private"], rights.OWN)


class Runs(unittest.IsolatedAsyncioTestCase):
    async def test_the_output_of_a_run_that_read_a_plan_is_the_commanders(self):
        from agentos_workflows import Studio
        with tempfile.TemporaryDirectory() as d:
            st = {"rbac": {"role": "commander"}}

            async def ask(q, a, policy):
                rights.mark(st)
                return {"ok": True, "answer": "Plan Mango rests on dry weather", "steps": [], "decision": {}}
            s = Studio(Path(d), ask=ask, run_tool=None, request_approval=None, tool_names=lambda: set())
            a = s.upsert_agent({"name": "Scout", "tools": []})
            aid = (a.get("agent") or {}).get("id") or next(iter(s.agents))
            await s.run_agent(aid, "how is my plan?", wait=True)
            self.assertEqual(s.runs[0]["private"], "own")
            for who, sees in ((PC, True), (VIEW, False)):
                with As(who):
                    self.assertEqual("Mango" in text(s.snapshot(lambda r: rights.hears(st, r.get("private")))["runs"]), sees, who)


    async def test_a_no_from_a_phone_does_not_tell_it_the_plan(self):
        """Everybody who is signed in may say NO to an approval of AI CORE; the answer does not repeat what was asked."""
        import agentos
        import agentos_tools
        reg = agentos_tools.ToolRegistry()
        core = types.SimpleNamespace(state={"rbac": {"role": "commander"}}, tools=reg)

        async def decide(aid, yes, commander):
            return await reg.decide_approval(aid, yes, agentos_tools.ToolContext(commander=commander))

        async def nothing(*a, **k):
            pass
        core.decide_approval, core.broadcast_change = decide, nothing
        app = FastAPI()
        with mock.patch.object(agentos, "get", lambda *a, **k: core):
            app.include_router(agentos.build_router({"state": core.state, "audit": nothing, "commander": lambda: True, "host_only": lambda r: False, "hands": lambda r: False}))
            for who, sees in ((VIEW, False), (FULL, True)):
                with rights.reading(rights.OWN):
                    a = reg.request_approval("notify", {"message": "Plan Mango"}, None)
                with As(who):
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                        r = await c.post("/api/agentos/approvals/" + a["id"], json={"approve": False})
                self.assertTrue(r.json()["ok"], r.text)
                self.assertEqual("Mango" in r.text, sees, who)


class Voice(unittest.IsolatedAsyncioTestCase):
    async def test_what_the_microphone_wrote_down_is_not_told_to_others(self):
        import main
        said = [{"text": "set a tripwire for Plan Mango tomorrow 3 to 6 pm", "outcome": "x"}, {"text": "tell me a joke", "outcome": "x"}]
        with mock.patch.dict(main.state, {"voice": types.SimpleNamespace(diagnostics=lambda: {"utterances": list(said)}), "rbac": {"role": "commander"}}):
            self.assertIn("Mango", text(await main.voice_diagnostics()))
            with As(VIEW):
                got = text(await main.voice_diagnostics())
            self.assertNotIn("Mango", got)
            self.assertIn("joke", got)

    async def test_a_plan_is_no_habit(self):
        import memory
        m = memory.OperatorMemory.__new__(memory.OperatorMemory)
        m.data, m.save = {"patterns": {"voice_commands": {}}}, lambda: None
        for s in ("Set a tripwire for Plan Mango tomorrow 3 to 6 pm", "Open the map"):
            m.record_command(s, {})
        self.assertEqual(m.data["patterns"]["voice_commands"], {"open the map": 1})


class OverTheAir(unittest.TestCase):
    """A whole BUCS: the PC on one side, a phone that may see and ask and one with FULL CONTROL on the other."""
    ask, say = t_v107.OverTheAir.ask, classmethod(t_v107.OverTheAir.say.__func__)

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="ucs-tail-"))
        st = t_v107.status()
        st["Peer"]["b"]["Online"] = True
        cls.say(st, t_v107.SERVE)
        if os.name == "nt":
            (cls.dir / "tailscale.bat").write_text('@if "%1"=="serve" (type "%~dp0serve.json") else (type "%~dp0status.json")\r\n')
        else:
            f = cls.dir / "tailscale"
            f.write_text('#!/bin/sh\ncase "$1" in serve) cat "$(dirname "$0")/serve.json";; *) cat "$(dirname "$0")/status.json";; esac\n')
            f.chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": str(cls.dir) + os.pathsep + os.environ.get("PATH", "")}):
            cls.s = IsolatedServer(owner=True).start()
        cls.pc, cls.view, cls.full = ({}, ""), ({}, t_v107.PHONE), ({}, t_v107.OTHER)
        me = cls("test_one_day")
        for who, right in ((cls.view, "view"), (cls.full, "control")):
            me.ask(cls.pc, "/api/mobile/pair", {"right": right})
            n = me.ask(cls.pc, "/api/mobile/pair/number", {})[1]["number"]
            assert me.ask(who, "/api/pair", {"token": n, "key": right[0] * 32, "name": right})[1]["ok"], right

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def listen(self, who, work):
        """What the live line of this device carries while work() runs, and what it replays to a new line afterwards."""
        import websockets
        jar, ip = who
        head = {**({"X-Forwarded-For": ip, "X-Forwarded-Proto": "https"} if ip else {}), **({"Cookie": "; ".join(f"{k}={v}" for k, v in jar.items())} if jar else {})}

        async def go(during):
            got = []
            async with websockets.connect(self.s.base.replace("http", "ws") + "/ws", additional_headers=head, max_size=None) as w:
                t = threading.Thread(target=during, daemon=True)
                t.start()
                quiet = 0
                while t.is_alive() or quiet < 2:
                    try:
                        got.append(await asyncio.wait_for(w.recv(), .5))
                    except asyncio.TimeoutError:
                        quiet += 1
            return "\n".join(m if isinstance(m, str) else m.decode() for m in got)
        return asyncio.run(go(work)) + asyncio.run(go(lambda: None))

    def order(self, words, who=None):
        r = self.ask(who or self.pc, "/api/command", {"text": words, "source": "api"})[1]
        for _ in range(80):
            d = self.ask(who or self.pc, "/api/mobile/reply/" + r["id"])[1]
            if d.get("stage") in ("done", "failed", "cancelled"):
                return r["id"], d.get("reply") or ""
            time.sleep(.2)
        self.fail("no answer")

    def test_a_refused_field_is_not_repeated(self):
        for bad in ("x" * 9000, "\ud800" * 9000):                        # half letters once ended in a server fault
            code, r = self.ask(({}, t_v107.OTHER), "/api/pair", {"token": bad, "key": "k" * 32, "name": "x"})
            self.assertEqual(code, 422)
            self.assertIn("token", r["detail"][0]["loc"])
            self.assertLess(len(text(r)), 400)

    def test_one_day(self):
        now, got = time.time(), {}
        self.assertEqual(self.ask(self.pc, "/api/healthlink/settings", {"keep": True})[0], 200)
        self.ask(self.pc, "/api/healthlink/live", {"device": "Strap", "state": "live", "samples": [{"type": "heart_rate", "value": 143, "unit": "bpm", "time": now}]})
        self.assertTrue(self.ask(self.pc, "/api/tripwires", {"name": "Plan Mango", "text": "Plan Mango", "wires": [{"sense": "memory", "limit": 99}]})[1]["ok"])

        def work():
            got["pulse"] = self.order("what's my heart rate?")
            got["plan"] = self.order("list my tripwires")
        seen = self.listen(self.view, work)
        self.assertIn("143", got["pulse"][1])
        self.assertIn('"done"', seen)
        self.assertNotIn("143 beats", seen)                                                # rights-0
        self.assertNotIn("Mango", seen)                                                    # rights-2, rights-5
        self.assertIn("143 beats", self.listen(self.full, lambda: self.order("what's my heart rate?")))      # over https nothing is lost
        for who, sees in ((self.view, False), (self.full, True), (self.pc, True)):
            self.assertEqual("143 beats" in text(self.ask(who, "/api/engine")[1]), sees)
            self.assertEqual("143" in text(self.ask(who, "/api/mobile/reply/" + got["pulse"][0])[1].get("reply")), sees)
            self.assertEqual("Mango" in text(self.ask(who, "/api/dashboard/context/read/tripwires")[1]), sees)      # rights-3
            self.assertEqual(self.ask(who, "/api/intelligence")[0], 200 if sees else 403)   # rights-4
        for path in ("/api/timeline/events", "/api/enterprise", "/api/mobile/section/tripwires", "/api/dashboard/context/last", "/api/things", "/api/team-memory", "/api/tactical"):
            out = text(self.ask(self.view, path)[1])
            self.assertNotIn("Mango", out, path)
            self.assertNotIn("143 beats", out, path)
        # a plan that is ended by a sentence, and one that is armed: nothing of it on the line of the phone
        seen = self.listen(self.view, lambda: (self.order("end the tripwires for Plan Mango", self.full), self.ask(self.pc, "/api/tripwires", {"name": "Plan Mango", "text": "Plan Mango", "wires": [{"sense": "memory", "limit": 99}]})))
        self.assertIn('"done"', seen)
        self.assertNotIn("Mango", seen)
        self.assertNotIn("Mango", text(self.ask(self.view, "/api/enterprise")[1]))
        plans = self.ask(self.pc, "/api/tripwires")[1]["counts"]["plans"]
        # an observer at the PC
        self.ask(self.pc, "/api/role", {"role": "observer"})
        try:
            for s in ("what's my heart rate?", "list my tripwires", "end the tripwires for Plan Mango"):
                r = self.order(s)[1]
                self.assertNotIn("143", r, s)
                self.assertNotIn("rests on", r, s)
            self.assertEqual(self.ask(self.pc, "/api/tripwires")[1]["counts"]["plans"], plans)
        finally:
            self.ask(self.pc, "/api/role", {"role": "commander"})


if __name__ == "__main__":
    unittest.main()
