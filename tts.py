import asyncio
import base64
import os
import platform
import queue
import shutil
import subprocess
import threading
import time

OS = platform.system()   # "Windows" | "Darwin" | "Linux"


class TTSPlayer:
    """Async-friendly TTS worker.

    Windows: speech runs in a separate PowerShell + System.Speech process so it
    gets its own slot in the Windows Volume Mixer (bypasses the per-app mute
    that affects long-running python.exe under uvicorn). Since 2026-10-05 that
    process is PERSISTENT — warmed once, fed one line per utterance — which cut
    per-utterance latency from ~2.8 s to ~1.4 s. If it ever fails, playback
    falls back to the original one-process-per-utterance path.

    cancel() stops speech mid-sentence (barge-in / "stop") by killing the
    current speech process and draining the queue; the next utterance
    restarts a warm process.

    Broadcasts {voice: speak} when playback starts and {voice: idle} when it
    ends, so the dashboard waveform stays in sync.
    """

    def __init__(self, hub=None, max_queue: int = 8) -> None:
        self.hub = hub
        self.q: queue.Queue = queue.Queue()
        self.max_queue = max_queue
        self.enabled = False          # engine available (set at start)
        self.muted = False            # operator mute toggle (runtime)
        self.volume = 100             # 0-100 (Windows System.Speech)
        self.thread: threading.Thread | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.voice_hint = os.getenv("JARVIS_VOICE_NAME", "Microsoft David")
        self._ps: subprocess.Popen | None = None      # persistent Windows speaker
        self._ps_lock = threading.Lock()
        self._cur: subprocess.Popen | None = None     # process speaking right now
        self._persistent_ok = os.getenv("JARVIS_TTS_PERSISTENT", "1") != "0"
        self.speaking = False
        self.cancels = 0
        # Conversation Mode (operator toggle, persisted): only speech on the
        # "conversation" channel (replies to the operator) is voiced; ambient
        # speech — agent ticks, announcements, briefings, vitals — stays on
        # screen only. Measured 2026-10-05: ambient speech kept the mic muted
        # ~62% of the time, so the operator's words were being discarded.
        self.conversation_mode = True
        self.ambient_dropped = 0
        self.speaking_channel = ""
        self.rate = self._parse_rate(os.getenv("JARVIS_VOICE_RATE", "180"))
        # v9.7 AUDIO LINK: speak through a chosen device (a Bluetooth headset) instead of the
        # Windows default. System.Speech can only play to the default device, so for a chosen
        # device it renders to a WAV file and BUCS plays that on the device (sounddevice).
        self.output_name: str | None = None
        self.output_in_use = "Windows default"
        self._out_rescan = False
        self._sd_playing = False
        self._cancelled = False
        # v9.19 TURN-TAKING: while the operator holds the floor nothing new starts playing
        self.floor = threading.Event()
        self.floor.set()
        self.held_since = 0.0
        self._gen = 0                              # bumped by cancel(): anything older is dropped
        self._now: tuple | None = None             # the item playing now
        self._cut: list = []                       # speech interrupt() stopped, for resume()
        self.recent: list = []                     # (time, text) spoken lately, to recognise our own echo
        self.mouth = None                          # mouth.Mouth (v10): Piper or CosyVoice, when chosen
        self._load_pref()

    HOLD_MAX_S = 20.0

    @property
    def held(self) -> bool:
        return not self.floor.is_set()

    def hold(self) -> None:
        """The operator is speaking: finish nothing new until release()."""
        if self.floor.is_set():
            self.held_since = time.time()
            self.floor.clear()

    def release(self) -> None:
        self.floor.set()

    def interrupt(self) -> bool:
        """Stop talking at once but remember what was left, in case it was not the operator after all."""
        rest = [self._now] if self._now is not None else []
        while not self.q.empty():
            try:
                item = self.q.get_nowait()
            except queue.Empty:
                break
            if item is not None:
                rest.append(item)
        self.hold()
        was = self.cancel()
        self._cut = rest
        return was or bool(rest)

    def resume(self) -> None:
        """It was our own echo or a noise: say the rest, before anything queued since."""
        rest, self._cut = self._cut, []
        later = []
        while not self.q.empty():
            try:
                later.append(self.q.get_nowait())
            except queue.Empty:
                break
        for item in rest + later:
            self.q.put(item)
        self.release()

    # ── operator audio preference (persists across restarts) ──────
    _PREF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio_pref.json")

    def _load_pref(self) -> None:
        import json
        try:
            with open(self._PREF, encoding="utf-8") as f:
                d = json.load(f)
            self.muted = bool(d.get("muted", False))
            self.volume = max(0, min(100, int(d.get("volume", 100))))
            self.conversation_mode = bool(d.get("conversation_mode", True))
        except Exception:
            pass

    def _save_pref(self) -> None:
        import json
        try:
            from atomicio import atomic_write_text      # a crash mid-write must not lose the setting
            atomic_write_text(self._PREF, json.dumps({"muted": self.muted, "volume": self.volume,
                                                      "conversation_mode": self.conversation_mode}))
        except Exception:
            pass

    def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)
        if self.muted:
            self._drain()             # drop anything already queued
        self._save_pref()

    def set_volume(self, volume: int) -> None:
        self.volume = max(0, min(100, int(volume)))
        self._save_pref()

    def _drain(self) -> None:
        try:
            while not self.q.empty():
                item = self.q.get_nowait()
                if item and item[1] and self.loop and not item[1].done():
                    self.loop.call_soon_threadsafe(self._settle, item[1])
        except Exception:
            pass

    def set_conversation_mode(self, on: bool) -> None:
        self.conversation_mode = bool(on)
        if self.conversation_mode and self.speaking_channel == "ambient":
            self.cancel()             # stop the background chatter right away
        self._save_pref()

    def set_output(self, name: str | None, rescan: bool = False) -> None:
        """Speak through `name` (a Windows endpoint name), or the default (None)."""
        self.output_name = name or None
        self._out_rescan = self._out_rescan or rescan
        if not self.output_name:
            self.output_in_use = "Windows default"

    def _wav_path(self) -> str:
        import tempfile
        return os.path.join(tempfile.gettempdir(), f"bucs_tts_{os.getpid()}.wav")

    def _play_wav(self, path: str) -> bool:
        """Play the rendered reply on the chosen device. True when it played (or was cancelled)."""
        import wave
        try:
            with wave.open(path, "rb") as w:
                sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
                raw = w.readframes(w.getnframes())
        except Exception:
            return False
        return sw == 2 and bool(raw) and self._play(raw, sr, ch)

    def play_pcm(self, raw: bytes, sr: int) -> bool:
        """Play 16-bit mono samples (mouth.py) at BUCS's volume."""
        if self.volume < 100:
            import numpy as np
            raw = (np.frombuffer(raw, dtype=np.int16) * (self.volume / 100)).astype(np.int16).tobytes()
        self._cancelled = False
        return self._play(raw, sr, 1)

    def _play(self, raw: bytes, sr: int, ch: int) -> bool:
        try:
            import numpy as np
            import sounddevice as sd
            from audiodevices import PA_LOCK, pa_match
        except Exception:
            return False
        data = np.frombuffer(raw, dtype=np.int16).reshape(-1, ch)
        with PA_LOCK:
            if self._out_rescan:
                self._out_rescan = False
                try:
                    sd._terminate()
                    sd._initialize()
                except Exception:
                    pass
            dev = None
            try:
                dev = None if not self.output_name else pa_match([dict(d) for d in sd.query_devices()], [dict(h) for h in sd.query_hostapis()],
                               self.output_name or "", "output")
            except Exception:
                dev = None
            for target in ([dev, None] if dev is not None else [None]):
                try:
                    self._sd_playing = True
                    sd.play(data, sr, device=target)
                    sd.wait()
                    self.output_in_use = self.output_name if target is not None else "Windows default"
                    return True
                except Exception:
                    continue
                finally:
                    self._sd_playing = False
        return False

    def audio_state(self) -> dict:
        return {"available": self.enabled, "muted": self.muted, "volume": self.volume,
                "output": self.output_in_use,
                "conversation_mode": self.conversation_mode,
                "ambient_dropped": self.ambient_dropped}

    @staticmethod
    def _parse_rate(s: str) -> int:
        # pyttsx3 used WPM (~180). System.Speech uses -10..+10.
        # Map roughly: 180 wpm → 0, 220 → +2, 140 → -2.
        try:
            wpm = int(s)
        except Exception:
            wpm = 180
        rate = int(round((wpm - 180) / 20))
        return max(-10, min(10, rate))

    def start(self) -> bool:
        # Pick a speech backend for this OS. Returns False (silent dashboard)
        # only if no engine is available.
        self.engine = self._detect_engine()
        if not self.engine:
            import mouth                       # no system voice here: an added Piper voice can still speak
            if mouth.Piper().ready() is not None:
                return False
            self.engine = "mouth"
        self.enabled = True
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()
        return True

    def _detect_engine(self) -> str | None:
        if OS == "Windows":
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     "Add-Type -AssemblyName System.Speech; 'OK'"],
                    capture_output=True, text=True, timeout=15,
                    creationflags=self._creation_flags())
                if r.returncode == 0 and "OK" in (r.stdout or ""):
                    return "windows"
            except Exception:
                pass
            return None
        if OS == "Darwin":
            return "macos" if shutil.which("say") else None
        # Linux
        if shutil.which("spd-say"):
            return "linux-spd"
        if shutil.which("espeak-ng") or shutil.which("espeak"):
            return "linux-espeak"
        return None

    @staticmethod
    def _creation_flags() -> int:
        # creationflags must be 0 on POSIX (any other value raises ValueError)
        return getattr(subprocess, "CREATE_NO_WINDOW", 0) if OS == "Windows" else 0

    def _emit(self, event: str, **kw) -> None:
        if not (self.hub and self.loop):
            return
        try:
            asyncio.run_coroutine_threadsafe(
                self.hub.broadcast({"type": "voice", "event": event, **kw}),
                self.loop,
            )
        except Exception:
            pass

    def _build_ps_command(self, text: str) -> str:
        # Pass text as base64 to avoid PowerShell quoting/escaping pitfalls.
        b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
        voice_part = ""
        if self.voice_hint:
            v_b64 = base64.b64encode(self.voice_hint.encode("utf-8")).decode("ascii")
            voice_part = (
                f"$vbytes = [Convert]::FromBase64String('{v_b64}'); "
                f"$vname = [System.Text.Encoding]::UTF8.GetString($vbytes); "
                f"try {{ foreach ($v in $s.GetInstalledVoices()) {{ "
                f"  if ($v.VoiceInfo.Name -like \"*$vname*\") {{ $s.SelectVoice($v.VoiceInfo.Name); break }} "
                f"}} }} catch {{}}; "
            )
        return (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Volume = {self.volume}; "
            f"$s.Rate = {self.rate}; "
            + voice_part +
            f"$bytes = [Convert]::FromBase64String('{b64}'); "
            "$text = [System.Text.Encoding]::UTF8.GetString($bytes); "
            "$s.Speak($text); "
            "$s.Dispose()"
        )

    # ── persistent Windows speaker ───────────────────────────────
    def _ps_script(self) -> str:
        voice_part = ""
        if self.voice_hint:
            v_b64 = base64.b64encode(self.voice_hint.encode("utf-8")).decode("ascii")
            voice_part = (
                f"$vname = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{v_b64}')); "
                "try { foreach ($v in $s.GetInstalledVoices()) { "
                "  if ($v.VoiceInfo.Name -like \"*$vname*\") { $s.SelectVoice($v.VoiceInfo.Name); break } "
                "} } catch {}; "
            )
        # protocol: one line per utterance
        #   "<volume>|<rate>|<base64 utf-8 text>[|<base64 voice name>[|<base64 wav path>]]",
        # answered by DONE once playback finishes. The optional 4th field is an installed voice
        # for this utterance only (a custom agent's voice); without it the default voice speaks.
        # The optional 5th field (v9.7) renders to that WAV file instead of the speakers.
        return (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            + voice_part +
            "$def = $s.Voice.Name; "
            "[Console]::Out.WriteLine('READY'); [Console]::Out.Flush(); "
            "while (($l = [Console]::In.ReadLine()) -ne $null) { "
            "  $p = $l.Split('|'); $s.Volume = [int]$p[0]; $s.Rate = [int]$p[1]; "
            "  $want = $def; "
            "  if ($p.Length -gt 3 -and $p[3]) { $want = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($p[3])) }; "
            "  if ($s.Voice.Name -ne $want) { try { $s.SelectVoice($want) } catch { try { $s.SelectVoice($def) } catch {} } }; "
            "  $wav = ''; if ($p.Length -gt 4 -and $p[4]) { $wav = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($p[4])) }; "
            "  if ($wav) { try { $s.SetOutputToWaveFile($wav) } catch { $wav = '' } }; "
            "  $s.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($p[2]))); "
            "  if ($wav) { $s.SetOutputToDefaultAudioDevice() }; "
            "  [Console]::Out.WriteLine('DONE'); [Console]::Out.Flush() }"
        )

    def list_voices(self) -> list[str]:
        """Names of the voices installed for the active engine (Windows System.Speech only; the
        macOS / Linux backends speak with one configured voice). Blocking (~1 s the first time):
        call it off the event loop. Cached."""
        cached = getattr(self, "_voices", None)
        if cached is not None:
            return cached
        names: list[str] = []
        if OS == "Windows" and getattr(self, "engine", None) == "windows":
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     "Add-Type -AssemblyName System.Speech; "
                     "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                     "$s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name }"],
                    capture_output=True, text=True, timeout=20, creationflags=self._creation_flags())
                names = [ln.strip()[:80] for ln in (r.stdout or "").splitlines() if ln.strip()][:40]
            except Exception:
                names = []
        self._voices = names
        return names

    def _ensure_ps(self) -> subprocess.Popen | None:
        with self._ps_lock:
            if self._ps is not None and self._ps.poll() is None:
                return self._ps
            try:
                self._ps = subprocess.Popen(
                    ["powershell", "-NoProfile", "-Command", self._ps_script()],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8", creationflags=self._creation_flags())
                if (self._ps.stdout.readline() or "").strip() != "READY":
                    raise RuntimeError("speaker did not start")
                return self._ps
            except Exception:
                self._ps = None
                return None

    def warm(self) -> None:
        """Start the persistent speaker ahead of the first utterance."""
        if OS == "Windows" and getattr(self, "engine", None) == "windows" and self._persistent_ok:
            threading.Thread(target=self._ensure_ps, daemon=True).start()

    def _speak_persistent(self, text: str, voice: str | None = None) -> bool:
        ps = self._ensure_ps()
        if ps is None:
            return False
        b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
        wav = self._wav_path() if self.output_name else ""
        if voice or wav:                           # optional 4th protocol field (see _ps_script)
            b64 += "|" + (base64.b64encode(voice.encode("utf-8")).decode("ascii") if voice else "")
        if wav:                                    # optional 5th field: render to a file
            b64 += "|" + base64.b64encode(wav.encode("utf-8")).decode("ascii")
        if wav:
            try:
                os.remove(wav)                     # never replay a previous reply
            except OSError:
                pass
        try:
            self._cur = ps
            self._cancelled = False
            ps.stdin.write(f"{self.volume}|{self.rate}|{b64}\n")
            ps.stdin.flush()
            done = ps.stdout.readline()   # returns "" when cancel() killed it — fine
            if wav and done.strip() == "DONE" and not self._cancelled:
                self._cur = None
                if not self._play_wav(wav):
                    self.output_in_use = "Windows default (device failed)"
            elif not wav:
                self.output_in_use = "Windows default"
            return True
        except Exception:
            return ps.poll() is not None  # killed by cancel() → handled, not a failure
        finally:
            self._cur = None

    def cancel(self) -> bool:
        """Barge-in: stop speaking now and drop anything queued."""
        was = self.speaking or not self.q.empty()
        self._gen += 1
        cut, self._cut = self._cut, []
        for item in cut:                           # interrupted for good: free whoever waits on it
            if self.loop and item[1] and not item[1].done():
                self.loop.call_soon_threadsafe(self._settle, item[1])
        self._cancelled = True
        if self.mouth is not None:
            self.mouth.drop()
        self._drain()
        if self._sd_playing:                       # a reply playing on a chosen device
            try:
                import sounddevice as sd
                sd.stop()
            except Exception:
                pass
        cur = self._cur
        if cur is not None and cur.poll() is None:
            try:
                cur.kill()
            except Exception:
                pass
            if cur is self._ps:
                self._ps = None
                self.warm()               # pre-warm the replacement now, not on next say
        if was:
            self.cancels += 1
        return was

    def _run_cancellable(self, args: list, stdin_text: str | None = None) -> None:
        """POSIX speech process tracked in self._cur so cancel() can kill it (barge-in)."""
        try:
            proc = subprocess.Popen(args, stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            print(f"tts: {args[0]} unavailable: {e}")
            return
        self._cur = proc
        try:
            if stdin_text is not None:
                try:
                    proc.stdin.write(stdin_text.encode("utf-8"))
                    proc.stdin.close()
                except (OSError, ValueError):
                    pass                          # killed by cancel() mid-write
            try:
                proc.wait(timeout=120)
            except subprocess.TimeoutExpired:
                proc.kill()
        finally:
            self._cur = None

    def _speak_blocking(self, text: str, voice: str | None = None) -> None:
        if self.mouth is not None and self.mouth.speak(self, text, voice):
            return
        eng = getattr(self, "engine", None)
        if eng == "windows" and OS == "Windows":
            # a per-agent voice exists only on the persistent Windows speaker; every other
            # path speaks with the default voice
            if self._persistent_ok and self._speak_persistent(text, voice):
                return
            proc = subprocess.Popen(["powershell", "-NoProfile", "-Command", self._build_ps_command(text)],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    creationflags=self._creation_flags())
            self._cur = proc
            try:
                proc.wait(timeout=120)
            finally:
                self._cur = None
        elif eng == "macos":
            # macOS `say` — rate in words/min (~180 default). Text goes in on stdin
            # (`-f -`) so a reply starting with "-" can never be read as an option;
            # volume uses say's embedded [[volm]] command.
            try:
                wpm = max(80, min(400, int(os.getenv("JARVIS_VOICE_RATE", "180"))))
            except ValueError:
                wpm = 180
            args = ["say", "-r", str(wpm)]
            voice = os.getenv("JARVIS_MAC_VOICE", "")   # e.g. "Daniel", "Samantha"
            if voice:
                args += ["-v", voice]
            args += ["-f", "-"]
            vol = "" if self.volume >= 100 else f"[[volm {self.volume / 100:.2f}]] "
            self._run_cancellable(args, vol + text)
        elif eng == "linux-spd":
            self._run_cancellable(["spd-say", "-w", "-r", "0", "--", text])
        elif eng == "linux-espeak":
            exe = shutil.which("espeak-ng") or shutil.which("espeak")
            if exe:
                self._run_cancellable([exe, "--stdin"], text)

    def _worker(self) -> None:
        while True:
            item = self.q.get()
            if item is None:
                break
            text, fut = item[0], item[1]
            on_start = item[2] if len(item) > 2 else None
            self.speaking_channel = item[3] if len(item) > 3 else "ambient"
            voice = item[4] if len(item) > 4 else None
            own = item[5] if len(item) > 5 else {}               # {"private": …}: these words are the commander's own
            gen = self._gen
            while not self.floor.wait(0.2):       # the operator has the floor
                if gen != self._gen or time.time() - self.held_since > self.HOLD_MAX_S:
                    self.floor.set() if gen == self._gen else None
                    break
            if gen != self._gen:                  # cancelled while waiting: never say it
                if self.loop and fut and not fut.done():
                    self.loop.call_soon_threadsafe(self._settle, fut)
                continue
            self._now = item
            self.recent = [r for r in self.recent if time.time() - r[0] < 30][-12:] + [(time.time(), text)]
            self.speaking = True
            if on_start and self.loop:            # real playback start (latency metric)
                self.loop.call_soon_threadsafe(on_start)
            self._emit("speak", text=text[:200], **own)
            try:
                self._speak_blocking(text, voice) if voice else self._speak_blocking(text)
            except Exception as e:
                print(f"tts play error: {e}")
            finally:
                self.speaking = False
                self._now = None
                if self.recent:                   # stamp the end, so an echo right after it is recognised
                    self.recent[-1] = (time.time(), text)
                if self.q.empty() or self.held:
                    self._emit("idle")
                if self.loop and fut and not fut.done():
                    self.loop.call_soon_threadsafe(self._settle, fut)

    @staticmethod
    def _settle(fut) -> None:
        if not fut.done():
            fut.set_result(True)

    def silent_because(self) -> str:
        """Why nothing would be heard now, or "" when BUCS can speak."""
        return ("no voice is available on this computer" if not self.enabled else
                "BUCS's sound is muted: turn it on beside the volume" if self.muted else
                "BUCS's volume is at 0" if self.volume == 0 else "")

    async def say(self, text: str, on_start=None, channel: str = "ambient", voice: str | None = None) -> None:
        """channel: "conversation" for replies to the operator (always voiced
        unless muted); "ambient" (default, every legacy caller) for background
        speech, which Conversation Mode keeps silent."""
        if not self.enabled or self.muted or self.volume == 0 or not text or not text.strip():
            return
        if channel != "conversation" and self.conversation_mode:
            self.ambient_dropped += 1
            return
        if text.lstrip().startswith("["):
            return  # don't speak internal error markers
        if self.loop is None:
            self.loop = asyncio.get_running_loop()
        if self.q.qsize() >= self.max_queue:
            return  # backpressure
        fut = self.loop.create_future()
        import rights
        self.q.put((text, fut, on_start, channel, voice, rights.tag()))
        if self.mouth is not None:
            self.mouth.prepare(text, voice)        # ready by the time the sentence before it ends
        try:
            await fut
        except Exception:
            pass

    def stop(self) -> None:
        if self.enabled:
            self.enabled = False
            self.q.put(None)
        ps = self._ps
        if ps is not None and ps.poll() is None:
            try:
                ps.kill()
            except Exception:
                pass
