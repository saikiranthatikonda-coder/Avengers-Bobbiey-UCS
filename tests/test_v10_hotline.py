"""v10 HOTLINE: the AI is already on the line (hotline.py). The AI here is a small real program that speaks the Claude CLI's stream-json,
so pipes, early endings and time-outs are real; no question leaves this computer."""

import asyncio
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hotline  # noqa: E402
import talk  # noqa: E402
from brain import Brain  # noqa: E402

FAKE = r'''
import json, os, sys, time
out = lambda d: print(json.dumps(d), flush=True)
part = lambda t: out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}}})
def end(reason): out({"type": "stream_event", "event": {"type": "message_delta", "delta": {"stop_reason": reason}}}); out({"type": "stream_event", "event": {"type": "message_stop"}})
n = 0
print("a line that is not JSON", flush=True)
for raw in sys.stdin:
    c = json.loads(raw)["message"]["content"]; q = c[-1]["text"]; n += 1
    if q == "die": sys.exit("signed out")
    if q == "sleep": time.sleep(30)
    if q == "error": out({"type": "result", "is_error": True, "result": "usage limit reached"}); continue
    if q == "tools":
        part("Looking it up."); end("tool_use")
        out({"type": "user", "message": {"content": "see https://example.com/a"}})
        part("It is 21 degrees."); end("end_turn"); out({"type": "result", "result": "It is 21 degrees."}); continue
    part("answer %d " % n); part("to %s from %d with %d pictures" % (q, os.getpid(), len(c) - 1)); end("end_turn")
    time.sleep(.25)                                      # the CLI's own tidying up, which nobody should wait for
    out({"type": "result", "result": "late"})
'''


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        (self.dir / "ai.py").write_text(FAKE, encoding="utf-8")
        self.b = Brain()
        self.b.mode = "llm"
        self.b._cli_args = lambda system, mcp=None, effort="": [sys.executable, "-u", str(self.dir / "ai.py")]
        self.lines = []
        real = hotline.Line.start

        async def start(*a, **k):
            self.lines.append(await real(*a, **k))
            return self.lines[-1]
        for p in (mock.patch.object(hotline.Line, "start", start), mock.patch("brain.BRAIN_CWD", self.dir), mock.patch.object(hotline, "free_mb", lambda: self.room)):
            p.start()
            self.addCleanup(p.stop)
        self.room = 8000
        self.h = self.b.hotline = hotline.Hotline(self.b, {})
        self.key = ("Be brief.", "text", "")

    async def asyncTearDown(self):
        await asyncio.sleep(0.01)
        for _ in range(200):                                            # a session that is just being started belongs to the test too
            if not self.h.starting:
                break
            await asyncio.sleep(0.05)
        self.h.close()
        for ln in self.lines:
            ln.close()
            await asyncio.wait_for(ln.proc.wait(), 10)
            ln.proc._transport.close()                                  # its pipes too, while the loop still runs
        await asyncio.sleep(0.05)


class Lines(Base):
    async def test_the_answer_ends_at_its_last_word(self):
        ln = await self.b.new_line(self.key)
        got, t0 = [], time.perf_counter()

        async def delta(t):
            got.append(t)
        await ln.ask("one")
        r = await hotline.read_answer(ln, [], delta)
        self.assertTrue(r.startswith("answer 1 to one"), r)
        self.assertEqual("".join(got).strip(), r)
        first = time.perf_counter()
        await ln.ask("two", [b"\xff\xd8 a jpeg"])                       # the tail of the first answer is skipped, not taken for this one
        r = await hotline.read_answer(ln, [])
        self.assertTrue(r.startswith("answer 2 to two"), r)
        self.assertIn("with 1 pictures", r)
        self.assertLess(first - t0, 5)

    async def test_it_speaks_works_and_goes_on(self):
        ln, seen = await self.b.new_line(self.key), []
        turn = mock.Mock(see_urls=seen.append, cmd=None)
        await ln.ask("tools")
        self.assertEqual(await hotline.read_answer(ln, [], None, turn), "Looking it up.\nIt is 21 degrees.")
        self.assertIn("https://example.com/a", seen[0])

    async def test_errors_and_endings(self):
        ln = await self.b.new_line(self.key)
        await ln.ask("error")
        self.assertEqual(await hotline.read_answer(ln, []), "[brain error: usage limit reached]")
        await ln.ask("die")
        self.assertIsNone(await hotline.read_answer(ln, []))
        await asyncio.wait_for(ln.proc.wait(), 5)
        self.assertFalse(ln.alive)
        await asyncio.sleep(0.1)
        self.assertEqual(list(ln.errors), ["signed out"])


