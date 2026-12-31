"""ADSB GATE (v11): one daily allowance for everybody in BUCS who asks adsb.lol.

adsb.lol allows 500 requests a day for one internet address without a key, 1,000 with a free "adhoc" key and 7,200 for people who feed the network. The day is a
fixed 24-hour bucket on the Unix epoch. Over it comes 429 with Retry-After. A key goes into the header x-api-key. Data: ODbL 1.0.
Source: https://www.adsb.lol/docs/open-data/api/ (updated 2026-12-04, read 2026-12-30).

The radar, the military picture (osint.py), MY TRIPS and nobody else ask through `ask()`. The gate
  counts      every request of this epoch day, also over a restart (.update/adsb_gate.json);
  shares      the military picture keeps what it needs for the rest of the day, trips have a small share, the radar gets what is left;
  paces       the radar looks every 8 seconds while there is plenty, then more and more slowly, and is told when the next look is allowed;
  obeys       429 and Retry-After for all of them at once.
The count covers BUCS on this PC. Another program behind the same internet address uses the same allowance: then adsb.lol refuses earlier, and the page says so.

  GET  /api/adsb        what is left, who used it, when the next look is
  POST /api/adsb/key    {"key": "…", "plan": "adhoc"} · {"key": ""} takes it away. Commander at this PC. The key is never shown again.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import threading
import time
from email.utils import parsedate_to_datetime
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from atomicio import atomic_write_text

HERE = Path(__file__).resolve().parent
STORE = HERE / ".update" / "adsb_gate.json"
KEY_STORE = HERE / ".update" / "adsb_key.json"
DOCS = "https://www.adsb.lol/docs/open-data/api/"
HOST = "https://api.adsb.lol/"
DAY = 86400
PLANS = {"none": 500, "anonymous": 500, "adhoc": 1000, "feeder": 7200}      # requests a day, from DOCS
WHO = {"radar": "Surroundings Radar", "mil": "Military picture", "trips": "My Trips"}
MIL_IDLE, MIL_LOOKED = 600.0, 300.0      # s between two looks at the military picture with 500 a day: nobody looks / somebody does
MIL_LEAST = 60.0
TRIPS_PART = 0.12                        # of the day's allowance, kept only on days with a flight
RADAR_STEPS = ((0.8, 8.0), (0.6, 15.0), (0.3, 30.0), (0.1, 60.0))      # more than this part of the radar's share left → seconds between looks
BACKOFF = 60.0                           # after a 429 that names no time: doubled each time, one hour at most


class Wait(RuntimeError):
    """Not now. `until` says when; the text is for people."""
    def __init__(self, text: str, until: float):
        super().__init__(text)
        self.until = until


def retry_after(value, now: float) -> float | None:
    """Seconds from a Retry-After header: a number or a date (RFC 9110, 10.2.3)."""
    s = str(value or "").strip()
    if re.fullmatch(r"\d{1,7}(?:\.\d+)?", s):
        return min(float(s), DAY)
    try:
        return max(0.0, min(parsedate_to_datetime(s).timestamp() - now, DAY)) if s else None
    except (TypeError, ValueError, IndexError):
        return None


def hhmm(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


class AdsbGate:
    def __init__(self, store: Path | None = STORE, key_store: Path | None = KEY_STORE, now=time.time):
        self.store, self.key_store, self.now = store, key_store, now
        self.day, self.by, self.last, self.refused = int(now() // DAY), {}, {}, 0
        self.wait_until = 0.0
        self.strikes = 0
        self.fails: dict[str, int] = {}                             # answers lost in a row, per user of the gate
        self.key_refused = False
        self._key, self.plan = "", "none"
        self._disk = threading.Lock()
        self._load()

    # ── kept over a restart ──
    def _load(self) -> None:
        def read(p):
            try:
                d = json.loads(p.read_text(encoding="utf-8")) if p else {}
            except (OSError, ValueError):
                d = {}
            return d if isinstance(d, dict) else {}
        t, k, d = self.now(), read(self.key_store), read(self.store)
        if isinstance(k.get("key"), str) and k["key"]:
            self._key, self.plan = k["key"], k.get("plan") if k.get("plan") in PLANS else "anonymous"
        if d.get("day") == self.day and isinstance(d.get("by"), dict):
            self.by = {w: int(n) for w, n in d["by"].items() if w in WHO and isinstance(n, (int, float)) and n >= 0}
            self.refused = int(d.get("refused") or 0)
        if isinstance(d.get("wait_until"), (int, float)) and d["wait_until"] <= t + DAY:      # a clock that was wrong must not lock it for years
            self.wait_until = float(d["wait_until"])
        if isinstance(d.get("last"), dict):
            self.last = {w: float(v) for w, v in d["last"].items() if w in WHO and isinstance(v, (int, float)) and v <= t}

    def _write(self) -> None:
        if self.store is None:
            return
        with self._disk:
            try:
                self.store.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_text(self.store, json.dumps({"day": self.day, "by": dict(self.by), "refused": self.refused, "wait_until": self.wait_until, "last": dict(self.last)}))
            except OSError:
                pass

    def set_key(self, key: str, plan: str = "anonymous") -> None:
        self._key, self.plan = key, (plan if plan in PLANS and plan != "none" else "anonymous") if key else "none"
        self.key_refused, self.wait_until, self.strikes = False, 0.0, 0      # another key, another allowance
        if self.key_store is not None:
            self.key_store.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.key_store, json.dumps({"key": key, "plan": self.plan, "set_at": int(self.now())}) if key else "{}")

    @property
    def has_key(self) -> bool:
        return bool(self._key)

    # ── counting ──
    def _roll(self) -> float:
        t = self.now()
        if int(t // DAY) != self.day:
            self.day, self.by, self.refused = int(t // DAY), {}, 0
        return t

    @property
    def limit(self) -> int:
        return PLANS["none"] if self.key_refused else PLANS[self.plan]

    def used(self) -> int:
        self._roll()
        return sum(self.by.values())

    def left(self) -> int:
        return max(0, self.limit - self.used())

    def resets_at(self) -> float:
        return (int(self._roll() // DAY) + 1) * DAY

    # ── pacing ──
    def mil_every(self, looked: bool = False) -> float:
        return max(MIL_LEAST, (MIL_LOOKED if looked else MIL_IDLE) * PLANS["none"] / self.limit)

    def trips_share(self) -> int:
        return round(self.limit * TRIPS_PART)

    def radar_left(self) -> float:
        """What the radar may use of the rest: without what the military picture needs until the day ends, and without the trips on a day with a flight."""
        rest = self.resets_at() - self.now()
        trips = max(0, self.trips_share() - self.by["trips"]) * rest / DAY if self.by.get("trips") else 0
        return self.left() - math.ceil(rest / self.mil_every()) - trips

    def interval(self, who: str, looked: bool = False) -> float:
        if who == "mil":
            return self.mil_every(looked)
        if who == "trips":
            return 0.0                                              # trips.py plans its own looks
        rest, mine = self.resets_at() - self.now(), self.radar_left()
        if mine < 1:
            return max(900.0, rest / max(1, self.left()))
        part = mine / max(1.0, self.limit - DAY / self.mil_every())
        even = rest / mine                                          # spread over the rest of the day
        return next((min(s, max(RADAR_STEPS[0][1], even)) for p, s in RADAR_STEPS if part > p), max(60.0, even))

    def next_at(self, who: str, looked: bool = False) -> float:
        t = self._roll()
        if self.wait_until > t:
            return self.wait_until
        if self.left() <= 0 or who == "trips" and self.by.get("trips", 0) >= self.trips_share():
            return self.resets_at()
        return self.last[who] + self.interval(who, looked) if who in self.last else t

    def due(self, who: str, looked: bool = False) -> bool:
        at = self.next_at(who, looked)                              # first: it may answer "now", and a clock read before that is already behind it
        return self.now() >= at

    def why(self, who: str = "radar", looked: bool = False) -> str:
        at, t = self.next_at(who, looked), self._roll()
        if self.wait_until > t:
            return f"adsb.lol asks to wait until {hhmm(self.wait_until)}"
        if self.left() <= 0:
            return f"today's {self.limit} requests to adsb.lol are used, the next ones come at {hhmm(at)}"
        return f"saving requests to adsb.lol, next look at {hhmm(at)}" if at > t else "ready"

    # ── asking ──
    async def ask(self, who: str, url: str, go, looked: bool = False) -> tuple[int, object]:
        """go(headers) → (status, body) or (status, body, answer headers). Raises Wait when it is not this one's turn."""
        if who not in WHO or not url.startswith(HOST):
            raise ValueError("the gate is for adsb.lol only")
        t = self._roll()
        if not self.due(who, looked):
            raise Wait(self.why(who, looked), self.next_at(who, looked))
        self.last[who] = t
        self.by[who] = self.by.get(who, 0) + 1                      # counted before it goes out: a request that breaks off was sent, too
        sent = bool(self._key) and not self.key_refused
        try:
            ans = await go({"x-api-key": self._key} if sent else {})
            code, body, head = (*ans, {})[:3]
            t = self.now()
            if code == 429:
                self.refused += 1
                self.strikes += 1
                w = retry_after({str(k).lower(): v for k, v in dict(head or {}).items()}.get("retry-after"), t)
                self.wait_until = t + (w if w else min(3600.0, BACKOFF * 2 ** (self.strikes - 1)))
                raise Wait(self.why(who, looked), self.wait_until)
            if code in (401, 403) and sent:
                self.key_refused = True                             # go on without it, and say it
            elif code == 200:
                self.strikes = 0
                self.fails.pop(who, None)
            if code != 200:
                self._sooner(who, looked)
            return code, body
        except Wait:
            raise
        except Exception:
            self._sooner(who, looked)
            raise
        finally:
            await asyncio.to_thread(self._write)

    def _sooner(self, who: str, looked: bool) -> None:
        """No answer: the next try comes in a minute, not after a whole interval. Still none: 2, 4, 8 minutes, or a silent adsb.lol eats the day's allowance."""
        n = self.fails[who] = min(self.fails.get(who, 0) + 1, 12)
        self.last[who] -= max(0.0, self.interval(who, looked) - 60 * 2 ** (n - 1))

    # ── telling ──
    def snapshot(self) -> dict:
        t, left = self._roll(), self.left()
        return {"limit": self.limit, "used": self.used(), "left": left, "resets_at": self.resets_at(), "by": [{"who": n, "n": self.by.get(k, 0)} for k, n in WHO.items()],
                "wait_until": self.wait_until if self.wait_until > t else None, "refused": self.refused, "key": self.has_key, "plan": self.plan, "key_refused": self.key_refused,
                "radar_every_s": round(self.interval("radar")), "radar_next": self.next_at("radar"), "mil_every_s": round(self.mil_every()), "mil_next": self.next_at("mil"),
                "line": self.line(), "generated": t, "source": "counted by BUCS on this PC", "url": DOCS}

    def line(self) -> str:
        if self.wait_until > self._roll():
            return f"adsb.lol asks to wait until {hhmm(self.wait_until)}"
        return f"{self.left():,} of {self.limit:,} requests left until {hhmm(self.resets_at())}"


