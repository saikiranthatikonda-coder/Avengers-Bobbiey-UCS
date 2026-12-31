"""82 FUTURES (v11.1) · the next two days, calculated 82 times, and your plan put into every one of them.

ECMWF calculates the weather 51 times and NOAA 31 times, each run with slightly different beginnings (skydata.runs). A forecast shows one line. This section
shows all of them, says where they part, finds the hour in which most of them let you do what you want, and counts in how many your appointments stay dry.

What it can't do: see a thunderstorm between two grid points (they are about 25 km apart), or know a cause nobody calculated. Such runs are often too sure of
themselves. A place without runs gets no picture, and nothing here is made up in between except the hours inside a step of three.
"""
from __future__ import annotations

import asyncio
import re
import time

from pydantic import BaseModel, Field

import plain
import skydata

HOURS = 48
KEEP = 1800
NAMES = ("precipitation", "temperature_2m", "wind_gusts_10m")
MODELS = ("ecmwf", "noaa")
LIMIT = "The runs see no single storm between two grid points about 25 km apart, and they are often too sure of themselves. Official warnings always win."
# what must hold: rain below (mm in the whole time), gusts below (km/h), coldest and warmest (°C), cloud below (%), light: "day", "night" or any
ACTS = {
    "walk": {"name": "A WALK", "say": "a walk", "hours": 1, "rain": .2, "gust": 45, "low": 8, "high": 34, "light": "", "words": r"walk|stroll|walk the dog"},
    "run": {"name": "A RUN", "say": "a run", "hours": 1, "rain": .3, "gust": 40, "low": 4, "high": 28, "light": "", "words": r"run|jog|running|jogging|workout outside|exercise outside"},
    "ride": {"name": "TWO WHEELS", "say": "a ride", "hours": 1, "rain": .2, "gust": 45, "low": 8, "high": 36, "light": "", "words": r"ride|bike ride|cycle|cycling|bike|motorbike|scooter"},
    "meal": {"name": "EATING OUTSIDE", "say": "a meal outside", "hours": 2, "rain": .1, "gust": 35, "low": 17, "high": 33, "light": "", "words": r"picnic|barbecue|bbq|meal outside|eat outside|dinner outside|lunch outside"},
    "laundry": {"name": "LAUNDRY", "say": "drying laundry outside", "hours": 4, "rain": .1, "gust": 55, "low": 12, "high": 60, "light": "day", "words": r"laundry|washing|clothes"},
    "drone": {"name": "A DRONE", "say": "a drone flight", "hours": 1, "rain": .05, "gust": 30, "low": 2, "high": 40, "light": "day", "words": r"drone|drone flight|kite"},
    "stars": {"name": "STARS", "say": "looking at the stars", "hours": 1, "rain": .1, "gust": 45, "low": -20, "high": 45, "light": "night", "cloud": 25, "words": r"stars|stargazing|stargaze|telescope|astronomy"},
}
FAILS = {"rain": "rain", "gust": "gusts", "low": "cold", "high": "heat", "cloud": "cloud"}


def hm(t: float, off: int) -> str:
    """The clock of the place that is looked at. off: its seconds ahead of UTC."""
    return time.strftime("%H:%M", time.gmtime(t + off))


