"""SIDEKICK's moods and its little sounds (v10.3). No window and no drawing here, so everything can be tried without a screen.

`Mood.feel()` is called for every frame with what the pointer, the hand and BUCS are doing. It says which face to make and
collects sounds in `heard`. `Chirps` makes those sounds itself, from sines: no audio file is shipped, and nothing plays while
BUCS listens to somebody, while the sound is muted, or when the operator switched them off.
"""

from __future__ import annotations

import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

LAST = {"love": 2.6, "giggle": 1.1, "wink": 0.8, "surprised": 0.8, "dizzy": 2.4, "proud": 2.6, "sad": 2.6, "happy": 1.0, "dance": 6.0, "yawn": 1.3}
FIRM = ("dance", "nap")                                  # asked for by the operator: a glance at the pointer doesn't end it
DROWSY, ASLEEP = 90.0, 150.0                             # seconds without pointer, keys, voice or work


class Mood:
    def __init__(self, now: float = 0.0) -> None:
        self.name, self.since, self.until = "", now, 0.0
        self.blush, self.heard = 0.0, []
        self.prev, self.turns, self.way, self.close_since, self.quiet_since = None, [], 0, None, now
        self.startled, self.bounces, self.was, self.clicks = -99.0, [], {}, []

    def sound(self, name: str) -> None:
        self.heard.append(name)

    def make(self, name: str, now: float, sound: str = "", last: float | None = None) -> None:
        self.name, self.since, self.until = name, now, now + (LAST.get(name, 1.0) if last is None else last)
        if sound:
            self.sound(sound)

    def nap(self, now: float) -> None:
        self.make("nap", now, "yawn", 1e9)

    def click(self, now: float) -> None:
        """A press on the orb. Five in a row tickle it."""
        self.clicks = [t for t in self.clicks if now - t < 1.6] + [now]
        self.quiet_since = now
        if self.name == "nap":
            self.make("surprised", now, "wake")
        elif len(self.clicks) >= 5:
            self.clicks = []
            self.make("giggle", now, "giggle")
        elif len(self.clicks) == 2:
            self.make("wink", now, "kiss")
        elif len(self.clicks) == 3:
            self.make("love", now, "coo")
        else:
            self.sound("chirp")

    def bounce(self, now: float) -> None:
        self.bounces = [t for t in self.bounces if now - t < 3] + [now]
        self.sound("boing")
        if len(self.bounces) >= 2:
            self.make("dizzy", now)

    def feel(self, now: float, dt: float, px: float, py: float, size: float, held: bool, view: dict) -> str:
        """px, py: the pointer, measured from the middle of the orb. size: the orb's half width. → the face to make ("" = the usual one)."""
        far = math.hypot(px, py)
        dx, dy = (px - self.prev[0], py - self.prev[1]) if self.prev else (0.0, 0.0)
        was_far = math.hypot(*self.prev) if self.prev else far
        self.prev = (px, py)
        moved, speed = math.hypot(dx, dy), math.hypot(dx, dy) / max(dt, 0.001)
        voice = view.get("voice") or "idle"
        c = (view.get("computer") or {}).get("status") or ""
        if moved > 0.5 or held or voice != "idle" or view.get("doing") or view.get("typing") or c in ("acting", "thinking"):
            if self.name in ("sleepy", "asleep", "yawn"):
                self.make("happy" if far < size * 4 else "", now, last=0.7)
            self.quiet_since = now
        # what BUCS does comes first
        pend = (view.get("pending") or {}).get("id")
        old, self.was = self.was, {"pend": pend, "c": c, "lost": bool(view.get("lost"))}
        if old:
            if pend and pend != old["pend"]:
                self.make("surprised", now, "ask")
            elif c != old["c"] and c == "done":
                self.make("proud", now, "tada")
            elif (c != old["c"] and c in ("failed", "error")) or (view.get("lost") and not old["lost"]):
                self.make("sad", now, "uhoh")
        # a stroking hand: the pointer goes back and forth over the orb without a button
        if far < size and not held and moved > 0.5:
            way = 1 if dx > 0.4 else -1 if dx < -0.4 else self.way
            if way and self.way and way != self.way:
                self.turns = [t for t in self.turns if now - t[0] < 1.4] + [(now, speed)]
            self.way = way
            fast = sum(1 for t in self.turns if t[1] > size * 45)
            if len(self.turns) >= 7 and fast >= 5 and self.name != "giggle":
                self.turns = []
                self.make("giggle", now, "giggle")
            elif len(self.turns) >= 3 and self.name not in ("love", "giggle"):
                self.make("love", now, "purr")
            elif len(self.turns) >= 3 and self.name == "love":
                self.until = now + 1.4                   # it stays happy as long as you stroke it
        elif far > size * 1.6:
            self.turns, self.way = [], 0
        # somebody rushes at it, or waits next to it
        if speed > size * 85 and far < size * 1.7 and was_far > size * 2.4 and now - self.startled > 8 and not held and self.name in ("", "curious"):
            self.startled = now
            self.make("surprised", now, "eep")
        if size < far < size * 2.6 and speed < size and voice == "idle":
            self.close_since = self.close_since or now
            if now - self.close_since > 1.4 and not self.name:
                self.make("curious", now, last=1e9)
        else:
            self.close_since = None
            if self.name == "curious":
                self.name = ""
        # nothing happens for a long time
        idle = now - self.quiet_since
        if idle > ASLEEP and self.name in ("", "sleepy"):
            self.make("asleep", now, last=1e9)
        elif DROWSY < idle < ASLEEP and self.name == "":
            self.make("yawn", now, "yawn")
        if self.name and now > self.until:
            self.make("sleepy", now, last=1e9) if self.name == "yawn" else self.make("", now, last=0)
        if self.name in FIRM and (pend or voice in ("listening", "waiting") or c in ("acting", "awaiting_approval")):
            self.name = ""                               # there is something to do
        warm = 1.0 if self.name in ("love", "giggle") else 0.55 if self.name in ("happy", "proud", "wink") else 0.0
        self.blush += (warm - self.blush) * (1 - math.exp(-dt * 5))
        return self.name


