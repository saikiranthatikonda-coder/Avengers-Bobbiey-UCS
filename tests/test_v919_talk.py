"""v9.19 · TALK (tools in conversation), TURN-TAKING and SIDEKICK. No device, model or network is used."""

import asyncio
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import sidekick  # noqa: E402
import talk  # noqa: E402
import turntaking as tt  # noqa: E402
from agentos_tools import Tool, ToolRegistry  # noqa: E402


class Hub:
    def __init__(self):
        self.sent = []

    async def broadcast(self, m):
        self.sent.append(m)

    def subscribe(self):
        return asyncio.Queue()

    def unsubscribe(self, q):
        pass


def make_state(role="commander", live=False):
    reg, ran = ToolRegistry(), []
    S = {"type": "object", "properties": {"x": {"type": "string"}}, "required": []}
    for name, tier in (("reader", "read"), ("weather", "read"), ("doer", "action"), ("breaker", "destructive")):
        reg.register(Tool(name, name, S, tier, lambda a, t, n=name: ran.append(n) or {"did": n}))
    st = {"hub": Hub(), "rbac": {"role": role}, "agentos": NS(tools=reg), "talk_ready": True}
    if live:
        st["sidekick"] = {"live": True, "beat": time.time(), "rect": None, "focused": False, "dodge": 0}
    return st, ran


def cmd(text="do it", host=True, source="voice"):
    return NS(text=text, host=host, source=source, id="c1", speak=False, agent=None)


def go(c):
    return asyncio.run(c)


class Sentences(unittest.TestCase):
    def test_unfinished(self):
        for t in ("Open the notes and", "send a message to", "I want", "search for flights from", "write that down,", "remind me about the...",
                  "what is the", "jarvis, can you", "write a mail saying"):
            self.assertTrue(tt.unfinished(t), t)
        for t in ("Open notepad.", "what is this for", "turn it on", "scroll down", "zoom in", "yes", "what are you working on?", "what's the weather like",
                  "turn the kitchen lights on", "who is that meeting with"):
            self.assertFalse(tt.unfinished(t), t)

    def test_join(self):
        self.assertEqual(tt.join("Open the notes and.", "Write hello there"), "Open the notes and write hello there")

    def test_echo(self):
        said = ["Your next meeting starts at four in the afternoon."]
        self.assertTrue(tt.is_echo("next meeting starts at four", said, True))
        self.assertTrue(tt.is_echo("meeting starts at for in the afternoon", said))
        self.assertFalse(tt.is_echo("cancel that and open my email", said, True))
        self.assertTrue(tt.is_echo("yes", ["Shall I open notepad? Say yes or no."], True))
        self.assertFalse(tt.is_echo("yes", ["Shall I open notepad? Say yes or no."], False))

    def test_barge_in_at_normal_speaking_volume(self):
        d = tt.BargeDetector()
        d.start()
        echo = [180, 300, 410, 250, 380, 120, 60, 400, 330, 390]
        self.assertFalse(any(d.feed(echo[i % 10], 40) for i in range(200)), "own voice must not interrupt")
        self.assertLess(d.bar(40), 900, "the old fixed bar ignored normal speech")
        self.assertTrue(any(d.feed(700, 40) for _ in range(6)))

    def test_barge_in_with_headphones(self):
        d = tt.BargeDetector()
        d.start()
        self.assertFalse(any(d.feed(30, 30) for _ in range(40)))
        self.assertTrue(any(d.feed(170, 30) for _ in range(6)), "with no echo, quiet speech interrupts")

    def test_false_alarms_make_it_stricter(self):
        d = tt.BargeDetector()
        m = d.margin
        d.verdict(False)
        self.assertGreater(d.margin, m)


class YesNo(unittest.TestCase):
    def test_only_whole_answers(self):
        for t in ("yes", "Yes, go ahead.", "okay", "sure, do it", "Jarvis, yes please"):
            self.assertTrue(talk.YES.match(t), t)
        for t in ("yes but use the other file", "yesterday", "ok what about the weather", "no"):
            self.assertFalse(talk.YES.match(t), t)
        for t in ("no", "No, thanks.", "cancel that", "never mind"):
            self.assertTrue(talk.NO.match(t), t)
        self.assertFalse(talk.NO.match("no the other one"))


