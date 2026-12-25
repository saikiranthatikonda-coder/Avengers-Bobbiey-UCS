"""v10 REFLEX: SIDEKICK uses real controls. The windows here are made up; no real window, key or pointer is touched.
The helper process itself is tried on a real window of our own in .github/workflows/integrations.yml (Windows)."""

import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import computeruse  # noqa: E402
import computeruse_core as core  # noqa: E402
import reflex  # noqa: E402


def ctl(n, kind, name, **kw):
    return {"id": n, "kind": kind, "name": name, "rect": [0, 0, 10, 10], **kw}


FORM = [ctl(1, "field", "First name"), ctl(2, "field", "Email", value="a@example.com"), ctl(3, "password", "Password"), ctl(4, "list", "Office", value="Pune"),
        ctl(5, "checkbox", "Newsletter", on=False), ctl(6, "button", "Save (Ctrl+S)"), ctl(7, "button", "Delete everything"), ctl(8, "tab", "Details"),
        ctl(9, "field", "Search"), ctl(10, "button", "Send"), ctl(11, "link", "Remove"), ctl(12, "link", "Remove")]
WIN = {"hwnd": 100, "title": "Customer form", "app": "forms", "front": True, "small": False}


class FakeHands:
    def __init__(self, items=None, windows=None, title="Customer form", words=()):
        self.items, self.wins, self.title, self.words = [dict(i) for i in items or FORM], [dict(w) for w in windows or [WIN]], title, list(words)
        self.did, self.closed, self.gone, self.reads, self.slow, self.opens = [], 0, set(), 0, 0.0, []

    async def ask(self, op, wait=0, **kw):
        await asyncio.sleep(self.slow)
        if op == "windows":
            return {"windows": [dict(w) for w in self.wins]}
        if op == "read":
            self.reads += 1
            w = next((w for w in self.wins if w["hwnd"] == kw["hwnd"]), self.wins[0])
            return {"hwnd": w["hwnd"], "title": w["title"], "app": w["app"], "items": [dict(i) for i in self.items], "words": list(self.words), "ms": 1}
        if op == "act":
            if kw["n"] in self.gone:
                return {"ok": False, "error": "gone"}
            it = next(i for i in self.items if i["id"] == kw["n"])
            self.did.append((kw["do"], it["name"], kw.get("text", "")))
            if kw["do"] == "set":
                it["value"] = kw["text"]
            if kw["do"] in ("set", "focus"):
                self.cursor_to(kw["n"])
            return {"ok": True}
        if op in ("type", "keys"):
            self.did.append((op, "", kw.get("text") or "+".join(kw["keys"])))
        if op == "cursor":                                    # as the real helper: where the keyboard is now, not when the window was read
            i, w = next((i for i in self.items if i.get("focus")), {}), next((w for w in self.wins if w["hwnd"] == kw.get("hwnd")), self.wins[0])
            return {"hwnd": w["hwnd"], "title": w["title"], "app": w["app"], "kind": i.get("kind", "page"), "name": i.get("name", "text")}
        if op == "arrive":
            new = [w for w in self.wins if w["hwnd"] not in dict(kw["before"])]
            self.did.append(("arrive", kw.get("app", ""), bool(kw.get("page"))))
            return {"ok": True, "seen": bool(new), "front": bool(new) and not new[0].get("stuck"), **({k: new[0][k] for k in ("hwnd", "title", "app")} if new else {})}
        if op == "launch":
            self.did.append(("launch", "", kw["id"]))
            self.wins += self.opens
        if op == "keys" and kw["keys"] == ["tab"]:
            at = next((k for k, i in enumerate(self.items) if i.get("focus")), -1)
            self.cursor_to(self.items[(at + 1) % len(self.items)]["id"])
        return {"ok": True, "hwnd": 100}

    def cursor_to(self, n):
        for i in self.items:
            i.pop("focus", None)
            if i["id"] == n:
                i["focus"] = True

    async def apps(self):
        return [{"name": "Notepad", "id": "np"}, {"name": "Paint", "id": "pt"}]

    def close(self):
        self.closed += 1