class Ready(Base):
    async def ask(self, text, key=None, **kw):
        return await self.b._claude_stream(text, (key or self.key)[0], kw.pop("timeout", 20), **kw)

    async def test_one_question_per_session(self):
        self.assertTrue(await self.h.prepare(self.key))
        self.assertTrue((await self.ask("one")).startswith("answer 1 to one"))
        self.assertEqual(len(self.lines), 1)                            # the waiting one answered
        self.assertEqual(self.h.served, {"ready": 1, "cold": 0})
        self.assertFalse(self.h.lines)
        b = await self.ask("two")
        self.assertTrue(b.startswith("answer 1 to two"), b)             # a new one, which knows nothing of the first question
        self.assertEqual((self.h.served, len(self.lines)), ({"ready": 1, "cold": 1}, 2))
        for ln in self.lines:                                           # and both are over
            await asyncio.wait_for(ln.proc.wait(), 5)

    async def test_a_waiting_session_that_died_costs_nothing(self):
        await self.h.prepare(self.key)
        self.h.lines[self.key].proc.kill()
        await self.h.lines[self.key].proc.wait()
        self.assertTrue((await self.ask("one")).startswith("answer 1 to one"))

    async def test_when_the_ai_is_signed_out_the_reason_is_said_and_no_programs_are_started_in_vain(self):
        for _ in range(2):
            r = await self.ask("die")
            self.assertEqual(r, "[brain error: signed out]")
        self.assertFalse(self.h.usable())
        self.assertFalse(await self.h.prepare(self.key))

    async def test_a_time_limit_is_kept(self):
        t0 = time.perf_counter()
        self.assertEqual(await self.ask("sleep", timeout=1.5), "[brain timeout]")
        self.assertLess(time.perf_counter() - t0, 4)

    async def test_who_gets_the_waiting_session(self):
        await self.h.prepare(self.key)
        self.assertIsNone(self.h.take(("Other instructions", "text", "")))
        self.assertIsNone(self.h.take(self.key, mock.Mock(host=False)))  # asked from a phone: the waiting one may use this PC
        self.assertIn(self.key, self.h.lines)
        self.assertIsNotNone(self.h.take(self.key))

    async def test_memory_is_given_back(self):
        self.room = hotline.ROOM_MB - 1
        self.assertFalse(await self.h.prepare(self.key))
        self.assertEqual(self.h.note, "waiting for free memory")
        self.room = hotline.ROOM_MB + 1
        self.assertTrue(await self.h.prepare(self.key))
        self.assertFalse(await self.h.prepare(("Second", "text", "")))  # one is kept with little room, more only with plenty
        self.h.touched = time.time()
        self.h.tidy()
        self.assertEqual(len(self.h.lines), 1)
        self.room = hotline.LOW_MB - 1
        self.h.tidy()
        self.assertEqual((len(self.h.lines), self.h.note), (0, "closed to give memory back"))

    async def test_it_closes_when_nobody_talks_or_another_ai_is_chosen(self):
        for change in (lambda: setattr(self.h, "touched", time.time() - hotline.IDLE_S - 1), lambda: setattr(self.b, "force_local", True),
                       lambda: setattr(self.b, "cloud_locked", True), lambda: setattr(self.h.lines[self.key], "born", time.monotonic() - hotline.MAX_AGE_S - 1)):
            self.b.force_local = self.b.cloud_locked = False
            self.h.touched = time.time()
            self.assertTrue(await self.h.prepare(self.key))
            self.h.tidy()
            self.assertEqual(len(self.h.lines), 1)
            change()
            self.h.tidy()
            self.assertEqual(len(self.h.lines), 0)

    async def test_the_token_file_is_gone_when_the_session_is(self):
        self.h.state.update(talk_ready=True)
        self.assertTrue(await self.h.prepare(("Be brief.", "talk", "")))
        cfg = list(self.dir.glob("talk-*.json"))
        self.assertEqual(len(cfg), 1)
        token = json.loads(cfg[0].read_text())["mcpServers"]["bucs"]["headers"]["Authorization"].split()[1]
        self.assertIn(token, talk.TURNS)
        self.assertNotIn(token, " ".join(self.b._cli_args("x")))
        self.h.close()
        self.assertEqual((list(self.dir.glob("talk-*.json")), token in talk.TURNS), ([], False))

    async def test_what_is_kept_ready(self):
        self.h.state.update(team={"jarvis": mock.Mock(system_prompt="You are JARVIS.")})
        self.assertEqual(self.h.wanted(), [("You are JARVIS.", "text", "")])
        self.h.done(self.key, True, 800.0, True, True)
        self.h.recent[("Old", "text", "")] = time.time() - hotline.IDLE_S - 1
        self.assertEqual(self.h.wanted(), [("You are JARVIS.", "text", ""), self.key])
        s = self.h.snapshot()
        self.assertEqual((s["first_word_ms"], s["answers"]), ({"ready": 800, "cold": None}, {"ready": 1, "cold": 0}))
        await asyncio.sleep(0)

    async def test_switched_off_everything_still_works(self):
        with mock.patch.dict("os.environ", {"BUCS_HOTLINE": "0"}):
            self.h = self.b.hotline = hotline.Hotline(self.b, {})
        self.assertFalse(await self.h.prepare(self.key))
        self.assertTrue((await self.ask("one")).startswith("answer 1 to one"))