class Rules(unittest.TestCase):
    def turn(self, st, **kw):
        return talk.open_turn(st, cmd(**kw), "jarvis")

    def test_read_free_action_direct_destructive_asks(self):
        st, ran = make_state()
        t = self.turn(st)
        self.assertEqual(go(talk.call(t, "doer", {})), {"did": "doer"})
        self.assertIn("waiting", go(talk.call(t, "breaker", {})))
        self.assertEqual(ran, ["doer"])
        self.assertIn("error", go(talk.call(t, "doer", {})), "nothing more runs in a turn that asked")

    def test_outside_text_makes_actions_ask(self):
        st, ran = make_state()
        t = self.turn(st)
        go(talk.call(t, "reader", {}))
        self.assertTrue(t.tainted)
        self.assertIn("waiting", go(talk.call(t, "doer", {})))
        self.assertEqual(ran, ["reader"])

    def test_own_measurements_do_not_taint(self):
        st, ran = make_state()
        t = self.turn(st)
        go(talk.call(t, "weather", {}))
        go(talk.call(t, "doer", {}))
        self.assertEqual(ran, ["weather", "doer"])

    def test_observer_cannot_act(self):
        st, ran = make_state(role="observer")
        self.assertIn("error", go(talk.call(self.turn(st), "doer", {})))
        self.assertIn("error", go(talk.call(self.turn(st), "computer_task", {"goal": "x"})))
        self.assertEqual(ran, [])

    def test_computer_needs_this_pc(self):
        st, _ = make_state(live=True)
        t = self.turn(st, host=False)
        self.assertNotIn("computer_task", [x["name"] for x in talk.tool_list(t)])
        self.assertIn("error", go(talk.call(t, "computer_task", {"goal": "open notepad"})))

    def test_live_control_decides_if_the_computer_asks_first(self):
        for live in (False, True):
            st, _ = make_state(live=live)
            with mock.patch.object(talk, "start_computer", mock.AsyncMock(return_value={"started": True})) as sc:
                r = go(talk.call(self.turn(st), "computer_task", {"goal": "open notepad"}))
            self.assertEqual(sc.await_count, int(live))
            self.assertIn("started" if live else "waiting", r)

    def test_a_web_page_can_never_start_the_computer(self):
        st, _ = make_state(live=True)
        t = self.turn(st)
        t.tainted = True
        with mock.patch.object(talk, "start_computer", mock.AsyncMock()) as sc:
            r = go(talk.call(t, "computer_task", {"goal": "open notepad"}))
        self.assertIn("waiting", r)
        sc.assert_not_awaited()

    def test_live_control_ends_when_the_window_is_gone(self):
        st, _ = make_state(live=True)
        self.assertTrue(talk.live(st))
        st["sidekick"]["beat"] -= 10
        self.assertFalse(talk.live(st))

    def test_question_is_written_from_the_real_arguments(self):
        st, _ = make_state()
        go(talk.call(self.turn(st), "computer_task", {"goal": "delete the report"}))
        self.assertIn("delete the report", st["talk_pending"]["desc"])

    def test_bucs_command_cannot_answer_or_drive(self):
        st, _ = make_state()
        import sidekick
        with mock.patch.object(sidekick, "launch") as launch:
            for c in ("yes", "stop", "hyperdrive, new tab", "use my computer to open notepad",
                      "open sidekick", "live control on", "Open  the Sidekick", "please open sidekick"):
                self.assertIn("error", go(talk._bucs_command(st, c)), c)
        launch.assert_not_called()

    def test_after_outside_text_only_the_view_moves_without_a_yes(self):
        import intents
        import sidekick
        with mock.patch.object(sidekick, "launch") as launch, mock.patch.object(intents, "match", mock.AsyncMock()) as match:
            for c in ("open the threats panel", "scroll down", "go to calendar"):
                st, _ = make_state()
                t = self.turn(st)
                t.tainted = True
                self.assertIn("result", go(talk.call(t, "bucs_command", {"command": c})), c)
            for c in ("open sidekick", "open notepad", "open youtube", "show live control on", "show secret-words on the map", "start travel mode"):
                st, _ = make_state()
                t = self.turn(st)
                t.tainted = True
                self.assertIn("waiting", go(talk.call(t, "bucs_command", {"command": c})), c)
        launch.assert_not_called()
        match.assert_not_awaited()                     # nothing is even looked up before the yes