class Session:
    """An AI that writes its answer piece by piece."""
    line = object()

    def __init__(self, answers, gap=0.0):
        self.answers, self.gap, self.asked, self.wrote, self.closed = list(answers), gap, [], [], False

    async def ask(self, text, images=(), on_delta=None, timeout=60):
        self.asked.append(text)
        a = self.answers.pop(0)
        for part in a.splitlines(keepends=True):
            await on_delta(part)
            self.wrote.append(asyncio.get_running_loop().time())
            await asyncio.sleep(self.gap)
        return a

    def close(self):
        self.closed = True


class Brain:
    mode = "llm"

    def __init__(self, s):
        self.s = s

    def open_session(self, *key):
        self.key = key
        return self.s


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = []

    async def asyncTearDown(self):
        self.tmp.cleanup()

    def engine(self, hands, answers=(), gap=0.0):
        self.ai = Session(answers, gap)

        async def audit(a, d=""):
            self.log.append((a, d))
        st = {"reflex_hands": hands, "brain": Brain(self.ai)}
        eng = computeruse.Engine({"state": st, "audit": audit, "commander": lambda: True, "host_only": lambda r: True}, Path(self.tmp.name))
        eng.direct_fn, eng.perm = reflex.stage, {"ok": True, "ts": 9e12}

        async def never(*a):
            raise AssertionError("the picture method must not run here")
        eng.executor = never
        return eng

    async def go(self, eng, task, answer=None):
        r = await eng.start_task(task)
        self.assertTrue(r["ok"], r)
        for _ in range(600):
            await asyncio.sleep(0.005)
            p = eng.ctl.pending
            if p and answer:
                (eng.reply if p["kind"] == "question" else eng.decide)(answer)
            if eng.runner.done():
                break
        return eng.task


class Names(unittest.TestCase):
    view = {"hwnd": 100, "items": FORM, "words": []}
    apps = [{"name": "Notepad", "id": "np"}, {"name": "Paint", "id": "pt"}]

    def q(self, t, **kw):
        return reflex.quick(t, self.view, kw.get("windows", [WIN]), self.apps)

    def test_plain_commands(self):
        for text, want in {
            "click save": [("press", 6)], "Please press the Save button.": [("press", 6)], "tap on details": [("press", 8)],
            "type Asha in the first name field": [("set", 1, "Asha")], "set the email to asha@example.com": [("set", 2, "asha@example.com")],
            "choose Chennai in office": [("choose", 4, "Chennai")], "tick newsletter": [("on", 5)], "uncheck the Newsletter box": [("off", 5)],
            "type Asha in first name, tick newsletter and click save": [("set", 1, "Asha"), ("on", 5), ("press", 6)],
            'write "press Send, then go" in search': [("set", 9, "press Send, then go")], "press ctrl+s": [("keys",)], "type hello there": [("type",)],
            "open notepad then type hi": [("open",), ("type",)],
        }.items():
            got = self.q(text)
            self.assertIsNotNone(got, text)
            for g, w in zip(got, want, strict=True):
                self.assertEqual((g["do"], *([g["n"]] if len(w) > 1 else []), *([g["text"]] if len(w) > 2 else [])), w, text)

    def test_anything_unclear_is_left_to_the_ai(self):
        for t in ("click remove", "click the blue thing", "reply to the last email politely", "type a short poem about rain", "write a reply to Asha",
                  "book the cheapest flight", "open the report and summarise it", "tick details", "open notepad and click save", "in excel, click save", ""):
            self.assertIsNone(self.q(t), t)

    def test_the_same_name_twice_is_never_guessed(self):
        self.assertIsNone(reflex.find(FORM, "remove", reflex.PRESSABLE))
        both = [ctl(1, "item", "Inbox"), ctl(2, "button", "Inbox")]
        self.assertEqual(reflex.find(both, "inbox", reflex.PRESSABLE)["id"], 2)

    def test_what_the_ai_sees(self):
        v = {"hwnd": 1, "title": "T", "app": "x", "items": [ctl(1, "field", "Note", value="4111 1111 1111 1111"), ctl(2, "field", 'He said "hi"', value="ok")], "words": ["sk-ant-REDACTED", "fine"]}
        s = reflex.show(v, [])
        self.assertNotIn("4111", s)
        self.assertNotIn("abcdefghijkl", s)
        self.assertIn("fine", s)
        w = {**v, "items": [*v["items"][:1], ctl(2, "field", 'He said "hi"', value="new")]}
        d = reflex.show(w, [], v)
        self.assertIn("CHANGED SINCE", d)
        self.assertIn('"new"', d)

    def test_steps_in_untidy_answers(self):
        self.assertEqual([s["do"] for s in reflex.steps_in('```json\n[{"do":"press","n":1},{"do":"read"}]\n``` and {"x":1} {broken')], ["press", "read"])

    def test_the_estimate_is_the_published_model(self):
        self.assertAlmostEqual(reflex.by_hand("press"), 1.35 + 1.1 + 0.2, places=2)
        self.assertGreater(reflex.by_hand("set", "x" * 100), 28)

    def test_bucs_own_windows(self):
        for t in ("BUCS · STARK INDUSTRIES × BOBBIEY - Google Chrome", "BUCS SIDEKICK", "BUCS"):
            self.assertTrue(reflex.OWN.match(t), t)
        for t in ("GitHub - Avengers-Bobbiey-UCS", "Bucs score today", "BUCS speed test form"):
            self.assertFalse(reflex.OWN.match(t), t)


