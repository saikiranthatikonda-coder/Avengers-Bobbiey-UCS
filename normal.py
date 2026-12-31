"""PERSONAL NORMAL (v11) · what is usual for YOU at this hour of this weekday, and whether now is different.

Off until the commander switches it on. Then BUCS notes one figure an hour per metric (the middle value of that hour) in .update/normal.db, for 120 days.
It never leaves this computer and one click deletes all of it.

Usual = the median of the same part of the day on the same weekday; until there are enough of those, of the same part of the day on workdays or on weekends.
Different = the robust score M = 0.6745 · (now - median) / MAD beyond 3.5 (Iglewicz and Hoaglin, NIST handbook,
https://www.itl.nist.gov/div898/handbook/eda/section3/eda35h.htm). MAD is the middle distance from the median, so one wild evening does not change what is usual.
A floor under the MAD keeps a line that never moves from calling every small step unusual. No figure is judged before MIN_DAYS different days.

Other parts of BUCS add their own figures with note(state, "steps", 5120, "Steps", "", per="day"); a figure per day has to be finished (yesterday's steps,
last night's resting pulse), because half a day never looks like a whole one. Health figures carry health=True: the page then says
that this is no medical advice.

What it can't do: say why something is different, or whether different is bad. In the first weeks it only learns."""

from __future__ import annotations

import asyncio
import re
import sqlite3
import statistics
import threading
import time
from pathlib import Path

from atomicio import drop_database, put_aside

DB = Path(__file__).resolve().parent / ".update" / "normal.db"
KEEP_DAYS, MIN_SAME, MIN_DAYS, OUT, MIN_MINUTES = 120, 4, 7, 3.5, 15
PARTS = ("night", "morning", "afternoon", "evening")                                  # 0-6, 6-12, 12-18, 18-24
# key: name, unit, floor under the MAD, does "4 times your usual" make sense
METRICS = {"cpu": ("Processor", "%", 3, False), "mem": ("Memory", "%", 2, False), "disk": ("Disk used", "%", .5, False), "net_down": ("Receiving", " KB/s", 20, True), "net_up": ("Sending", " KB/s", 10, True), "latency": ("Reply time of the internet", " ms", 4, True)}
LIMIT = "It knows what is different, not why, and not whether that is bad. The first weeks are for learning."
HEALTH = "Not medical advice."


def slot(ts: float) -> tuple[int, int]:
    t = time.localtime(ts)
    return t.tm_wday, t.tm_hour // 6


def robust(x: float, usual: list[float], floor: float = 0) -> dict:
    """{median, mad, m, low, high}: the modified z-score of x and the borders where it would pass OUT."""
    med = statistics.median(usual)
    mad = max(statistics.median(abs(v - med) for v in usual), floor, abs(med) * .03, 1e-9)
    width = OUT * mad / .6745
    return {"median": med, "mad": mad, "m": .6745 * (x - med) / mad, "low": med - width, "high": med + width}


def when(kind: str, wday: int, part: int) -> str:
    day = time.strftime("%A", (2024, 1, 1 + wday, 0, 0, 0, wday, 1, 0))
    if kind == "same":
        return f"your usual {day} {PARTS[part]}"
    return f"your usual {PARTS[part]} on {'weekends' if wday > 4 else 'workdays'}" if kind == "like" else "your usual day"


