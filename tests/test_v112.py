"""v11.2 · what a real customer met on a second computer: a deaf SIDEKICK, presses that did nothing, a silent face."""

import asyncio
import inspect
import io
import json
import re
import sys
import tempfile
import time
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import intents  # noqa: E402
import sidekick_app as sk  # noqa: E402
import sidekick_mood  # noqa: E402
import voicepower  # noqa: E402

read = lambda f: (ROOT / f).read_text(encoding="utf-8")


class Hub:
    def __init__(self):
        self.said, self.subscribers = [], []

    async def broadcast(self, m):
        self.said.append(m)


class Voice:
    def __init__(self):
        self.status, self.engine, self.ended, self.hf_asleep = "starting", None, False, False

    async def run(self):
        self.status = "listening"
        try:
            await asyncio.Event().wait()
        finally:
            self.ended = True


class Microphone(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file = Path(self.dir.name) / "v.json"
        self.st = {"hub": Hub(), "make_voice": Voice, "runtime_started": True, "engine": "the engine", "runtime_tasks": {}, "runtime_factories": {}, "voice": None}
        self.p = voicepower.Power(self.st, self.file)

    def have(self, parts, model):
        for m in (mock.patch("voicepower.addons.installed", lambda a: parts), mock.patch("voicepower.have_model", lambda n="": model)):
            m.start()
            self.addCleanup(m.stop)

    async def test_on_and_off_while_bucs_runs_and_the_choice_stays(self):
        self.have(True, True)
        d = await self.p.on()
        self.assertTrue(d["ok"] and d["on"])
        await asyncio.sleep(0.05)
        v = self.st["voice"]
        self.assertEqual((v.engine, self.p.view()["state"], voicepower.wanted(self.file)), ("the engine", "on", True))
        self.assertIn("voice", self.st["runtime_tasks"])                       # the self-healing watches it like the others
        d = await self.p.off()
        self.assertTrue(v.ended)
        self.assertEqual((d["state"], self.st["voice"], self.st["runtime_tasks"], self.st["runtime_factories"]), ("off", None, {}, {}))
        self.assertFalse(voicepower.wanted(self.file))
        self.assertIn({"type": "voice", "event": "off"}, self.st["hub"].said)

    async def test_nothing_is_downloaded_without_a_second_yes(self):
        self.have(False, False)
        got = []

        async def install(aid, progress=None):
            got.append(aid)
        with mock.patch("voicepower.addons.install", install):
            d = await self.p.on()
            self.assertFalse(d["ok"])
            self.assertIn(f"{d['need_mb']} MB", d["error"])
            self.assertEqual((got, self.st["voice"], self.file.exists()), ([], None, False))
            await self.p.on(fetch=True)
            await asyncio.sleep(0.05)
        self.assertEqual(got, ["voice"])
        self.assertIsNotNone(self.st["voice"])
        await self.p.off()

    async def test_a_failed_download_says_why(self):
        self.have(False, True)

        async def install(aid, progress=None):
            raise voicepower.addons.Refused("not enough free disk space")
        with mock.patch("voicepower.addons.install", install):
            await self.p.on(fetch=True)
            await asyncio.sleep(0.05)
        d = self.p.view()
        self.assertEqual((d["state"], d["on"]), ("off", False))
        self.assertIn("not enough free disk space", d["line"])

    def test_the_settings_file_counts_until_the_switch_was_used(self):
        for env, want in (("1", True), ("0", False)):
            with mock.patch.dict("os.environ", {"JARVIS_VOICE": env}):
                self.assertEqual(voicepower.wanted(self.file), want)
        voicepower.keep(False, self.file)
        with mock.patch.dict("os.environ", {"JARVIS_VOICE": "1"}):
            self.assertFalse(voicepower.wanted(self.file))

    async def test_the_sentence_works_too(self):
        self.have(True, True)
        ctx = {"voicepower": self.p, "voice": None, "rbac": {"role": "commander"}}
        r = await intents.match(ctx, "switch the microphone on")
        self.assertEqual(r["action"], {"name": "voice.power", "target": "on"})
        await asyncio.sleep(0.05)
        r = await intents.match(ctx, "turn off the mic")
        self.assertIn("off", r["reply"] if "reply" in r else str(r))
        self.assertIsNone(self.st["voice"])

    def test_the_model_never_loads_on_the_dashboards_own_thread(self):
        import voice
        src = inspect.getsource(voice.VoiceLoop._run)
        self.assertIn("asyncio.to_thread(WhisperModel", src)
        self.assertIn("asyncio.to_thread(parts)", src)


class Popup(unittest.TestCase):
    """The window without a window: only what a press does."""

    def make(self, answer):
        a = object.__new__(sk.App)
        a.ui = {"page": "", "to": "", "hover": "", "flags": (), "down": ""}
        a.view, a.base, a.awake_until, a.sure = {"mic": "off", "voice": "idle"}, "http://127.0.0.1:1/api/sidekick", 0.0, 0.0
        a.nudge = types.SimpleNamespace(set=lambda: None)
        a.mood = types.SimpleNamespace(sound=lambda n: None)
        a.sent = []

        def post(path, body=None):
            a.sent.append((path, body))
            if isinstance(answer, Exception):
                raise answer
            return answer
        a._post = post
        a.post = lambda path, body=None, done="": a._quiet(path, body, done)
        return a

    def test_no_press_stays_without_an_answer(self):
        for answer, want, bad in (({"ok": False, "error": "no task is running"}, "No task is running.", True), (OSError(), "BUCS did not answer.", True), ({"ok": True}, "Paused.", False)):
            a = self.make(answer)
            a.act("tile:AUTO.5")
            self.assertTrue(a.ui["note"].startswith(want), a.ui["note"])
            self.assertEqual(a.ui["note_bad"], bad)

    def test_the_microphone_key_switches_on_and_asks_before_a_download(self):
        a = self.make({"ok": False, "need_mb": 570, "error": "I need my ears first: about 570 MB from the internet, once. Press again to fetch them."})
        a.act("mic")
        self.assertEqual(a.sent[-1], ("listen", {"on": True, "fetch": False}))
        self.assertIn("570 MB", a.ui["note"])
        a.act("mic")
        self.assertEqual(a.sent[-1], ("listen", {"on": True, "fetch": True}))

    def test_a_refusal_is_read_and_not_taken_for_silence(self):
        a = object.__new__(sk.App)
        a.base = "http://x"
        e = urllib.error.HTTPError("u", 402, "", {}, io.BytesIO(json.dumps({"ok": False, "error": "BUCS licence required"}).encode()))
        with mock.patch("urllib.request.urlopen", side_effect=e):
            r = a._post("beat")
        self.assertEqual((r["ok"], r["refused"], r["error"]), (False, 402, "BUCS licence required"))
        self.assertEqual(sk.status({"why": "x", "lost": True})[0], "BUCS SAYS NO")

    def test_quick_presses_are_all_heard(self):
        self.assertNotIn('bind("<Double', read("sidekick_app.py"))            # Tk would give it every second press

    def test_a_slipping_hand_still_presses(self):
        a = object.__new__(sk.App)
        a.paint, a.focused, a.moved = types.SimpleNamespace(p=lambda n: n), False, False
        a.press, a.trail = (100, 100, (0, 0), "tile:DO.0", None), []
        a.drag(types.SimpleNamespace(x_root=108, y_root=104))
        self.assertFalse(a.moved)

    def test_the_card_is_drawn_anew_for_a_note(self):
        p = sk.Painter(1.0)
        u = {"right": True, "up": True, "hover": "", "page": "", "to": "", "flags": ()}
        k1, _ = p.still({"voice": "idle", "mic": "off"}, u, True, True)
        k2, _ = p.still({"voice": "idle", "mic": "off"}, {**u, "note": "Nothing was running.", "note_until": time.time() + 5}, True, True)
        self.assertNotEqual(k1, k2)


class Face(unittest.TestCase):
    """The same sounds everywhere: the popup window, the dashboard, activation, sign-in and the website."""

    def test_one_list_of_sounds(self):
        js = re.search(r"const SOUNDS = (\{.*?\});", read("static/orb.js"))[1]
        got = json.loads(re.sub(r"(\w+): \[", r'"\1": [', js))
        self.assertEqual({k: [list(x) for x in v] for k, v in sidekick_mood.SOUNDS.items()}, got)
        self.assertNotIn("createOscillator", read("docs/assets/bucs-site.js"))

    def test_it_is_silent_when_the_dashboard_is_muted_or_somebody_speaks(self):
        s = re.search(r"function sound\(name\) \{.*?\n  \}", read("static/orb.js"), re.S)[0]
        for x in ("dashAudioMuted", '"listen"', '"speak"', "!may"):
            self.assertIn(x, s)

    def test_presses_in_a_row_feel_different(self):
        m = sidekick_mood.Mood(0.0)
        for i in range(5):
            m.click(1 + i * 0.2)
        self.assertEqual(m.heard, ["chirp", "kiss", "coo", "chirp", "giggle"])


class Network(unittest.IsolatedAsyncioTestCase):
    """Only on 127.0.0.x: a test never opens anything to the real network."""

    async def asyncSetUp(self):
        import netpower
        import socket
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        s = socket.socket(); s.bind(("127.0.0.1", 0)); self.port = s.getsockname()[1]; s.close()
        self.ips = ["127.0.0.1"]

        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"BUCS"})
        env = mock.patch.dict("os.environ", {"JARVIS_HOST": "127.0.0.1"})
        env.start(); self.addCleanup(env.stop)
        self.n = netpower.Net({"hub": Hub()}, app, Path(self.dir.name) / "n.json", lambda: list(self.ips), self.port)

    async def ask(self):
        try:
            r, w = await asyncio.open_connection("127.0.0.1", self.port)
        except OSError:
            return None
        w.write(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        d = await r.read()
        w.close()
        return b"BUCS" in d

    async def test_open_and_closed_at_once_without_a_restart(self):
        import devices_link
        self.assertIsNone(await self.ask())
        d = await self.n.on()
        self.assertTrue(d["on"] and d["urls"] and self.n.wanted())
        self.assertEqual(devices_link.BIND, "0.0.0.0")
        self.assertTrue(await self.ask())
        self.assertIn("nobody gets further", d["line"])                     # no password yet: said, not hidden
        self.ips.clear()                                                    # the Wi-Fi is gone
        await self.n.look()
        self.assertIsNone(await self.ask())
        self.ips.append("127.0.0.1")
        await self.n.look()
        self.assertTrue(await self.ask())
        d = await self.n.off()
        self.assertFalse(d["on"] or self.n.wanted())
        self.assertIsNone(await self.ask())
        self.assertEqual(devices_link.BIND, "127.0.0.1")

    async def test_the_end_of_bucs_keeps_the_choice(self):
        await self.n.on()
        await self.n.off(forget=False)
        self.assertTrue(self.n.wanted())


class Cards(unittest.IsolatedAsyncioTestCase):
    async def test_a_page_opened_late_still_gets_the_headlines(self):
        import hub
        h = hub.Hub()
        await h.broadcast({"type": "news", "items": ["a"]})
        for i in range(60):
            await h.broadcast({"type": "net", "n": i})
        got = h.catch_up()
        self.assertEqual([m["type"] for m in got].count("news"), 1)
        self.assertEqual((got[0]["type"], len(got)), ("news", 31))
        await h.broadcast({"type": "news", "items": ["b"]})
        self.assertEqual([m["items"] for m in h.catch_up() if m["type"] == "news"], [["b"]])      # once, and the newest

    def test_no_hidden_settings_file_in_what_a_person_reads(self):
        for f in ("static/audiolink.js", "static/connection.js", "static/screenlink.js", "static/devices.js"):
            self.assertNotRegex(read(f), r"JARVIS_\w+=")
        for f in ("connection.py", "screens.py"):
            self.assertNotRegex(read(f), r"JARVIS_\w+=\S+ in \.env")


class FindsItsAI(unittest.IsolatedAsyncioTestCase):
    def brain(self, says):
        import brain
        b = brain.Brain("__none__", local_brain=object())

        async def cli(arg, *more):
            x = says.get(arg)
            if x is None:
                raise FileNotFoundError
            return x
        b._cli_says = cli
        return b

    async def test_signed_out_is_not_working(self):
        b = self.brain({"--version": "2.1", "--help": "--print", "auth": '{"loggedIn": false, "email": null}'})
        self.assertEqual((await b.probe(), b.signed_out, b.cli_here), ("local", True, True))
        import connection
        s = connection.think({"brain": b})
        self.assertEqual((s["state"], s["claude"]), ("need", "signed out"))
        self.assertIn("nobody is signed in", s["line"])

    async def test_an_older_claude_without_the_question_still_works(self):
        for answer in ("", "error: unknown command 'auth'"):
            b = self.brain({"--version": "1.0", "--help": "", "auth": answer})
            self.assertEqual((await b.probe(), b.signed_out), ("llm", False))

    async def test_it_goes_on_looking_and_tells_the_page(self):
        import aiwake
        says = {}
        b, hub, applied = self.brain(says), Hub(), []
        await b.probe()
        st = {"brain": b, "hub": hub, "providers": types.SimpleNamespace(_apply=lambda: applied.append(1))}
        t = asyncio.create_task(aiwake.watch(st, 0.02))
        await asyncio.sleep(0.08)
        self.assertEqual(hub.said, [])                                       # nothing new: nothing said
        says.update({"--version": "2.1", "--help": "", "auth": '{"loggedIn": true}'})       # installed and signed in meanwhile
        await asyncio.sleep(0.1)
        t.cancel()
        self.assertEqual((b.mode, applied, [m["type"] for m in hub.said]), ("llm", [1], ["models-updated", "log"]))

    def test_claude_is_found_where_it_installs_itself(self):
        import brain
        import os
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / ("claude.cmd" if os.name == "nt" else "claude")
            exe.write_text("")
            exe.chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": ""}), mock.patch.object(brain, "cli_places", lambda: [Path(d) / "no", Path(d)]):
                got = brain.resolve_claude_bin("claude")
                self.assertEqual(Path(got).stem, "claude")
                self.assertTrue(os.environ["PATH"].endswith(d))              # an npm installation needs its node, which lies beside it
                brain.resolve_claude_bin("claude")
                self.assertEqual(os.environ["PATH"].count(d), 1)
                self.assertEqual(brain.resolve_claude_bin("__sandbox__"), "__sandbox__")

    def test_the_sign_in_window(self):
        import aiwake
        self.assertEqual(aiwake.login_command("C:\\x\\claude.exe", "win32")[-3:], ["C:\\x\\claude.exe", "auth", "login"])
        cmd = aiwake.login_command("/Users/a b/claude", "darwin")
        f = Path(cmd[1])
        s = f.read_text(encoding="utf-8")
        f.unlink()
        f.parent.rmdir()
        self.assertEqual(cmd[0], "open")
        self.assertIn("'/Users/a b/claude' auth login", s)


if __name__ == "__main__":
    unittest.main()
