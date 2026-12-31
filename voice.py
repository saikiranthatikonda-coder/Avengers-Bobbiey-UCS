"""Continuous speech-to-text wake-phrase loop.

Accuracy upgrades over v1:
  * base.en whisper model (~150 MB, far more accurate than tiny.en)
  * initial_prompt biases whisper toward Avenger names — big recall boost
  * beam_size=5, best_of=5 for higher-quality decoding
  * 300 ms pre-roll buffer captures the "hey" at speech onset
  * 1.2 s end-of-speech silence threshold (handles natural pauses)
  * Fuzzy agent-name matching (difflib) absorbs transcription noise
  * Self-mutes while TTS speaks so JARVIS doesn't trigger on its own voice
"""

import asyncio
import json
from pathlib import Path
import os
import re
import time
import traceback
from collections import deque

import turntaking

# Whisper's well-known phantom outputs on noise/silence (trained on subtitles).
# Ignored when they are the WHOLE utterance — never filtered inside a sentence.
PHANTOMS = {"thank you", "thanks", "thank you very much", "thanks for watching", "you",
            "bye", "okay", "ok", "so", "uh", "um", "hmm", "mm", "oh", "ah", "yeah",
            "subtitles by the amaraorg community", "please subscribe", "the end", "i", "a"}


def is_phantom(text: str, seconds: float) -> bool:
    norm = re.sub(r"[^a-z ]", "", (text or "").lower()).strip()
    return (not norm) or (norm in PHANTOMS and seconds < 2.5)
from difflib import SequenceMatcher


# Wake phrases → agent key. Order matters: longer first so "stark" doesn't
# shadow "hey stark".
AGENT_TRIGGERS: list[tuple[str, str]] = [
    ("hey jarvis", "jarvis"),
    ("hey stark", "stark"),
    ("hey iron man", "stark"),
    ("hey tony", "stark"),
    ("iron man", "stark"),
    ("hey captain america", "captain"),
    ("hey captain", "captain"),
    ("hey cap", "captain"),
    ("hey steve", "captain"),
    ("hey black widow", "widow"),
    ("hey widow", "widow"),
    ("hey natasha", "widow"),
    ("black widow", "widow"),
    ("hey hawkeye", "hawkeye"),
    ("hey clint", "hawkeye"),
    ("hey barton", "hawkeye"),
    ("hey hulk", "hulk"),
    ("hey banner", "hulk"),
    ("hey bruce", "hulk"),
    ("hey thor", "thor"),
    ("hey vision", "vision"),
    ("hey doctor doom", "doom"),
    ("hey dr doom", "doom"),
    ("doctor doom", "doom"),
    ("dr doom", "doom"),
    ("hey doom", "doom"),
    ("hey bobbiey", "bob"),
    ("hey bobby", "bob"),
    ("hey bob", "bob"),
    # bare names
    ("jarvis", "jarvis"),
    ("stark", "stark"),
    ("captain", "captain"),
    ("hawkeye", "hawkeye"),
    ("widow", "widow"),
    ("hulk", "hulk"),
    ("thor", "thor"),
    ("vision", "vision"),
    ("doom", "doom"),
    ("bobbiey", "bob"),
    ("bob", "bob"),
]

# Wake phrases of custom team members (customagents.py keeps this list in sync: enabled agents
# only, phrases that collide with a built-in are refused there). Whole-word matches only, no
# fuzzy matching, so an ordinary word can never summon one.
CUSTOM_TRIGGERS: list[tuple[str, str]] = []


def _dictation_holding() -> bool:
    try:
        import dictation
        return dictation.holding()
    except Exception:
        return False


def match_custom(text: str) -> tuple[str | None, str | None, int]:
    """(agent_key, command, position) for the custom wake phrase that occurs first in `text`
    (longest wins on a tie), or (None, None, -1)."""
    low = re.sub(r"[^\w\s]", " ", (text or "").lower())
    low = re.sub(r"\s+", " ", low).strip()
    best = None
    for phrase, key in CUSTOM_TRIGGERS:
        m = re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", low)
        if m and (best is None or (m.start(), -len(phrase)) < (best[0], -len(best[1]))):
            best = (m.start(), phrase, key, low[m.end():].strip())
    if best is None:
        return None, None, -1
    return best[2], best[3] or None, best[0]


# Hands-free settings (Conversation Mode): which agent you're talking to and the idle auto-pause.
HF_FILE = Path(__file__).resolve().parent / ".update" / "handsfree.json"
HF_IDLE_DEFAULT, HF_IDLE_MAX = 10, 240


def _load_handsfree() -> dict:
    try:
        d = json.loads(HF_FILE.read_text(encoding="utf-8"))
        return {"agent": str(d.get("agent") or "jarvis")[:24],
                "idle_sleep_min": max(0, min(HF_IDLE_MAX, int(d.get("idle_sleep_min", HF_IDLE_DEFAULT)))),
                "enabled": bool(d.get("enabled", True))}
    except Exception:
        return {}


def _save_handsfree(d: dict) -> None:
    try:
        HF_FILE.parent.mkdir(parents=True, exist_ok=True)
        from atomicio import atomic_write_text
        atomic_write_text(HF_FILE, json.dumps(d))
    except Exception:
        pass


# Used by the fuzzy fallback when exact substring matching misses.
FUZZY_NAMES: dict[str, str] = {
    "jarvis": "jarvis",
    "stark": "stark", "tony": "stark", "ironman": "stark",
    "captain": "captain", "cap": "captain", "steve": "captain", "rogers": "captain",
    "widow": "widow", "natasha": "widow", "romanoff": "widow",
    "hawkeye": "hawkeye", "clint": "hawkeye", "barton": "hawkeye",
    "hulk": "hulk", "banner": "hulk", "bruce": "hulk",
    "thor": "thor",
    "vision": "vision",
}

# Whisper's `initial_prompt` biases the language model. We seed it with every
# wake phrase plus a few Indian-English context words so Whisper picks the
# right tokens even when the audio is mushy or the accent is Indian English.
# Short vocabulary hint. A long, oddly-phrased prompt makes Whisper
# hallucinate its words into silence/noise, so keep it to names + commands.
HOTWORDS = ("Jarvis Stark Tony Captain Cap Steve Widow Natasha Hawkeye Clint "
            "Hulk Banner Bruce Thor Vision Doom Bob Bobbiey CPU memory disk network threat "
            "calendar meetings inbox weather news briefing scroll up down top bottom full screen "
            "operator view global activity map OSINT radar brief")

INITIAL_PROMPT = "Hey Jarvis. Hey Stark, what's the CPU load? Hey Cap, open threat intelligence."