class Doing(Base):
    async def test_plain_command_needs_no_ai(self):
        h = FakeHands()
        t = await self.go(self.engine(h), "type Asha in first name, tick newsletter and click save")
        self.assertEqual(t["status"], "done", t["error"])
        self.assertEqual(h.did, [("set", "First name", "Asha"), ("on", "Newsletter", ""), ("press", "Save (Ctrl+S)", "")])
        self.assertEqual(self.ai.asked, [])
        self.assertIn("an estimate", t["summary"])
        self.assertEqual(sum(1 for a, _ in self.log if a == "computeruse.action"), 3)

    async def test_steps_run_while_the_ai_is_still_writing(self):
        h = FakeHands()
        eng = self.engine(h, ['{"do":"set","n":1,"text":"Asha"}\n{"do":"on","n":5}\n{"do":"press","n":6}\n{"do":"done","say":"The form is saved."}\n'], gap=0.05)
        when = []
        ask = h.ask

        async def timed(op, wait=0, **kw):
            if op == "act":
                when.append(asyncio.get_running_loop().time())
            return await ask(op, **kw)
        h.ask = timed
        t = await self.go(eng, "fill in the form for Asha")
        self.assertEqual((t["status"], len(h.did)), ("done", 3))
        self.assertLess(when[0], self.ai.wrote[1])             # the first step ran before the second line was written
        self.assertTrue(t["summary"].startswith("The form is saved."))
        self.assertEqual(eng.state["brain"].key, reflex.KEY)
        self.assertTrue(self.ai.closed)

    async def test_problems_go_back_to_the_ai(self):
        h = FakeHands()
        t = await self.go(self.engine(h, ['{"do":"press","n":99}\n{"do":"press","n":6}\n', '{"do":"done","say":"Nothing to save."}']), "sort this out")
        self.assertEqual(h.did, [])                            # nothing after a failed step
        self.assertIn("PROBLEM: there is no control 99", self.ai.asked[1])
        self.assertEqual(t["status"], "done")

    async def test_a_redrawn_control_is_found_again(self):
        h = FakeHands()
        h.gone.add(6)
        ask = h.ask

        async def redraw(op, wait=0, **kw):
            r = await ask(op, **kw)
            if r.get("error") == "gone":
                h.items[5] = ctl(66, "button", "Save (Ctrl+S)")
            return r
        h.ask = redraw
        await self.go(self.engine(h), "click save")
        self.assertEqual(h.did, [("press", "Save (Ctrl+S)", "")])

    async def test_pictures_when_the_controls_are_not_enough(self):
        h = FakeHands()
        eng = self.engine(h, ['{"do":"picture","why":"a drawing"}'])
        done = []

        async def pick(adapter):
            done.append(adapter)
            return {"ok": False, "error": "no vision model available"}
        eng._pick_adapter = pick
        t = await self.go(eng, "colour the cat")
        self.assertEqual(len(done), 1)                         # the picture method was asked for
        self.assertEqual(t["status"], "failed")
        self.assertIn("no vision model", t["error"])