class Rounds(Base):
    async def test_the_rounds_of_a_task_share_one_session(self):
        s = self.b.open_session("You plan.")
        a, b = await s.ask("one"), await s.ask("two", timeout=10)
        self.assertTrue(b.startswith("answer 2 to two"), b)
        self.assertEqual(a.split(" from ")[1], b.split(" from ")[1])
        self.assertIsNotNone(s.first_ms)
        s.close()

    async def test_a_session_that_breaks_is_replaced_and_told_what_happened(self):
        s = self.b.open_session("You plan.")
        a = await s.ask("one")
        s.line.proc.kill()
        await s.line.proc.wait()
        b = await s.ask("two")
        self.assertIn("EARLIER MESSAGE:\none", b)
        self.assertIn("NOW:\ntwo", b)
        self.assertNotEqual(a.split(" from ")[-1], b.split(" from ")[-1])
        s.close()

    async def test_a_round_that_hangs_is_ended(self):
        s = self.b.open_session("You plan.")
        with self.assertRaises(asyncio.TimeoutError):
            await s.ask("sleep", timeout=1)
        self.assertEqual((s.line, len(self.lines)), (None, 1))          # not started again to hang a second time

    async def test_without_claude_another_ai_answers(self):
        self.b.mode = "local"
        self.b.stream = mock.AsyncMock(return_value=("local answer", "local-llm"))
        s = self.b.open_session("You plan.")
        self.assertEqual(await s.ask("one"), "local answer")
        self.assertFalse(self.lines)


class Pictures(unittest.TestCase):
    def test_only_a_picture_that_is_too_large_is_changed(self):
        small = b"\xff\xd8" + b"x" * 1000
        self.assertIs(hotline.fit_picture(small), small)
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow")
        import random
        f = io.BytesIO()
        Image.frombytes("RGB", (1700, 900), random.Random(1).randbytes(1700 * 900 * 3)).save(f, "PNG")
        self.assertGreater(len(f.getvalue()), hotline.PICTURE_MAX)
        out = hotline.fit_picture(f.getvalue())
        self.assertLess(len(out), hotline.PICTURE_MAX)
        self.assertEqual((hotline.picture_type(out), max(Image.open(io.BytesIO(out)).size)), ("image/jpeg", 1568))
        for head, kind in ((b"\x89PNG\r\n\x1a\n", "png"), (b"GIF89a", "gif"), (b"RIFF0000WEBP", "webp"), (b"\xff\xd8", "jpeg")):
            self.assertEqual(hotline.picture_type(head + b"0" * 20), "image/" + kind)


if __name__ == "__main__":
    unittest.main()
