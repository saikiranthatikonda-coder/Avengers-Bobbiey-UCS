"""ODDS (v11) · not one forecast, but how many of the model's runs meet your condition: "37 of 51 runs stay dry (73%)".

A weather centre computes the same days many times with slightly different starting values. The runs are counted here one by one, against up to three
conditions at the same time ("dry AND gusts below 40"), which no single forecast can answer.

Source: Open-Meteo Ensemble API (https://open-meteo.com/en/docs/ensemble-api), ECMWF IFS 0.25° with 51 runs for 15 days and NOAA GFS 0.25° with 31 runs
for 10 days. Data licence CC BY 4.0.
ODDS is off until the operator chooses the access. The free access is for non-commercial use, below 10,000 calls a day (https://open-meteo.com/en/terms); commercial use needs a paid key and another address
(https://open-meteo.com/en/pricing). Both are settings here: .update/odds.json, or BUCS_OPENMETEO_ENSEMBLE and BUCS_OPENMETEO_KEY. One question costs
5.1 counted calls per quantity from ECMWF and 3.1 from GFS (their X-RateLimit-Cost, measured 30 Dec 2026), so answers are kept for an hour.

What it can't do: see a single local thunderstorm (the grid is about 25 km), or be right about its own certainty: ensembles are often too sure.
Official warnings always win."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import plain
from atomicio import atomic_write_text

STORE = Path(__file__).resolve().parent / ".update" / "odds.json"
FREE, PAID = "https://ensemble-api.open-meteo.com/v1/ensemble", "https://customer-ensemble-api.open-meteo.com/v1/ensemble"
PAST = "https://api.open-meteo.com/v1/forecast"                      # the same service's analysis of past hours: settles a prediction (trackrecord.py)
MODELS = {"ecmwf_ifs025_ensemble": ("ECMWF", 51, 15), "ncep_gefs025": ("NOAA GFS", 31, 10)}
KEEP, DAY_BUDGET = 3600, 3000.0                                       # a third of the free 10,000: the other panels ask Open-Meteo too
LIMIT = "Counted from computer runs on a grid of about 25 km, so a single local storm can be missed, and such runs are often too sure of themselves. Official warnings always win."
# kind: words, quantity, operator, usual limit, unit, how the hours become one value, "sum of the hour before" (True) or a moment (False)
KINDS = {"dry": ("stays dry", "precipitation", "<", 0.2, "mm", "sum", True), "rain": ("rain of at least", "precipitation", ">=", 1.0, "mm", "sum", True),
         "warmer": ("gets warmer than", "temperature_2m", ">", 30.0, "°C", "max", False), "colder": ("gets colder than", "temperature_2m", "<", 10.0, "°C", "min", False),
         "calm": ("gusts stay below", "wind_gusts_10m", "<", 40.0, "km/h", "max", True), "windy": ("gusts reach", "wind_gusts_10m", ">=", 50.0, "km/h", "max", True),
         "clear": ("cloud cover stays below", "cloud_cover", "<", 40.0, "%", "mean", False)}
RANGE = {"mm": (0.1, 500), "°C": (-60, 60), "km/h": (5, 250), "%": (5, 100)}
# ICD 203: the word and its range always go together (https://archive.dni.gov/files/documents/ICD/ICD-203.pdf)
WORDS = [(5, "almost no chance", "1 to 5%"), (20, "very unlikely", "5 to 20%"), (45, "unlikely", "20 to 45%"), (55, "roughly even", "45 to 55%"), (80, "likely", "55 to 80%"), (95, "very likely", "80 to 95%"), (101, "almost certain", "95 to 99%")]


def word(pct: float) -> str:
    return next(f"{w} ({r})" for top, w, r in WORDS if pct < top or top > 100)


def members(hourly: dict, name: str) -> list[list]:
    """The runs of one quantity: the control run carries the plain name, the others end in _member01 and so on."""
    keys = [k for k in hourly if k == name or re.fullmatch(re.escape(name) + r"_member\d+", k)]
    return [hourly[k] for k in sorted(keys, key=lambda k: (len(k), k))]


def value(times: list[int], row: list, start: float, end: float, how: str, before: bool) -> float | None:
    """One run's value for the time between start and end. Rain and gusts at 15:00 stand for 14:00 to 15:00, a temperature for that moment."""
    got = [v for t, v in zip(times, row) if (t > start and t - 3600 < end if before else start <= t <= end)]
    if not got and not before and times:                                  # a window inside one hour: the nearest moment
        i = min(range(len(times)), key=lambda i: abs(times[i] - (start + end) / 2))
        got = [row[i]] if abs(times[i] - (start + end) / 2) <= 3600 else []
    if not got or any(v is None for v in got):
        return None                                                       # a run with a hole is not counted, never filled
    return sum(got) if how == "sum" else sum(got) / len(got) if how == "mean" else max(got) if how == "max" else min(got)