# ── sounds: (start Hz, end Hz, seconds, loudness, wobble Hz) one after another ──
SOUNDS = {
    "hello": [(523, 659, .08, .8, 0), (784, 988, .13, 1, 0)],
    "bye": [(784, 659, .08, .8, 0), (523, 440, .14, .8, 0)],
    "chirp": [(880, 1320, .05, .8, 0), (1175, 1760, .07, .9, 0)],
    "pop": [(420, 880, .06, .9, 0)],
    "fold": [(880, 420, .06, .7, 0)],
    "purr": [(118, 132, .95, 1, 24)],
    "giggle": [(1050, 1400, .05, .8, 0), (1000, 1320, .05, .8, 0), (1100, 1500, .05, .9, 0), (1040, 1380, .05, .7, 0), (1180, 1600, .07, .8, 0)],
    "boing": [(190, 430, .2, 1, 19)],
    "whoosh": [(260, 940, .11, .5, 0), (940, 300, .13, .4, 0)],
    "tada": [(523, 523, .08, .8, 0), (659, 659, .08, .8, 0), (784, 784, .08, .9, 0), (1047, 1055, .24, 1, 0)],
    "uhoh": [(440, 415, .13, .9, 0), (330, 294, .2, .9, 0)],
    "yawn": [(420, 700, .25, .6, 0), (700, 230, .5, .6, 0)],
    "wake": [(392, 784, .1, .8, 0), (988, 1175, .09, .8, 0)],
    "ask": [(660, 660, .08, .9, 0), (990, 1000, .13, .9, 0)],
    "eep": [(1300, 1900, .08, .7, 0)],
    "kiss": [(700, 1900, .055, .7, 0), (2100, 900, .045, .6, 0)],
    "coo": [(500, 640, .12, .8, 0), (640, 590, .2, .9, 7)],
}
RATE, LOUD = 22050, 0.16


def tone(name: str) -> bytes:
    """16-bit mono samples: a soft bell without clicks at the ends."""
    out, phase = [], 0.0
    for f0, f1, sec, vol, wob in SOUNDS[name]:
        n = int(RATE * sec)
        for i in range(n):
            t = i / n
            phase += 2 * math.pi * (f0 + (f1 - f0) * t) / RATE
            body = math.sin(phase) + 0.28 * math.sin(2 * phase) + 0.1 * math.sin(3 * phase)
            env = min(1.0, i / (RATE * .006), (n - i) / (RATE * .02)) * (1 - 0.45 * t)
            if wob:
                env *= 0.62 + 0.38 * math.sin(2 * math.pi * wob * i / RATE)
            out.append(int(32767 * LOUD * vol * env * body / 1.38))
    return struct.pack(f"<{len(out)}h", *out)


class Chirps:
    def __init__(self, on: bool = True, folder: str | None = None) -> None:
        self.on, self.dir, self.own, self.proc = on, folder, folder is None, None

    def path(self, name: str) -> str:
        if self.dir is None:
            self.dir = tempfile.mkdtemp(prefix="bucs-chirps-")
        p = Path(self.dir) / f"{name}.wav"
        if not p.exists():
            with wave.open(str(p), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(tone(name))
        return str(p)

    def may(self, view: dict) -> bool:
        """Never into the operator's sentence, and never when the sound is off."""
        return self.on and not view.get("muted") and view.get("voice") not in ("listening", "waiting", "processing", "speaking")

    def play(self, name: str, view: dict) -> bool:
        if name not in SOUNDS or not self.may(view):
            return False
        try:
            if os.name == "nt":
                import winsound
                winsound.PlaySound(self.path(name), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            else:
                exe = "afplay" if sys.platform == "darwin" else next((x for x in ("paplay", "aplay") if shutil.which(x)), None)
                if exe is None:
                    return False
                if self.proc is not None and self.proc.poll() is None:
                    self.proc.terminate()                # the new sound takes over, as on Windows
                self.proc = subprocess.Popen([exe, self.path(name)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            return False                                 # no sound card, or it is taken: a face without a sound

    def end(self) -> None:
        if self.own and self.dir:
            shutil.rmtree(self.dir, ignore_errors=True)
