"""v10 parts and voices: addons.py (downloads that are checked), ears.py (speech or noise) and mouth.py (natural voices).
No model and no internet: files come from a server in this file. The real programs run in .github/workflows/integrations.yml."""

import asyncio
import hashlib
import http.server
import importlib.util
import io
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

import httpx
from fastapi import FastAPI

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import addons  # noqa: E402
import ears  # noqa: E402
import mouth  # noqa: E402

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
GOOD = bytes(range(256)) * 400                                # 102,400 bytes


class Hub:
    def __init__(self):
        self.sent = []

    async def broadcast(self, m):
        self.sent.append(m)


def app_for(module, state, commander=True, host=True):
    audits = []

    async def audit(a, d=""):
        audits.append((a, d))
    a = FastAPI()
    a.include_router(module.build_router({"state": state, "audit": audit, "commander": lambda: commander, "host_only": lambda r: host}))
    a.audits = audits
    return a


async def call(app, method, path, body=None):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.request(method, path, json=body)
        return r.status_code, r.json()


class Folder(unittest.IsolatedAsyncioTestCase):
    """Everything is added to a temporary folder instead of BUCS's own."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        p = mock.patch.object(addons, "HOME", self.dir)
        p.start()
        self.addCleanup(p.stop)
        before = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), before))


class Downloads(Folder):
    @classmethod
    def setUpClass(cls):
        class Files(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/missing":
                    self.send_error(404)
                    return
                body = {"/good": GOOD, "/other": GOOD[:-1] + b"X", "/long": GOOD + b"more", "/cut": GOOD}[self.path]
                self.send_response(200)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[:50000] if self.path == "/cut" else body)

            def log_message(self, *a):
                pass
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Files)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def file(self, path):
        return ("model.onnx", f"http://127.0.0.1:{self.srv.server_port}{path}", len(GOOD), hashlib.sha256(GOOD).hexdigest())

    async def test_the_right_file_arrives(self):
        seen = []

        async def progress(pct, step):
            seen.append(pct)
        await addons.fetch([self.file("/good")], self.dir / "x", progress)
        self.assertEqual((self.dir / "x" / "model.onnx").read_bytes(), GOOD)
        self.assertEqual(os.listdir(self.dir / "x"), ["model.onnx"])
        self.assertEqual(seen[-1], 100)

    async def test_anything_else_is_thrown_away(self):
        for path, why in (("/other", "checksum"), ("/long", "larger"), ("/missing", "404")):
            with self.subTest(path):
                with self.assertRaisesRegex(addons.Refused, why):
                    await addons.fetch([self.file(path)], self.dir / "x")
                self.assertEqual(os.listdir(self.dir / "x"), [])

    async def test_a_broken_connection_leaves_nothing_behind(self):
        with self.assertRaises((addons.Refused, httpx.HTTPError)):
            await addons.fetch([self.file("/cut")], self.dir / "x")
        self.assertEqual(os.listdir(self.dir / "x"), [])


class Parts(Folder):
    def test_every_part_says_what_it_is(self):
        for k, a in addons.CATALOG.items():
            with self.subTest(k):
                self.assertTrue(a["name"] and a["what"] and a["by"] and a["licence"])
                self.assertRegex(a["url"], r"^https?://")
                for f in a.get("files", ()):
                    self.assertRegex(f[1], r"^https://")
                    self.assertGreater(f[2], 0)
                    self.assertRegex(f[3], r"^[0-9a-f]{64}$")
                for p in a.get("packages", ()):               # exactly this version, never "the newest"
                    self.assertRegex(p, r"^@?[\w/.-]+(==|@)\d[\w.]*$")

    def test_licences_that_must_stay_outside(self):
        """BUCS is sold: AGPL code (Ultralytics) is never offered or used, GPL code (Piper) only as a separate program."""
        self.assertFalse([k for k, a in addons.CATALOG.items() if "AGPL" in a["licence"] or "ultralytics" in json.dumps(a).lower()])
        self.assertTrue(all(a.get("private") for a in addons.CATALOG.values() if "GPL" in a["licence"]))
        (self.dir / "piper" / "site").mkdir(parents=True)
        (self.dir / "pdf" / "site").mkdir(parents=True)
        addons.link()
        self.assertIn(str(self.dir / "pdf" / "site"), sys.path)
        self.assertNotIn(str(self.dir / "piper" / "site"), sys.path)
        bad = [p.name for p in ROOT.glob("*.py") if re.search(r"^\s*(?:import|from)\s+(?:piper\w*|ultralytics)\b", p.read_text(encoding="utf-8"), re.M)]
        self.assertEqual(bad, [])
        self.assertNotRegex((ROOT / "requirements.txt").read_text(encoding="utf-8").lower(), r"piper|ultralytics")

    def test_what_is_missing_is_said_in_plain_words(self):
        self.assertIn("Piper voices", addons.blocked("piper-northern"))
        with mock.patch.object(addons, "_has", lambda m: False):
            self.assertIn("Listening", addons.blocked("ocr-fast"))
            self.assertIsNone(addons.blocked("voice"))
        with mock.patch.object(addons, "node", lambda: (None, None)):
            self.assertIn("Node.js", addons.blocked("browser"))

    def test_only_complete_files_count_as_installed(self):
        name, _, size, _ = addons.CATALOG["objects"]["files"][0]
        self.assertFalse(addons.installed("objects"))
        (self.dir / "objects").mkdir()
        (self.dir / "objects" / name).write_bytes(b"half of it")
        self.assertFalse(addons.installed("objects"))
        with open(self.dir / "objects" / name, "wb") as f:
            f.truncate(size)
        self.assertTrue(addons.installed("objects"))

    async def test_packages_go_into_their_own_folder(self):
        ran = []

        async def run(args, cwd, limit):
            ran.append([str(a) for a in args])
        with mock.patch.object(addons, "_run", run), mock.patch.object(addons, "node", lambda: ("node", "npm-cli.js")):
            await addons.install("pdf")
            await addons.install("browser")
        pip, npm = ran
        self.assertEqual(pip[pip.index("--target") + 1], str(self.dir / "pdf" / "site"))
        self.assertIn(":all:", pip)                            # ready-made packages only: no code of theirs runs while installing
        self.assertIn("--no-deps", pip)
        self.assertIn("--ignore-scripts", npm)
        self.assertTrue(addons.installed("browser"))

    async def test_no_room_no_download(self):
        with mock.patch.object(addons.shutil, "disk_usage", lambda p: mock.Mock(free=50e6)), mock.patch.object(addons, "_has", lambda m: True):
            with self.assertRaisesRegex(addons.Refused, "disk space"):
                await addons.install("objects")

    async def test_who_may_add_and_remove(self):
        st = {"hub": Hub()}
        for kw in ({"commander": False}, {"host": False}):
            for path in ("install", "remove"):
                code, r = await call(app_for(addons, st, **kw), "POST", f"/api/addons/{path}", {"id": "pdf"})
                self.assertEqual((code, r["ok"]), (403, False))

    async def test_removing_touches_only_its_own_folder(self):
        app, keep = app_for(addons, {"hub": Hub()}), self.dir / "keep.txt"
        keep.write_text("mine")
        (self.dir / "pdf" / "site").mkdir(parents=True)
        for bad in ("..", "../..", "keep.txt", "", "pdf/../ocr"):
            self.assertEqual((await call(app, "POST", "/api/addons/remove", {"id": bad}))[0], 409)
        code, r = await call(app, "POST", "/api/addons/remove", {"id": "pdf"})
        self.assertEqual((code, r["removed"], keep.exists(), (self.dir / "pdf").exists()), (200, True, True, False))

    async def test_a_failed_download_is_reported(self):
        st = {"hub": Hub()}
        app = app_for(addons, st)

        async def broken(*a, **k):
            raise addons.Refused("yolox_tiny.onnx does not match its checksum, so it was thrown away")
        with mock.patch.object(addons, "_has", lambda m: True), mock.patch.object(addons, "fetch", broken):
            self.assertTrue((await call(app, "POST", "/api/addons/install", {"id": "objects"}))[1]["started"])
            for _ in range(100):
                if any(m.get("done") for m in st["hub"].sent):
                    break
                await asyncio.sleep(0.01)
        end = next(m for m in st["hub"].sent if m.get("done"))
        self.assertEqual((end["ok"], "checksum" in end["error"], addons.BUSY), (False, True, {}))


@unittest.skipUnless(HAVE_NUMPY, "numpy comes with the add-on Listening")
class Ears(unittest.TestCase):
    class Loud:
        """Stands in for the network: how loud is the frame?"""
        def __init__(self):
            self.frames, self.resets = [], 0

        def __call__(self, frame):
            self.frames.append(frame.copy())
            return float(abs(frame).max())

        def reset(self):
            self.resets += 1

    def test_packets_of_any_size_become_whole_frames(self):
        import numpy as np
        m = self.Loud()
        e = ears.Ear(m)
        whole = (np.sin(np.arange(24000) / 7) * 8000).astype(np.int16)
        i = 0
        for n in (800, 1, 333, 1600, 5, 800) * 6:
            e.feed(whole[i:i + n])
            i += n
        self.assertEqual(len(m.frames), i // ears.FRAME)
        got = np.concatenate(m.frames)
        want = whole[:len(got)].astype("float32") / 32768      # 8000 is louder than LEVEL, so nothing is lifted
        self.assertLess(float(abs(got - want).max()), 1e-5)    # no sample lost, doubled or moved

    def test_a_short_word_is_not_averaged_away(self):
        import numpy as np
        e = ears.Ear(self.Loud())
        x = np.zeros(ears.FRAME * 4, dtype=np.int16)
        x[ears.FRAME + 5] = 12000
        self.assertGreater(e.feed(x), 0.3)

    def test_a_quiet_microphone_is_lifted_but_not_without_limit(self):
        import numpy as np
        for level, least, most in ((300, 0.15, 0.25), (3, 0.0, 0.01)):       # of full scale; LEVEL is 0.18
            m = self.Loud()
            e = ears.Ear(m)
            for _ in range(800):                               # 40 seconds
                e.feed(np.full(800, level, dtype=np.int16))
            self.assertTrue(least <= float(abs(m.frames[-1]).max()) <= most, level)

    def test_without_the_model_the_loudness_rule_stays(self):
        with mock.patch.dict(os.environ, {"BUCS_SILERO": "0"}):
            self.assertEqual(ears.load(), (None, "switched off (BUCS_SILERO=0)"))
        with mock.patch.object(ears, "model_files", lambda: []):
            ear, why = ears.load()
        self.assertIsNone(ear)
        self.assertTrue(why)

    def test_the_newest_model_file_is_taken(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "assets").mkdir()
            spec = mock.Mock(origin=str(Path(d) / "__init__.py"))
            with mock.patch("importlib.util.find_spec", return_value=spec):
                self.assertEqual(ears.model_files(), [])
                for n in ("silero_encoder_v5.onnx", "silero_decoder_v5.onnx"):
                    (Path(d) / "assets" / n).touch()
                self.assertEqual(len(ears.model_files()), 2)
                (Path(d) / "assets" / "silero_vad_v6.onnx").touch()
                self.assertEqual([os.path.basename(p) for p in ears.model_files()], ["silero_vad_v6.onnx"])


class Player:
    def __init__(self):
        self._gen, self.played = 0, []

    def play_pcm(self, data, rate):
        self.played.append((len(data), rate))
        return True


def wav(channels=1, seconds=0.5, rate=22050) -> bytes:
    f = io.BytesIO()
    with wave.open(f, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x02" * int(seconds * rate) * channels)
    return f.getvalue()


class Mouths(Folder):
    def setUp(self):
        super().setUp()
        self.file = self.dir / "mouth.json"
        self.m = mouth.Mouth({}, self.file)
        self.m.engine = "piper"
        self.p = Player()

    def test_only_a_server_of_ones_own(self):
        for url, ok in (("http://127.0.0.1:50000/x?y=1", "http://127.0.0.1:50000"), ("192.168.1.20:50000", "http://192.168.1.20:50000"), ("http://[::1]:50000", "http://[::1]:50000")):
            self.assertEqual(mouth.near(url), ok)
        for url in ("http://8.8.8.8:50000", "https://1.1.1.1", "file:///etc/passwd", "ftp://127.0.0.1", "http://me:secret@127.0.0.1", "", "http://"):
            with self.subTest(url), self.assertRaises(mouth.Trouble):
                mouth.near(url)

    def test_a_name_that_leads_outside_is_refused(self):
        with mock.patch.object(socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("192.168.1.5", 80)), (2, 1, 6, "", ("93.184.216.34", 80))]):
            with self.assertRaisesRegex(mouth.Trouble, "private"):
                mouth.near("http://voices.example:50000")

    def test_when_the_voice_fails_the_system_voice_speaks(self):
        with mock.patch.object(self.m, "why_not", lambda e: None), mock.patch.object(self.m, "make", side_effect=mouth.Trouble("Piper answered 500")) as make:
            self.assertFalse(self.m.speak(self.p, "One."))
            self.assertEqual(self.m.error, "Piper answered 500")
            self.assertFalse(self.m.speak(self.p, "Two."))     # resting: the second sentence does not wait for a dead program
            self.assertEqual(make.call_count, 1)
            self.m.rest = 0.0
            make.side_effect, make.return_value = None, (b"\0\0" * 100, 22050)
            self.assertTrue(self.m.speak(self.p, "Three."))
        self.assertEqual((self.p.played, self.m.error), ([(200, 22050)], ""))

    def test_a_slow_start_does_not_keep_bucs_silent(self):
        """Piper's very first start took 37 seconds on a new Mac: the system voice speaks until it is ready."""
        go = threading.Event()

        def make(text, engine=None):
            go.wait(10)
            return b"\0\0" * 100, 22050
        with mock.patch.object(self.m, "why_not", lambda e: None), mock.patch.object(self.m, "make", make), mock.patch.object(mouth, "PATIENCE_S", 0.2):
            t0 = time.perf_counter()
            self.assertFalse(self.m.speak(self.p, "One."))
            self.assertIn("system voice", self.m.error)
            self.assertFalse(self.m.speak(self.p, "Two."))     # at once: the program is known to be busy
            self.assertLess(time.perf_counter() - t0, 1)
            go.set()
            self.m.late.result(5)
            self.assertTrue(self.m.speak(self.p, "Three."))
            self.assertEqual((len(self.p.played), self.m.error), (1, ""))
            go.clear()                                         # and the operator can interrupt while a sentence is being made
            threading.Timer(0.05, lambda: setattr(self.p, "_gen", 9)).start()
            t0 = time.perf_counter()
            with mock.patch.object(mouth, "PATIENCE_S", 5):
                self.assertTrue(self.m.speak(self.p, "Four."))
            self.assertLess(time.perf_counter() - t0, 1)
            go.set()
        self.assertEqual(len(self.p.played), 1)

    def test_an_interrupted_sentence_is_never_played(self):
        def make(text, engine=None):
            self.p._gen += 1                                   # the operator spoke while it was being made
            return b"\0\0" * 100, 22050
        with mock.patch.object(self.m, "why_not", lambda e: None), mock.patch.object(self.m, "make", make):
            self.assertTrue(self.m.speak(self.p, "Too late."))
        self.assertEqual(self.p.played, [])

    def test_the_next_sentence_is_ready_early(self):
        made = []

        def make(text, engine=None):
            made.append(text)
            return b"\0\0" * 50, 22050
        with mock.patch.object(self.m, "why_not", lambda e: None), mock.patch.object(self.m, "make", make):
            for t in ("One.", "Two.", "Two."):
                self.m.prepare(t)
            self.assertTrue(self.m.speak(self.p, "One.") and self.m.speak(self.p, "Two."))
        self.assertEqual((made, len(self.p.played)), (["One.", "Two."], 2))

    def test_telugu_gets_the_telugu_voice(self):
        with mock.patch.object(mouth.Piper, "voices", staticmethod(lambda: ["piper-norman", "piper-telugu"])):
            self.assertEqual(self.m.pick("నమస్కారం"), "piper-telugu")
            self.assertEqual(self.m.pick("Hello"), "piper-norman")      # the chosen one is not installed
        with mock.patch.object(mouth.Piper, "voices", staticmethod(lambda: ["piper-northern"])):
            self.assertEqual(self.m.pick("నమస్కారం"), "piper-northern")

    def test_settings_survive_and_nonsense_does_not(self):
        self.m.speed, self.m.voice = 1.2, "piper-norman"
        self.m.save()
        n = mouth.Mouth({}, self.file)
        self.assertEqual((n.engine, n.voice, n.speed), ("piper", "piper-norman", 1.2))
        self.file.write_text(json.dumps({"engine": "rm -rf", "voice": "../x", "speed": 99, "cosy": {"url": "http://127.0.0.1:1", "other": 1}}), encoding="utf-8")
        n = mouth.Mouth({}, self.file)
        self.assertEqual((n.engine, n.voice, n.speed, "other" in n.cosy), ("system", "piper-northern", 1.6, False))
        self.file.write_text("[broken", encoding="utf-8")
        self.assertEqual(mouth.Mouth({}, self.file).engine, "system")

    def test_piper_is_a_separate_program_that_gets_no_secrets(self):
        seen = {}

        class Proc:
            stderr = ()

            def __init__(self, args, **kw):
                seen.update(args=args, **kw)
                self.s = socket.create_server(("127.0.0.1", int(args[args.index("--port") + 1])))

            def poll(self):
                return None

            def kill(self):
                self.s.close()

            def wait(self, t):
                pass
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "a", "CLAUDE_X": "b", "OPENAI_API_KEY": "c", "JARVIS_PIN": "d", "BUCS_X": "e"}), \
                mock.patch.object(mouth.Piper, "ready", lambda s: None), mock.patch.object(mouth.Piper, "voices", staticmethod(lambda: ["piper-northern"])), \
                mock.patch.object(mouth.subprocess, "Popen", Proc):
            base = self.m.piper.start()
            self.assertEqual(self.m.piper.start(), base)       # one program, not one per sentence
            self.m.piper.stop()
        self.assertRegex(base, r"^http://127\.0\.0\.1:\d+$")
        self.assertEqual(seen["args"][seen["args"].index("--host") + 1], "127.0.0.1")
        self.assertFalse([k for k in seen["env"] if k.upper().startswith(("ANTHROPIC", "CLAUDE", "OPENAI", "JARVIS", "BUCS"))])

    def test_sound_formats(self):
        data, rate = mouth.pcm(wav())
        self.assertEqual((len(data), rate), (22050, 22050))
        with self.assertRaises(mouth.Trouble):
            mouth.pcm(wav(channels=2))
        self.assertTrue(mouth.same("Good evening all systems are ready", "Good evening. All systems are ready."))
        self.assertFalse(mouth.same("Thank you for watching", "Good evening. All systems are ready."))

    @unittest.skipUnless(HAVE_NUMPY, "numpy comes with the add-on Listening")
    def test_sixteen_thousand_samples_a_second(self):
        for rate in (16000, 22050, 24000, 48000):
            self.assertAlmostEqual(len(mouth.at_16k(b"\0\0" * rate, rate)), 16000, delta=2)

    async def test_the_words_go_to_the_server_as_it_expects_them(self):
        """CosyVoice's own FastAPI server: form fields, raw 16-bit samples back."""
        got = []

        class Cosy(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                got.append((self.path, self.rfile.read(int(self.headers["content-length"])).decode("utf-8", "replace")))
                body = b"" if "empty" in got[-1][1] else b"\x01\x00" * 4000
                self.send_response(200)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Cosy)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.m.cosy.update(url=f"http://127.0.0.1:{srv.server_port}", speaker="Asha", rate=24000)
        data, rate = await asyncio.to_thread(self.m.make, "Good evening.", "cosyvoice")
        self.assertEqual((len(data), rate, got[0]), (8000, 24000, ("/inference_sft", "tts_text=Good+evening.&spk_id=Asha")))
        with self.assertRaisesRegex(mouth.Trouble, "without sound"):
            await asyncio.to_thread(self.m.make, "empty", "cosyvoice")
        sample = self.dir / "me.wav"
        sample.write_bytes(wav())
        self.m.cosy.update(prompt_wav=str(sample), prompt_text="my own words")
        await asyncio.to_thread(self.m.make, "Hello.", "cosyvoice")
        self.assertEqual(got[-1][0], "/inference_zero_shot")
        for part in ('name="tts_text"', 'name="prompt_text"', 'name="prompt_wav"; filename="voice.wav"'):
            self.assertIn(part, got[-1][1])
        self.assertNotIn(str(self.dir), got[-1][1])            # where the file is stays private

    async def test_the_routes(self):
        st = {"hub": Hub(), "tts": None}
        with mock.patch.object(mouth, "FILE", self.file), mock.patch.object(mouth.Mouth.__init__, "__defaults__", (self.file,)):
            app = app_for(mouth, st)
            for body, code in (({"engine": "loud"}, 400), ({"voice": "me"}, 400), ({"engine": "piper"}, 409), ({"engine": "cosyvoice"}, 409), ({"url": "http://8.8.8.8"}, 400),
                               ({"prompt_wav": str(self.dir / "no.wav")}, 400), ({"rate": 123}, 400), ({"url": "127.0.0.1:50000", "engine": "cosyvoice"}, 200)):
                with self.subTest(str(body)):
                    self.assertEqual((await call(app, "POST", "/api/mouth", body))[0], code)
            self.assertEqual((await call(app, "GET", "/api/mouth"))[1]["cosy"]["url"], "http://127.0.0.1:50000")
            self.assertEqual((await call(app, "POST", "/api/mouth/say", {"text": "hi"}))[0], 409)       # speech is off
            other = app_for(mouth, st, host=False)
            self.assertIsNone((await call(other, "GET", "/api/mouth"))[1]["cosy"])                     # other computers don't see the address
            self.assertEqual((await call(other, "POST", "/api/mouth", {"url": "127.0.0.1:1"}))[0], 403)
            self.assertEqual((await call(app_for(mouth, st, commander=False), "POST", "/api/mouth", {"speed": 1}))[0], 403)


if __name__ == "__main__":
    t0 = time.time()
    unittest.main()