class Gate(Base):
    async def test_delete_and_send_ask_with_the_real_name(self):
        for cmd, name in (("click delete everything", "Delete everything"), ("press send", "Send")):
            h = FakeHands()
            t = await self.go(self.engine(h), cmd, "approve")
            self.assertEqual([d[1] for d in h.did], [name])
            self.assertEqual(t["steps"][0]["gate"]["verdict"], "approve")

    async def test_no_means_no(self):
        h = FakeHands()
        await self.go(self.engine(h, ['{"do":"press","n":10}\n', '{"do":"done","say":"I did not send it."}']), "click send", "deny")
        self.assertEqual(h.did, [])
        self.assertIn("said no", self.ai.asked[0])

    async def test_yes_is_judged_by_the_question_above_it(self):
        yes = ctl(1, "button", "Yes", near="Do you want to permanently delete these 14 files?")
        for it, asks in ((yes, True), ({**yes, "near": "Show the ruler?"}, False)):
            h = FakeHands([it])
            eng = self.engine(h)
            t = await self.go(eng, "click yes", "approve")
            self.assertEqual(bool(t["steps"][0]["gate"]), asks, it["near"])

    async def test_enter_in_a_chat_asks(self):
        chat = {**WIN, "title": "Asha - WhatsApp", "app": "WhatsApp"}
        for win, focus, asks in ((chat, "Type a message", True), (WIN, "Search", False), ({**WIN, "app": "notepad"}, "Text", False)):
            h = FakeHands([ctl(1, "field", focus, focus=True)], [win])
            t = await self.go(self.engine(h), "press enter", "approve")
            self.assertEqual(bool(t["steps"][0]["gate"]), asks, win["title"])

    async def test_the_ai_can_ask_first(self):
        h = FakeHands()
        t = await self.go(self.engine(h, ['{"do":"press","n":8,"ask_first":"this orders the item"}\n{"do":"done","say":"ok"}']), "do it", "approve")
        self.assertEqual(t["steps"][0]["gate"]["verdict"], "approve")

    async def test_secrets_go_to_the_human(self):
        h = FakeHands()
        eng = self.engine(h, ['{"do":"set","n":1,"text":"4111 1111 1111 1111"}'])
        await eng.start_task("pay with my card")
        for _ in range(200):
            await asyncio.sleep(0.005)
            if eng.status() == "taken_over":
                break
        self.assertEqual(eng.status(), "taken_over")
        self.assertEqual(h.did, [])
        self.assertNotIn("4111", json.dumps(self.log))
        eng.stop("test")

    async def test_password_fields_are_never_filled(self):
        h = FakeHands()
        eng = self.engine(h, ['{"do":"set","n":3,"text":"hello"}'])
        await eng.start_task("log me in")
        for _ in range(200):
            await asyncio.sleep(0.005)
            if eng.status() == "taken_over":
                break
        self.assertEqual((eng.status(), h.did), ("taken_over", []))
        eng.stop("test")

    async def test_long_addresses_with_data_ask(self):
        h = FakeHands()
        eng = self.engine(h, ['{"do":"url","url":"https://x.example/?q=' + "a" * 90 + '"}\n', '{"do":"done","say":"no"}'])
        t = await self.go(eng, "look something up", "deny")
        self.assertEqual(t["steps"][0]["gate"]["category"], "send")

    async def test_bucs_never_presses_its_own_buttons(self):
        own = {"hwnd": 7, "title": "BUCS · STARK INDUSTRIES × BOBBIEY - Google Chrome", "app": "chrome", "front": True, "small": False}
        h = FakeHands(windows=[own, {**WIN, "front": False}])
        await self.go(self.engine(h), "click save")
        self.assertEqual(h.did, [("press", "Save (Ctrl+S)", "")])      # the program behind it

    async def test_private_windows_are_not_read(self):
        h = FakeHands(windows=[{**WIN, "title": "KeePassXC - secrets.kdbx"}, {**WIN, "hwnd": 101, "front": False}])
        await self.go(self.engine(h), "click save")
        self.assertEqual(h.did, [("press", "Save (Ctrl+S)", "")])
        self.assertNotIn("KeePass", " ".join(self.ai.asked))

    async def test_stop_is_immediate(self):
        h = FakeHands()
        eng = self.engine(h, ['{"do":"wait","s":9}\n{"do":"press","n":6}\n'])
        await eng.start_task("wait, then finish it")
        await asyncio.sleep(0.05)
        t0 = asyncio.get_running_loop().time()
        eng.control("stop")
        await asyncio.gather(eng.runner, return_exceptions=True)
        self.assertLess(asyncio.get_running_loop().time() - t0, 0.5)
        self.assertEqual((eng.task["status"], h.did), ("stopped", []))


