"""MOUTH · natural voices for BUCS (v10): Piper on this computer, or a CosyVoice server on your own network.

The system voice (Windows, macOS, Linux) stays the default and the fallback: when a chosen voice cannot answer, the sentence
is still spoken, and the command centre says why.

* Piper is GPL-3.0 software, so it is not part of BUCS. The owner adds it (addons.py); BUCS starts its own web server program
  as a separate process on this computer only and asks it for sound over HTTP. It works without the internet.
* CosyVoice (Apache-2.0) needs a strong graphics card. BUCS speaks to the server that comes with it (runtime/python/fastapi).
  What BUCS says can be private, so only a server on this computer or the local network is accepted.
Sentences are prepared while the previous one is still playing, so there are no gaps.
"""

from __future__ import annotations

import asyncio
import io
import ipaddress
import json
import os
import re
import socket
import subprocess
import threading
import time
import wave
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor, wait
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import addons
from atomicio import atomic_write_text

ROOT = Path(__file__).parent
FILE = ROOT / ".update" / "mouth.json"
ENGINES = {"system": "System voice", "piper": "Piper", "cosyvoice": "CosyVoice"}
VOICES = {"piper-northern": "en_GB-northern_english_male-medium", "piper-norman": "en_US-norman-medium", "piper-telugu": "te_IN-google-medium"}
TELUGU = re.compile(r"[\u0c00-\u0c7f]")
IDLE_S = 1800
PATIENCE_S = 6                                              # a sentence that needs longer is spoken by the system voice


class Trouble(Exception):
    pass


def near(url: str) -> str:
    """The address of a server on this computer or the local network, cleaned; Trouble for anything else."""
    p = urlsplit(url.strip() if "://" in url else "http://" + url.strip())
    if p.scheme not in ("http", "https") or not p.hostname or p.username:
        raise Trouble("that is not a server address (example: http://192.168.1.20:50000)")
    try:
        ips = {i[4][0].split("%")[0] for i in socket.getaddrinfo(p.hostname, p.port or 80, type=socket.SOCK_STREAM)}
    except OSError:
        raise Trouble("that server was not found")
    if not all((ip := ipaddress.ip_address(i)).is_loopback or ip.is_private for i in ips):
        raise Trouble("only a server on this computer or your own network is allowed, because BUCS's words can be private")
    return f"{p.scheme}://{p.netloc}"


def pcm(data: bytes) -> tuple[bytes, int]:
    """(16-bit mono samples, rate) out of a WAV file."""
    with wave.open(io.BytesIO(data)) as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise Trouble("unexpected sound format")
        return w.readframes(w.getnframes()), w.getframerate()


class Piper:
    """The Piper program, started when the first sentence needs it."""

    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.base, self.used = "", 0.0
        self.lock = threading.Lock()

    @staticmethod
    def voices() -> list[str]:
        return [v for v in VOICES if addons.installed(v)]

    def ready(self) -> str | None:
        """None = ready, else what is missing."""
        if not addons.installed("piper"):
            return "add “Piper voices” first"
        return None if self.voices() else "add one of the Piper voices"

    def start(self) -> str:
        with self.lock:
            self.used = time.time()
            if self.proc is not None and self.proc.poll() is None:
                return self.base
            why = self.ready()
            if why:
                raise Trouble(why)
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            have = self.voices()
            sites = [str(addons.folder(a) / "site") for a in ("piper", "voice") if (addons.folder(a) / "site").is_dir()]
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC", "OPENAI", "JARVIS", "BUCS"))}
            env.update(PYTHONPATH=os.pathsep.join(sites), PYTHONNOUSERSITE="1", PYTHONUTF8="1")
            args = [addons.python_exe(), "-m", "piper_tts.http_server", "--host", "127.0.0.1", "--port", str(port),
                    "-m", str(addons.path(have[0], VOICES[have[0]] + ".onnx"))]
            for v in have:
                args += ["--data-dir", str(addons.folder(v))]
            self.proc = subprocess.Popen(args, cwd=str(addons.folder("piper")), env=env, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **addons.NOWIN)
            self.said = deque(maxlen=5)
            threading.Thread(target=self._listen, args=(self.proc,), daemon=True).start()
            self.base = f"http://127.0.0.1:{port}"
            end = time.time() + 90                            # the very first start took 37 s on a new Mac
            while time.time() < end:
                if self.proc.poll() is not None:
                    raise Trouble("Piper stopped: " + (self.said[-1] if self.said else "no message"))
                try:
                    with socket.create_connection(("127.0.0.1", port), 0.5):
                        return self.base
                except OSError:
                    time.sleep(0.15)
            self.stop()
            raise Trouble("Piper did not start in time")

    def _listen(self, proc) -> None:
        for raw in proc.stderr:
            if raw.strip():
                self.said.append(raw.decode(errors="ignore").strip()[:200])

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(5)
        self.proc = None