class ClapDetector:
    """Double-clap detector on 50 ms int16 blocks.

    A clap is an impulsive transient: a block whose peak is far above both an
    absolute floor and the room's noise floor, with a SUDDEN ONSET (the block
    before was quiet) and a FAST DECAY (the next block's RMS falls below
    `decay` of the clap block's). Speech fails at least one: plosives keep
    sustained energy, and the end of a loud sentence has no sudden onset.
    Two claps 0.2–0.9 s apart = summon. Tunable via JARVIS_CLAP_PEAK."""

    def __init__(self, peak_floor: float | None = None, gap=(0.2, 0.9), decay=0.35,
                 onset=0.3) -> None:
        self.peak_floor = float(peak_floor or os.getenv("JARVIS_CLAP_PEAK", "7000"))
        self.gap = gap
        self.decay = decay
        self.onset = onset
        self._pending = None          # (t, rms) of a spike awaiting its decay check
        self._last_clap: float | None = None
        self._prev_rms = 0.0
        self.last_peak = 0.0

    def feed(self, peak: float, rms: float, noise_rms: float, now: float) -> bool:
        """Returns True when a double clap completes on this block."""
        fired = False
        if self._pending is not None:
            t0, r0 = self._pending
            self._pending = None
            if rms < r0 * self.decay:                          # sharp decay → clap
                if (self._last_clap is not None
                        and self.gap[0] <= t0 - self._last_clap <= self.gap[1]):
                    fired = True
                    self._last_clap = None
                else:
                    self._last_clap = t0
        if (peak >= self.peak_floor and peak >= noise_rms * 25
                and self._prev_rms < rms * self.onset                # sudden onset
                and (self._last_clap is None or now - self._last_clap > 0.12)):
            self._pending = (now, rms)
            self.last_peak = peak
        self._prev_rms = rms
        return fired