def judge(now_v: float, rows: list[tuple[float, float]], ts: float, floor: float = 0, per: str = "hour") -> dict:
    """rows: [(when, value)] of the past, without today. → what is usual and whether now_v is different, or how many days are still missing."""
    wday, part = slot(ts)
    today = time.strftime("%Y-%m-%d", time.localtime(ts))
    day = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))                              # noqa: E731
    rows = [(t, v) for t, v in rows if day(t) != today]
    tries = [("all", rows, 14)] if per == "day" else [("same", [r for r in rows if slot(r[0]) == (wday, part)], MIN_SAME), ("like", [r for r in rows if slot(r[0])[1] == part and (slot(r[0])[0] > 4) == (wday > 4)], MIN_DAYS)]
    for kind, rs, least in tries:
        n = len({day(t) for t, _ in rs})
        if n >= least:
            r = robust(now_v, [v for _, v in rs], floor)
            return {"known": True, "days": n, "against": when(kind, wday, part), "odd": abs(r["m"]) > OUT, "side": "high" if r["m"] > 0 else "low", **{k: round(v, 3) for k, v in r.items()}}
    n = len({day(t) for t, _ in tries[-1][1]})
    return {"known": False, "days": n, "needs": tries[-1][2] - n}


def figure(v: float, unit: str) -> str:
    return f"{v:,.0f}{unit}" if abs(v) >= 20 or v == int(v) else f"{v:.1f}{unit}"


def sentence(name: str, unit: str, v: float, j: dict, times: bool) -> str:
    if not j["known"]:
        return f"Still learning: {j['days']} of {j['days'] + j['needs']} days."
    if not j["odd"]:
        if j["median"] > 0 and not .67 <= v / j["median"] <= 1.5:                              # inside the usual, yet far from its middle: "around 43" would contradict the 4 beside it
            return f"Within the range of {j['against']}: {figure(max(0, j['low']), unit)} to {figure(j['high'], unit)}."
        return f"Like {j['against']}: around {figure(j['median'], unit)}."
    if times and j["median"] > 0 and v / j["median"] >= 1.5:
        return f"{v / j['median']:.1f} times {j['against']} ({figure(j['median'], unit)})."
    return f"{figure(abs(v - j['median']), ' points' if unit == '%' else unit)} {'above' if j['side'] == 'high' else 'below'} {j['against']} ({figure(j['median'], unit)})."