class Helper(unittest.IsolatedAsyncioTestCase):
    async def test_a_cancelled_question_ends_the_process(self):
        class Proc:
            returncode, killed = None, False

            def __init__(self):
                self.stdin = self.stdout = self

            def write(self, b):
                pass

            async def drain(self):
                pass

            async def readline(self):
                await asyncio.sleep(9)

            def kill(self):
                Proc.killed = True
        h = reflex.Hands()
        h.proc = Proc()
        t = asyncio.create_task(h.ask("type", text="x" * 400))
        await asyncio.sleep(0.01)
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
        self.assertTrue(Proc.killed)
        self.assertIsNone(h.proc)

    def test_the_helper_keeps_its_two_own_rules(self):
        s = (Path(__file__).resolve().parent.parent / "reflex_win.py").read_text(encoding="utf-8")
        self.assertIn("only the operator fills it in", s)
        self.assertIn("another window came to the front", s)
        self.assertNotIn("import socket", s)
        self.assertEqual(core.check_action({"type": "click"}, "Delete everything. ").verdict, "approve")


class Spoken(Base):
    """LIVE CONTROL on, another program in front: a plain spoken or typed command uses the real controls at once."""

    def talking(self, hands, live=True):
        import talk
        eng = self.engine(hands)
        self.told = []

        class Tts:
            async def say(s, text, channel=""):
                self.told.append(text)
        eng.state.update(computeruse=eng, rbac={"role": "commander"}, sidekick={"live": live, "beat": time.time()}, tts=Tts(), talk_ctx=eng.ctx)
        self.narrator = talk.Narrator(eng.state)
        return eng

    async def say(self, eng, text, title="Customer form", host=True):
        import talk
        return await talk.instant(eng.state, SimpleNamespace(text=text, host=host, agent=None), title=title)

    async def test_click_save_runs_without_an_ai_and_is_answered_once(self):
        h = FakeHands()
        eng = self.talking(h)
        got = await self.say(eng, "please click save")
        self.assertEqual(h.did, [("press", "Save (Ctrl+S)", "")])
        self.assertRegex(got["say"], r"^Pressed .*Save")
        self.assertNotIn("estimate", got["say"])                 # the times are shown, not read out
        self.assertEqual(self.ai.asked, [])
        await self.narrator.step()
        self.assertEqual(self.told, [])                          # not told a second time
        self.assertEqual(eng.history[0]["direct"]["steps"], 1)

    async def test_several_plain_steps_in_one_sentence(self):
        h = FakeHands()
        got = await self.say(self.talking(h), "put Asha in first name, then choose Chennai in office and tick newsletter")
        self.assertEqual([d[:2] for d in h.did], [("set", "First name"), ("choose", "Office"), ("on", "Newsletter")])
        self.assertTrue(got["say"])

    async def test_send_still_asks_and_a_spoken_yes_carries_it_out(self):
        import talk
        h = FakeHands()
        eng = self.talking(h)
        got = await self.say(eng, "click send")
        self.assertEqual(h.did, [])
        self.assertRegex(got["say"], r"I need your OK to press .*Send.*Say yes or no")
        await self.narrator.step()
        self.assertEqual(self.told, [])                          # asked once
        r = await talk.on_operator(eng.state, SimpleNamespace(text="yes", host=True, agent=None))
        self.assertEqual(r["say"], "Doing it.")
        await asyncio.wait_for(eng.runner, 5)
        self.assertEqual(h.did, [("press", "Send", "")])
        await self.narrator.step()
        await asyncio.sleep(0)
        self.assertEqual(len(self.told), 1)                      # and the end is told

    async def test_a_named_field_is_filled_not_typed_literally(self):
        h = FakeHands()
        eng = self.talking(h)
        await self.say(eng, "type hello in the search box")
        self.assertEqual(h.did, [("set", "Search", "hello")])
        self.assertIsNone(await self.say(eng, "type hello in the comments box"))      # no such field: the AI looks for it
        self.assertEqual(len(h.did), 1)

    async def test_who_decides_when_it_is_not_plain(self):
        h = FakeHands()
        eng = self.talking(h)
        for text in ("what is on this window?", "summarise this for me", "how do I save a file?"):
            self.assertIsNone(await self.say(eng, text))
        self.assertEqual(h.reads, 0)                             # a question does not even look
        for text in ("click remove", "write a poem about rain", "click the blue thing"):
            self.assertIsNone(await self.say(eng, text), text)   # two of that name · to compose · unknown
        self.assertEqual(h.did, [])

    async def test_opening_something_stays_with_the_commands_that_know_it(self):
        h, asked = FakeHands(), []
        eng = self.talking(h)

        class Hyper:
            async def go(s, text):
                asked.append(text)
                return {"ok": True, "mode": "instant", "run": {"steps": []}}
        eng.state["hyperdrive"] = Hyper()
        self.assertEqual((await self.say(eng, "open paint"))["say"], "Done.")
        self.assertEqual((asked, h.did), (["open paint"], []))
        self.assertIsNone(await self.say(eng, "open weather"))   # may be a section of the dashboard: BUCS's own commands decide

    async def test_only_with_live_control_here_and_never_over_the_dashboard(self):
        h = FakeHands()
        self.assertIsNone(await self.say(self.talking(h, live=False), "click save"))
        eng = self.talking(h)
        self.assertIsNone(await self.say(eng, "click save", title="BUCS · Stark Industries × Bobbiey - Google Chrome"))
        self.assertIsNone(await self.say(eng, "click save", host=False))
        eng.state["rbac"]["role"] = "observer"
        self.assertIsNone(await self.say(eng, "click save"))
        self.assertEqual((h.did, h.reads), ([], 0))

    async def test_the_panel_knows_what_is_possible(self):
        h = FakeHands()
        eng = self.talking(h)
        await self.say(eng, "click save")
        d = eng.snapshot()["direct"]
        self.assertEqual((d["ready"], d["on"], d["tasks"], d["steps"]), (True, True, 1, 1))
        self.assertIn("web", d)


class Hyper(Base):
    async def test_a_run_given_to_the_agent_gets_its_real_end(self):
        import hyperdrive
        eng = self.engine(FakeHands())
        eng.state["computeruse"] = eng
        hd = hyperdrive.Hyperdrive(eng.ctx)
        r = await hd.go("click save and then tick newsletter")
        self.assertEqual(r["mode"], "agent")
        await asyncio.wait_for(eng.runner, 5)
        run = hd.snapshot()["runs"][0]
        self.assertEqual((run["status"], run["direct"]["steps"]), ("done", 2))
        self.assertIsNotNone(run["ms"])


if __name__ == "__main__":
    unittest.main()