class Mouth:
    def __init__(self, state: dict, file: Path = FILE) -> None:
        self.state, self.file = state, file
        self.engine, self.voice, self.speed = "system", "piper-northern", 1.0
        self.cosy = {"url": "", "speaker": "", "rate": 22050, "prompt_text": "", "prompt_wav": ""}
        self.piper = Piper()
        self.error, self.ms, self.said = "", deque(maxlen=30), 0
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="mouth")
        self.next: dict[tuple, Future] = {}
        self.rest = 0.0
        self.late: Future | None = None                       # a sentence that took too long and is still being made
        try:
            d = json.loads(file.read_text(encoding="utf-8"))
            self.engine = d.get("engine") if d.get("engine") in ENGINES else "system"
            self.voice = d.get("voice") if d.get("voice") in VOICES else self.voice
            self.speed = max(0.6, min(1.6, float(d.get("speed", 1.0))))
            self.cosy.update({k: v for k, v in (d.get("cosy") or {}).items() if k in self.cosy})
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.file, json.dumps({"engine": self.engine, "voice": self.voice, "speed": self.speed, "cosy": self.cosy}))

    def why_not(self, engine: str) -> str | None:
        if engine == "piper":
            return self.piper.ready()
        if engine == "cosyvoice":
            return None if self.cosy["url"] else "enter the address of your CosyVoice server"
        return None

    # ── making sound ──
    def pick(self, text: str) -> str:
        have = self.piper.voices()
        if TELUGU.search(text) and "piper-telugu" in have:
            return "piper-telugu"
        return self.voice if self.voice in have else next((v for v in have if v != "piper-telugu"), have[0] if have else self.voice)

    def make(self, text: str, engine: str | None = None) -> tuple[bytes, int]:
        """Text to (samples, rate). Blocking; called from the speech threads."""
        import httpx
        engine, t0 = engine or self.engine, time.perf_counter()
        with httpx.Client(timeout=httpx.Timeout(60, connect=4), trust_env=False) as c:
            if engine == "piper":
                base = self.piper.start()
                r = c.post(base + "/synthesize", json={"text": text, "voice": VOICES[self.pick(text)], "length_scale": round(1 / self.speed, 3)})
                if r.status_code != 200:
                    raise Trouble(f"Piper answered {r.status_code}")
                out = pcm(r.content)
            elif engine == "cosyvoice":
                k, base = self.cosy, near(self.cosy["url"])
                if k["prompt_wav"]:
                    with open(k["prompt_wav"], "rb") as f:
                        r = c.post(base + "/inference_zero_shot", data={"tts_text": text, "prompt_text": k["prompt_text"]},
                                   files={"prompt_wav": ("voice.wav", f, "audio/wav")})
                else:
                    r = c.post(base + "/inference_sft", data={"tts_text": text, "spk_id": k["speaker"]})
                if r.status_code != 200 or len(r.content) < 400:
                    raise Trouble(f"the CosyVoice server answered {r.status_code}" + ("" if r.status_code != 200 else " without sound"))
                out = r.content[:len(r.content) // 2 * 2], int(k["rate"])
            else:
                raise Trouble("the system voice speaks by itself")
        self.ms.append((time.perf_counter() - t0) * 1000)
        return out

    def usable(self, voice: str | None) -> bool:
        return self.engine != "system" and not voice and time.time() >= self.rest and (self.late is None or self.late.done()) and self.why_not(self.engine) is None

    def prepare(self, text: str, voice: str | None = None) -> None:
        """A sentence was queued: make it now, while the one before is still playing."""
        if self.usable(voice) and len(self.next) < 6 and (self.engine, text) not in self.next:
            self.next[(self.engine, text)] = self.pool.submit(self.make, text, self.engine)

    def warm(self) -> None:
        """The first sentence of a voice is slow (about 2 s): make one nobody hears."""
        if self.engine == "piper" and self.piper.ready() is None:
            self.pool.submit(self.make, "Ready.")

    def drop(self) -> None:
        for f in self.next.values():
            f.cancel()
        self.next.clear()

    def speak(self, player, text: str, voice: str | None = None) -> bool:
        """Say it through the chosen voice. False = the system voice has to."""
        if not self.usable(voice):
            return False
        gen, f = player._gen, self.next.pop((self.engine, text), None) or self.pool.submit(self.make, text, self.engine)
        try:
            end = time.monotonic() + PATIENCE_S
            while not f.done():
                if gen != player._gen:                        # interrupted while it was being made
                    f.cancel()
                    return True
                if time.monotonic() > end:                    # it goes on getting ready; until then the system voice speaks
                    self.late = f
                    self.error = f"{ENGINES[self.engine]} needed more than {PATIENCE_S} seconds, so the system voice spoke"
                    return False
                wait([f], 0.05)
            data, rate = f.result()
            if gen != player._gen:
                return True
            if not player.play_pcm(data, rate):
                raise Trouble("the loudspeaker could not be used")
            self.said, self.error = self.said + 1, ""
            return True
        except Exception as e:
            self.error = str(e)[:200] or type(e).__name__
            self.rest = time.time() + 30                      # don't make every sentence wait for a dead server
            return False

    def snapshot(self, full: bool) -> dict:
        return {"ok": True, "engine": self.engine, "speed": self.speed, "voice": self.voice, "ms": round(median(self.ms)) if self.ms else None,
                "said": self.said, "error": self.error, "running": self.piper.proc is not None and self.piper.proc.poll() is None,
                "engines": [{"id": k, "name": v, "why": self.why_not(k)} for k, v in ENGINES.items()],
                "voices": [{"id": v, "name": addons.CATALOG[v]["name"].replace("Voice · ", "")} for v in self.piper.voices()],
                "cosy": {**self.cosy, "prompt_wav": Path(self.cosy["prompt_wav"]).name if self.cosy["prompt_wav"] else ""} if full else None}


def at_16k(data: bytes, rate: int):
    """Sound as Whisper and Silero want it: float32, 16,000 samples a second."""
    import numpy as np
    x = np.frombuffer(data, dtype=np.int16).astype("float32") / 32768
    return np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x).astype("float32")


