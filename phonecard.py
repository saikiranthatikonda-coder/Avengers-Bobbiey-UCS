"""The phones of the operator as living cards (v10.7): battery, network, listening now or not, and RING.

Everything is in memory: what a phone told last, and the one ring that is wanted. The live line carries only "a ring is wanted, number n";
the phone then asks GET /api/mobile whether n is still wanted, so an old message can never make a phone ring later.
"""
from __future__ import annotations

import time

WANT_SEC, MOST = 45, 6
STATES = ("ringing", "found", "blocked")


class Cards:
    def __init__(self, now=time.time) -> None:
        self.now, self.beats, self.lines, self.ring, self.times = now, {}, {}, None, []
        self.n = int(now())                                         # a phone ignores numbers it knows, also after BUCS was started again: so they go on with the clock

    # ── who listens now ──
    def line(self, pid: str, on: bool) -> bool:
        """A live line of this phone opened or closed. True when that changed what the card says."""
        before = self.lines.get(pid, 0)
        self.lines[pid] = max(0, before + (1 if on else -1))
        return (before > 0) != (self.lines[pid] > 0)

    def live(self, pid: str) -> bool:
        return self.lines.get(pid, 0) > 0

    def beat(self, pid: str, battery, charging, net: str, ring, app: str, disk=None, mem=None) -> None:
        b = int(battery) if isinstance(battery, (int, float)) and 0 <= battery <= 100 else None
        pct = lambda v: int(v) if isinstance(v, (int, float)) and 0 <= v <= 100 else None      # noqa: E731
        self.beats[pid] = {"disk": pct(disk), "mem": pct(mem), "battery": b, "charging": bool(charging), "net": str(net)[:16], "ring": bool(ring), "app": str(app)[:12], "ts": self.now()}

    def card(self, pid: str) -> dict:
        b, r = self.beats.get(pid), self.wanted(pid) or self.ring
        out = {"live": self.live(pid), "battery": None, "charging": False, "net": "", "heard_s": None, "may_ring": None, "app": "", "ring": "", "disk": None, "mem": None}
        if b:
            out.update(battery=b["battery"], charging=b["charging"], net=b["net"], heard_s=round(self.now() - b["ts"]), may_ring=b["ring"], app=b["app"], disk=b["disk"], mem=b["mem"])
        if r and r["id"] == pid and self.now() - r["ts"] < 120:
            out["ring"] = r["state"]
        return out

    # ── ringing ──
    def wanted(self, pid: str) -> dict | None:
        """The ring this phone should do now. Nobody answered in time: it is over."""
        r = self.ring
        if r and r["state"] in ("asked", "ringing") and self.now() - r["ts"] > WANT_SEC:
            r["state"] = "silent"
        return r if r and r["id"] == pid and r["state"] in ("asked", "ringing") else None

    def start(self, pid: str) -> dict:
        now = self.now()
        self.times = [t for t in self.times if now - t < 60]
        if not self.live(pid):
            return {"ok": False, "error": "This phone is not listening now. Open BUCS on it, or switch on “Stay connected” there (LINK)."}
        b = self.beats.get(pid)
        if b is None or not b["ring"]:
            return {"ok": False, "error": "On this phone, “My PC may ring this phone” is switched off, or its app is older than 10.7."}
        if len(self.times) >= MOST:
            return {"ok": False, "error": "It rang often enough for one minute. Try again in a moment."}
        self.times.append(now)
        self.n += 1
        self.ring = {"id": pid, "n": self.n, "ts": now, "state": "asked"}
        return {"ok": True, "n": self.n}

    def stop(self, pid: str) -> bool:
        if self.wanted(pid) is None:
            return False
        self.ring["state"] = "stopped"
        return True

    def says(self, pid: str, n: int, state: str) -> bool:
        """The addressed phone tells how it went. "found" also counts a little later: somebody walked to it."""
        r = self.ring
        if state not in STATES or not r or r["id"] != pid or r["n"] != n or self.now() - r["ts"] > 120 or r["state"] in ("found", "stopped", "blocked"):
            return False
        r["state"] = state
        return True