async def fetch(url: str, headers: dict, agent: str, timeout: float = 20.0) -> tuple[int, object, dict]:
    """The one real call. No redirects: the key goes to adsb.lol and nowhere else."""
    import httpx
    async with httpx.AsyncClient(timeout=timeout, headers={"User-Agent": agent, **headers}, follow_redirects=False) as c:
        r = await c.get(url)
        return r.status_code, (r.json() if "json" in r.headers.get("content-type", "") else r.text), dict(r.headers)


def of(state: dict | None, test: bool = False, now=time.time) -> AdsbGate:
    """The one gate of this BUCS. test: somebody brought their own fetch, so nothing is read from or written to this PC."""
    st = state if state is not None else {}
    if "adsb" not in st:
        st["adsb"] = AdsbGate(None, None, now) if test else AdsbGate(now=now)
    return st["adsb"]


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/adsb")
    async def adsb_get():
        return of(ctx["state"]).snapshot()

    @r.post("/api/adsb/key")
    async def adsb_key(request: Request):
        if not ctx["commander"]() or not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "Only the commander at this PC can set the adsb.lol key."}, status_code=403)
        try:
            b = await request.json()
        except Exception:
            b = {}
        if not isinstance(b, dict) or not isinstance(b.get("key"), str):      # only an empty text takes the key away, never a broken request
            return JSONResponse({"ok": False, "error": "Send the key as text."}, status_code=400)
        key, plan = str(b.get("key") or "").strip(), str(b.get("plan") or "anonymous")
        if key and not re.fullmatch(r"[A-Za-z0-9_\-.]{8,200}", key):
            return JSONResponse({"ok": False, "error": "That does not look like an adsb.lol key."}, status_code=400)
        g = of(ctx["state"])
        await asyncio.to_thread(g.set_key, key, plan)
        try:
            await ctx["audit"]("adsb.key", "set" if key else "removed")
        except Exception:
            pass
        return {"ok": True, **g.snapshot()}

    return r