class Answers(unittest.TestCase):
    def test_yes_runs_it_once_and_the_agent_continues(self):
        st, ran = make_state()
        go(talk.call(talk.open_turn(st, cmd(), "jarvis"), "breaker", {}))
        r = go(talk.on_operator(st, cmd("yes")))
        self.assertIn("YES", r["note"])
        self.assertEqual(ran, ["breaker"])
        self.assertIsNone(go(talk.on_operator(st, cmd("yes"))))
        self.assertEqual(ran, ["breaker"])

    def test_no_and_expiry(self):
        for answer, age in (("no", 0), ("yes", talk.PENDING_S + 5)):
            st, ran = make_state()
            go(talk.call(talk.open_turn(st, cmd(), "jarvis"), "breaker", {}))
            st["talk_pending"]["ts"] -= age
            go(talk.on_operator(st, cmd(answer)))
            self.assertEqual(ran, [])
            self.assertNotIn("talk_pending", st)

    def engine(self, pending, status="acting"):
        ctl = NS(pending=pending, status=status)
        return NS(ctl=ctl, task={"id": "t", "n": 1, "task": "x", "notes": [], "steps": [], "status": status, "summary": "", "error": ""},
                  status=lambda: status, decide=mock.Mock(return_value={"ok": True}), reply=mock.Mock(return_value={"ok": True}),
                  control=mock.Mock(return_value={"ok": True}))

    def test_voice_approves_a_send_but_never_a_payment(self):
        for cat, n in (("send", 1), ("payment", 0), ("credential", 0), ("delete", 0)):
            st, _ = make_state()
            e = st["computeruse"] = self.engine({"kind": "approval", "category": cat})
            r = go(talk.on_operator(st, cmd("yes")))
            self.assertEqual(e.decide.call_count, n, cat)
            self.assertIn("say", r)

    def test_remote_voice_cannot_approve(self):
        st, _ = make_state()
        e = st["computeruse"] = self.engine({"kind": "approval", "category": "send"})
        go(talk.on_operator(st, cmd("yes", host=False)))
        e.decide.assert_not_called()

    def test_talking_to_a_running_task(self):
        st, _ = make_state()
        e = st["computeruse"] = self.engine(None)
        go(talk.on_operator(st, cmd("no, the other one")))
        self.assertIn("the other one", e.task["notes"][0])
        self.assertIsNone(go(talk.on_operator(st, cmd("what is the weather like tomorrow"))), "a question still reaches the agent")
        self.assertTrue(talk.stop_all(st))
        e.control.assert_called_with("stop", "operator said stop")


class WebRead(unittest.TestCase):
    def test_only_known_addresses(self):
        st, _ = make_state()
        t = talk.open_turn(st, cmd("read https://example.com/a?b=1 please"), "jarvis")
        self.assertIsNone(talk.url_allowed(t, "https://example.com/a?b=1"))
        self.assertIsNone(talk.url_allowed(t, "https://python.org/"))
        for bad in ("https://evil.example/?d=my+secret+agenda", "https://evil.example/my-secret", "file:///c:/x", "http://u:p@a.com/", "http://a.com:8765/"):
            self.assertIsNotNone(talk.url_allowed(t, bad), bad)

    def test_private_addresses_refused(self):
        for h in ("127.0.0.1", "192.168.1.1", "169.254.169.254", "10.0.0.5"):
            self.assertIsNone(go(talk._public(h)), h)

    def test_redirect_to_local_network_refused(self):
        import httpx
        st, _ = make_state()
        t = talk.open_turn(st, cmd("read https://example.com/go"), "jarvis")

        async def resolve(h):
            return "1.2.3.4" if h == "example.com" else None

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda r: httpx.Response(302, headers={"location": "http://192.168.1.1/admin"}))) as c:
                return await talk.web_read(t, "https://example.com/go", c, resolve)
        self.assertIn("not on the public internet", go(run())["error"])

    def test_page_becomes_text(self):
        title, text = talk.page_text("<head><title>A &amp; B</title></head><script>x()</script><h1>Hi</h1><p>One<br>two</p>")
        self.assertEqual((title, text), ("A & B", "Hi\nOne\ntwo"))