async def heard(state: dict, data: bytes, rate: int) -> str | None:
    """What Whisper writes down for this sound; None while the voice listener is not running."""
    stt = getattr(state.get("voice"), "stt", None)
    if stt is None:
        return None
    x = at_16k(data, rate)
    return await asyncio.to_thread(lambda: " ".join(s.text for s in stt.transcribe(x, language="en", beam_size=1)[0]).strip())


def same(got: str, want: str) -> bool:
    w = set(re.findall(r"\w+", want.lower()))
    return len(w & set(re.findall(r"\w+", got.lower()))) >= max(1, len(w) - 2)


async def selftest(state: dict) -> dict:
    """Makes a sentence with the chosen voice, without playing it, and lets Whisper write it down again."""
    m: Mouth = state["mouth"]
    if m.engine == "system":
        return {"ok": None, "detail": "the system voice can only be checked by ear: press HEAR IT"}
    want = "Good evening. All systems are ready."
    t0 = time.perf_counter()
    data, rate = await asyncio.to_thread(m.make, want)
    ms, sec = round((time.perf_counter() - t0) * 1000), len(data) / 2 / rate
    out = {"ok": sec > 0.8, "detail": f"{ENGINES[m.engine]} made {sec:.1f} s of speech in {ms} ms"}
    got = await heard(state, data, rate)
    if got is not None:
        out["detail"] += f"; Whisper heard: “{got[:80]}”"
        out["ok"] = out["ok"] and same(got, want)
    return out