class VoiceLoop:
    def __init__(self, hub, brain, team, services: dict | None = None) -> None:
        self.hub = hub
        self.brain = brain
        self.team = team
        self.services = services or {}   # agenda / threats / insights handles
        self.muted = False
        self.convo: list[tuple[str, str]] = []   # rolling (question, answer) memory
        # conversation mode: after a clap summon or an answer, the next
        # utterance goes to this agent without needing a wake word
        self.follow_agent: str | None = None
        self.follow_until = 0.0
        # HANDS-FREE (Conversation Mode): every utterance goes to the active agent — no wake word.
        # Naming an agent at the start ("Doom, …", "Hey Cap …") switches to it and it stays active.
        # "go quiet" / "stop listening" pauses; any agent's name (or "wake up") resumes. After
        # idle_sleep_min minutes without a request it pauses itself (0 = never), so a room's chatter
        # is not answered forever.
        hf = _load_handsfree()
        self.hf_agent: str = hf.get("agent") or "jarvis"
        self.hf_idle_min: int = hf.get("idle_sleep_min", HF_IDLE_DEFAULT)
        self.hf_asleep = False
        # HANDS-FREE (v8.6) is its own switch, separate from Conversation ON/OFF:
        #   conversation ON  + hands-free ON  → just talk, no wake word
        #   conversation ON  + hands-free OFF → wake words (a name anywhere) + a short follow-up window
        #   conversation OFF (either)         → strict: only "Hey <agent> …" at the start of a sentence
        self.hf_enabled: bool = hf.get("enabled", True)
        self.hf_last = time.time()
        self.noise_rms = 60.0                    # adaptive room noise floor
        self.clap = ClapDetector() if os.getenv("JARVIS_CLAP", "1") != "0" else None
        self.engine = None                       # realtime.Engine, set by main.py
        self.diag: deque = deque(maxlen=30)      # per-utterance diagnostics (/api/voice/diagnostics)
        self.echo_rms = 0.0                      # learned level of our own voice in the mic
        self.barge_ins = 0
        self.false_barges = 0
        self.merged = 0
        self.barge = turntaking.BargeDetector()
        self.ear = None                          # ears.Ear: Silero VAD (v10); None = the loudness rule
        self.ear_note = "not started"
        self.speech_p = 0.0
        self.noises = 0                          # recordings thrown away because no voice was in them
        self._mic_on = False                     # someone is speaking right now
        self._stt_busy = False                   # …or their words are being transcribed
        self._open: dict | None = None           # the request being collected: text, agent, cmd, ended
        self._reply_t = 0.0                      # when the last reply ended (a live conversation)
        self.status = "starting"                 # starting · loading model · listening · error: …
        # v9.7 AUDIO LINK: the microphone to listen with (None = Windows default). audiodevices.py
        # sets it when you pick a device or a Bluetooth headset connects; the loop re-opens the mic.
        self.input_name: str | None = None
        self.input_in_use = "Windows default"
        self._reopen = False
        self._rescan = False

    async def run(self) -> None:
        """Listens until it is cancelled (the microphone switch, voicepower.py). Its helpers end with it."""
        self._kids: list[asyncio.Task] = []
        try:
            await self._run()
        finally:
            for t in self._kids:
                t.cancel()

    async def _run(self) -> None:
        def parts():                       # these are large: never on the thread that serves the dashboard
            import sounddevice as sd
            import numpy as np
            from faster_whisper import WhisperModel
            return sd, np, WhisperModel
        try:
            while True:
                try:
                    sd, np, WhisperModel = await asyncio.to_thread(parts)
                    break
                except Exception as e:     # noqa: BLE001
                    if type(e).__name__ != "PortAudioError":
                        raise
                    self.status = "waiting for a sound system"         # Linux without a running one, or not yet: it looks again
                    await asyncio.sleep(20)
        except (ImportError, OSError) as e:
            self.status = "error: the listening part is missing. Switch the microphone off and on again to fetch it"
            await self.hub.broadcast({"type": "log", "level": "warn", "msg": f"voice listener: a part is missing ({getattr(e, 'name', None) or type(e).__name__})"})
            await asyncio.Event().wait()   # nothing a restart could repair: wait for the switch
        except Exception as e:             # noqa: BLE001 - a part that is there but does not fit this computer
            self.status = "error: the listening part does not work on this computer"
            print("[voice] the listening part does not work here:", "".join(traceback.format_exception(e))[-1500:], flush=True)
            await self.hub.broadcast({"type": "log", "level": "error", "msg": f"voice listener: {type(e).__name__}: {str(e)[:200]}"})
            await asyncio.Event().wait()

        self._kids.append(asyncio.create_task(self._hub_listener()))
        # transcription runs in its own worker so capture NEVER pauses: before
        # this, the mic loop waited on Whisper (1-14 s) — readings stalled,
        # audio backed up and phrases were processed late, in bursts
        self._utt_q: asyncio.Queue = asyncio.Queue()
        self._kids.append(asyncio.create_task(self._stt_worker()))

        # Default to `small` (multilingual). Indian-accented English transcribes
        # noticeably better than with the English-only models because the
        # multilingual training set contains much more accent diversity.
        model_name = os.getenv("JARVIS_WHISPER_MODEL", "small")
        self.model_name = model_name
        self.status = f"loading speech model ({model_name})"
        await self.hub.broadcast({
            "type": "log", "level": "info",
            "msg": f"loading whisper {model_name} (first run downloads model — ~500 MB for 'small')…",
        })

        while True:
            try:                           # in a thread: the first start downloads the model, and the dashboard must go on
                stt = self.stt = await asyncio.to_thread(WhisperModel, model_name, device="cpu", compute_type="int8")       # shared with dictation.py
                break
            except Exception as e:         # noqa: BLE001 - usually no internet at the first start: it tries again by itself
                self.status = "error: the speech model could not be loaded. BUCS tries again in a minute"
                await self.hub.broadcast({"type": "log", "level": "warn", "msg": f"speech model {model_name}: {type(e).__name__}: {str(e)[:160]}"})
                await asyncio.sleep(60)
                self.status = f"loading speech model ({model_name})"

        await self.hub.broadcast({
            "type": "log", "level": "info",
            "msg": ("voice listener online — say 'Hey Jarvis', 'Hey Stark', 'Hey Cap'…"
                    + (" · double-clap to summon JARVIS" if self.clap else "")),
        })
        await self.hub.broadcast({"type": "voice", "event": "ready"})

        sample_rate = 16000
        chunk_samples = int(sample_rate * 0.05)  # 50 ms
        # JARVIS_VOICE_THRESHOLD pins a fixed trigger level; otherwise it adapts
        # to the room: 4.5× the learned noise floor, never below 120 (a fixed
        # 300 missed soft speech and clipped the "hey" on a quiet laptop mic)
        fixed_thr = os.getenv("JARVIS_VOICE_THRESHOLD")
        fixed_thr = float(fixed_thr) if fixed_thr and fixed_thr.strip() else None
        # v9.6: 0.7 s trailing silence ends an utterance (was 1.0 s: every command waited a full
        # second after the last word before Whisper even started)
        end_silence_chunks = int(os.getenv("JARVIS_END_SILENCE_MS", "700")) // 50
        max_utterance_chunks = 500 # v9.19: 25 s (was 11: long requests were cut in half)
        min_utterance_chunks = 8   # 0.4 s floor (reject blips)
        preroll_chunks = 6         # 300 ms pre-roll captured before speech onset

        loop = asyncio.get_event_loop()
        # v10: Silero VAD decides what is speech; the loudness rule stays for PCs without the model
        import ears
        if fixed_thr is None:
            self.ear, self.ear_note = await loop.run_in_executor(None, ears.load)
        else:
            self.ear_note = "off: a fixed trigger level is set (JARVIS_VOICE_THRESHOLD)"
        if self.ear is not None and not os.getenv("JARVIS_END_SILENCE_MS"):
            end_silence_chunks = ears.END_MS // 50
        end_s = end_silence_chunks * 0.05
        await self.hub.broadcast({"type": "log", "level": "info", "msg": "speech detection: " + (
            f"Silero VAD {self.ear.model.version}, on this PC" if self.ear else f"by loudness ({self.ear_note})")})
        q: asyncio.Queue = asyncio.Queue()

        def make_cb(rate):
            def cb(indata, frames, time_info, status):
                try:
                    blk = indata.copy()
                    if rate != sample_rate:             # a headset that can't do 16 kHz: resample
                        x = blk[:, 0].astype(np.float32)
                        n = len(x)
                        m = max(1, int(round(n * sample_rate / rate)))
                        blk = np.interp(np.linspace(0, n - 1, m), np.arange(n), x).astype(np.int16)[:, None]
                    loop.call_soon_threadsafe(q.put_nowait, blk)
                except Exception:
                    pass
            return cb

        try:
            while True:
                dev, rate, label = await self._resolve_input(sd, loop)
                while not q.empty():                    # audio from the previous device is stale
                    q.get_nowait()
                try:
                    stream_cm = sd.InputStream(samplerate=rate, channels=1, dtype="int16", device=dev,
                                               blocksize=int(rate * 0.05), callback=make_cb(rate))
                except Exception as e:
                    await self._input_failed(label, e)
                    if dev is None:                     # no usable microphone at all right now:
                        self.status = "waiting for a microphone"
                        await asyncio.sleep(5)          # retry (a headset may be reconnecting)
                        self._rescan = True
                    continue
                self.status = "listening"
                self.input_in_use = label
                self._peaks = []
                if self.ear is not None:
                    self.ear.reset()
                with stream_cm as stream:
                    buffer: list = []
                    voiced = 0
                    barged = False
                    was_muted = False
                    started = 0.0
                    preroll: deque = deque(maxlen=preroll_chunks)
                    in_speech = False
                    silence_count = 0

                    while True:
                        if self._reopen:                # a different microphone was chosen
                            self._reopen = False
                            break
                        try:
                            pkt = await asyncio.wait_for(q.get(), 3.0)
                        except asyncio.TimeoutError:
                            # no audio for 3 s: the device went away (headset off or out of range)
                            await self._input_failed(label, "no audio for 3 s")
                            self._rescan = True
                            break
                        if self.muted:
                            # mic is muted while BUCS speaks (no self-triggering), but
                            # two barge-ins stay live:
                            #  · double clap
                            #  · Conversation Mode: sustained speech clearly LOUDER than
                            #    our own voice's echo (the laptop's echo cancellation only
                            #    partly removes it: measured p95 ~410, peaks ~700 RMS)
                            f32 = pkt[:, 0].astype(np.float32)
                            b_rms = float(np.sqrt(np.mean(f32 ** 2)))
                            preroll.append(pkt[:, 0])
                            p = self.ear.feed(pkt[:, 0]) if self.ear is not None else None
                            if self.engine is not None:
                                if self.clap and self.clap.feed(float(np.max(np.abs(f32))), b_rms,
                                                                self.noise_rms, time.time()):
                                    await self.engine.cancel(reason="double clap (barge-in)")
                                    self.muted = False
                                    continue
                                if self._conversation():
                                    self.echo_rms = 0.95 * self.echo_rms + 0.05 * min(b_rms, 4000)
                                    if not was_muted:
                                        self.barge.start()
                                    was_muted = True
                                    if self.barge.feed(b_rms, self.noise_rms) and (p is None or p >= ears.OFF):
                                        # v9.19: go quiet at once, then check the words. Our own echo or a
                                        # noise resumes the reply; real speech takes over.
                                        self.barge_ins += 1
                                        self._quiet()
                                        self.muted = was_muted = False
                                        in_speech, silence_count, voiced = True, 0, 4
                                        barged, started = True, time.time() - 0.3
                                        self._mic_on = True
                                        buffer = list(preroll)        # keep the words that interrupted
                                        await self.hub.broadcast({"type": "voice", "event": "listening"})
                                        continue
                            buffer = []
                            in_speech = False
                            silence_count = 0
                            continue
                        was_muted = False

                        samples = pkt[:, 0]
                        f32 = samples.astype(np.float32)
                        rms = float(np.sqrt(np.mean(f32 ** 2)))
                        peak = float(np.max(np.abs(f32)))
                        p = self.speech_p = self.ear.feed(samples) if self.ear is not None else None
                        if not in_speech:     # learn the room while nobody talks
                            self.noise_rms = 0.97 * self.noise_rms + 0.03 * min(rms, self.noise_rms * 3)
                        threshold = fixed_thr or max(120.0, self.noise_rms * 4.5)
                        if p is None:
                            talking, quiet = rms > threshold, rms < threshold
                        else:                 # a voice, and not one from the next room
                            talking, quiet = p >= ears.ON and rms > self.noise_rms * 1.3, p < ears.OFF
                        now_t = time.time()
                        # v9.17: a muted mic (Windows mute or the laptop's mic key) delivers exact zeros; say so
                        if peak > 0:
                            self._silent_since = None
                        elif getattr(self, "_silent_since", None) is None:
                            self._silent_since = now_t
                        elif now_t - self._silent_since > 8 and now_t - getattr(self, "_silent_hint_t", 0.0) > 600:
                            self._silent_hint_t = now_t
                            await self.hub.broadcast({"type": "voice", "event": "mic-silent",
                                                      "hint": "Your microphone is delivering pure silence: it is muted in "
                                                              "Windows or by the laptop's mic key. Press the mic key or "
                                                              "unmute it in Settings > System > Sound > Input."})
                            await self.hub.broadcast({"type": "log", "level": "warn", "msg": "microphone is muted (pure "
                                                      "silence for 8 s): press the laptop's mic key or unmute it in Windows"})
                        self._lvl_peak = max(getattr(self, "_lvl_peak", 0.0), peak)
                        if now_t - getattr(self, "_lvl_t", 0.0) > 0.25:
                            self._lvl_t = now_t
                            await self.hub.broadcast({"type": "mic", "peak": round(self._lvl_peak),
                                                      "rms": round(rms), "noise": round(self.noise_rms),
                                                      "trigger": round(threshold), "speech": None if p is None else round(p, 2)})
                            self._lvl_peak = 0.0

                        if self.clap and self.clap.feed(peak, rms, self.noise_rms, time.time()):
                            buffer, in_speech, silence_count, barged = [], False, 0, False
                            self._mic_on = False
                            self._floor(False)
                            preroll.clear()
                            await self._summon()
                            continue

                        if in_speech:
                            buffer.append(samples)
                            voiced += p is not None and p >= ears.ON
                            if quiet:
                                silence_count += 1
                                if silence_count >= end_silence_chunks:
                                    self._enqueue(buffer, stt, np, min_utterance_chunks,
                                                  {"start": started, "end": now_t - end_s, "barge": barged, "cut": False,
                                                   "voiced": None if p is None else voiced})
                                    buffer, in_speech, silence_count, barged = [], False, 0, False
                                    preroll.clear()
                            else:
                                silence_count = 0
                            if len(buffer) >= max_utterance_chunks:
                                self._enqueue(buffer, stt, np, min_utterance_chunks,
                                              {"start": started, "end": now_t, "barge": barged, "cut": True})
                                buffer, in_speech, silence_count, barged = [], False, 0, False
                                preroll.clear()
                        else:
                            preroll.append(samples)
                            if talking:
                                in_speech, voiced = True, 1
                                started = now_t
                                self._mic_on = True
                                self._floor(True)                   # BUCS starts nothing new while you speak
                                buffer = list(preroll) + [samples]  # prepend pre-roll
                                silence_count = 0
                                await self.hub.broadcast({"type": "voice", "event": "listening"})
        except Exception as e:
            self.status = f"error: {e}"[:160]
            await self.hub.broadcast({
                "type": "log", "level": "error",
                "msg": f"voice loop crashed: {e}",
            })

    # ── v9.7 AUDIO LINK: choose / switch the microphone ──
    def set_input(self, name: str | None, why: str = "", rescan: bool = True) -> None:
        """Listen with `name` (a Windows endpoint name) or the default (None). The capture loop
        re-opens the microphone within 50 ms; `rescan` re-reads the device list first so a headset
        that has just connected is visible."""
        name = name or None
        if name == self.input_name and not rescan:
            return
        self.input_name = name
        self.input_why = why
        self._rescan = self._rescan or rescan
        self._reopen = True

    async def _resolve_input(self, sd, loop):
        """(PortAudio device index or None, sample rate, label) for the chosen microphone."""
        if self._rescan:
            self._rescan = False

            def reinit():
                from audiodevices import PA_LOCK
                with PA_LOCK:                           # never while the speaker is playing
                    sd._terminate()
                    sd._initialize()
            try:
                await loop.run_in_executor(None, reinit)
            except Exception:
                pass
        name = self.input_name
        if not name:
            return None, 16000, "Windows default"
        try:
            from audiodevices import pa_match
            idx = pa_match([dict(d) for d in sd.query_devices()], [dict(h) for h in sd.query_hostapis()],
                           name, "input")
        except Exception:
            idx = None
        if idx is None:
            await self._input_failed(name, "not found")
            return None, 16000, "Windows default"
        rate = 16000
        try:
            sd.check_input_settings(device=idx, samplerate=16000, channels=1, dtype="int16")
        except Exception:
            try:
                rate = int(sd.query_devices(idx)["default_samplerate"]) or 16000
            except Exception:
                rate = 16000
        return idx, rate, name

    async def _input_failed(self, label: str, err) -> None:
        """The chosen microphone could not be used: go back to the default and say so."""
        if label == "Windows default":
            if time.time() - getattr(self, "_mic_warn_t", 0.0) < 60:
                return
            self._mic_warn_t = time.time()
            await self.hub.broadcast({"type": "log", "level": "warn",
                                      "msg": f"microphone: {err} · re-opening the default microphone"})
            return
        self.input_name = None
        self._rescan = True
        await self.hub.broadcast({"type": "log", "level": "warn",
                                  "msg": f"microphone {label[:60]} unavailable ({str(err)[:80]}) · "
                                         "using the Windows default microphone"})
        await self.hub.broadcast({"type": "audio-devices", "msg": f"{label[:60]} unavailable"})

    def _enqueue(self, buffer, stt, np, min_chunks, meta=None) -> None:
        q = getattr(self, "_utt_q", None)
        if q is None:                                   # not running (tests): process inline
            asyncio.create_task(self._finish(buffer, stt, np, min_chunks, meta))
            return
        while q.qsize() >= 4:                           # real-time: only a real backlog is dropped (v9.19: was 2)
            try:
                q.get_nowait()
                self.dropped_stale = getattr(self, "dropped_stale", 0) + 1
            except asyncio.QueueEmpty:
                break
        q.put_nowait((list(buffer), stt, np, min_chunks, meta))
        self._mic_on = False

    async def _stt_worker(self) -> None:
        while True:
            buffer, stt, np, min_chunks, meta = await self._utt_q.get()
            self._stt_busy = True
            try:
                await self._finish(buffer, stt, np, min_chunks, meta)
            except Exception as e:
                await self.hub.broadcast({"type": "log", "level": "warn", "msg": f"voice worker: {e}"})
            finally:
                self._stt_busy = False
                if not self.hearing:
                    if self._open is None or self._open.get("cmd") is not None:
                        self._floor(False)

    async def _hub_listener(self) -> None:
        q = self.hub.subscribe()
        try:
            while True:
                msg = await q.get()
                if msg.get("type") != "voice":
                    continue
                ev = msg.get("event")
                if ev == "speak":
                    self.muted = True
                elif ev == "idle":
                    self.muted = False
                    self._reply_t = time.time()
        except Exception:
            pass
        finally:
            self.hub.unsubscribe(q)

    @property
    def hearing(self) -> bool:
        q = getattr(self, "_utt_q", None)
        return self._mic_on or self._stt_busy or bool(q is not None and not q.empty())

    def _awaited(self, text: str) -> bool:
        """A plain yes / no that BUCS is waiting for ("okay" alone is otherwise treated as noise)."""
        if self.engine is None:
            return False
        import talk
        st = self.engine.state
        ctl = getattr(talk.cu(st), "ctl", None) if talk.cu_active(st) else None
        return bool((st.get("talk_pending") or getattr(ctl, "pending", None)) and (talk.YES.match(text or "") or talk.NO.match(text or "")))

    def _tts(self):
        return self.engine.state.get("tts") if self.engine is not None else None

    def _floor(self, operator: bool) -> None:
        """The operator holds the floor: speech that is ready waits; released, it plays."""
        t = self._tts()
        if t is not None and hasattr(t, "hold"):
            t.hold() if operator and self._conversation() else t.release()

    def _quiet(self) -> None:
        t = self._tts()
        if t is not None and hasattr(t, "interrupt"):
            t.interrupt()

    def _false_alarm(self, meta) -> None:
        """What stopped BUCS was not a request: carry on speaking from the interrupted sentence."""
        if meta and meta.get("barge"):
            self.false_barges += 1
            self.barge.verdict(False)
            t = self._tts()
            if t is not None and hasattr(t, "resume"):
                t.resume()

    async def _finish(self, buffer, stt, np, min_chunks, meta=None) -> None:
        import ears
        noise = (meta or {}).get("voiced") is not None and meta["voiced"] < ears.MIN_VOICED
        self.noises += noise
        if len(buffer) < min_chunks or noise:             # too short, or Silero heard no voice in it
            self._false_alarm(meta)
            await self.hub.broadcast({"type": "voice", "event": "idle"})
            return
        audio = np.concatenate(buffer).astype("float32") / 32768.0
        # auto-gain: laptop array mics often deliver quiet speech that Whisper's
        # VAD drops; normalise to ~0.9 peak (gain capped at 20x so pure noise
        # isn't blown up into words)
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        level = {"peak": round(peak * 32768), "gain": 1.0}
        if 0 < peak < 0.9:
            g = min(40.0, 0.9 / peak)          # v9.6: 40x (was 20x: quiet laptop mics stayed at ~20% after gain)
            audio = audio * g
            level["gain"] = round(g, 1)
        self.last_level = level
        self._peaks = (getattr(self, "_peaks", []) + [level["peak"]])[-6:]
        if self.mic_quiet() and time.time() - getattr(self, "_quiet_hint_t", 0.0) > 600:
            self._quiet_hint_t = time.time()
            await self.hub.broadcast({"type": "voice", "event": "mic-quiet", "peaks": self._peaks,
                                      "hint": "Your microphone is very quiet, so speech is being misheard. Raise the "
                                              "input volume to 80-100% (Windows: Settings > System > Sound > Input), or "
                                              "move closer to the mic."})
            await self.hub.broadcast({"type": "log", "level": "warn", "msg": "microphone input is very quiet (peaks "
                                      f"{max(self._peaks)} of 32768): raise the input volume to 80-100% for reliable voice commands"})
        await self.hub.broadcast({"type": "voice", "event": "processing"})

        seconds = round(len(audio) / 16000, 2)
        loop = asyncio.get_running_loop()
        t_stt = time.perf_counter()
        try:
            self._doubt = False
            text = await loop.run_in_executor(None, self._transcribe, stt, audio)
        except Exception as e:
            await self.hub.broadcast({
                "type": "log", "level": "warn",
                "msg": f"transcribe error: {e}",
            })
            self._false_alarm(meta)
            await self.hub.broadcast({"type": "voice", "event": "idle"})
            return

        entry = {"ts": time.time(), "text": text or "", "seconds": seconds,
                 "stt_ms": round((time.perf_counter() - t_stt) * 1000),
                 "peak": level["peak"], "gain": level["gain"],
                 "noise_rms": round(self.noise_rms), "model": getattr(self, "model_name", "?"),
                 "outcome": ""}
        self.diag.append(entry)
        if not text or len(text) < 2 or (is_phantom(text, seconds) and not self._awaited(text)):
            entry["outcome"] = "ignored (empty / phantom)"
            self._false_alarm(meta)
            await self._unclear(seconds, meta)
            await self.hub.broadcast({"type": "voice", "event": "idle"})
            return
        if _dictation_holding():
            # the operator is dictating into the dashboard's command bar: that speech is
            # text for the box, not a spoken command — hands-free must not answer it too
            entry["outcome"] = "ignored (dashboard dictation in progress)"
            await self.hub.broadcast({"type": "voice", "event": "idle"})
            return

        # v9.19: BUCS hearing itself is never a command
        t = self._tts()
        recent = getattr(t, "recent", None)
        if isinstance(recent, list) and recent:
            barge = bool(meta and meta.get("barge"))
            near = [s for ts, s in recent if barge or (meta and meta["start"] - ts < 0.8)]
            from intents import is_cancel as _stop
            if near and not _stop(text) and turntaking.is_echo(text, near[-4:], barge):
                entry["outcome"] = "ignored (BUCS's own voice)"
                self._false_alarm(meta)
                await self.hub.broadcast({"type": "voice", "event": "idle"})
                return
        if meta and meta.get("barge"):
            self.barge.verdict(True)
            await self.engine.cancel(reason="operator spoke (barge-in)")

        await self.hub.broadcast({"type": "voice", "event": "heard", "text": text,
                                  "level": getattr(self, "last_level", None),
                                  "seconds": seconds, "stt_ms": entry["stt_ms"]})

        # "stop" / "cancel" / "never mind" need no wake word while BUCS is busy
        if self.engine is not None:
            from intents import is_cancel
            import talk
            if is_cancel(text) and (self.engine.active or talk.cu_active(self.engine.state) or getattr(self.engine.state.get("tts"), "speaking", False)):
                entry["outcome"] = "cancel"
                await self.engine.submit(text, source="voice")
                return
            # Conversation Mode: one agent (JARVIS). Say "Jarvis" anywhere to
            # start; then no wake word is needed while the conversation is
            # live (ENGAGED_S after each reply / summon). Outside that window
            # other people's chatter is ignored instead of answered.
            # a custom team member addressed by its wake phrase ("Nova, …") is heard in every
            # mode; in Conversation Mode the operator must name it each time (no follow-up window)
            ckey, crest, cpos = match_custom(text)
            if ckey and ckey in self.team and not (cpos > 0 and self._mentions_jarvis(text)[0]):
                entry["outcome"] = f"→ {ckey} (custom agent)"
                await self.hub.broadcast({"type": "voice", "event": "routed",
                                          "agent": ckey, "command": crest or "(no command)"})
                if crest:
                    await self.engine.submit(crest, source="voice", agent=ckey)
                else:
                    await self.engine.summon(ckey, source="voice")
                return
            if self._conversation() and self.hf_enabled:
                await self._handsfree(text, entry, meta)
                return

        # CONVERSATION OFF (strict, v8.5.1): only a sentence that STARTS with a wake phrase
        # ("Hey Jarvis …", "OK Doom …") reaches an agent. No name-anywhere matching and no
        # follow-up window, so talking with colleagues in the room is never taken as a task.
        agent_key, command = self._match_agent(text)
        relaxed = self._conversation()            # conversation ON, hands-free OFF: classic wake-word mode
        if relaxed:
            if not agent_key and self.follow_agent and time.time() < self.follow_until:
                agent_key, command = self.follow_agent, text.strip()     # follow-up after a reply / summon
        elif time.time() < getattr(self, "summon_until", 0.0) and not (agent_key and self._wake_lead(text)):
            agent_key, command = self.follow_agent, text.strip()     # the operator just summoned this agent
            self.summon_until = 0.0                                     # one sentence only
        elif agent_key and not self._wake_lead(text) and not self._named_order(text):
            entry["outcome"] = "ignored (conversation off — no wake phrase at the start)"
            await self.hub.broadcast({"type": "voice", "event": "unrouted", "text": text,
                                      "hint": "conversation is off: start with \"Hey Jarvis\", \"Hey Doom\"…"})
            await self.hub.broadcast({"type": "voice", "event": "idle"})
            return
        entry["outcome"] = f"→ {agent_key}" if agent_key else "no wake word"
        if not agent_key:
            await self.hub.broadcast({
                "type": "log", "level": "info",
                "msg": f"no wake-phrase in: \"{text}\"",
            })
            await self.hub.broadcast({"type": "voice", "event": "unrouted", "text": text})
            await self.hub.broadcast({"type": "voice", "event": "idle"})
            return

        agent = self.team.get(agent_key)
        if not agent:
            await self.hub.broadcast({"type": "voice", "event": "idle"})
            return

        await self.hub.broadcast({
            "type": "voice", "event": "routed",
            "agent": agent_key, "command": command or "(no command)",
        })
        try:
            mem = self.services.get("memory")
            if mem and command:
                mem.record_command(command, getattr(self.engine, "state", None))   # memory learns command habits
        except Exception:
            pass

        # ── real-time engine: one pipeline for voice/text/UI ─────────
        if self.engine is not None:
            if not command:                                    # bare "Hey Jarvis"
                await self.engine.summon(agent_key, source="voice")
                self._open_followup(agent_key, 15.0, summon=True)
                return
            # JARVIS is the coordinator: "Hey Jarvis …" lets the engine delegate
            # to the right specialist; "Hey Stark …" addresses Stark directly
            explicit = None if agent_key == "jarvis" else agent_key
            await self.engine.submit(
                command, source="voice", agent=explicit,
                on_done=lambda c, k=agent_key: self._open_followup(c.handled_by or k))
            return

        # ── legacy path (engine unavailable) ──────────────────────────
        if not command:
            command = "Sir is summoning you. Greet briefly and ask what he needs."

        # ── tool layer: answer from live data / control the dashboard ──
        handled = await self._try_intent(agent, command)
        if handled:
            return

        # ── LLM path with conversation memory ──────────────────────
        # Instant spoken acknowledgment so the operator hears feedback in <1s
        # while the model composes the full reply (masks LLM latency).
        if agent.speaker:
            import random as _r
            ack = _r.choice(["On it, sir.", "One moment.", "Right away.", "Working on it, sir."])
            try:
                await agent.speaker.say(ack)
            except Exception:
                pass
        prompt = command
        if self.convo:
            ctx = " | ".join(f"Q:{q[:60]} A:{a[:80]}" for q, a in self.convo[-3:])
            prompt = f"(recent conversation: {ctx}) New request: {command}"
        reply = await agent.handle(prompt)
        self.convo = (self.convo + [(command, reply)])[-6:]
        self._open_followup(agent_key)

    # ── voice tool-calling: real data, instant answers ───────────
    async def _try_intent(self, agent, command: str) -> bool:
        low = command.lower()
        agenda = self.services.get("agenda")
        threats = self.services.get("threats")

        async def respond(text: str) -> None:
            await agent._emit("reply", q=command[:140], a=text[:400])
            self.convo = (self.convo + [(command, text)])[-6:]
            self._open_followup(agent.name)
            if agent.speaker:
                try:
                    await agent.speaker.say(text)
                except Exception:
                    pass

        # memory: "what do you know about me" / "who am I"
        memory = self.services.get("memory")
        if memory and re.search(r"\b(what do you know about me|who am i|remember about me|my memory)\b", low):
            await respond(memory.summary_text())
            return True

        # vision: "what do you see" / "what am I doing" / "look at me"
        if re.search(r"\b(what do you see|what am i doing|look at me|see me|analys?e me|how do i look)\b", low):
            await self.hub.broadcast({"type": "vision-request"})
            await respond("Let me take a look, sir.")
            return True

        # dashboard control: "open/show <section>"
        if re.search(r"\b(open|show|bring up|display)\b", low):
            targets = {
                "threat": "threats", "security": "threats",
                "map": "map", "global": "map",
                "agenda": "agenda", "calendar": "agenda", "schedule": "agenda",
                "insight": "insights", "intel": "insights",
                "news": "news", "feed": "news",
                "camera": "camera", "operator": "camera",
                "roster": "roster", "agent": "roster",
                "readiness": "readiness", "mission": "readiness",
            }
            for word, target in targets.items():
                if word in low:
                    await self.hub.broadcast({"type": "dash-cmd", "target": target})
                    await respond(f"Bringing up {target} now, sir.")
                    return True

        # calendar queries
        if agenda and re.search(r"\b(meeting|meetings|schedule|agenda|calendar|today)\b", low) \
                and re.search(r"\b(what|how many|next|today|do i have|upcoming)\b", low):
            snap = agenda.snapshot()
            intel = snap.get("intel", {})
            evs = snap.get("events") or []
            if not evs:
                await respond("Your calendar is clear, sir. No upcoming meetings.")
                return True
            nxt = evs[0]
            parts = [f"You have {intel.get('meetings_today', len(evs))} meetings today."]
            parts.append(f"Next is {nxt['title']} in {max(0, round(nxt['minutes_until']))} minutes.")
            if intel.get("conflicts"):
                parts.append(f"Warning: {intel['conflicts']} scheduling conflict detected.")
            if intel.get("largest_free_block_min"):
                parts.append(f"Your largest focus block is {intel['largest_free_block_min']} minutes.")
            await respond(" ".join(parts))
            return True

        # inbox summary
        if agenda and re.search(r"\b(inbox|email|emails|mail)\b", low):
            snap = agenda.snapshot()
            mails = snap.get("emails") or []
            prio = [m for m in mails if m.get("priority") == "priority"]
            if not mails:
                await respond("Inbox is clear, sir.")
                return True
            line = f"{len(mails)} messages in view, {len(prio)} priority."
            if prio:
                line += f" Top priority: {prio[0]['subject']} from {prio[0]['sender'].split('@')[0]}."
            await respond(line)
            return True

        # threat / security status
        if threats and re.search(r"\b(threat|threats|security|risk)\b", low):
            await respond(threats.summary_text())
            return True

        return False

    ENGAGED_S = 20.0

    # ── HANDS-FREE conversation ───────────────────────────────────
    _HF_LEAD = r"(?:(?:hey|ok|okay|hi|yo|so|and|now|please)\s+)*"
    _HF_SLEEP = re.compile(r"^(?:go (?:to )?sleep|sleep now|go quiet|be quiet|stop listening|pause listening|"
                           r"that'?s all|that is all|goodbye|good bye|bye for now)\b")
    _HF_WAKE = re.compile(r"^(?:wake up|i'?m back|are you there|resume listening)\b")

    @staticmethod
    def _norm(text: str) -> str:
        low = re.sub(r"[^\w\s']", " ", (text or "").lower())
        return re.sub(r"\s+", " ", low).strip()

    def _addressed(self, text: str) -> tuple[str | None, str]:
        """(agent the utterance OPENS with, the rest) — names mid-sentence ("my vision for…",
        "the doom of…") never switch agents in hands-free mode."""
        low = self._norm(text)
        ckey, crest, cpos = match_custom(text)
        if ckey and ckey in self.team:
            lead = re.match(self._HF_LEAD, low)
            if cpos <= (lead.end() if lead else 0):
                return ckey, crest or ""
        aliases = [(t[4:] if t.startswith("hey ") else t, k) for t, k in AGENT_TRIGGERS] + \
                  [("jervis", "jarvis"), ("javis", "jarvis"), ("jarvas", "jarvis")]
        for phrase, key in sorted(set(aliases), key=lambda x: -len(x[0])):
            m = re.match(self._HF_LEAD + re.escape(phrase) + r"(?:'s)?(?!\w)", low)
            if m and key in self.team:
                return key, low[m.end():].strip()
        return None, ""

    async def _handsfree(self, text: str, entry: dict, meta=None) -> None:
        now = time.time()
        if not self.hf_asleep and self.hf_idle_min and now - self.hf_last > self.hf_idle_min * 60:
            self.hf_asleep = True                               # long silence → pause itself
            await self._hf_broadcast("auto-paused after silence")
        key, rest = self._addressed(text)
        low = self._norm(text)
        body = rest if key else low
        if self._HF_SLEEP.match(body):
            self.hf_asleep = True
            if key:
                self.hf_agent = key
            entry["outcome"] = "hands-free paused"
            await self._hf_broadcast("paused — say an agent's name to resume")
            await self._hf_say("Going quiet. Say my name when you need me.")
            await self.hub.broadcast({"type": "voice", "event": "idle"})
            return
        woke = bool(self._HF_WAKE.match(body))
        if self.hf_asleep and not (key or woke):
            try:                                        # a clear dashboard command wakes it too
                from intents import looks_like_command
                woke = looks_like_command(text)
            except Exception:
                woke = False
        if self.hf_asleep and not (key or woke):
            entry["outcome"] = "ignored (hands-free paused — say an agent's name)"
            await self.hub.broadcast({"type": "voice", "event": "unrouted", "text": text,
                                      "hint": "hands-free is paused — say an agent's name to resume"})
            await self.hub.broadcast({"type": "voice", "event": "idle"})
            return
        was_asleep, switched = self.hf_asleep, bool(key and key != self.hf_agent)
        self.hf_asleep, self.hf_last = False, now
        if key:
            self.hf_agent = key
        agent = self.hf_agent if self.hf_agent in self.team else "jarvis"
        if switched or was_asleep:
            _save_handsfree({"agent": self.hf_agent, "idle_sleep_min": self.hf_idle_min, "enabled": self.hf_enabled})
            await self._hf_broadcast(f"talking to {agent.upper()}")
        req = (rest if key else text.strip())
        if woke and not key:
            req = re.sub(self._HF_WAKE, "", low).strip()
        if not req:                                             # just a name / "wake up"
            entry["outcome"] = f"summon {agent} (hands-free)"
            await self.engine.summon(agent, source="voice")
            return
        entry["outcome"] = f"→ {agent} (hands-free{', named' if key else ''})"
        await self.hub.broadcast({"type": "voice", "event": "routed", "agent": agent, "command": req})
        await self._turn(req, agent, meta, named=bool(key))

    # ── one thought = one request (v9.19) ─────────────────────────
    PAUSE_S = 1.8                                # how long an unfinished sentence may pause
    REJOIN_S = 2.0                               # words this soon after a request belong to it

    async def _turn(self, req: str, agent: str, meta=None, named: bool = False) -> None:
        """Collect a request that arrives in pieces, then submit it once.
        · it ends mid-sentence ("open the notes and…") → wait for the rest
        · more words follow before any answer began → the two become one request"""
        now = time.time()
        meta = meta or {"start": now, "end": now, "cut": False}
        op = self._open
        if op is not None and not named:
            c = op.get("cmd")
            waiting = c is None
            early = c is not None and c.id in self.engine.active and not c.path and "first_speech_ms" not in c.marks \
                and not c.reply and not c.tools
            if (waiting or early) and meta["start"] - op["end"] < (self.PAUSE_S + 1.5 if waiting else self.REJOIN_S):
                if early:
                    await self.engine.cancel(c.id, reason="you kept talking")
                req, agent = turntaking.join(op["text"], req), op["agent"]
                self.merged += 1
                await self.hub.broadcast({"type": "voice", "event": "merged", "text": req})
        elif op is not None and op.get("cmd") is None:       # another agent was named: the open piece goes out alone
            await self._send(op)
        op = self._open = {"text": req, "agent": agent, "end": meta["end"], "cmd": None}
        if turntaking.unfinished(req) or meta.get("cut"):
            asyncio.create_task(self._send_later(op))
            await self.hub.broadcast({"type": "voice", "event": "waiting", "text": req})
            return
        await self._send(op)

    async def _send_later(self, op: dict) -> None:
        deadline = time.time() + 12
        while self._open is op and op["cmd"] is None and time.time() < deadline:
            if not self.hearing and time.time() - op["end"] > self.PAUSE_S:
                break
            await asyncio.sleep(0.1)
        if self._open is op and op["cmd"] is None:
            await self._send(op)

    async def _send(self, op: dict) -> None:
        op["cmd"] = await self.engine.submit(op["text"], source="voice", agent=op["agent"], on_done=lambda c: self._hf_touch())
        if not self._mic_on:
            self._floor(False)

    async def _unclear(self, seconds: float, meta) -> None:
        """Real speech in a live conversation that Whisper itself doubts: ask, instead of silence."""
        now = time.time()
        if not getattr(self, "_doubt", False) or seconds < 1.2 or not self._conversation() or self.hf_asleep or (meta or {}).get("barge") \
                or now - max(self._reply_t, self.hf_last) > 30 or now - getattr(self, "_sorry_t", 0.0) < 20:
            return
        self._sorry_t = now
        await self.hub.broadcast({"type": "voice", "event": "unclear"})
        await self._hf_say("Sorry, I didn't catch that. Say it again?")

    def _hf_touch(self) -> None:
        self.hf_last = time.time()                              # idle timer counts from the last reply

    async def _hf_say(self, line: str) -> None:
        tts = self.engine.state.get("tts") if self.engine is not None else None
        try:
            r = tts.say(line, channel="conversation") if tts is not None else None
            if asyncio.iscoroutine(r):                          # never wait here: the listener would stall
                asyncio.create_task(r)
        except Exception:
            pass

    def handsfree_state(self) -> dict:
        return {"agent": self.hf_agent, "asleep": self.hf_asleep, "idle_sleep_min": self.hf_idle_min,
                "enabled": self.hf_enabled, "idle_range_min": [0, HF_IDLE_MAX], "agents": sorted(self.team.keys())}

    async def set_handsfree(self, agent: str | None = None, asleep: bool | None = None,
                            idle_sleep_min: int | None = None, enabled: bool | None = None) -> dict:
        if enabled is not None:
            self.hf_enabled = bool(enabled)
            self.hf_asleep = False
            self.hf_last = time.time()
        if agent is not None:
            a = str(agent).lower().strip()
            if a not in self.team:
                return {"ok": False, "error": f"unknown agent '{a}'"}
            self.hf_agent = a
        if idle_sleep_min is not None:
            self.hf_idle_min = max(0, min(HF_IDLE_MAX, int(idle_sleep_min)))
        if asleep is not None:
            self.hf_asleep = bool(asleep)
            if not self.hf_asleep:
                self.hf_last = time.time()
        _save_handsfree({"agent": self.hf_agent, "idle_sleep_min": self.hf_idle_min, "enabled": self.hf_enabled})
        await self._hf_broadcast("updated")
        return {"ok": True, **self.handsfree_state()}

    async def _hf_broadcast(self, note: str = "") -> None:
        try:
            await self.hub.broadcast({"type": "voice", "event": "handsfree", "note": note, **self.handsfree_state()})
        except Exception:
            pass


    _WAKE_LEAD = r"^(?:hey|ok|okay|hi|hello)\s+"

    @classmethod
    def _wake_lead(cls, text: str) -> bool:
        """True when the utterance OPENS with a wake phrase: hey/ok/hi + an agent name."""
        low = cls._norm(text)
        names = {(t[4:] if t.startswith("hey ") else t) for t, _k in AGENT_TRIGGERS}
        names |= {"jarvis", "jervis", "javis", "jarvas", "travis"}
        names |= {(t[4:] if t.startswith("hey ") else t) for t, _k in CUSTOM_TRIGGERS}
        return any(re.match(cls._WAKE_LEAD + re.escape(n) + r"(?:'s)?(?!\w)", low) for n in names if n)

    @staticmethod
    def _named_order(text: str) -> bool:
        """v10.3: "Jarvis, open calendar." starts with a name and is a clear order: heard without a "hey". Until then it was ignored, and nothing said so."""
        import acts
        import intents
        m = re.match(r"\W*[a-z]+(?: [a-z]+)?\s*[,:.!]\s*(\S.*)$", text or "", re.I)
        return bool(m and intents.addressed(text) and (intents.looks_like_command(m.group(1)) or acts.order(m.group(1))))

    @staticmethod
    def _mentions_jarvis(text: str) -> tuple[bool, str]:
        """("Jarvis" said anywhere, the request without the name). Tolerant of
        the usual mis-hearings ("Jarvis," "Jervis", "jarvis's")."""
        low = re.sub(r"[^\w\s']", " ", (text or "").lower())
        m = re.search(r"\b(hey |ok |okay |hi )?(jarvis|jervis|javis|jarvas|travis)('s)?\b", low)
        if not m:
            return False, ""
        rest = (low[:m.start()] + " " + low[m.end():]).strip()
        return True, re.sub(r"\s+", " ", rest).strip()

    def _conversation(self) -> bool:
        tts = self.engine.state.get("tts") if self.engine is not None else None
        return bool(getattr(tts, "conversation_mode", False))

    def mic_quiet(self) -> bool:
        """The last few utterances all peaked under ~6% of full scale: the input volume is too low
        for reliable recognition (field data 2026-12-02: peaks 250-700 of 32768)."""
        p = getattr(self, "_peaks", [])
        return len(p) >= 3 and max(p) < 2000

    def diagnostics(self) -> dict:
        return {"model": getattr(self, "model_name", None), "mic_quiet": self.mic_quiet(),
                "mic_peaks": list(getattr(self, "_peaks", [])),
                "noise_rms": round(self.noise_rms), "vad": "silero" if self.ear else "loudness", "vad_note": self.ear_note,
                "vad_ms": round(self.ear.ms, 2) if self.ear else None, "noises_ignored": self.noises,
                "echo_rms": round(self.echo_rms), "barge_ins": self.barge_ins,
                "false_barge_ins": self.false_barges, "merged": self.merged, "barge_bar": round(self.barge.bar(self.noise_rms)),
                "dropped_stale": getattr(self, "dropped_stale", 0),
                "conversation_mode": self._conversation(), "status": self.status,
                "utterances": list(self.diag)[::-1]}

    def _open_followup(self, agent_key: str, seconds: float = 12.0, summon: bool = False) -> None:
        self.follow_agent = agent_key
        self.follow_until = time.time() + seconds
        # only an explicit summon (double clap / a bare "Hey Jarvis") lets the NEXT sentence through
        # without a wake phrase when conversation is off; a finished reply never does
        self.summon_until = self.follow_until if summon else 0.0
        try:   # the dashboard orb glows while BUCS is waiting for the operator
            asyncio.get_running_loop().create_task(self.hub.broadcast(
                {"type": "voice", "event": "engaged", "agent": agent_key, "seconds": seconds}))
        except RuntimeError:
            pass                                    # no loop (sync caller) — nothing to show

    async def _summon(self) -> None:
        """Double clap → JARVIS pops up on the dashboard and answers."""
        await self.hub.broadcast({"type": "voice", "event": "summon", "agent": "jarvis",
                                  "peak": round(self.clap.last_peak) if self.clap else None})
        self._open_followup("jarvis", 15.0, summon=True)
        if self.engine is not None:
            await self.engine.summon("jarvis", source="clap")
            return
        jarvis = self.team.get("jarvis")
        greeting = "Yes, sir? I'm listening."
        if jarvis is not None:
            await jarvis._emit("reply", q="(double clap)", a=greeting)
            if jarvis.speaker:
                try:
                    await jarvis.speaker.say(greeting)
                except Exception:
                    pass

    def _transcribe(self, stt, audio) -> str:
        # Accuracy-first decode (operator request, 2026-09-30): beam search 5
        # with a short hint + hotwords; temperature fallback rescues low-
        # confidence segments. On the Core Ultra 9 CPU a 2-4 s command decodes
        # in ~1-2 s with `small`.
        #
        # 2026-10-05 field data: weak mic input (peaks 1-8% of full scale) made
        # Whisper re-decode at higher temperatures (up to 14 s for 2 s of audio)
        # and invent sentences ("It's going to be OK" x3). So: one temperature,
        # and segments Whisper itself isn't confident about are DROPPED rather
        # than answered — silence beats a wrong command.
        kw = dict(
            language="en",
            # v9.6: greedy decoding. Benchmarked on 12 BUCS commands (base and small, quiet and
            # normal levels): same accuracy as beam 5, 5-20% faster.
            beam_size=1, best_of=1,
            without_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
            initial_prompt=INITIAL_PROMPT,
            condition_on_previous_text=False,
            temperature=0.0,
        )
        try:
            segments, _info = stt.transcribe(audio, hotwords=HOTWORDS, **kw)
        except TypeError:          # older faster-whisper without `hotwords`
            segments, _info = stt.transcribe(audio, **kw)
        segments = list(segments)
        out = " ".join(s.text for s in segments if VoiceLoop._confident(s)).strip()
        # words were there but Whisper doubted them (not silence): worth asking about
        self._doubt = not out and any(getattr(s, "no_speech_prob", 1.0) < 0.3 and len(s.text.split()) >= 3 for s in segments)
        return out

    @staticmethod
    def _confident(seg) -> bool:
        """Whisper's own signals: likely-silence, low token confidence, or
        looping/repetitive output (compression ratio) mean "don't trust it"."""
        if getattr(seg, "no_speech_prob", 0.0) > 0.6:
            return False
        if getattr(seg, "avg_logprob", 0.0) < -1.0:
            return False
        if getattr(seg, "compression_ratio", 1.0) > 2.4:
            return False
        return True

    @staticmethod
    def _match_agent(text: str) -> tuple[str | None, str | None]:
        low = re.sub(r"[^\w\s]", " ", text.lower()).strip()
        low = re.sub(r"\s+", " ", low)

        # 1) exact substring match, longest phrases first (a custom agent's wake phrase wins
        #    when it comes earlier in the sentence than the built-in one)
        ckey, ccmd, cpos = match_custom(text)
        for trigger, agent_key in AGENT_TRIGGERS:
            mt = re.search(rf"(?<!\w){re.escape(trigger)}(?!\w)", low)
            if mt:
                idx = mt.start()
                if ckey and cpos < idx:
                    return ckey, ccmd
                cmd = low[idx + len(trigger):].strip()
                return agent_key, cmd or None
        if ckey:
            return ckey, ccmd

        # 2) fuzzy token match — handles "starck", "stork", "thoor", "wido", etc.
        tokens = low.split()
        best_agent: str | None = None
        best_ratio = 0.0
        best_idx = -1
        for i, tok in enumerate(tokens):
            if len(tok) < 3:
                continue
            for name, agent in FUZZY_NAMES.items():
                if abs(len(tok) - len(name)) > 1:      # "author" is not "thor", "visionary" not "vision"
                    continue
                r = SequenceMatcher(None, tok, name).ratio()
                if r > best_ratio:
                    best_ratio = r
                    best_agent = agent
                    best_idx = i
        if best_ratio >= 0.72:
            cmd = " ".join(tokens[best_idx + 1:]).strip()
            return best_agent, cmd or None
        return None, None
