"""v10.2.1 · The look at a place comes last, right before the press; STOP and PAUSE reach hands that are in the middle of a text; a long text is written
completely. Nothing here presses, moves or types anything: every hand is an imitation."""

import asyncio
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import computeruse as cu                                     # noqa: E402
import computeruse_core as core                              # noqa: E402
import computeruse_models as models                          # noqa: E402
import computeruse_screen as scr                             # noqa: E402
import frontwin                                              # noqa: E402
import hyperdrive                                            # noqa: E402
import talk                                                  # noqa: E402
import test_computeruse as cutest                            # noqa: E402

CLICK, ENTER = {"type": "click", "x": 10, "y": 10}, {"type": "key", "keys": ["enter"], "repeat": 1}
PAGE = {"hwnd": 1, "app": "WINWORD", "kind": "page", "name": "Page 1 content"}
QUESTION = {"hwnd": 2, "app": "WINWORD", "kind": "button", "name": "Yes", "near": "Delete the 12 selected files permanently?"}
MIXED = "Hello wörld, ₹500 – “quoted” नमस्ते తెలుగు 😀 ok"


class Plans(models.Adapter):
    """Claude with an API key plans several steps in one reply."""
    id, name = "script", "script"

    def __init__(self, plans, seen=None):
        self.plans, self.seen = list(plans), seen if seen is not None else []

    async def plan(self, job, frame):
        self.seen.append(job)
        if not self.plans:
            return models.Step(final="end")
        return models.Step(reasoning="go on", actions=[{"action": dict(a)} for a in self.plans.pop(0)])


