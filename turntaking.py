"""TURN-TAKING · who has the floor (v9.19). Pure logic, no audio device, so it is testable.

Field data behind it: BUCS's own voice reaches the laptop mic at ~410 RMS (p95), and the old
interruption bar was a fixed 900 RMS that ordinary speech never reached, so BUCS kept talking
over the operator. A 0.7 s pause also ended every request, so one thought became two commands.
"""

from __future__ import annotations

import re


class BargeDetector:
    """Is someone speaking over BUCS? Learns how loud BUCS's own voice is in this room and fires on
    ~0.2 s that stands clearly above it. A wrong guess is cheap (speech resumes) and makes it stricter."""

    WARMUP = 6                                    # frames (50 ms) of each reply spent learning the echo

    def __init__(self) -> None:
        self.ref = 0.0
        self.margin = 1.4
        self.n = 0
        self.hits: list[bool] = []

    def start(self) -> None:
        self.n, self.hits = 0, []
        self.ref *= 0.7

    def bar(self, noise: float) -> float:
        return max(150.0, noise * 5, self.ref * self.margin)

    def feed(self, rms: float, noise: float) -> bool:
        self.n += 1
        if self.n <= self.WARMUP:
            self.ref = max(self.ref, rms)
            return False
        over = rms > self.bar(noise)
        self.hits = (self.hits + [over])[-5:]
        if not over:                              # our own voice: follow its peaks, forget slowly
            self.ref = max(rms, self.ref * 0.985)
        if sum(self.hits) >= 4:
            self.hits = []
            return True
        return False

    def verdict(self, real: bool) -> None:
        self.margin = max(1.3, self.margin - 0.1) if real else min(2.6, self.margin + 0.2)


def _words(t: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", (t or "").lower())


def is_echo(heard: str, spoken: list[str], barge: bool = False) -> bool:
    """Did the mic hear BUCS itself? True when most heard words come, in order, from what it just said."""
    h = _words(heard)
    if not h:
        return True
    for s in spoken:
        w = _words(s)
        if len(h) == 1:
            if barge and h[0] in w:
                return True
            continue
        i = hit = 0
        for x in h:                               # in-order match, tolerant of misheard words
            try:
                i = w.index(x, i) + 1
                hit += 1
            except ValueError:
                pass
        if hit / len(h) >= 0.7:
            return True
    return False


_OPEN_END = re.compile(
    r"(?:\b(?:and|or|but|so|because|then|to|the|a|an|my|your|of|in|on|at|for|with|from|about|if|when|that|which|is|are|"
    r"called|named|saying|like|um+|uh+|er+|also|plus|please open|i want|i need|can you|could you|let me|tell me about)|[,:…-]|\.\.\.)\W*$", re.I)
# a question or a phrasal verb may well end in "like", "for", "on" ("what's the weather like", "turn the lights on")
_WHOLE = re.compile(r"^(?:(?:hey|ok|okay|so|and|jarvis|please|can you|could you)[, ]+)*(?:"
                    r"(?:what|who|where|when|why|how|which)(?:'s|'re)?\b.+\b(?:for|about|like|from|with|on|in|of|at|to|is|are)|"
                    r"(?:turn|switch|put|log|sign|zoom|come|go|carry|move|hold|bring)\b.*\b(?:on|in))\W*$", re.I)


def unfinished(text: str) -> bool:
    """The words stop where a sentence can't: the operator is still thinking."""
    t = (text or "").strip()
    return bool(t and not _WHOLE.match(t.strip(" .")) and _OPEN_END.search(t.rstrip(" .") if not t.endswith("...") else t))


def join(a: str, b: str) -> str:
    a = re.sub(r"[\s.…,-]+$", "", a or "")
    b = (b or "").strip()
    return f"{a} {b[:1].lower() + b[1:] if b[1:2].islower() and not b.startswith('I ') else b}".strip()