class Normal:
    def __init__(self, state: dict | None = None, db: Path = DB, now=time.time, read=None) -> None:
        self.state, self.path, self.now, self._read = state if state is not None else {}, Path(db), now, read
        self.lock = threading.Lock()
        self.conn: sqlite3.Connection | None = None
        self.hour, self.bag, self.latest, self.kinds = 0, {}, {}, {}
        self._cache: tuple[float, dict] | None = None
        self.why = ""
        if self.path.exists():
            try:
                self._open()
            except sqlite3.DatabaseError as e:
                if type(e) is not sqlite3.DatabaseError:                    # only locked: not broken
                    raise
                self.aside()                                                # and the powers beside it go on

    def aside(self) -> None:
        """The damaged file is put aside; a new one starts when the operator switches it on."""
        with self.lock:
            if self.conn is not None:
                self.conn.close()
            self.conn, self.kinds, self.bag, self.latest, self._cache = None, {}, {}, {}, None
            put_aside(self.path)
            self.why = "its file was damaged and was put aside, so it starts anew when you switch it on"

    def _open(self) -> sqlite3.Connection:
        if self.conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            c = sqlite3.connect(str(self.path), check_same_thread=False)
            try:
                c.executescript("""PRAGMA journal_mode=WAL; PRAGMA secure_delete=ON;
                CREATE TABLE IF NOT EXISTS v (k TEXT, ts INTEGER, x REAL, PRIMARY KEY (k, ts)) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS kind (k TEXT PRIMARY KEY, name TEXT, unit TEXT, floor REAL, per TEXT, health INTEGER);
                CREATE TABLE IF NOT EXISTS conf (k TEXT PRIMARY KEY, x TEXT);""")
                self.kinds = {r[0]: {"name": r[1], "unit": r[2], "floor": r[3], "per": r[4], "health": bool(r[5])} for r in c.execute("SELECT * FROM kind")}
            except sqlite3.Error:
                c.close()                                                   # lets go of the file
                raise
            self.conn = c
        return self.conn

    # ── on, off, gone ──
    @property
    def on(self) -> bool:
        if self.conn is None:
            return False
        with self.lock:
            r = self.conn.execute("SELECT x FROM conf WHERE k='on'").fetchone()
        return bool(r and r[0] == "1")

    def switch(self, on: bool) -> dict:
        self._cache = None
        if not on and self.conn is None:
            return {"ok": True, "on": False}
        with self.lock:
            self._open().execute("INSERT OR REPLACE INTO conf VALUES ('on', ?)", ("1" if on else "0",))
            self.conn.commit()
        self.bag, self.latest = {}, {}
        return {"ok": True, "on": on}

    def forget(self, key: str = "") -> dict:
        """Delete one metric, or everything and switch off."""
        self._cache = None
        with self.lock:
            if self.conn is None:
                if not key:
                    drop_database(self.path)
                    self.why = ""
                return {"ok": True, "gone": 0}
            try:
                n = self.conn.execute("SELECT COUNT(*) FROM v" + (" WHERE k=?" if key else ""), (key,) if key else ()).fetchone()[0]
            except sqlite3.DatabaseError:
                if key:
                    raise
                n = 0                                                       # a damaged file can't be counted, but it can be deleted
            if key:
                self.conn.execute("DELETE FROM v WHERE k=?", (key,))
                self.conn.execute("DELETE FROM kind WHERE k=?", (key,))
                self.kinds.pop(key, None)
                self.conn.commit()
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()      # or it stays readable in normal.db-wal
            else:
                self.conn.close()
                self.conn, self.kinds, self.bag, self.latest = None, {}, {}, {}
                drop_database(self.path)
                self.why = ""
        return {"ok": True, "gone": n}

    # ── noting ──
    def put(self, key: str, value: float, ts: float | None = None, per: str = "hour") -> None:
        ts = ts or self.now()
        if per == "day":
            t = time.localtime(ts)
            at = int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 12, 0, 0, 0, 0, -1)))
        else:
            at = int(ts // 3600) * 3600
        with self.lock:
            if self.conn is not None:
                self.conn.execute("INSERT OR REPLACE INTO v VALUES (?,?,?)", (key, at, float(value)))
                self.conn.commit()

    def add(self, key: str, value, name: str = "", unit: str = "", floor: float = 0, per: str = "day", health: bool = False, ts: float | None = None) -> bool:
        """A figure from another part of BUCS. Kept only while the commander has this section on."""
        if not self.on or not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", key or "") or isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            return False
        if key not in METRICS and key not in self.kinds:
            with self.lock:
                self.conn.execute("INSERT OR REPLACE INTO kind VALUES (?,?,?,?,?,?)", (key, name[:40] or key, unit[:12], float(floor), "day" if per == "day" else "hour", int(health)))
                self.conn.commit()
            self.kinds[key] = {"name": name[:40] or key, "unit": unit[:12], "floor": float(floor), "per": "day" if per == "day" else "hour", "health": health}
        self.put(key, value, ts, per)
        self.latest[key] = (ts or self.now(), float(value))
        self._cache = None
        return True

    def read(self) -> dict:
        """What this PC measures right now. A source that is silent is left out."""
        if self._read is not None:
            return self._read()
        out = {}
        m = getattr(self.state.get("sysmon"), "latest", None) or {}
        out.update({k: m[k] for k in ("cpu", "mem", "disk", "net_down", "net_up") if isinstance(m.get(k), (int, float))})
        lat = getattr(self.state.get("net"), "last_latency_ms", None)
        if isinstance(lat, (int, float)) and lat > 0:
            out["latency"] = lat
        return out

    def tick(self) -> None:
        """Once a minute: collect; at the turn of the hour, write the middle value of that hour."""
        if not self.on:
            return
        now, hour = self.now(), int(self.now() // 3600)
        if hour != self.hour:
            for k, vs in self.bag.items():
                if len(vs) >= MIN_MINUTES:
                    self.put(k, statistics.median(vs), self.hour * 3600)
            self.bag, self.hour = {}, hour
            with self.lock:
                self.conn.execute("DELETE FROM v WHERE ts < ?", (now - KEEP_DAYS * 86400,))
                self.conn.commit()
        for k, v in self.read().items():
            self.bag.setdefault(k, []).append(float(v))
            before = self.latest.get(k, ())
            tail = ((before[2] if len(before) > 2 else []) + [float(v)])[-5:]
            self.latest[k] = (now, statistics.median(tail), tail)                      # five minutes, so one blip is not "now"

    # ── reading ──
    def look(self) -> dict:
        now = self.now()
        if self._cache and 0 <= now - self._cache[0] < 20:
            return self._cache[1]
        if not self.on:
            return {"ok": True, "on": False, "rows": [], "odd": 0, "kept": self.conn is not None or any(self.path.parent.glob(self.path.name + ".broken*")), "say": "PERSONAL NORMAL is switched off, so nothing is recorded. Switch it on in EXTRAORDINARY INTELLIGENCE." + (f" {self.why[0].upper()}{self.why[1:]}." if self.why else ""), "why": self.why, "limit": LIMIT}
        with self.lock:
            past: dict[str, list] = {}
            for k, ts, x in self.conn.execute("SELECT k, ts, x FROM v ORDER BY ts"):
                past.setdefault(k, []).append((ts, x))
        rows = []
        for k in dict.fromkeys([*METRICS, *self.kinds, *past]):
            kind = self.kinds.get(k) or ({"name": METRICS[k][0], "unit": METRICS[k][1], "floor": METRICS[k][2], "per": "hour", "health": False} if k in METRICS else None)
            cur = self.latest.get(k)
            if kind is None or cur is None or now - cur[0] > (172800 if kind["per"] == "day" else 600):
                continue
            j = judge(cur[1], past.get(k, []), now, kind["floor"], kind["per"])
            rows.append({"key": k, "name": kind["name"], "unit": kind["unit"], "now": round(cur[1], 2), "at": cur[0], "text": sentence(kind["name"], kind["unit"], cur[1], j, k in METRICS and METRICS[k][3]) + (f" {HEALTH}" if kind["health"] else ""), "health": kind["health"], **j,
                         "trail": [round(x, 2) for t, x in past.get(k, []) if t > now - 7 * 86400][-168:]})
        rows.sort(key=lambda r: (not r.get("odd"), not r["known"]))
        odd, known = [r for r in rows if r.get("odd")], [r for r in rows if r["known"]]
        say = (f"{odd[0]['name']}: {odd[0]['text']}" + (f" {plain_many(len(odd) - 1)} different too." if len(odd) > 1 else "")) if odd else "All as usual for this time." if known else \
              f"Still learning what is usual: {min((r['days'] for r in rows), default=0)} of {MIN_DAYS} days." if rows else "Nothing measured yet. The first figures come within a minute."
        out = {"ok": True, "on": True, "kept": True, "rows": rows, "odd": len(odd), "say": say, "at": now, "days": max((len({t // 86400 for t, _ in v}) for v in past.values()), default=0), "limit": LIMIT, "keep_days": KEEP_DAYS}
        self._cache = (now, out)
        return out

    async def loop(self) -> None:
        await asyncio.sleep(20)
        while True:
            if self.conn is not None:
                try:
                    await asyncio.to_thread(self.tick)
                except Exception as e:
                    print(f"[normal] {type(e).__name__}")
            await asyncio.sleep(60)


def plain_many(n: int) -> str:
    return "1 more figure is" if n == 1 else f"{n} more figures are"


def get(state: dict) -> Normal:
    if state.get("normal") is None:
        state["normal"] = Normal(state)
    return state["normal"]


def note(state: dict, key: str, value, name: str = "", unit: str = "", **kw) -> bool:
    """For other parts of BUCS: note(state, "resting_pulse", 58, "Resting pulse", " bpm", floor=2, health=True). False while the section is off."""
    try:
        return get(state).add(key, value, name, unit, **kw)
    except Exception:
        return False