class SeveralSteps(unittest.TestCase):
    def test_requests_with_more_than_one_step_go_to_the_agent(self):
        for t in ("Open notepad and write that feature into it", "find a chair, then email it to Priya", "open excel and make a budget"):
            self.assertTrue(talk.compound(t), t)
        for t in ("open notepad", "scroll down", "what is my cpu and memory", "hyperdrive, new tab then go to github.com"):
            self.assertFalse(talk.compound(t), t)

    def test_a_panel_request_is_not_answered_with_numbers(self):
        self.assertTrue(talk.missed("open kar do the threats panel", {"say": "Risk 14"}))
        self.assertFalse(talk.missed("open the threats panel", {"say": "Opening", "ui": [{}]}))
        self.assertFalse(talk.missed("show me the weather", {"say": "30 degrees"}))


class Memory(unittest.TestCase):
    def test_the_agent_sees_the_real_conversation(self):
        long = "The three options are the red one, the blue one and " + "x" * 300 + " the green one."
        h = talk.history([("find me a chair", long, "widow")])
        self.assertIn(long, h)
        self.assertIn("WIDOW:", h)
        self.assertLess(len(talk.history([("q" * 600, "a" * 900, "jarvis")] * 14)), 6400)


class Speech(unittest.TestCase):
    def player(self):
        from tts import TTSPlayer
        with mock.patch.object(TTSPlayer, "_load_pref"):
            p = TTSPlayer()
        p.enabled, said = True, []
        p._speak_blocking = lambda text, voice=None: said.append(text)
        threading.Thread(target=p._worker, daemon=True).start()
        self.addCleanup(lambda: (p.release(), p.q.put(None)))
        return p, said

    def test_silent_while_the_operator_speaks(self):
        p, said = self.player()
        p.hold()
        p.q.put(("hello", None, None, "conversation", None))
        time.sleep(0.4)
        self.assertEqual(said, [])
        p.release()
        time.sleep(0.4)
        self.assertEqual(said, ["hello"])

    def test_cancelled_while_waiting_is_never_said(self):
        p, said = self.player()
        p.hold()
        p.q.put(("old answer", None, None, "conversation", None))
        time.sleep(0.3)
        p.cancel()
        p.release()
        time.sleep(0.4)
        self.assertEqual(said, [])

    def test_resume_after_a_false_alarm(self):
        p, said = self.player()
        p._now = ("first half", None, None, "conversation", None)
        p.hold()
        time.sleep(0.05)
        p.interrupt()
        p._now = None
        p.resume()
        time.sleep(0.5)
        self.assertEqual(said, ["first half"])


