"""POWER SENSE (v11): what a plug's watts say about the thing that hangs on it.

  cycle     washing machine, dishwasher, dryer    "It has finished": learned from one run of this very machine, never from a fixed number
  turns     fridge, freezer                        its compressor comes and goes; a pause or a run much longer than it ever had is unusual
  hot       iron, heater, cooker, geyser, pump     in use longer than its owner wants
  standby   television, computer, charger          what it draws when nobody uses it
  figures   anything else                          the watts and the kilowatt-hours, nothing more

Readings come from plugs that are already under DEVICES, only for things the owner named here:
  Shelly Gen2  /rpc/Shelly.GetStatus: switch:N.apower (W), aenergy.total (Wh)     https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Switch
  Shelly Gen1  /status: meters[N].power (W), total (watt-minutes)                 https://shelly-api-docs.shelly.cloud/gen1/
  Tasmota      Status 10: StatusSNS.ENERGY.Power (W), Total (kWh)                 https://tasmota.github.io/docs/JSON-Status-Responses/
  Home Assistant   a sensor in W or kW                                            homelink.py, or /api/states/<entity>

When a home washes and irons is private. It stays in .update/powersense.json on this PC and goes when the owner presses FORGET.
A silent plug is "no reading", never 0 W. What happened while nobody could look is said as a span of time, not as a minute."""

from __future__ import annotations

import asyncio
import contextlib
import json
import statistics
import time
from collections import deque
from pathlib import Path

import devicesafe
import plain
from atomicio import atomic_write_text
from devdrive import Trouble

STORE = Path(__file__).resolve().parent / ".update" / "powersense.json"
KINDS = {"cycle": "tells you when it has finished", "turns": "tells you when it does not cool as usual", "hot": "tells you when it is in use too long", "standby": "shows what it draws when nobody uses it",
         "figures": "shows what it draws"}
BY_LOAD = {"washer": "cycle", "fridge": "turns", "iron": "hot", "heater": "hot", "cooker": "hot", "geyser": "hot", "pump": "hot", "tv": "standby", "audio": "standby", "computer": "standby", "charger": "standby", "ac": "figures"}
LIMIT = {"iron": 20, "cooker": 60, "geyser": 45, "pump": 30, "heater": 120}      # minutes until the first reminder; the owner can change them
HOT_W, STILL = 25.0, 12 * 60        # a heating element or a motor draws far more; a thermostat may pause a hot iron for some minutes, and it is still on
GAP = 150.0                          # seconds without a reading: what happened in between is not known
EVERY, BUSY = 30.0, 12.0
MOST, RUNS, DAYS, MINUTES = 30, 40, 62, 24 * 60