class LookLast(unittest.TestCase):
    """COMPUTER USE by pictures: first the pause and the pace between two steps, then the look, then the act."""

    def task(self, plans, cursor, during=None, answer="approve", pace=0.3):
        """→ (what was done, what was asked about, the task, what the model was told). `cursor` gets the seconds since the last act."""
        did, asked, told, last = [], [], [], [0.0]

        async def go():
            with tempfile.TemporaryDirectory() as tmp:
                eng, _ = cutest.make_engine(tmp, [], did)
                eng.settings["min_interval"] = pace
                eng.adapter_factory = lambda ch: Plans(plans, told)
                eng.cursor_fn = lambda: cursor(time.monotonic() - last[0] if did else 0)

                async def act(a, frame):
                    did.append(a)
                    last[0] = time.monotonic()
                    return True, "OK", None
                eng.executor = act
                self.assertTrue((await eng.start_task("test"))["ok"])
                if during:
                    asyncio.create_task(during(eng, did))
                for _ in range(600):
                    await asyncio.sleep(0.01)
                    if eng.ctl.pending and (not asked or asked[-1] is not eng.ctl.pending):
                        asked.append(eng.ctl.pending)
                        eng.decide(answer)
                    if eng.runner.done():
                        break
                return eng.task
        with mock.patch.object(cu, "SETTLE", 0.0), mock.patch.object(cu, "LAUNCH_SETTLE", 0.0):
            t = asyncio.run(go())
        return [core.describe(a) for a in did], [x["category"] for x in asked], t, told

    def test_a_question_that_comes_up_during_the_pause_between_two_steps(self):
        """"Click Save, then press Enter": a tenth of a second after the click a question comes up. Until v10.2.0 the Enter had been judged by then."""
        did, asked, _, _ = self.task([[CLICK, ENTER]], lambda since: QUESTION if since > 0.1 else PAGE, answer="deny")
        self.assertEqual((did, asked), (["click at (10,10)"], ["delete"]))
        self.assertEqual(self.task([[CLICK, ENTER]], lambda since: PAGE)[:2], (["click at (10,10)", "key enter"], []))        # without a question nobody is asked

    def test_a_plan_from_before_a_pause_is_not_carried_out(self):
        """The operator pauses, moves the windows and goes on: the click was meant for the old picture."""
        async def pause(eng, did):
            while not did:
                await asyncio.sleep(0.005)
            eng.control("pause")
            await asyncio.sleep(0.2)
            eng.control("resume")
        did, _, t, told = self.task([[CLICK, {**CLICK, "x": 50}, ENTER], [{**CLICK, "x": 70}]], lambda since: PAGE, during=pause)
        self.assertEqual(did, ["click at (10,10)", "click at (70,10)"])                    # nothing more of the old plan, then the new one
        self.assertIn("not done: you had the computer in between", [s["result"] for s in t["steps"]])
        self.assertIn(cu.OLD_PLAN, str([j.__dict__ if hasattr(j, "__dict__") else j for j in told]))

    def test_a_pause_while_the_question_is_open(self):
        """PAUSE, windows are moved, RESUME, YES: where BUCS cannot tell what is at that place, the click was meant for the old picture."""
        pay = {**CLICK, "x": 30}

        def run(cursor, hold):
            did, told = [], []

            async def go():
                with tempfile.TemporaryDirectory() as tmp:
                    eng, _ = cutest.make_engine(tmp, [], did)
                    eng.settings.update(min_interval=0.0, approve_all=True)
                    eng.adapter_factory = lambda ch: Plans([[pay]], told)
                    eng.cursor_fn = lambda: cursor
                    await eng.start_task("test")
                    for _ in range(400):
                        await asyncio.sleep(0.01)
                        if eng.ctl.pending:
                            if hold:
                                eng.control("pause")
                                eng.control("resume")
                            eng.decide("approve")
                        if eng.runner.done():
                            break
                    return eng.task["steps"][0]["result"]
            with mock.patch.object(cu, "SETTLE", 0.0):
                return asyncio.run(go()), len(did)
        self.assertEqual(run(None, True), ("not done: you had the computer in between", 0))
        self.assertEqual(run(None, False), ("OK", 1))
        self.assertEqual(run({"hwnd": 1, "app": "paint", "kind": "field", "name": "Canvas"}, True), ("OK", 1))             # it is still the same place

    def test_nothing_waits_between_the_look_and_the_act(self):
        """The pace is kept before the look, however slow the pace is, and a slow dashboard on another computer cannot hold the act up."""
        looks, acts, log = [], [], []

        async def slow(msg):
            await asyncio.sleep(0.25)
            log.append(msg)

        async def go():
            with tempfile.TemporaryDirectory() as tmp:
                eng, _ = cutest.make_engine(tmp, [], [])
                eng.settings["min_interval"] = 0.3
                eng.state["hub"] = types.SimpleNamespace(broadcast=slow)
                eng.adapter_factory = lambda ch: Plans([[CLICK, ENTER, CLICK]])
                eng.cursor_fn = lambda: looks.append(time.monotonic()) or PAGE

                async def act(a, frame):
                    acts.append(time.monotonic())
                    return True, "OK", None
                eng.executor = act
                await eng.start_task("test")
                await asyncio.wait_for(eng.runner, 20)
        with mock.patch.object(cu, "SETTLE", 0.0):
            asyncio.run(go())
        self.assertEqual((len(looks), len(acts)), (3, 3))
        self.assertLess(max(a - l for l, a in zip(looks, acts)), 0.1)
        self.assertTrue(all(b - a >= 0.28 for a, b in zip(acts, acts[1:])))


class Hands(scr.Input):
    """The hands without a computer: what they would press is written down."""

    def __init__(self, after=None):
        self.out, self.after, self.primary, self.last_set, self.pg = [], after, (0, 0, 1920, 1080), None, mock.Mock()

    def _failsafe(self):
        pass

    def _write(self, some, *how):
        self.out.append(some)
        if self.after:
            self.after(self)

    def move(self, x, y):
        self.last_set = (x, y)

    def cursor(self):
        return self.last_set or (5, 5)

    def button(self, which, down):
        self.out.append((which, down))