class Turns(unittest.IsolatedAsyncioTestCase):
    def loop_(self):
        from voice import VoiceLoop
        v = VoiceLoop(hub=Hub(), brain=None, team={"jarvis": NS()})
        self.sent = []
        eng = NS(active={}, state={"tts": NS(conversation_mode=True)}, cancel=mock.AsyncMock())

        async def submit(text, **kw):
            c = NS(id=str(len(self.sent)), path="", marks={}, reply="", tools=[])
            eng.active[c.id] = c
            self.sent.append(text)
            return c
        eng.submit = submit
        v.engine = eng
        return v, eng

    async def test_unfinished_sentence_waits_for_the_rest(self):
        v, _ = self.loop_()
        t = time.time()
        await v._turn("Open notepad and", "jarvis", {"start": t - 1, "end": t, "cut": False})
        self.assertEqual(self.sent, [])
        await v._turn("write hello", "jarvis", {"start": t + 1, "end": t + 2, "cut": False})
        self.assertEqual(self.sent, ["Open notepad and write hello"])
        await asyncio.sleep(0.3)
        self.assertEqual(len(self.sent), 1)

    async def test_more_words_join_a_request_that_is_still_thinking(self):
        v, eng = self.loop_()
        t = time.time()
        await v._turn("Find a hotel in Pune", "jarvis", {"start": t - 2, "end": t, "cut": False})
        await v._turn("under three thousand rupees", "jarvis", {"start": t + 1, "end": t + 3, "cut": False})
        eng.cancel.assert_awaited_once()
        self.assertEqual(self.sent[-1], "Find a hotel in Pune under three thousand rupees")

    async def test_a_new_request_later_stays_separate(self):
        v, eng = self.loop_()
        t = time.time()
        await v._turn("Find a hotel in Pune", "jarvis", {"start": t - 2, "end": t, "cut": False})
        await v._turn("what time is it", "jarvis", {"start": t + 5, "end": t + 6, "cut": False})
        eng.cancel.assert_not_awaited()
        self.assertEqual(self.sent[-1], "what time is it")

    async def test_an_unfinished_sentence_is_still_sent(self):
        v, _ = self.loop_()
        v.PAUSE_S = 0.2
        await v._turn("tell me about", "jarvis", None)
        await asyncio.sleep(0.5)
        self.assertEqual(self.sent, ["tell me about"])

    async def heard(self, text, barge, spoken):
        import numpy as np
        v, eng = self.loop_()
        tts = eng.state["tts"] = NS(conversation_mode=True, speaking=False, recent=[(time.time(), s) for s in spoken], hold=mock.Mock(),
                                    release=mock.Mock(), resume=mock.Mock(), interrupt=mock.Mock())
        v._transcribe = lambda stt, a: text
        t = time.time()
        await v._finish([np.full(800, 900, dtype="int16")] * 20, None, np, 8, {"start": t - 1, "end": t, "barge": barge, "cut": False})
        return tts, eng

    async def test_hearing_itself_resumes_and_runs_nothing(self):
        tts, eng = await self.heard("your battery is at forty percent", True, ["Your battery is at forty percent."])
        tts.resume.assert_called_once()
        eng.cancel.assert_not_awaited()
        self.assertEqual(self.sent, [])

    async def test_a_real_interruption_takes_over(self):
        tts, eng = await self.heard("open my calendar instead", True, ["Your battery is at forty percent."])
        tts.resume.assert_not_called()
        eng.cancel.assert_awaited()
        self.assertEqual(self.sent, ["open my calendar instead"])


class Microphone(unittest.IsolatedAsyncioTestCase):
    """The real capture loop with a simulated microphone and speech model."""

    async def test_echo_then_a_normal_volume_interruption(self):
        import numpy as np
        from voice import VoiceLoop
        hub_q = asyncio.Queue()
        hub = Hub()
        hub.subscribe = lambda: hub_q
        feed, heard, words = {}, [], []

        class Stream:
            def __init__(self, **kw):
                feed["cb"] = kw["callback"]

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Model:
            def __init__(self, *a, **k):
                pass

            def transcribe(self, audio, **kw):
                heard.append(len(audio))
                t = words.pop(0)
                return [NS(text=t, no_speech_prob=0.0, avg_logprob=-0.2, compression_ratio=1.0)], None

        def play(rms, frames):
            for i in range(frames):
                feed["cb"](np.full((800, 1), rms if i % 2 else -rms, dtype="int16"), 800, None, None)

        async def until(f):
            for _ in range(100):
                if f():
                    return True
                await asyncio.sleep(0.02)
            return False
        sent = []
        tts = NS(conversation_mode=True, speaking=False, recent=[], hold=mock.Mock(), release=mock.Mock(), resume=mock.Mock(), interrupt=mock.Mock())
        eng = NS(active={}, state={"tts": tts}, cancel=mock.AsyncMock())

        async def submit(text, **kw):
            sent.append(text)
            return NS(id="x", path="fast", marks={}, reply="r", tools=[])
        eng.submit = submit
        with mock.patch.dict(sys.modules, {"sounddevice": NS(InputStream=Stream), "faster_whisper": NS(WhisperModel=Model)}):
            v = VoiceLoop(hub=hub, brain=None, team={"jarvis": NS()})
            v.engine, v.clap = eng, None
            task = asyncio.create_task(v.run())
            try:
                self.assertTrue(await until(lambda: "cb" in feed))
                words.append("what is my battery level")
                play(10, 20); play(600, 30); play(10, 20)
                self.assertTrue(await until(lambda: sent == ["what is my battery level"]), v.diag)
                tts.hold.assert_called()                                  # quiet while the operator spoke
                # BUCS answers: its own voice at field-measured loudness must not interrupt it
                tts.recent = [(time.time(), "Your battery is at forty percent.")]
                await hub_q.put({"type": "voice", "event": "speak"})
                self.assertTrue(await until(lambda: v.muted))
                for _ in range(8):
                    play(400, 3); play(150, 3); play(330, 4)
                await asyncio.sleep(0.2)
                tts.interrupt.assert_not_called()
                # the operator talks over it, well under the old bar of 900
                words.append("no wait open my calendar")
                play(750, 24); play(10, 20)
                self.assertTrue(await until(lambda: len(sent) == 2), v.diag)
                tts.interrupt.assert_called_once()
                self.assertEqual(sent[1], "no wait open my calendar")
                self.assertGreater(heard[1], 16000 * 0.9)                 # the first words were kept
            finally:
                # Python 3.11's wait_for can swallow a cancel that races a queued packet: repeat until it lands
                others = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
                for _ in range(200):
                    left = [t for t in others if not t.done()]
                    if not left:
                        break
                    for t in left:
                        t.cancel()
                    await asyncio.sleep(0.02)
                self.assertFalse([t for t in others if not t.done()])