def day_word(t: float, now: float, off: int) -> str:
    n = int((t + off) // 86400 - (now + off) // 86400)
    return {0: "today", 1: "tomorrow"}.get(n, time.strftime("%A", time.gmtime(t + off)))


def shape(got: list[tuple[str, dict]], t0: int, names=NAMES) -> dict:
    """The answers of the weather centres on one axis of hours from t0: {"times", "runs": [{"m": which centre, name: [values]}]}. A run with a hole is left out."""
    times = [t0 + 3600 * i for i in range(HOURS + 1)]
    runs = []
    for m, d in got:
        h = d["hourly"]
        at = {t: i for i, t in enumerate(h["time"])}
        cols = {n: skydata.rows_of(h, n) for n in names}
        for r in range(min(len(c) for c in cols.values())):
            x = {n: [c[r][at[t]] if t in at else None for t in times] for n, c in cols.items()}
            if all(v is not None for n in names for v in x[n][1:]) and x["temperature_2m"][0] is not None:
                runs.append({"m": m, **x})
    return {"times": times, "runs": runs}


def breaks(r: dict, i: int, j: int, need: dict) -> tuple[int, str] | None:
    """Where and why a plan from hour i to hour j ends in one run: (hour, which limit), or None when it holds. Rain, gusts and cloud of an hour stand at its end."""
    wet = 0.0
    for k in range(i, j + 1):
        t = r["temperature_2m"][k]
        if t < need["low"]:
            return k, "low"
        if t > need["high"]:
            return k, "high"
        if k > i:
            wet += r["precipitation"][k]
            if wet >= need["rain"]:
                return k, "rain"
            if r["wind_gusts_10m"][k] >= need["gust"]:
                return k, "gust"
            if need.get("cloud") and r["cloud_cover"][k] >= need["cloud"]:
                return k, "cloud"
    return None


def reasons(why: list) -> dict:
    out: dict = {}
    for w in why:
        if w:
            out[w[1]] = out.get(w[1], 0) + 1
    return dict(sorted(out.items(), key=lambda x: -x[1]))


def fork(data: dict) -> dict | None:
    """The first hour in which the runs really disagree about rain."""
    n = len(data["runs"])
    for i in range(1, len(data["times"])):
        wet = sum(r["precipitation"][i] >= .1 for r in data["runs"])
        if .2 * n <= wet <= .8 * n:
            return {"t": data["times"][i] - 3600, "wet": wet, "n": n}
    return None


def summary(data: dict, now: float) -> str:
    o = data["off"]
    n, runs, times = len(data["runs"]), data["runs"], data["times"]
    wet = sum(sum(r["precipitation"][1:]) >= .5 for r in runs)
    f = fork(data)
    rain = ("None of them brings rain in the next two days." if not wet else f"All {n} bring rain in the next two days." if wet == n else f"{wet} of them bring rain in the next two days.")
    if f and wet:
        rain += f" They part {day_word(f['t'], now, o)} at {hm(f['t'], o)}: rain in {f['wet']}, none in {n - f['wet']}."
    tops = sorted(max(r["temperature_2m"]) for r in runs)
    hot = max(range(len(times)), key=lambda i: sum(r["temperature_2m"][i] for r in runs))
    return f"{n} futures for {data['place']}. {rain} The warmest hour is about {hm(times[hot], o)} {day_word(times[hot], now, o)}, between {tops[0]:.0f} and {tops[-1]:.0f} degrees."


class Futures:
    def __init__(self, state: dict | None = None, fetch=None, now=time.time) -> None:
        self.state, self._fetch, self.now = state if state is not None else {}, fetch, now
        self.data: dict | None = None
        self.locks: dict = {}

    async def look(self, place: str = "", cloud: bool = False, wait: float | None = None) -> dict:
        """All runs for a place, from memory for half an hour. {"ok", ...} or {"ok": False, "error"}."""
        import intelligence
        p = await intelligence.place_of(self.state, re.sub(r"\s+", " ", place or "").strip()[:80])
        if p.get("error"):
            return {"ok": False, "error": p["error"]}
        names = NAMES + (("cloud_cover",) if cloud else ())
        at, t0 = (round(p["lat"], 2), round(p["lon"], 2)), int(self.now() // 3600) * 3600
        d = self.data
        if d and not d["half"] and d["at"] == at and d["times"][0] == t0 and self.now() - d["read"] < KEEP and (not cloud or d["cloud"]):
            return {"ok": True, **d}
        ask = self._fetch or skydata.runs
        got = await asyncio.gather(*(ask(m, *at, t0, t0 + HOURS * 3600, names, wait) for m in MODELS), return_exceptions=True)
        good = [(m, g) for m, g in zip(MODELS, got) if not isinstance(g, BaseException)]
        silent = [{"name": skydata.MODELS[m]["name"], "why": plain.why(g).rstrip(".")} for m, g in zip(MODELS, got) if isinstance(g, BaseException)]
        if not good:
            return {"ok": False, "error": silent[0]["why"], "silent": silent}
        s = await asyncio.to_thread(shape, good, t0, names)
        if len(s["runs"]) < 10:
            return {"ok": False, "error": "too few complete runs for this place"}
        off = skydata.offset(await asyncio.to_thread(skydata.zone, *at), t0)
        self.data = {"at": at, "off": off, "half": any("on its way" in x["why"] for x in silent), "place": p["name"].split(",")[0], "read": self.now(), "cloud": cloud, "silent": silent, **s,
                     "models": [{"key": m, "name": skydata.MODELS[m]["name"], "n": sum(r["m"] == m for r in s["runs"]), "run": g["run"]} for m, g in good]}
        return {"ok": True, **self.data}

    def lit(self, d: dict, t: float, light: str) -> bool:
        if not light:
            return True
        s = skydata.sun(t, *d["at"])
        return s > 0 if light == "day" else s < -.2                          # night: the sun 12 degrees or more below the horizon

    def need(self, act: str, limits: dict | None) -> dict | str:
        base = ACTS.get(act)
        if base is None:
            return "choose what you want to do"
        n = {k: v for k, v in base.items() if k != "words"}
        for k, lo, hi in (("rain", .05, 100), ("gust", 5, 200), ("low", -50, 50), ("high", -50, 60)):
            v = (limits or {}).get(k)
            if v is not None:
                if not lo <= v <= hi:
                    return f"the limit for {FAILS[k]} has to be between {lo:g} and {hi:g}"
                n[k] = v
        return n if n["low"] < n["high"] else "the coldest limit has to be below the warmest"

    def weigh(self, d: dict, act: str, hours: int | None = None, start: float | None = None, limits: dict | None = None, day: str = "") -> dict:
        """Every possible beginning, how many futures let it happen, the best three, and one chosen time in detail. Nobody is sent out between 22 and 6 o'clock, except to the stars."""
        need = self.need(act, limits)
        if isinstance(need, str):
            return {"ok": False, "error": need}
        dur, now, n, times, off = max(1, min(12, int(hours or need["hours"]))), self.now(), len(d["runs"]), d["times"], d["off"]
        awake = lambda t: need["light"] == "night" or 6 <= (t + off) % 86400 / 3600 <= 22      # noqa: E731
        rows = []
        for i in range(0, len(times) - dur):
            a, b = times[i], times[i + dur]
            ok = a + 1800 > now and awake(a) and awake(b) and all(self.lit(d, t, need["light"]) for t in (a, (a + b) / 2, b))
            why = [breaks(r, i, i + dur, need) for r in d["runs"]] if ok else None
            rows.append({"t": a, "hit": None if why is None else sum(w is None for w in why), "why": why, "i": i})
        fit = [r for r in rows if r["hit"] is not None and (not day or day_word(r["t"], now, off) == day)]
        best: list = []
        for r in sorted(fit, key=lambda r: (-r["hit"], r["t"])):
            if len(best) < 3 and all(abs(r["t"] - b["t"]) >= dur * 3600 for b in best):
                best.append(r)
        if not best:
            return {"ok": False, "error": f"no {'daylight' if need['light'] == 'day' else 'dark' if need['light'] else 'free'} hour is left for that{' ' + day if day else ' in the next two days'}"}
        pick = min(fit, key=lambda r: abs(r["t"] - start)) if start else best[0]
        top, win = best[0], lambda r: {"start": r["t"], "end": r["t"] + dur * 3600, "hit": r["hit"], "n": n, "why": reasons(r["why"])}      # noqa: E731
        when = f"{day_word(top['t'], now, off)} from {hm(top['t'], off)} to {hm(top['t'] + dur * 3600, off)}"
        say = f"Best time for {need['say']}: {when}. It works in {top['hit']} of {n} futures."
        if top["hit"] < .5 * n:
            say = f"No good time for {need['say']}{' ' + day if day else ' in the next two days'}. The best is {when}, and it works in only {top['hit']} of {n} futures."
        if (w := reasons(top["why"])) and top["hit"] < n:
            say += f" What ends the others: {FAILS[next(iter(w))]}."
        return {"ok": True, "act": act, "hours": dur, "n": n, "need": {k: need.get(k) for k in ("rain", "gust", "low", "high", "cloud", "light")}, "say": say, "best": [win(b) for b in best],
                "pick": {**win(pick), "breaks": [None if w is None else [w[0], w[1]] for w in pick["why"]]}, "rows": [{"t": r["t"], "hit": r["hit"]} for r in rows]}

    def plans(self, d: dict) -> list[dict]:
        """The appointments of the next two days that have a place: how many futures leave them dry and without a gale. Calculated for the place of the picture, not for theirs."""
        import premortem
        pm, out = premortem.get(self.state), []
        for day in ("today", "tomorrow"):
            for e in pm.events(day):
                if not e["place"] or e["online"] or e["end"] <= self.now() or e["start"] >= d["times"][-1]:
                    continue
                i = max(0, int((e["start"] - d["times"][0]) // 3600))
                j = min(len(d["times"]) - 1, max(i + 1, int(-(-(e["end"] - d["times"][0]) // 3600))))
                why = [breaks(r, i, j, {"rain": .5, "gust": 60, "low": -60, "high": 70}) for r in d["runs"]]
                out.append({"title": e["title"][:60], "start": e["start"], "end": e["end"], "hit": sum(w is None for w in why), "n": len(why), "why": reasons(why)})
        return out[:8]

    def view(self, d: dict, own: bool) -> dict:
        """The picture for a page: whole numbers where they are enough, no coordinates."""
        n = len(d["runs"])
        return {"ok": True, "place": d["place"], "read": d["read"], "loading": d["half"], "off": d["off"], "times": d["times"], "models": d["models"], "silent": d["silent"], "limit": LIMIT, "say": summary(d, self.now()), "fork": fork(d),
                "acts": {k: {x: a[x] for x in ("name", "hours", "rain", "gust", "low", "high")} for k, a in ACTS.items()}, "n": n,
                "night": [skydata.sun(t, *d["at"]) < 0 for t in d["times"]], "plans": self.plans(d) if own else [],
                "runs": [{"m": r["m"], "t": [round(v, 1) for v in r["temperature_2m"]], "r": [round(v or 0, 1) for v in r["precipitation"]], "g": [round(v or 0) for v in r["wind_gusts_10m"]]} for r in d["runs"]]}


def get(state: dict) -> Futures:
    if state.get("futures") is None:
        state["futures"] = Futures(state)
    return state["futures"]


# ── sentences ────────────────────────────────────────────────────────────────
_DAY = r"(?: (?P<d>today|tomorrow|tonight))?"
_IN = r"(?: in (?P<p>(?!the\b|an?\b|my\b|\d)[^\W\d][\w .,'-]{1,58}?))?"
_BEST = re.compile(rf"^(?:what(?:'s| is) |tell me |find (?:me )?)?(?:the )?best (?:time|hour|moment)(?P<d0> today| tomorrow| tonight)? (?:for|to) (?:go |do |have |fly |dry |watch |hang (?:out |up )?|look at |see )?(?:for )?(?:an? |my |the )?(?P<w>[a-z ]+?){_IN}{_DAY}{_IN.replace('<p>', '<p2>')}$", re.I)
_WHEN = re.compile(rf"^when (?:should|can|could|is it best to|would it be best to) (?:i |we )?(?:go |do |have |fly |dry |watch |hang (?:out |up )?|look at |see )?(?:for )?(?:an? |my |our |the )?(?P<w>[a-z ]+?){_IN}{_DAY}{_IN.replace('<p>', '<p2>')}$", re.I)
_SHOW = re.compile(rf"^(?:show (?:me )?|open |what (?:do|are) |tell me |look (?:in)?to |look at )?(?:my |the |all |all the )?(?:82 |many |possible |weather )?futures(?: say| look like)?(?: for (?!an? |my )(?P<p>[^\W\d][\w .,'-]{{1,58}}))?$", re.I)
_HOLD = re.compile(r"^(?:in )?how many (?:of the )?futures (?:does|do|will|would) my (?:day|plans?|appointments?) (?:hold|survive|work|stay dry)(?: (?:today|tomorrow))?(?: in)?$|^(?:does|do|will) my (?:day|plans?|appointments?) survive the weather$", re.I)


AT = [{"type": "dash-cmd", "target": "futures"}]


def understand(text: str) -> dict | None:
    s = re.sub(r"\s+", " ", (text or "").replace("\u2019", "'")).strip(" .?!")
    s = re.sub(r"^please,? |,? please$", "", s, flags=re.I).strip(" .?!")
    if _HOLD.match(s):
        return {"kind": "hold"}
    m = _SHOW.match(s)
    if m:
        return {"kind": "show", "place": m["p"] or ""}
    m = _BEST.match(s) or _WHEN.match(s)
    if not m:
        return None
    w = m["w"].lower().strip()
    act = next((k for k, a in ACTS.items() if re.fullmatch(rf"(?:{a['words']})(?: outside| outdoors)?", w)), None)
    if not act:
        return None
    d = (m.groupdict().get("d0") or m["d"] or "").strip().lower()
    return {"kind": "best", "act": act, "day": "today" if d == "tonight" else d, "place": m["p"] or m["p2"] or ""}


async def intent(ctx: dict, text: str, low: str) -> dict | None:
    """"best time for a run tomorrow", "show my futures", "in how many futures does my day hold" """
    q = understand(low or text) or understand(text)
    if not q:
        return None
    import rights
    e = get(ctx)

    act = {"name": "futures.ask"}

    async def ask():
        d = await e.look(q.get("place") or "", cloud=q.get("act") == "stars")
        if not d["ok"]:
            return f"I can't look at the futures: {d['error'].rstrip('.')}.", False
        if ctx.get("hub"):
            await ctx["hub"].broadcast({"type": "futures", "act": q.get("act") or "", "place": q.get("place") or ""})
        if q["kind"] == "best":
            w = e.weigh(d, q["act"], day=q["day"])
            return (w["say"] + (f" That is for {d['place']}." if q["place"] else ""), True) if w["ok"] else (f"I found no time: {w['error']}.", True)
        if q["kind"] == "hold":
            if not rights.own(ctx):
                return "Your appointments are for the commander only.", False
            rights.mark(ctx)
            ps = e.plans(d)
            if not ps:
                return "None of your appointments in the next two days has a place outside this screen, so the weather can't break them.", True
            return " ".join(f"“{p['title']}” {day_word(p['start'], e.now(), d['off'])} at {hm(p['start'], d['off'])} holds in {p['hit']} of {p['n']} futures{', the rest bring ' + FAILS[next(iter(p['why']))] if p['why'] else ''}." for p in ps[:4]) + f" Calculated for {d['place']}.", True
        return summary(d, e.now()), True
    async def go(_p=None):
        say, act["ok"] = await ask()
        return say
    return {"say": None, "agent": "thor", "slow": True, "run": go, "ui": AT, "action": act, "intent": "futures", "private": rights.OWN if q["kind"] == "hold" else "", "no_ai": q["kind"] == "hold"}


class Limits(BaseModel):
    rain: float | None = None
    gust: float | None = None
    low: float | None = None
    high: float | None = None


class Plan(BaseModel):
    act: str = Field(max_length=20)
    place: str = Field("", max_length=80)
    hours: int | None = Field(None, ge=1, le=12)
    start: float | None = None
    limits: Limits | None = None


def build_router(ctx: dict):
    from fastapi import APIRouter
    import rights
    r, st = APIRouter(), ctx["state"]

    @r.get("/api/futures")
    async def whole(place: str = ""):
        """The picture. The first look at a region reads up to 9 MB; a page that waited 20 s gets "loading" and asks again."""
        e = get(st)
        d = await e.look(place, wait=20.0)
        if not d["ok"]:
            return {"ok": False, "loading": "on its way" in d["error"], "error": d["error"]}
        own = rights.own(st)
        if own:
            rights.mark(st)
        return await asyncio.to_thread(e.view, d, own and not (place or "").strip())      # the weather of another place says nothing about the operator's day

    @r.post("/api/futures/plan")
    async def plan(b: Plan):
        e = get(st)
        d = await e.look(b.place, cloud=b.act == "stars", wait=25.0)
        if not d["ok"]:
            return {"ok": False, "loading": "on its way" in d["error"], "error": d["error"]}
        return await asyncio.to_thread(e.weigh, d, b.act, b.hours, b.start, b.limits.model_dump() if b.limits else None)
    return r