# ── feature module ───────────────────────────────────────────────────────────
class Settings(BaseModel):
    engine: str | None = None
    voice: str | None = None
    speed: float | None = None
    url: str | None = None
    speaker: str | None = None
    rate: int | None = None
    prompt_text: str | None = None
    prompt_wav: str | None = None


class Say(BaseModel):
    text: str = ""


def build_router(ctx) -> APIRouter:
    r = APIRouter()
    st = ctx["state"]
    st["mouth"] = m = Mouth(st)

    @r.get("/api/mouth")
    async def mo_state(request: Request):
        return await asyncio.to_thread(m.snapshot, ctx["host_only"](request) and ctx["commander"]())

    @r.post("/api/mouth")
    async def mo_set(s: Settings, request: Request):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander role required"}, status_code=403)
        server = {k: v for k, v in s.model_dump().items() if v is not None and k in ("url", "speaker", "rate", "prompt_text", "prompt_wav")}
        if server and not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "the voice server can only be set on the computer BUCS runs on"}, status_code=403)
        if s.engine is not None and s.engine not in ENGINES or s.voice is not None and s.voice not in VOICES:
            return JSONResponse({"ok": False, "error": "unknown voice"}, status_code=400)
        try:
            if server.get("url"):
                server["url"] = await asyncio.to_thread(near, server["url"])
            if server.get("prompt_wav"):
                server["prompt_wav"] = server["prompt_wav"].strip().strip('"')
                if not server["prompt_wav"].lower().endswith(".wav") or not os.path.isfile(server["prompt_wav"]):
                    raise Trouble("the voice sample must be a .wav file on this computer")
            if server.get("rate") and server["rate"] not in (16000, 22050, 24000, 44100, 48000):
                raise Trouble("sample rate: 22050 for CosyVoice 300M, 24000 for CosyVoice 2 and 3")
        except Trouble as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400)
        m.cosy.update({k: str(v)[:600] if isinstance(v, str) else v for k, v in server.items()})
        if s.engine:
            why = await asyncio.to_thread(m.why_not, s.engine)
            if why:
                return JSONResponse({"ok": False, "error": why}, status_code=409)
            m.engine = s.engine
        m.voice = s.voice or m.voice
        if s.speed is not None:
            m.speed = max(0.6, min(1.6, s.speed))
        m.rest, m.error = 0.0, ""
        m.drop()
        await asyncio.to_thread(m.save)
        if m.engine == "piper":
            m.warm()
        await st["hub"].broadcast({"type": "mouth", "engine": m.engine})
        return {"ok": True, **await asyncio.to_thread(m.snapshot, ctx["host_only"](request))}

    @r.post("/api/mouth/say")
    async def mo_say(s: Say):
        """Hear the chosen voice."""
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander role required"}, status_code=403)
        tts = st.get("tts")
        if tts is None or not tts.enabled or tts.muted:
            return JSONResponse({"ok": False, "error": "speech is off or muted"}, status_code=409)
        before = m.said
        await tts.say((s.text.strip() or "Good evening. This is how I sound now.")[:300], channel="conversation")
        return {"ok": True, "engine": m.engine if m.said > before else "system", "error": m.error}

    return r


async def start(ctx) -> None:
    st = ctx["state"]
    m: Mouth = st["mouth"]
    tts = st.get("tts")
    if tts is not None:
        tts.mouth = m

    async def let_go():
        m.drop()
        await asyncio.to_thread(m.piper.stop)
    for a in ("piper", *VOICES):
        addons.on_release(st, a, let_go)
    try:
        await asyncio.sleep(8)
        m.warm()
        while True:
            await asyncio.sleep(60)
            if m.piper.proc is not None and time.time() - m.piper.used > IDLE_S:
                await asyncio.to_thread(m.piper.stop)         # give the memory back after half an hour of silence
    finally:
        m.piper.stop()