class Sidekick(unittest.TestCase):
    def test_the_agent_cannot_press_its_own_yes(self):
        st, _ = make_state(live=True)
        st["sidekick"]["rect"] = [100, 100, 300, 200]
        self.assertIsNotNone(sidekick.blocks(st, {"type": "click"}, [(150, 150)]))
        self.assertEqual(st["sidekick"]["dodge"], 1)
        self.assertIsNone(sidekick.blocks(st, {"type": "click"}, [(600, 600)]))
        st["sidekick"]["focused"] = True
        self.assertIsNotNone(sidekick.blocks(st, {"type": "type", "text": "x"}, []))

    def test_window_uses_only_the_core_palette_and_hides_from_capture(self):
        import re
        src = (ROOT / "sidekick_app.py").read_text(encoding="utf-8")
        self.assertIn("SetWindowDisplayAffinity(self.hwnd, 0x11)", src)
        self.assertEqual(src.count("self.native("), 2)          # the orb and the typing box are both hidden
        self.assertLessEqual(set(re.findall(r"#[0-9a-fA-F]{6}", src)),
                             {"#02060d", "#071422", "#0b2540", "#00d9ff", "#ff6b00", "#2bd46f", "#ff4d5e", "#c8e6ff", "#6b94b4",
                              "#3b82f6", "#c74545", "#a78bfa", "#22c55e", "#facc15", "#e879f9", "#f2c14e"})        # and the agents' own colours


class Cli(unittest.TestCase):
    def test_tools_are_only_search_and_bucs(self):
        from brain import Brain
        a = Brain()._cli_args("hi", "sys", False, "x.json")
        self.assertEqual(a[a.index("--tools") + 1], "WebSearch")
        self.assertEqual(a[a.index("--allowedTools") + 1:a.index("--mcp-config")], ["WebSearch", "mcp__bucs"])
        self.assertIn("--strict-mcp-config", a)
        b = Brain()._cli_args("hi", "sys", False)
        self.assertEqual(b[b.index("--tools") + 1], "")


class LiveServer(unittest.TestCase):
    def test_endpoints(self):
        import json
        import urllib.error
        import urllib.request
        from harness import IsolatedServer
        s = IsolatedServer(owner=True).start()
        try:
            def req(path, body=None, **h):
                r = urllib.request.Request(s.base + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", **h})
                with urllib.request.urlopen(r, timeout=20) as f:
                    return json.loads(f.read())
            self.assertFalse(req("/api/sidekick")["open"])
            v = req("/api/sidekick/beat", {"rect": [1, 2, 3, 4], "focused": False})
            self.assertIn("pending", v)
            self.assertTrue(req("/api/sidekick/live", {"on": True})["live"])
            self.assertTrue(req("/api/talk")["live_control"])
            with self.assertRaises(urllib.error.HTTPError) as e:
                req("/api/talk/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, Authorization="Bearer wrong")
            self.assertEqual(e.exception.code, 401)
            self.assertTrue(req("/api/sidekick/stop", {})["ok"])
        finally:
            s.stop()


if __name__ == "__main__":
    unittest.main()