def clock(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


def span(s: float) -> str:
    m = max(0, round(s / 60))
    return plain.many(m, "minute") if m < 60 else f"{m // 60} h {m % 60} min" if m % 60 else plain.many(m // 60, "hour")


def day(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(t))


# ═══ reading a plug ═══
def _num(x) -> float | None:
    try:
        v = float(x)
        return v if v == v and abs(v) < 1e9 else None
    except (TypeError, ValueError):
        return None


def shelly2(j: dict) -> dict[str, dict]:
    out = {}
    for k, v in j.items():
        kind, _, n = k.partition(":")
        if kind in ("switch", "pm1", "light") and isinstance(v, dict) and _num(v.get("apower")) is not None:
            out[n if kind == "switch" else k] = {"w": abs(_num(v["apower"])), "wh": _num((v.get("aenergy") or {}).get("total")), "on": v.get("output")}
    return out


def shelly1(j: dict) -> dict[str, dict]:
    relays, out = j.get("relays") or [], {}
    for i, m in enumerate(j.get("meters") or []):
        if isinstance(m, dict) and _num(m.get("power")) is not None and m.get("is_valid") is not False:
            t = _num(m.get("total"))
            out[str(i)] = {"w": _num(m["power"]), "wh": None if t is None else t / 60, "on": (relays[i] or {}).get("ison") if i < len(relays) else None}
    for i, m in enumerate(j.get("emeters") or []):           # EM and 3EM count in watt-hours
        if isinstance(m, dict) and _num(m.get("power")) is not None and m.get("is_valid") is not False:
            out[f"e{i}"] = {"w": abs(_num(m["power"])), "wh": _num(m.get("total")), "on": None}
    return out


def tasmota(j: dict) -> dict[str, dict]:
    e = (j.get("StatusSNS") or {}).get("ENERGY") or {}
    ws, total = e.get("Power"), _num(e.get("Total")) if not isinstance(e.get("Total"), list) else None
    ws = ws if isinstance(ws, list) else [ws]
    return {str(i + 1): {"w": _num(w), "wh": None if total is None or len(ws) > 1 else total * 1000, "on": None} for i, w in enumerate(ws) if _num(w) is not None}


def ha_watts(state, unit) -> float | None:
    v = _num(state)
    return None if v is None else v * 1000 if str(unit) == "kW" else v if str(unit) == "W" else None


async def look(dev: dict) -> dict[str, dict]:
    """All readings of one plug: {"0": {"w", "wh", "on"}}. For Home Assistant: every sensor in watts, by its name."""
    import devices
    try:
        if dev["kind"] == "shelly":
            gen = await devices._shelly_gen(dev)
            r = await devices._http(dev, "GET", "/rpc/Shelly.GetStatus" if gen >= 2 else "/status", auth=devices._auth(dev, digest=gen >= 2))
            if r.status_code != 200:
                raise Trouble(devicesafe.reason(r.status_code, dev["name"]))
            return (shelly2 if gen >= 2 else shelly1)(r.json())
        if dev["kind"] == "tasmota":
            pw = {"user": dev.get("user") or "admin", "password": dev["password"]} if dev.get("password") else {}
            j = (await devices._http(dev, "GET", "/cm", params={**pw, "cmnd": "Status 10"})).json()
            if "WARNING" in j:
                raise Trouble(f"{dev['name']} wants a password. Add it under DEVICES, EDIT.")
            return tasmota(j)
        if dev["kind"] == "homeassistant":
            import homelink
            h = (homelink.HOMES.get(dev["id"]) or (None,))[0]
            if h is not None and h.connected:
                rows = [(e, s["s"], s["a"]) for e, s in h.states.items() if e.startswith("sensor.")]
            else:
                r = await devices._http(dev, "GET", "/api/states", headers=devices._bearer(dev), timeout=10)
                if r.status_code != 200:
                    raise Trouble(devicesafe.reason(r.status_code, "Home Assistant"))
                rows = [(s.get("entity_id", ""), s.get("state"), s.get("attributes") or {}) for s in r.json() if str(s.get("entity_id", "")).startswith("sensor.")]
            return {e: {"w": w, "wh": None, "on": None, "name": str(a.get("friendly_name") or e)[:60]} for e, s, a in rows if (w := ha_watts(s, a.get("unit_of_measurement"))) is not None}
    except devices.Refused:
        raise Trouble(f"The address of {dev['name']} is not in your own network. Check it under DEVICES.") from None
    return {}


# ═══ learning and noticing ═══   everything below only looks at (time, watts), so that a test can play a whole day in a moment
def learn_run(rec: list, done: float) -> dict:
    """One recorded run → what idle means for this machine and how long it may pause. rec = [(t, w)], done = when its owner said it has finished."""
    w = [x for _, x in rec]
    if len(rec) < 10 or rec[-1][0] - rec[0][0] < 240:
        raise Trouble("That was too short to learn from. Start recording before the machine starts, and press IT IS DONE when it has finished.")
    first = statistics.median(w[:2])
    after = [x for t, x in rec if t >= done]
    idle = min(first, statistics.median(after)) if after else first
    high = sorted(x for x in w if x > idle * 1.6 + 3)
    if len(high) < 5:
        raise Trouble("The power hardly changed during this run. Is the machine really on this plug, and did you start recording before it started?")
    low = high[len(high) // 10]
    line = idle + max(1.0, (low - idle) * 0.4)
    ups = [t for t, x in rec if x > line and t <= done + 60]
    pause = max((b - a for a, b in zip(ups, ups[1:])), default=0)
    step = statistics.median([b[0] - a[0] for a, b in zip(rec, rec[1:])])
    return {"idle": round(idle, 1), "line": round(line, 1), "quiet": round(max(90.0, pause * 1.5 + 2 * step)), "pause": round(pause), "took": round(ups[-1] - ups[0]), "at": done, "began": ups[0], "ended": ups[-1]}


def cycle(a: dict, s: dict, t: float, w: float, wh: float | None) -> list[dict]:
    """A machine that runs and ends. s is its state now: phase idle | run | done."""
    k, out = a.get("learn"), []
    if not k:
        s["phase"] = "unknown"
        return out
    s.setdefault("phase", "idle")
    gap = t - s["seen"] if s.get("seen") else 0
    up, name = w > k["line"], a["name"]
    if s["phase"] in ("idle", "done", "unknown"):
        if up:
            s["ups"] = s.get("ups", 0) + 1
            s.setdefault("rise", t), s.setdefault("rise_wh", wh)
            if s["ups"] >= 2:                                # one spike is somebody opening the door
                old, before = s.get("last"), {**a, "runs": a.get("runs", [])[:-1]}
                if s["phase"] == "done" and old and s["rise"] - old["end"] < 600 + 2 * k["quiet"] and gap < GAP and old["end"] - old["start"] < 0.85 * (usually(before) or 0):
                    # shorter than usual, and it goes on: that was a long pause and not the end. Remember it, and take the word back
                    k["pause"], k["quiet"] = round(s["rise"] - old["end"]), round((s["rise"] - old["end"]) * 1.5 + 60)
                    a["runs"] = [r for r in a.get("runs", []) if r["end"] != old["end"]]
                    s.update(phase="run", since=old["start"], high=t, wh0=old.get("wh0"))
                    out.append({"kind": "still", "text": f"{name} is still running. That was only a long pause, and BUCS knows it now."})
                else:
                    s.update(phase="run", since=s["rise"], high=t, wh0=s["rise_wh"])
                    s.pop("dark", None)
                s.pop("ups"), s.pop("rise"), s.pop("rise_wh")
        else:
            s.pop("ups", None), s.pop("rise", None), s.pop("rise_wh", None)
    else:
        if gap > GAP:
            s["dark"] = [s["seen"], t]                       # nobody looked in this time
        if up:
            pause = t - s["high"]
            if pause > k["pause"] and gap <= GAP:
                k["pause"], k["quiet"] = round(pause), max(k["quiet"], round(pause * 1.5 + 30))
            s["high"] = t
            s.pop("dark", None)
        elif t - s["high"] >= k["quiet"]:
            end, dark = s["high"], s.pop("dark", None)
            used = None if wh is None or s.get("wh0") is None or wh < s["wh0"] else round(wh - s["wh0"])
            run = {"start": round(s["since"]), "end": round(end), "wh": used}
            usual = usually(a)
            a["runs"] = [*a.get("runs", []), run][-RUNS:]
            s.update(phase="done", last={**run, "wh0": s.get("wh0")})
            how = f"It ran {span(end - s['since'])}" + (f" and used {used / 1000:.2f} kWh" if used else "")
            if dark and dark[1] - dark[0] > GAP:
                text = f"{name} has finished, some time between {clock(dark[0])} and {clock(dark[1])}. The plug gave no reading in between."
            elif usual and end - s["since"] < usual * 0.4:
                text = f"{name} has stopped. {how}, much shorter than usual. Have a look at it."
            else:
                text = f"{name} has finished. {how}."
            out.append({"kind": "done", "text": text})
    return out


def usually(a: dict) -> float | None:
    """The usual length of a run in seconds, from its own runs."""
    n = [r["end"] - r["start"] for r in a.get("runs", [])[-9:]]
    return statistics.median(n) if n else (a.get("learn") or {}).get("took")


def turns(a: dict, s: dict, t: float, w: float, on) -> list[dict]:
    """A compressor that comes and goes."""
    out, k = [], a.setdefault("learn", {})
    if on is False:
        if not s.get("told_off"):
            s["told_off"] = True
            out.append({"kind": "unusual", "text": f"The plug of {a['name']} is switched off. Nothing in it is being cooled."})
        return out
    s.pop("told_off", None)
    if s.get("seen") and t - s["seen"] > GAP:
        s.pop("since", None), s.pop("told", None)
    seen = s.setdefault("levels", [])
    seen.append(round(w, 1))
    del seen[:-2000]
    if len(seen) >= 60 and len(seen) % 20 == 0:
        q = sorted(seen)
        lo, hi = q[len(q) // 10], q[len(q) * 9 // 10]
        k.update({"line": round((lo + hi) / 2, 1), "lo": lo, "hi": hi} if hi > lo * 1.6 + 12 else {"line": None})
    line = k.get("line")
    if not line:
        return out
    run = w > line
    if s.get("run") is None or "since" not in s:
        first = s.get("run") is not None
        s.update(run=run, since=t, whole=False)
        if first:
            return out
    if run != s["run"]:
        if s.get("whole"):                                   # began and ended while BUCS looked
            key = "ons" if s["run"] else "offs"
            k[key] = [*k.get(key, []), round(t - s["since"])][-60:]
        s.update(run=run, since=t, whole=True)
        s.pop("told", None)
        return out
    past = k.get("ons" if run else "offs", [])
    if len(past) >= 6 and not s.get("told") and t - s["since"] > 3 * max(past):
        s["told"], took, usual = True, span(t - s["since"]), span(statistics.median(past))
        out.append({"kind": "unusual", "text": f"{a['name']} has been cooling without a pause for {took}; {usual} is usual. That is unusual. Is its door shut?" if run else
                    f"{a['name']} has not started cooling for {took}; {usual} is usual. That is unusual. Have a look whether it is still cold inside."})
    return out


def hot(a: dict, s: dict, t: float, w: float) -> list[dict]:
    """Something that must not be forgotten."""
    if s.get("seen") and t - s["seen"] > GAP and s.get("since"):
        s["dark"] = True
    if w > HOT_W:
        if not s.get("since"):
            s.update(since=t, told=0)
            s.pop("dark", None)
        s["high"] = t
    elif s.get("since") and t - s["high"] > STILL:
        for x in ("since", "told", "high", "dark"):
            s.pop(x, None)
    if not s.get("since"):
        s["phase"] = "idle"
        return []
    s["phase"] = "run"
    limit = float(a.get("limit") or 30) * 60
    if w <= HOT_W or s["told"] >= 3 or t - s["since"] < limit * (1 + s["told"]):
        return []
    s["told"] += 1
    return [{"kind": "long", "text": f"{a['name']} has been in use for {'at least ' if s.get('dark') else ''}{span(t - s['since'])}. Is somebody with it?"}]


def standby(mins) -> dict | None:
    """From a day of minutes: what it draws when nobody uses it. None: not clear, or it has no idle level of its own."""
    w = sorted(x[1] for x in mins)
    if len(w) < 720:
        return None
    lo = w[len(w) // 5]
    hi = w[len(w) * 95 // 100]
    if lo < 0.3 or hi < lo * 2 + 5:
        return None
    idle = [x for x in w if x <= lo * 1.5 + 1]
    level = statistics.median(idle)
    return {"w": round(level, 1), "share": round(len(idle) / len(w), 2), "kwh_year": round(level * len(idle) / len(w) * 8.766, 1)}


# ═══ the sense ═══
class Sense:
    def __init__(self, state: dict, store: Path | None = None, now=time.time, read=look) -> None:
        self.state, self.store, self.now, self.read = state, store or STORE, now, read
        self.things: dict[str, dict] = {}
        self.price: float | None = None
        self.unit = ""
        self.live: dict[str, dict] = {}                      # id → {"w", "wh", "on", "at", "error"}
        self.mins: dict[str, deque] = {}
        self.told = None                                     # set by dumbthings.py: how a piece of news reaches the owner
        self._saved, self._due = 0.0, {}
        with contextlib.suppress(OSError, ValueError, AttributeError, TypeError, KeyError):
            d = json.loads(self.store.read_text(encoding="utf-8"))
            self.things = {a["id"]: a for a in d["things"] if a.get("id") and a.get("dev")}
            self.price, self.unit = _num(d.get("price")), str(d.get("unit") or "")[:6]
            self.mins = {k: deque([tuple(x) for x in v], MINUTES) for k, v in (d.get("mins") or {}).items() if k in self.things}

    def _write(self):
        """→ a function that may run in a thread: what changes while it writes is copied now."""
        self._saved = self.now()
        head, mins = json.dumps({"things": list(self.things.values()), "price": self.price, "unit": self.unit}, separators=(",", ":")), {k: list(v) for k, v in self.mins.items()}

        def go() -> None:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.store, head[:-1] + ',"mins":' + json.dumps(mins, separators=(",", ":")) + "}")
        return go

    def save(self) -> None:
        self._write()()

    # ── what is watched ──
    def watch(self, tid: str, name: str, load: str, dev: str, ch: str, kind: str = "", limit: float | None = None) -> dict:
        if len(self.things) >= MOST and tid not in self.things:
            raise Trouble(f"BUCS watches at most {MOST} plugs.")
        if any(a["dev"] == dev and a["ch"] == ch and a["id"] != tid for a in self.things.values()):
            raise Trouble("Another thing is on this plug already.")
        old = self.things.get(tid) or {}
        kind = kind if kind in KINDS else BY_LOAD.get(load, "figures")
        same = old and old["dev"] == dev and old["ch"] == ch and old["kind"] == kind
        a = {**(old if same else {}), "id": tid, "name": name, "load": load, "dev": dev, "ch": ch, "kind": kind, "since": old.get("since") if same else self.now()}
        if kind == "hot":
            a["limit"] = max(1.0, min(1440.0, float(limit or old.get("limit") or LIMIT.get(load, 60))))
        self.things[tid] = a
        if not same:
            self.mins.pop(tid, None), self.live.pop(tid, None)
        self.save()
        return a

    def leave(self, tid: str) -> bool:
        """Stops watching and forgets everything about it."""
        had = self.things.pop(tid, None)
        self.mins.pop(tid, None), self.live.pop(tid, None), self._due.pop(tid, None)
        if had:
            self.save()
        return bool(had)

    def forget(self) -> int:
        n = len(self.things)
        self.things.clear(), self.mins.clear(), self.live.clear(), self._due.clear()
        self.save()
        return n

    def record(self, tid: str) -> dict:
        a = self.things[tid]
        if a["kind"] != "cycle":
            raise Trouble("Only machines that run and finish are recorded.")
        a["rec"] = {"at": self.now(), "done": None, "s": []}
        self._due[tid] = 0
        self.save()
        return a

    def done(self, tid: str) -> dict:
        """The owner says it has finished: two more minutes are recorded, then it is learned."""
        a = self.things[tid]
        if not a.get("rec"):
            raise Trouble("Nothing is being recorded now.")
        a["rec"]["done"] = self.now()
        self.save()
        return a

    def _recorded(self, a: dict, t: float) -> list[dict]:
        r = a["rec"]
        if r["done"] is None and t - r["at"] < 8 * 3600 or r["done"] is not None and t - r["done"] < 120:
            return []
        a.pop("rec")
        if r["done"] is None:
            return [{"kind": "learned", "text": f"BUCS recorded {a['name']} for eight hours and nobody said that it has finished. Nothing was learned; try it with the next run."}]
        try:
            k = learn_run([(x[0], x[1]) for x in r["s"]], r["done"])
        except Trouble as e:
            return [{"kind": "learned", "text": f"{a['name']}: {e}"}]
        w0, w1 = (next((x[2] for x in q if len(x) > 2 and x[2] is not None), None) for q in (r["s"], r["s"][::-1]))
        a["runs"] = [*a.get("runs", []), {"start": round(k.pop("began")), "end": round(k.pop("ended")), "wh": round(w1 - w0) if w0 is not None and w1 is not None and w1 >= w0 else None}][-RUNS:]
        a["learn"], a["state"] = k, {"phase": "idle"}
        return [{"kind": "learned", "text": f"BUCS has learned {a['name']}: idle is about {k['idle']:g} W, and its longest pause was {span(k['pause'])}. From the next run on it tells you when it has finished."}]

    # ── one reading ──
    def feed(self, tid: str, t: float, r: dict) -> list[dict]:
        a, w = self.things[tid], r["w"]
        self.live[tid] = {**r, "at": t, "error": ""}
        s, wh = a.setdefault("state", {}), r.get("wh")
        m = self.mins.setdefault(tid, deque(maxlen=MINUTES))
        k = int(t // 60) * 60
        if m and m[-1][0] == k:
            n = m[-1][2] + 1
            m[-1] = (k, round((m[-1][1] * m[-1][2] + w) / n, 1), n)
        else:
            m.append((k, round(w, 1), 1))
        self._count(a, s, t, w, wh)
        out = []
        if a.get("rec"):
            a["rec"]["s"].append([round(t), round(w, 1), wh])
            del a["rec"]["s"][4000:]
            out += self._recorded(a, t)
        elif a["kind"] == "cycle":
            out += cycle(a, s, t, w, wh)
        elif a["kind"] == "turns":
            out += turns(a, s, t, w, r.get("on"))
        elif a["kind"] == "hot":
            out += hot(a, s, t, w)
        s["seen"] = t
        return out

    @staticmethod
    def _count(a: dict, s: dict, t: float, w: float, wh: float | None) -> None:
        """Kilowatt-hours of today: the plug's own counter where it has one, otherwise added up from the watts, and then it is called an estimate."""
        d = day(t)
        days = a.setdefault("days", {})
        if d not in days:
            days[d] = 0.0
            for old in sorted(days)[:-DAYS]:
                days.pop(old)
        last, seen = s.get("wh"), s.get("seen")
        dark = not seen or t - seen > GAP
        if (a.get("whole") or {}).get("d") != d:
            a["whole"] = {"d": d, "ok": not dark}                      # did BUCS look at midnight? What ran before its first reading is not in the sum
        elif dark and wh is None:
            a["whole"]["ok"] = False                                   # without a counter a gap is missing for good
        if wh is not None:
            a["counted"] = True
            if last is not None:
                step = wh - last if wh >= last else wh       # the counter started again
                if seen and (day(seen) == d or t - seen <= GAP):      # what ran while BUCS was off for days belongs to no single day
                    days[d] = round(days[d] + step, 2)
            s["wh"] = wh
        elif seen and t - seen <= GAP:
            a["counted"] = False
            days[d] = round(days[d] + w * (t - seen) / 3600, 3)

    def silent(self, tid: str, t: float, why: str) -> None:
        self.live[tid] = {"w": None, "wh": None, "on": None, "at": (self.live.get(tid) or {}).get("at"), "error": why, "asked": t}

    async def tick(self, force: bool = False) -> list[tuple[dict, dict]]:
        """Reads the plugs whose time has come, each plug once however many things hang on it."""
        import devices
        from devdrive import plain as words
        t, due = self.now(), {}
        for a in self.things.values():
            busy = a.get("rec") or (a.get("state") or {}).get("phase") == "run"
            if force or t - self._due.get(a["id"], 0) >= (BUSY if busy else EVERY) - 1:
                self._due[a["id"]] = t
                due.setdefault(a["dev"], []).append(a)
        news: list[tuple[dict, dict]] = []

        async def one(did: str, its: list[dict]) -> None:
            dev = devices._devices.get(did)
            try:
                if dev is None:
                    raise Trouble("Its plug is not under DEVICES any more.")
                got = await asyncio.wait_for(self.read(dev), 12)
                for a in its:
                    if a["ch"] not in got:
                        self.silent(a["id"], t, "The plug gives no power reading now.")
                    elif a["id"] in self.things:
                        news.extend((a, e) for e in self.feed(a["id"], self.now(), got[a["ch"]]))
            except Exception as e:      # noqa: BLE001 - a silent plug must not stop the others
                for a in its:
                    self.silent(a["id"], t, words(e, "The plug"))
        await asyncio.gather(*(one(k, v) for k, v in due.items()))
        if news or due and self.now() - self._saved > 600:
            await asyncio.to_thread(self._write())
        for a, e in news:
            if self.told:
                with contextlib.suppress(Exception):
                    await self.told(a, e)
        return news

    # ── for the page and the agents ──
    def public(self, tid: str, history: bool = False) -> dict | None:
        a = self.things.get(tid)
        if a is None:
            return None
        t, v, s = self.now(), self.live.get(tid) or {}, a.get("state") or {}
        fresh = v.get("w") is not None and t - v["at"] < GAP
        days, d = a.get("days") or {}, day(t)
        out = {"id": tid, "name": a["name"], "kind": a["kind"], "what": KINDS[a["kind"]], "dev": a["dev"], "ch": a["ch"], "w": round(v["w"], 1) if fresh else None, "at": v.get("at"), "error": v.get("error") or "",
               "on": v.get("on") if fresh else None, "today": round(days.get(d, 0) / 1000, 3) if d in days else None, "whole_day": a.get("whole") == {"d": d, "ok": True},
               "counted": a.get("counted"), "since": a.get("since"), "limit": a.get("limit"), "learned": bool((a.get("learn") or {}).get("line")), "recording": None, "says": self.says(a, s, fresh, t), "phase": s.get("phase") if fresh else None}
        if a.get("rec"):
            out["recording"] = {"since": a["rec"]["at"], "ending": a["rec"]["done"] is not None}
        if self.price is not None and out["today"] is not None:
            out["cost"] = round(out["today"] * self.price, 2)
        if a["kind"] == "cycle":
            out["runs"] = a.get("runs", [])[-6:][::-1]
            if fresh and s.get("phase") == "run" and len(a.get("runs", [])) >= 2:
                left = usually(a) - (t - s["since"])
                out["left"] = round(left) if left > 60 else 0
        if a["kind"] == "standby" and tid in self.mins:
            out["standby"] = standby(self.mins[tid])
        if history:
            out["line"] = self.line(tid)
            out["days"] = [{"d": k, "kwh": round(x / 1000, 3)} for k, x in sorted(days.items())[-14:]]
        return out

    def line(self, tid: str, points: int = 96) -> list[list]:
        """The last 24 hours in quarters of an hour: [time, watts or null]. A quarter without a reading stays empty."""
        t = self.now()
        step = 86400 / points
        start = t - 86400
        box: dict[int, list[float]] = {}
        for k, w, _ in self.mins.get(tid, ()):
            if k >= start:
                box.setdefault(min(points - 1, int((k - start) // step)), []).append(w)
        return [[round(start + i * step), round(statistics.fmean(box[i]), 1) if i in box else None] for i in range(points)]

    def says(self, a: dict, s: dict, fresh: bool, t: float) -> str:
        if a.get("rec"):
            return "Almost done: two more minutes, then BUCS has learned it." if a["rec"]["done"] else "Recording this run. Press IT IS DONE when the machine has finished."
        if not fresh:
            v = self.live.get(a["id"]) or {}
            return v.get("error") or ("No reading yet." if not v.get("at") else f"No reading since {clock(v['at'])}.")
        p, k = s.get("phase"), a.get("learn") or {}
        if a["kind"] == "cycle":
            if not k.get("line"):
                return "Not learned yet. Press RECORD A RUN before you start the machine."
            if p == "run":
                return f"Running since {clock(s['since'])}."
            return f"Finished at {clock(s['last']['end'])}." if p == "done" and s.get("last") and t - s["last"]["end"] < 86400 else "Not running."
        if a["kind"] == "turns":
            n = min(len(k.get("ons", [])), len(k.get("offs", [])))
            if not k.get("line"):
                return "Learning. It takes about half a day until its turns are known." if len(s.get("levels", [])) < 1500 else "This one has no clear turns, so BUCS only shows its power."
            now = f"{'Cooling' if s.get('run') else 'Resting'} since {clock(s['since'])}." if "since" in s else ""
            return now if n >= 6 else f"{now} Learning its turns: {n} of 6 seen."
        if a["kind"] == "hot":
            return f"In use since {clock(s['since'])}." if p == "run" else "Not in use."
        return "Drawing power." if (self.live[a["id"]]["w"] or 0) > 1 else "Next to nothing."

    async def loop(self) -> None:
        await asyncio.sleep(12)
        while True:
            try:
                if self.things:
                    await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as e:      # noqa: BLE001 - one odd reading must not end the sense
                print(f"[power] {type(e).__name__}")
            await asyncio.sleep(3)


async def sources(read=look) -> list[dict]:
    """Every plug under DEVICES that tells its power, with what it says now."""
    import devices
    devs = [d for d in list(devices._devices.values()) if d["kind"] in ("shelly", "tasmota", "homeassistant")]

    async def one(d):
        try:
            return d, await asyncio.wait_for(read(d), 8)
        except Exception:      # noqa: BLE001 - it is simply not in the list
            return d, None
    out = []
    for d, got in await asyncio.gather(*(one(d) for d in devs)):
        for ch, r in list((got or {}).items())[:80]:
            out.append({"dev": d["id"], "ch": ch, "name": r.get("name") or (d["name"] + (f" · {ch}" if len(got) > 1 else "")), "w": r["w"], "load": d.get("load") or ""})
        if got is None or not got and d["kind"] != "homeassistant":
            out.append({"dev": d["id"], "ch": "", "name": d["name"], "w": None, "why": "does not answer" if got is None else "has no power meter"})
    return out