def meets(v: float, op: str, limit: float) -> bool:
    return v < limit if op == "<" else v > limit if op == ">" else v >= limit


def count(hourly: dict, start: float, end: float, conds: list[dict]) -> dict:
    """How many runs meet every condition. runs = one entry per run: [value per condition, met]."""
    times = [int(t) for t in hourly.get("time") or []]
    rows = [members(hourly, KINDS[c["kind"]][1]) for c in conds]
    n = min((len(r) for r in rows), default=0)
    runs = []
    for i in range(n):
        vs = [value(times, r[i], start, end, *KINDS[c["kind"]][5:7]) for r, c in zip(rows, conds)]
        if any(v is None for v in vs):
            continue
        runs.append([[round(v, 2) for v in vs], all(meets(v, KINDS[c["kind"]][2], c["limit"]) for v, c in zip(vs, conds))])
    hit = sum(1 for r in runs if r[1])
    each = [sum(1 for r in runs if meets(r[0][j], KINDS[c["kind"]][2], c["limit"])) for j, c in enumerate(conds)]
    spread = []
    for j in range(len(conds)):
        s = sorted(r[0][j] for r in runs)
        spread.append({"low": s[len(s) // 10], "mid": s[len(s) // 2], "high": s[-1 - len(s) // 10]} if s else None)
    return {"n": len(runs), "hit": hit, "pct": round(100 * hit / len(runs)) if runs else None, "each": each, "runs": runs, "spread": spread}


def said(c: dict) -> str:
    w, _, _, _, unit, _, _ = KINDS[c["kind"]]
    return w if c["kind"] == "dry" else f"{w} {c['limit']:g}{'' if unit == '%' else ' '}{unit}"


def clean(conds) -> list[dict] | str:
    """Up to three conditions as [{kind, limit}], or why not."""
    out = []
    for c in list(conds or [])[:3]:
        k = str((c or {}).get("kind") or "")
        if k not in KINDS:
            return "choose a condition"
        lim = KINDS[k][3] if c.get("limit") in (None, "") or k == "dry" else c["limit"]
        try:
            lim = float(lim)
        except (TypeError, ValueError):
            return "the limit has to be a number"
        lo, hi = RANGE[KINDS[k][4]]
        if k != "dry" and not lo <= lim <= hi:
            return f"the limit has to be between {lo:g} and {hi:g} {KINDS[k][4]}"
        if k not in [x["kind"] for x in out]:
            out.append({"kind": k, "limit": lim})
    return out or "choose a condition"


OFF = "the weather runs are switched off until you choose the access under ODDS in EXTRAORDINARY INTELLIGENCE: free for private use, or your own Open-Meteo key"


class Odds:
    def __init__(self, state: dict | None = None, store: Path = STORE, fetch=None, now=time.time) -> None:
        self.state, self.store, self._fetch, self.now = state if state is not None else {}, Path(store), fetch, now
        self.cache: dict[tuple, tuple[float, dict]] = {}
        self.wait, self.last = 0.0, None
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.cfg = {k: str(d.get(k) or "") for k in ("key", "base", "free")} if isinstance(d, dict) else {"key": "", "base": "", "free": ""}
        self.used = d.get("used") if isinstance(d, dict) and isinstance(d.get("used"), list) else ["", 0.0]
        self._lock = asyncio.Lock()

    def _save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({**self.cfg, "used": self.used}))

    # ── address, key, allowance ──
    def key(self) -> str:
        return self.cfg["key"] or os.getenv("BUCS_OPENMETEO_KEY", "").strip()

    def base(self) -> str:
        return self.cfg["base"] or os.getenv("BUCS_OPENMETEO_ENSEMBLE", "").strip() or (PAID if self.key() else FREE)

    def ready(self) -> bool:
        """Off until the operator has said which access it is: free for private use, an own key, or an own address. Nobody else can answer that question."""
        return bool(self.cfg["free"] or self.key() or self.cfg["base"] or os.getenv("BUCS_OPENMETEO_ENSEMBLE", "").strip())

    def settings(self, key: str | None = None, base: str | None = None, free: bool | None = None) -> dict:
        if base is not None:
            base = base.strip()
            if base and not re.fullmatch(r"https://[a-z0-9.-]+(?::\d+)?/[\w./-]*", base, re.I):
                return {"ok": False, "error": "the address has to start with https:// and have no question mark"}
            self.cfg["base"] = base
        if key is not None:
            key = key.strip()
            if key and not re.fullmatch(r"[\w-]{6,120}", key):
                return {"ok": False, "error": "this does not look like an Open-Meteo key"}
            self.cfg["key"] = key
        if free is not None:
            self.cfg["free"] = "private" if free else ""
        self.cache.clear()
        self.wait = 0.0
        self._save()
        return {"ok": True, **self.public()}

    def _today(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(self.now()))

    def spent(self) -> float:
        return float(self.used[1]) if self.used[0] == self._today() else 0.0

    def public(self) -> dict:
        paid, own = bool(self.key()), self.cfg["base"] or os.getenv("BUCS_OPENMETEO_ENSEMBLE", "").strip()
        host = urlsplit(own).hostname or ""
        return {"ready": self.ready(), "paid": paid, "free": bool(self.cfg["free"]), "own_address": bool(own), "host": host, "key_saved": bool(self.cfg["key"]), "base_saved": bool(self.cfg["base"]), "used": round(self.spent()), "budget": None if paid else int(DAY_BUDGET), "waits_until": self.wait if self.wait > self.now() else None,
                "terms": f"With your own key, through {host}." if paid and own else "Paid access with your own key." if paid else f"Your own address, {host}." if own else "Free access: for non-commercial use only, below 10,000 calls a day. For work, enter a paid Open-Meteo key.",
                "kinds": {k: {"say": v[0], "limit": v[3], "unit": v[4], "fixed": k == "dry"} for k, v in KINDS.items()}, "limit": LIMIT, "last": shown(self.last)}

    async def _get(self, url: str, params: dict) -> dict:
        """One question to Open-Meteo. The address with the key never gets into an error text."""
        if self.now() < self.wait:
            raise RuntimeError(f"Open-Meteo asked to wait until {time.strftime('%H:%M', time.localtime(self.wait))}")
        if self._fetch is not None:
            code, head, d = await self._fetch(url, params)
        else:
            import httpx
            async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=6), headers={"User-Agent": "BUCS"}) as c:
                r = await c.get(url, params=params)
                try:
                    code, head, d = r.status_code, dict(r.headers), r.json()
                except ValueError:
                    code, head, d = r.status_code, dict(r.headers), None
        head = {str(k).lower(): v for k, v in (head or {}).items()}
        if code == 429:
            try:
                wait = float(head.get("retry-after") or 60)
            except ValueError:
                wait = 60
            self.wait = self.now() + max(10, min(wait, 86400))
            raise RuntimeError("Open-Meteo has had enough questions for now")
        if code != 200 or not isinstance(d, dict) or d.get("error"):
            raise RuntimeError("Open-Meteo refused the key" if code in (401, 403) or "api key" in str((d or {}).get("reason") if isinstance(d, dict) else "").lower() else "Open-Meteo gave no usable answer")
        try:
            cost = float(head.get("x-ratelimit-cost") or 1)
        except ValueError:
            cost = 1
        self.used = [self._today(), self.spent() + cost]
        return d

    async def _runs(self, model: str, lat: float, lon: float, start: float, end: float, names: tuple) -> dict:
        a, b = int(start // 3600) * 3600, int(-(-end // 3600)) * 3600
        k = (model, lat, lon, a, b, names)
        hit = self.cache.get(k)
        if hit and self.now() - hit[0] < KEEP:
            return {**hit[1], "read": hit[0]}
        if not self.key() and self.spent() >= DAY_BUDGET:
            raise RuntimeError("today's share of the free Open-Meteo access is used up; it starts again at midnight UTC")
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M", time.gmtime(t))                       # noqa: E731
        p = {"latitude": lat, "longitude": lon, "hourly": ",".join(names), "models": model, "timeformat": "unixtime", "timezone": "GMT", "start_hour": iso(a), "end_hour": iso(b)}
        if self.key():
            p["apikey"] = self.key()
        d = await self._get(self.base(), p)
        h = d.get("hourly")
        if not isinstance(h, dict) or not h.get("time"):
            raise RuntimeError("Open-Meteo gave no usable answer")
        self.cache[k] = (self.now(), h)
        while len(self.cache) > 40:
            self.cache.pop(next(iter(self.cache)))
        return {**h, "read": self.now()}

    async def ask(self, lat: float, lon: float, start: float, end: float, conds, place: str = "") -> dict:
        conds = clean(conds)
        if isinstance(conds, str):
            return {"ok": False, "error": conds}
        if not self.ready():
            return {"ok": False, "off": True, "error": OFF}
        try:
            lat, lon, start, end = round(float(lat), 2), round(float(lon), 2), float(start), float(end)      # about 1 km, as for every outside service
        except (TypeError, ValueError):
            return {"ok": False, "error": "give a place and a time"}
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return {"ok": False, "error": "this is not a place on Earth"}
        if end <= start:
            return {"ok": False, "error": "the end has to be after the beginning"}
        if end < self.now():
            return {"ok": False, "error": "that time is over. ODDS looks ahead"}
        if end - start > 3 * 86400:
            return {"ok": False, "error": "choose at most three days"}
        far = (end - self.now()) / 86400
        if far > 14.5:
            return {"ok": False, "error": "the runs reach 15 days ahead, not further"}
        names = tuple(dict.fromkeys(KINDS[c["kind"]][1] for c in conds))
        async with self._lock:
            use = [m for m, (_, _, days) in MODELS.items() if far <= days - .5]
            got = await asyncio.gather(*(self._runs(m, lat, lon, start, end, names) for m in use), return_exceptions=True)
        systems, silent = [], []
        for m, r in zip(use, got):
            name = MODELS[m][0]
            if isinstance(r, BaseException):
                silent.append({"name": name, "why": plain.why(r)})
                continue
            c = count(r, start, end, conds)
            if c["n"] < 10:
                silent.append({"name": name, "why": "too few complete runs"})
                continue
            systems.append({"name": name, "read": r["read"], **c})
        if self.spent():
            await asyncio.to_thread(self._save)
        if not systems:
            return {"ok": False, "error": silent[0]["why"] if silent else "no runs for this time", "silent": silent}
        a = systems[0]
        what = " and ".join(said(c) for c in conds)
        if a["hit"] in (0, a["n"]):
            text = f"{'None' if not a['hit'] else 'All'} of the {a['n']} runs: {what}. That is {word(a['pct'])}, not {'impossible' if not a['hit'] else 'certain'}."
        else:
            text = f"{a['hit']} of {a['n']} runs: {what}. That is {a['pct']}%, {word(a['pct'])}."
        apart = abs(a["pct"] - systems[1]["pct"]) if len(systems) > 1 else 0
        if apart >= 25:
            text += f" {systems[1]['name']} sees it differently: {systems[1]['pct']}%. Treat this as open."
        elif len(systems) > 1:
            text += f" {systems[1]['name']}: {systems[1]['hit']} of {systems[1]['n']}."
        self.last = {"ok": True, "place": str(place)[:80], "lat": lat, "lon": lon, "start": start, "end": end, "conds": [{**c, "say": said(c), "unit": KINDS[c["kind"]][4]} for c in conds], "what": what, "pct": a["pct"], "word": word(a["pct"]), "systems": systems,
                     "silent": silent, "apart": apart >= 25, "text": text, "at": self.now(), "source": "Open-Meteo Ensemble API", "url": "https://open-meteo.com/", "licence": "CC BY 4.0", "limit": LIMIT}
        return self.last

    async def happened(self, spec: dict) -> dict:
        """Did it happen? Asked from Open-Meteo's analysis of the past hours. It is a model's picture of the past, no rain gauge, and says so."""
        conds = clean(spec.get("conds"))
        if isinstance(conds, str) or spec["end"] > self.now() - 7200:
            return {"ok": False, "error": "it is not over yet"}
        if not self.ready():
            return {"ok": False, "off": True, "error": OFF}
        if self.now() - spec["start"] > 80 * 86400:
            return {"ok": False, "error": "this is too long ago to look up"}
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M", time.gmtime(t))                       # noqa: E731
        p = {"latitude": spec["lat"], "longitude": spec["lon"], "hourly": ",".join(dict.fromkeys(KINDS[c["kind"]][1] for c in conds)), "timeformat": "unixtime", "timezone": "GMT",
             "start_hour": iso(spec["start"] // 3600 * 3600), "end_hour": iso(-(-spec["end"] // 3600) * 3600)}
        url = PAST
        if self.key() and self.base() == PAID:
            p["apikey"], url = self.key(), "https://customer-api.open-meteo.com/v1/forecast"
        try:
            c = count((await self._get(url, p)).get("hourly") or {}, spec["start"], spec["end"], conds)
        except Exception as e:
            return {"ok": False, "error": plain.why(e)}
        if c["n"] != 1:
            return {"ok": False, "error": "the past hours are not complete"}
        return {"ok": True, "happened": c["hit"] == 1, "by": "Open-Meteo's analysis of those hours", "values": [f"{v:g} {KINDS[x['kind']][4]}" for v, x in zip(c["runs"][0][0], conds)]}


def shown(d: dict | None) -> dict | None:
    """The answer for a page: without the coordinates, which may be the operator's own."""
    return {k: v for k, v in d.items() if k not in ("lat", "lon")} if d else None


def get(state: dict) -> Odds:
    if state.get("odds") is None:
        state["odds"] = Odds(state)
    return state["odds"]


# ── a sentence ────────────────────────────────────────────────────────────────
_DAY = r"today|tonight|tomorrow(?: (?:morning|afternoon|evening|night))?|this (?:morning|afternoon|evening)|(?:on |next )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?: (?:morning|afternoon|evening|night))?"
_BARE = r"tomorrow|(?:on |next )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
_CLOCK = r"\d{1,2}(?::\d{2})?(?: ?[ap]\.?m\.?)?"
_ASK = re.compile(rf"^(?:what(?:'s| is| are) the (?:odds|chances?)|how likely is it|(?:give me )?the odds|odds) (?:that |of |for )?(?:it |it's |the )?(?P<c>.+?)(?: (?P<d>{_DAY}))(?: (?:from |between |at )?(?P<a>{_CLOCK})(?: ?(?:to|and|until|till|-) ?(?P<b>{_CLOCK}))?)?(?: in (?P<p>[\w .,'-]{{2,60}}))?$", re.I)
_COND = [("dry", r"(?:staying|stays?|being|is|remains?|will stay|will be) dry|no rain|(?:it )?(?:does not|doesn't|will not|won't) rain|dry(?: weather)?"), ("rain", r"(?:rain(?:s|ing)?|will rain)(?: (?:over|more than|at least|of) (?P<n>[\d.]+) ?mm)?"),
         ("warmer", r"(?:gets? |goes |being |is |will (?:be|get) )?(?:hotter|warmer|above|over) (?:than )?(?P<n>-?[\d.]+)(?: ?(?:°c?|degrees(?: celsius)?))?"), ("colder", r"(?:gets? |goes |being |is |will (?:be|get) )?(?:colder|cooler|below|under) (?:than )?(?P<n>-?[\d.]+)(?: ?(?:°c?|degrees(?: celsius)?))?"),
         ("calm", r"(?:wind|gusts?) (?:staying |stays? |stay )?(?:below|under) (?P<n>[\d.]+)(?: ?km/?h)?"), ("windy", r"(?:wind|gusts?) (?:of |over |above |reach(?:ing|es)? )+(?P<n>[\d.]+)(?: ?km/?h)?"), ("clear", r"(?:a )?clear sk(?:y|ies)|(?:sky|skies) (?:being |is |are |stays? )?clear")]


def _hm(s: str, other: str = "") -> int | None:
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))? ?(?:([ap])\.?m\.?)?", (s or "").strip(), re.I)
    if not m:
        return None
    h, mi, ap = int(m[1]), int(m[2] or 0), m[3] or ("p" if re.search(r"p\.?m", other, re.I) and int(m[1]) < 12 else None)
    if h > 24 or mi > 59 or m[3] and not 1 <= h <= 12:
        return None
    return (h % 12 + (12 if ap.lower() == "p" else 0) if ap else h) * 60 + mi


def span(a: int, b: int | None, ap, part: str = "") -> tuple[int, int | None]:
    """The minutes of the day two clock times mean. ap: which of the two was said with am or pm; part: "afternoon", "evening" or "night" when the sentence names it (tonight is "night")."""
    if part in ("afternoon", "evening", "night") and not any(ap):                      # "tomorrow evening from 6 to 9", "tonight at 12"
        up = lambda x: x + (720 if x < 600 else 0) if part == "afternoon" else x + (1440 if part == "night" and x < 300 else 720 if x < 780 else 0)      # noqa: E731
        a, b = up(a), None if b is None else up(b)
    elif part in ("evening", "night"):                                                 # "tomorrow night at 1 am" is the night after tomorrow
        late = a < 300
        a, b = a + (1440 if late else 720 if not ap[0] and a < 720 else 0), b + 1440 if late and b is not None else b
    elif b is not None and a > b and ap[1] and not ap[0]:                              # "11 to 2 pm", "11 to 2 am"
        a += -720 if a >= 720 else 720
    while b is not None and b <= a:
        b += 1440 if ap[1] or not part and not ap[0] and a >= 780 else 720             # "6 pm to 9", "11 to 2": the next 9 and the next 2 on the clock
    return a, b


def understand(text: str, now: float) -> dict | None:
    """"what are the odds it stays dry tomorrow from 5 to 8 pm in Pune" → {conds, start, end, place, when}. None unless the whole sentence is understood."""
    s = re.sub(r"\s+", " ", (text or "").replace("\u2019", "'")).strip(" .?!")
    if re.search(r"\bday after\b", s, re.I):                                       # "in Goa the day after tomorrow" is not tomorrow
        return None
    s = re.sub(rf" (?:in the (morning|afternoon|evening)|at (night)) ({_BARE})$", r" \3 \1\2", s, flags=re.I)
    s = re.sub(rf"\b({_BARE}) (?:in the (morning|afternoon|evening)|at (night))\b", r"\1 \2\3", s, flags=re.I)                    # "tomorrow in the evening" names no place
    s = re.sub(rf"( in [\w .,'-]{{2,60}}?)( (?:at|from|between) {_CLOCK}(?: ?(?:to|and|until|till|-) ?{_CLOCK})?)$", r"\2\1", s, flags=re.I)      # "… tomorrow in Goa at 5 pm"
    clock = lambda x: re.sub(rf"( (?:at|from|between) {_CLOCK}(?: ?(?:to|and|until|till|-) ?{_CLOCK})?)( (?:{_DAY}))(?= in |$)", r"\2\1", x, flags=re.I)      # noqa: E731
    s = clock(re.sub(rf"^(.+?)( in (?!the |an? |\d)[\w .,'-]{{2,60}}?)( (?:{_DAY})(?: .*)?)$", r"\1\3\2", clock(s), flags=re.I))      # "… of rain in Goa tomorrow", "… at 5 pm tomorrow"
    m = _ASK.match(s)
    if not m:
        return None
    conds = []
    for part in re.split(r" and (?:the |it )?", m["c"], flags=re.I):
        for k, rx in _COND:
            c = re.fullmatch(rx, part.strip(), re.I)
            if c:
                g = c.groupdict().get("n")
                conds.append({"kind": k, "limit": float(g) if g and re.fullmatch(r"-?\d+(?:\.\d+)?", g) else None})
                break
        else:
            return None
    day, base = m["d"].lower().removeprefix("on ").removeprefix("next "), datetime.fromtimestamp(now)
    part = next((p for p in ("morning", "afternoon", "evening", "night") if p in day), "")
    first = day.split()[0]
    d0 = base.replace(hour=0, minute=0, second=0, microsecond=0)
    if first == "tomorrow":
        d0 += timedelta(days=1)
    elif first in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"):
        d0 += timedelta(days=(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday").index(first) - base.weekday()) % 7)
    a, b = {"morning": (360, 720), "afternoon": (720, 1080), "evening": (1080, 1440), "night": (1260, 1740)}.get("" if first == "tonight" else part, (1080, 1560) if first == "tonight" else (420, 1320))
    if m["a"]:
        a, b = _hm(m["a"], m["b"] or ""), _hm(m["b"]) if m["b"] else None
        if a is None or m["b"] and b is None:
            return None
        a, b = span(a, b, [bool(re.search(r"[ap]\.?m", x or "", re.I)) for x in (m["a"], m["b"])], part)
        b = a + 60 if b is None else b
    start, end = (d0 + timedelta(minutes=a)).timestamp(), (d0 + timedelta(minutes=b)).timestamp()
    if first.endswith("day") and first != "today" and (end <= now or d0.date() == base.date() and re.search(r"\bnext ", m["d"], re.I)):      # "Thursday" said on a Thursday is today while that is still ahead
        start, end = ((d0 + timedelta(days=7, minutes=x)).timestamp() for x in (a, b))
    if end <= now or re.search(r"\b(?:morning|afternoon|evening|night|in)\b", m["p"] or "", re.I):
        return None
    start = max(start, now)
    return {"conds": conds, "start": start, "end": end, "place": (m["p"] or "").strip()}