class RightBeforeThePress(unittest.TestCase):
    def test_a_text_is_written_completely(self):
        for text in (MIXED, "a\r\nb\tc\n\n", "👩‍👩‍👧‍👦" * 6, "x" * 1000, "e" + "\u0301" * 60, ""):
            h = Hands()
            h.type_text(text)
            self.assertEqual("".join(h.out), text)
            self.assertTrue(all(len(p.encode("utf-16-le")) // 2 <= 20 for p in h.out))       # a Mac cuts the letters of one key press off after 20
            self.assertTrue(all(p in ("\n", "\r\n", "\t") or not set(p) & set("\r\n\t") for p in h.out))
        self.assertIn("नमस्ते", " ".join(core.pieces("नमस्ते " * 9, 16)))                                                     # no vowel sign on its own
        self.assertFalse([p for p in core.pieces("नमस्ते " * 9, 16) if p[0] in "\u094d\u0947"])

    def test_the_hands_stop_in_the_middle_of_a_text(self):
        """STOP and PAUSE, and a window that comes to the front."""
        off = threading.Event()
        h = Hands(lambda h: off.set() if len(h.out) == 3 else None)
        with self.assertRaises(core.Halted) as e:
            h.type_text("x" * 500, scr.Place(None, off.is_set))
        self.assertEqual((e.exception.done, len(h.out)), (48, 3))
        front = [7]
        with mock.patch.multiple(scr, IS_WIN=True, IS_MAC=False), mock.patch.object(frontwin, "front", lambda: front[0]):
            h = Hands(lambda h: front.__setitem__(0, 8) if len(h.out) == 2 else None)
            with self.assertRaises(core.Moved) as e:
                h.type_text("one line\nand another one", scr.Place({"hwnd": 7}))
            self.assertEqual((e.exception.done, "".join(h.out)), (9, "one line\n"))
            with self.assertRaises(core.Moved):
                h.key(["enter"], 1, scr.Place({"hwnd": 7}))                                 # not pressed at all
            h.pg.press.assert_not_called()
            h.key(["down"], 2, scr.Place(None))                                              # a key that is harmless anywhere: nobody has looked
            self.assertEqual(h.pg.press.call_count, 2)

    def test_a_click_lands_in_the_window_that_was_looked_at(self):
        with mock.patch.multiple(scr, IS_WIN=True, IS_MAC=False), mock.patch.object(frontwin, "at", lambda x, y: 9 if x > 100 else 7), mock.patch.object(scr.time, "sleep", lambda s: None):
            h = Hands()
            h.click(50, 50, place=scr.Place({"hwnd": 7}))
            self.assertEqual(h.out, [("left", True), ("left", False)])
            h = Hands()
            with self.assertRaises(core.Moved):
                h.click(500, 50, place=scr.Place({"hwnd": 7}))
            self.assertEqual(h.out, [])

    def test_a_key_that_is_held_down_is_let_go_at_stop(self):
        off, h = threading.Event(), Hands()
        threading.Timer(0.15, off.set).start()
        t = time.monotonic()
        with self.assertRaises(core.Halted):
            h.hold_key(["w"], 10, scr.Place(None, off.is_set))
        self.assertLess(time.monotonic() - t, 1)
        h.pg.keyUp.assert_called_once_with("w")


class OnAMac(unittest.TestCase):
    """The keys of a Mac, with an imitation of the system: measured on three real ones, a line break of BUCS answered a question of macOS with "Allow"."""

    def setUp(self):
        import frontmac
        self.fm = frontmac
        for p in (mock.patch.multiple(scr, IS_MAC=True, IS_WIN=False), mock.patch.object(scr.time, "sleep", lambda s: None)):
            p.start()
            self.addCleanup(p.stop)

    def desk(self, holder=7, asking=0, carets=((0, 0, 0), (1, 1, 0)), scenes=(("w", 0, False),)):
        """What the system says: the program with the keyboard, a question on the screen, the cursor and the window at each look (the last answer stays)."""
        self.now, carets, scenes = {"holder": holder, "asking": asking}, list(carets), list(scenes)
        said = lambda rows: rows.pop(0) if len(rows) > 1 else rows[0]
        p = mock.patch.multiple(self.fm, holder=lambda: self.now["holder"], asking=lambda *at: self.now["asking"], caret=lambda pid: said(carets), scene=lambda pid: said(scenes), same_scene=lambda a, b: a == b)
        p.start()
        self.addCleanup(p.stop)

    TEXT = {"hwnd": 7, "app": "TextEdit", "kind": "field", "name": "", "lines": True}

    def write(self, text, at, after=None):
        """→ [(letters, for this program only?)], and what stopped it"""
        out = []

        class H(Hands):
            def _write(self, some, only=0, real=False):
                out.append((some, "real" if real else only))
                if after:
                    after(out)
        try:
            H().type_text(text, scr.Place(at))
        except (core.Moved, core.Halted) as e:
            return out, (type(e).__name__, e.done)
        return out, None

    def test_a_text_of_several_lines_goes_to_its_program_only(self):
        self.desk()
        out, stopped = self.write("one\ntwo\n", self.TEXT, after=lambda out: self.now.update(holder=99, asking=99))          # a question of macOS comes up after three letters
        self.assertEqual((out, stopped), ([("one", 7), ("\n", 7), ("two", 7), ("\n", 7)], None))

    def test_everything_else_is_looked_at_right_before(self):
        self.desk()
        out, stopped = self.write("only one line, but a long one", self.TEXT, after=lambda out: self.now.update(holder=99))
        self.assertEqual((out, stopped), ([("only one line, b", 0)], ("Moved", 16)))
        for at in ({**self.TEXT, "lines": False}, {**self.TEXT, "app": "Terminal"}):                                            # a cell of a table, a command window
            self.desk()
            self.assertEqual({only for _, only in self.write("a\nb", at)[0]}, {0}, at)
        self.desk(carets=(None,))                                                                                                # it doesn't say where its cursor is
        self.assertEqual({only for _, only in self.write("a\nb", self.TEXT)[0]}, {0})
        self.desk(holder=0, asking=0)                                                                                            # the system doesn't say who has the keyboard
        self.assertEqual(self.write("abc", self.TEXT)[1], None)
        self.now.update(asking=99)
        self.assertEqual(self.write("abc", self.TEXT)[1], ("Moved", 0))                                                          # and a question is on the screen

    def test_a_program_that_takes_no_letters_from_others(self):
        self.desk(carets=((4, 4, 0),))                                                                                           # its cursor does not move
        with mock.patch.object(scr.time, "monotonic", mock.Mock(side_effect=[i * 0.5 for i in range(50)])):
            out, _ = self.write("one\ntwo", self.TEXT)
        self.assertEqual(out, [("one", 7), ("one", 0), ("\n", 0), ("two", 0)])

    def test_a_dialog_of_the_program_itself(self):
        self.desk(scenes=(("w", 0, False), ("w", 1, True)))                                                                      # "A new version is available": Return would install it
        self.assertEqual(self.write("one\ntwo", self.TEXT), ([("one", 7)], ("Moved", 3)))

    def test_another_computer_in_a_window_gets_real_keys(self):
        self.desk()
        self.assertEqual({only for _, only in self.write("a\nb", {**self.TEXT, "app": "Microsoft Remote Desktop"})[0]}, {"real"})
        h = Hands()
        h.pg.isValidKey = lambda c: c in "abc"
        with self.assertRaisesRegex(core.ActionError, "ö ₹"):
            scr.Input._write(h, "aö₹", 0, True)
        h.pg.write.assert_not_called()

    def test_no_letter_is_lost(self):
        sent = []

        class Lib:
            def __getattr__(self, name):
                def f(*a):
                    if name == "CGEventCreateKeyboardEvent":
                        return {"code": a[1], "down": a[2], "text": ""}
                    if name == "CGEventKeyboardSetUnicodeString":
                        a[0]["text"] = bytes(a[2]).decode("utf-16-le")
                    if name == "CGEventSetFlags":
                        a[0]["flags"] = a[1]
                    if name in ("CGEventPost", "CGEventPostToPid"):
                        sent.append((a[1]["code"], a[1]["text"], a[1]["flags"], a[1]["down"], a[0] if name == "CGEventPostToPid" else 0))
                return f
        k = scr.MacKeys.__new__(scr.MacKeys)
        k.cg = k.cf = Lib()
        k.codes = {"h": 4, "e": 14, "1": 18, "!": 18, " ": 49}
        k.write(MIXED, 7)
        self.assertEqual("".join(t for _, t, _, down, _ in sent if down), MIXED)
        self.assertEqual([x[:3] + (x[4],) for x in sent if x[3]], [x[:3] + (x[4],) for x in sent if not x[3]])                    # every key is let go
        self.assertEqual((sent[0], sent[2]), ((4, "H", 0x20000, True, 7), (14, "e", 0, True, 7)))
        sent.clear()
        k.write("!\n\t1")
        self.assertEqual([x[:3] for x in sent if x[3]], [(18, "!", 0x20000), (36, "", 0), (48, "", 0), (18, "1", 0)])
        self.assertEqual({x[4] for x in sent}, {0})

    def test_a_click_is_not_for_a_question_on_top(self):
        self.desk(asking=99)
        for at, hit in ((self.TEXT, False), ({"hwnd": 99, "app": "UserNotificationCenter"}, True), (None, False)):               # the operator has said yes to a click on the question itself
            h = Hands()
            try:
                h.click(50, 50, place=scr.Place(at))
            except core.Moved:
                pass
            self.assertEqual(bool(h.out), hit, at)

    def test_who_has_the_keyboard(self):
        fm, title = self.fm, {5: "Spotlight", 6: ""}
        with mock.patch.multiple(fm, holder=lambda: 5, _called=lambda pid: "Spotlight.app", _app=lambda pid: pid, _text=lambda e, n: title[e]):
            self.assertEqual(fm.program(), (5, "Spotlight"))
        with mock.patch.multiple(fm, holder=lambda: 6, _called=lambda pid: "UserNotificationCenter", _app=lambda pid: pid, _text=lambda e, n: "Benachrichtigungen"):
            self.assertEqual(fm.program(), (6, "UserNotificationCenter"))                                                          # the system's own programs by the name of their file: it is the same in every language
        done = lambda a, **k: types.SimpleNamespace(stdout='"pid"=77\n"LSDisplayName"="Notes"')
        with mock.patch.multiple(fm, holder=lambda: 0), mock.patch.object(fm.subprocess, "run", done):
            self.assertEqual(fm.program(), (77, "Notes"))

    def test_a_question_on_the_screen(self):
        rows = [(3, 20, (0, 0, 1920, 1080)), (9, 8, (700, 300, 260, 300)), (7, 0, (0, 0, 1000, 800))]
        with mock.patch.multiple(self.fm, allowed=lambda: True, _screen=lambda: rows, _called=lambda pid: {9: "UserNotificationCenter", 3: "Dock", 7: "TextEdit"}[pid]):
            self.assertEqual([self.fm.asking(), self.fm.asking(750, 350), self.fm.asking(10, 10)], [9, 9, 0])
        with mock.patch.multiple(self.fm, allowed=lambda: False):
            self.assertEqual(self.fm.asking(), 0)


class ThePlace(unittest.TestCase):
    """What Enter means there."""
    ENTER = staticmethod(lambda **cur: core.check_action(ENTER, "", cursor=cur).category)

    def test_a_command_window_whatever_runs_in_it(self):
        """Windows names the program that runs in a classic command window, not the window: python, ssh, node. Until v10.2.0 Enter there was harmless."""
        self.assertEqual(self.ENTER(app="conhost", kind="page", name="Text Area"), "system")
        self.assertIn("frontwin.console(h)", (ROOT / "reflex_win.py").read_text(encoding="utf-8"))
        if frontwin.WIN:
            for name, want in (("ConsoleWindowClass", "conhost"), ("Notepad", "python")):
                def cls(h, b, n):
                    b.value = name
                    return len(name)
                with mock.patch.object(frontwin, "u", types.SimpleNamespace(GetClassNameW=cls, GetForegroundWindow=lambda: 5)), mock.patch.object(frontwin, "program", lambda h: ("python", 1)):
                    self.assertEqual(frontwin.front_program(), want)
            self.assertFalse(frontwin.console(0))

    def test_the_search_field_of_the_start_menu_in_every_language(self):
        for app, name in (("SearchHost", "Suchfeld"), ("SearchApp", "खोज बॉक्स"), ("StartMenuExperienceHost", "Zone de recherche"), ("Spotlight", "Spotlight-Suche"), ("Raycast", "")):
            self.assertEqual(self.ENTER(app=app, kind="field", name=name), "", (app, name))
        self.assertEqual(self.ENTER(app="Spotlight", kind="field", name="Message to Priya"), "send")                              # Spotlight of macOS 26 can send, too
        self.assertEqual(self.ENTER(app="chrome", kind="field", name="Suchfeld"), "send")                                         # elsewhere it is not known, so it asks


class TheRestOfAText(unittest.IsolatedAsyncioTestCase):
    """Another window comes to the front in the middle: judged again if it belongs to the same program, and left alone if it doesn't."""

    async def write(self, text, places, moved, allowed=""):
        """`places` = the answers of the looks after the first one, `moved` = the letters after which the window changes, one number for each time."""
        out, places, moved = [], list(places), list(moved)

        async def where(part):
            return places.pop(0)

        async def do(part):
            if moved:
                n = moved.pop(0)
                out.append(part["text"][:n])
                raise core.Moved(n)
            out.append(part["text"])
            return True, "OK", None
        r = await core.by_strokes({"type": "type", "text": text}, where, do, allowed, {"hwnd": 1, "app": "notepad", "kind": "page", "name": "Text editor"})
        return "".join(out), r

    async def test_in_the_same_program(self):
        page = {"hwnd": 3, "app": "notepad", "kind": "page", "name": "Text editor"}
        out, r = await self.write("twelve letters", [page], [6])
        self.assertEqual((out, r[0]), ("twelve letters", True))
        ask = {"hwnd": 4, "app": "notepad", "kind": "button", "name": "Save", "near": "Do you want to replace report.txt?"}
        out, r = await self.write("one\ntwo", [ask], [3])
        self.assertEqual((out, r[0]), ("one", False))                                        # the line break would have pressed the button
        self.assertIn("3 of 7 letters are written", r[1])

    async def test_in_another_program(self):
        chat = {"hwnd": 5, "app": "WhatsApp", "kind": "field", "name": "Type a message"}
        out, r = await self.write("my private notes", [chat], [4])
        self.assertEqual((out, r[0]), ("my p", False))
        self.assertIn("another window came to the front", r[1])
        self.assertIn("4 of 16 letters are written", r[1])

    async def test_the_start_menu_goes_on_in_the_search_window(self):
        start, search = ({"hwnd": n, "app": a, "kind": "field", "name": "Search box"} for n, a in ((1, "StartMenuExperienceHost"), (2, "SearchHost")))
        self.assertTrue(core.same_program(start, search))
        self.assertFalse(core.same_program(start, {"app": "chrome"}))
        self.assertFalse(core.same_program(None, None))                                      # nobody knows: then it is not the same

    async def test_a_window_that_flickers(self):
        page = {"hwnd": 3, "app": "notepad", "kind": "page", "name": "Text editor"}
        out, r = await self.write("x" * 50, [page] * 9, [1] + [0] * 9)
        self.assertEqual((len(out), r[0]), (1, False))
        self.assertIn("keeps changing", r[1])
        out, r = await self.write("x" * 50, [page] * 9, [1] * 9)                              # but the text goes on: a list of suggestions that opens at every word
        self.assertEqual((len(out), r[0]), (50, True))

    async def lines(self, text, places, allowed, first):
        out, places = [], list(places)

        async def where(part):
            return places.pop(0)

        async def do(part):
            out.append(part["text"])
            return True, "OK", None
        return out, await core.by_strokes({"type": "type", "text": text}, where, do, allowed, first)

    async def test_every_line_is_judged_where_it_lands(self):
        """In a chat or a form a line break sends. What comes after it is on the next page, perhaps on its Delete button."""
        chat, gone = {"hwnd": 1, "app": "chrome", "kind": "field", "name": "Message Priya"}, {"hwnd": 1, "app": "chrome", "kind": "button", "name": "Delete account"}
        out, r = await self.lines("one\ntwo\r\n\nthree", [chat] * 9, "send", chat)
        self.assertEqual((out, r[0]), (["one\n", "two\r\n", "\n", "three"], True))
        out, r = await self.lines("one\n\n", [gone], "send", chat)
        self.assertEqual((out, r[0]), (["one\n"], False))
        self.assertIn("“Delete account”", r[1])
        for page in ({"app": "winword", "kind": "page"}, {"app": "Code", "kind": "field"}, {"app": "Safari", "kind": "field", "lines": True}):         # a document takes them as letters
            self.assertEqual((await self.lines("one\n\ttwo\n", [], "", page))[0], ["one\n\ttwo\n"])

    async def test_a_key_is_judged_again_too(self):
        did, places = [], [QUESTION]

        async def where(part):
            return places.pop(0)

        async def do(part):
            did.append(part)
            raise core.Moved()
        ok, why, _ = await core.by_strokes(ENTER, where, do, "", PAGE)
        self.assertEqual((ok, len(did)), (False, 1))
        self.assertIn("delete", why)


class StopTheChain(unittest.IsolatedAsyncioTestCase):
    """HYPERDRIVE: until v10.2.0 STOP only reached a chain that was still waiting."""

    def make(self, act):
        seen = []

        async def cast(m):
            seen.append(m)
        h = hyperdrive.Hyperdrive({"state": {"hub": types.SimpleNamespace(broadcast=cast)}, "audit": lambda *a: None})
        h.executor = act
        h.ctx["state"]["hyperdrive"] = h
        return h, h.ctx["state"], seen

    async def test_it_ends_where_it_is(self):
        did = []

        async def act(a):
            did.append(a["type"])
            if len(did) == 2:
                await asyncio.sleep(20)                                                     # a program that takes its time to open
            return True, "OK"
        h, st, seen = self.make(act)
        job = asyncio.create_task(h.go("new tab then scroll down 2 then scroll up 2"))
        while len(did) < 2:
            await asyncio.sleep(0.01)
        t = time.monotonic()
        self.assertTrue(talk.stop_all(st))
        r = await asyncio.wait_for(job, 2)
        self.assertLess(time.monotonic() - t, 1)
        self.assertEqual((did, r["ok"], r["status"], h.busy, h.runs[0]["status"]), (["key", "scroll"], False, "stopped", False, "stopped"))
        self.assertIn("1 of 3 steps", r["error"])
        self.assertEqual([m["phase"] for m in seen][-1], "done")
        self.assertFalse(talk.stop_all(st))                                                  # nothing is running any more
        did.clear()
        did.extend(["", ""])
        self.assertTrue((await h.go("scroll down 2"))["ok"])                                 # and the next order is a new one

    async def test_hands_in_the_middle_of_a_text(self):
        async def act(a):
            hands = Hands(lambda h: time.sleep(0.01))
            await asyncio.to_thread(hands.type_text, a["text"], scr.Place(None, h.halt.is_set))
            return True, "OK"
        h, st, _ = self.make(act)
        job = asyncio.create_task(h.go("type " + "hello world " * 40))
        await asyncio.sleep(0.12)
        self.assertTrue(h.busy)
        h.stop()
        r = await asyncio.wait_for(job, 2)
        self.assertRegex(r["run"]["steps"][0]["result"], r"^stopped by you after \d+ of 479 letters$")

    async def test_a_wait_ends_at_once(self):
        h, st, _ = self.make(None)
        job = asyncio.create_task(h.go("wait 5 seconds then wait 5 seconds"))
        await asyncio.sleep(0.05)
        t = time.monotonic()
        h.stop()
        r = await asyncio.wait_for(job, 2)
        self.assertLess(time.monotonic() - t, 0.2)
        self.assertEqual((r["status"], len(r["run"]["steps"])), ("stopped", 1))

    async def test_the_order_itself_is_cancelled(self):
        """"Stop" is said while the order is still being answered: its task is cancelled, and nobody is left behind as busy."""
        async def act(a):
            await asyncio.sleep(20)
        h, st, seen = self.make(act)
        job = asyncio.create_task(h.go("scroll down 2"))
        await asyncio.sleep(0.05)
        job.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await job
        await asyncio.sleep(0.02)
        self.assertEqual((h.busy, h.halt.is_set(), h.runs[0]["status"], seen[-1]["phase"]), (False, True, "stopped", "done"))

    async def test_stop_after_the_last_step_changes_nothing(self):
        async def act(a):
            h.halt.set()
            return True, "OK"
        h, _, _ = self.make(act)
        r = await h.go("scroll down 2")
        self.assertEqual((r["ok"], r["run"]["status"]), (True, "done"))

    async def test_a_failed_step_says_why(self):
        async def act(a):
            return False, "no window of it is open"
        h, _, _ = self.make(act)
        r = await h.go("scroll down 2")
        self.assertEqual((r["ok"], r["status"]), (False, "failed"))
        self.assertIn("no window of it is open", r["error"])

    async def test_the_button_says_whether_there_was_something(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        st = {}
        app = FastAPI()
        app.include_router(hyperdrive.build_router({"state": st, "audit": lambda *a: None, "commander": lambda: True, "host_only": lambda r: True}))
        c = TestClient(app)
        self.assertEqual(c.post("/api/hyperdrive/stop").json(), {"ok": True, "engine": False, "stopped": False})
        st["hyperdrive"].busy = True
        self.assertTrue(c.post("/api/hyperdrive/stop").json()["stopped"])


if __name__ == "__main__":
    unittest.main()
