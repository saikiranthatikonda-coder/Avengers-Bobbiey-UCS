"""WORLD MONITOR · OSINT (v9.2) — open-source intelligence feeds, correlated with BUCS's own live data.
Inspired by open OSINT dashboards (World Monitor and others); every source here is free, keyless and
was verified to answer before it was added. Nothing is simulated; every item names its source and time.

  military   adsb.lol /v2/mil — military aircraft transmitting ADS-B right now (community receivers;
             many military flights never broadcast, so absence proves nothing). Grouped by theatre and
             role (tanker · ISR · AWACS · transport · fighter · helicopter), emergency squawks flagged.
  pulse      GDELT DOC 2.0 — the world's news in 65 languages, re-queried every 30 min per topic
             (conflict · protest · cyber · disaster · energy): latest headlines + coverage volume, with
             SURGE = last-6-hour coverage ÷ the 3-day average. GDELT allows one request per 5 s, so
             requests are queued 7 s apart.
  hotspots   countries named in those headlines (last 24 h), counted per topic.
  cables     TeleGeography submarine cable map (GeoJSON, refreshed daily) — and CABLES AT RISK: live
             M6+ earthquakes / high-severity disasters within 250 km of a cable route.
  risk       BUCS Country Risk Index — an indicative 0–100 score per country built only from the live
             signals above + disaster alerts + internet outages, with every factor shown. Not an
             official rating.
  tv         live news channels (official YouTube live streams, privacy-enhanced embed).

Demand-driven: feeds are only polled while a dashboard shows the panel, an agent asked (15 min) or the
correlation engine needs them (`keep`). How often the military picture is asked for is decided by the one
daily allowance for adsb.lol (adsbgate.py): every 5 minutes while somebody looks, every 10 otherwise.

  GET /api/osint            everything (military rows are compact)
  GET /api/osint/cables     cable GeoJSON (large, cached by the browser)
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import time
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response
import adsbgate
import plain
import tracks

HERE = Path(__file__).resolve().parent
CABLE_CACHE = HERE / ".update" / "osint_cables.json"
STATE_CACHE = HERE / ".update" / "osint_state.json"      # last pulse + military + coverage baseline (v9.5)
UA = "BUCS-OSINT/1.0 (+local dashboard; read-only)"
DEMAND_WINDOW = 900
PULSE_TTL, CABLE_TTL = 1800, 86400
GDELT_GAP = 12.0          # GDELT asks for ≤1 request / 5 s; shared IPs need more headroom
PULSE_RETRY = 300         # v10: a topic that got no answer is asked again after 5 min, then 10, 20; the others wait for their turn
RISK_KM = 250
RISK_SCALE = 20.0         # points for a score of 63; see risk_index

MIL_URL = "https://api.adsb.lol/v2/mil"
GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
CABLE_URL = "https://www.submarinecablemap.com/api/v3/cable/cable-geo.json"

TOPICS = [
    ("conflict", "CONFLICT", '(airstrike OR shelling OR "military offensive" OR clashes OR "armed forces" OR missile OR drone strike)'),
    ("protest", "PROTEST", "(protest OR protesters OR riot OR demonstrators OR strike action)"),
    ("cyber", "CYBER", '(cyberattack OR ransomware OR "data breach" OR hackers OR "zero-day")'),
    ("disaster", "DISASTER", "(earthquake OR flood OR cyclone OR wildfire OR tsunami OR landslide)"),
    ("energy", "ENERGY", '("oil price" OR pipeline OR OPEC OR "gas supply" OR "power outage" OR blackout)'),
]
CHANNELS = [  # verified channel IDs (og:title checked)
    ("Al Jazeera English", "UCNye-wNBqNL5ZzHSJj3l8Bg"), ("DW News", "UCknLrEdhRCp1aegoMqRaCZg"),
    ("France 24 English", "UCQfwfsi5VrQ8yKZ-UWmAEFg"), ("Sky News", "UCoMdktPbSTixAyNGwb-UYkQ"),
    ("WION", "UC_gUM8rL-Lrg6O3adPW9K1g"), ("NDTV 24x7", "UCZFMm1mMw0F81Z37aaEzTUA"),
    ("ABC News Australia", "UCVgO39Bk5sMo66-6o6Spn6Q"), ("Bloomberg Television", "UCIALMKvObZNtJ6AmdCLP7Lg"),
    ("euronews", "UCSrZ3UV4jOidv8ppoVuvW9Q"),
]
THEATRES = [  # first match wins: (name, lat0, lat1, lon0, lon1)
    ("Middle East", 12, 42, 25, 63), ("Europe", 35, 72, -25, 45), ("Africa", -36, 37, -20, 52),
    ("Indo-Pacific", -50, 55, 63, 180), ("Americas", -60, 75, -170, -30), ("Arctic / other", -90, 90, -180, 180),
]
ROLES = [
    ("tanker", r"^(K35R|KC35|KC46|K46|A332|MRTT|KC10|DC10|KC30|A310|K30|KC39|KC2|A400)$"),
    ("ISR / recon", r"^(R135|RC35|RC135|P8|P8A|E8|RQ4|Q4|GLOB|MQ9|MQ4|U2|EP3|E2|E6|E6B|E8C|CL60|C12|U28|P3|PC12|B350|DH8)$"),
    ("AWACS", r"^(E3TF|E3CF|E3|E7|E767|A50)$"),
    ("transport", r"^(C17|C5|C5M|C130|C30J|C2|A400|KC13|C160|C295|CN35|C27J|C40|C32|C37|C17A|B703|IL76|Y20|AN12|AN26|AN124)$"),
    ("fighter", r"^(F16|F15|F18|FA18|F35|F22|EUFI|TYPH|RFAL|GRIP|MIR2|SU27|SU30|SU35|MG29|TOR|F2|J10|JF17)$"),
    ("helicopter", r"^(H60|S70|UH60|MH60|HH60|CH47|H47|AS32|NH90|EC35|EC45|H145|EC55|A139|A169|H64|AH64|UH1|H1|LYNX|AW01|MI8|MI17|V22|AS65|H135)$"),
    ("trainer", r"^(PC21|PC9|PC7|TEX2|T6|CT4|DA40|DA42|G120|M346|K8|HAWK|T38|L39|SR22|TUCA|PC12T)$"),
    ("VIP / liaison", r"^(GLF[2-6]|GLEX|GL5T|GL7T|C68A|C56X|C25[A-C]|LJ35|LJ45|B762|B737|B752|A319|A320|F900|FA7X|CL35|E35L|BE20|B350)$"),
]
EMERGENCY = {"7500": "hijack", "7600": "radio failure", "7700": "general emergency"}
COUNTRIES = [
    "Afghanistan", "Algeria", "Argentina", "Armenia", "Australia", "Azerbaijan", "Bangladesh", "Belarus", "Brazil", "Burkina Faso",
    "Cameroon", "Canada", "Chad", "Chile", "China", "Colombia", "Congo", "Cuba", "Egypt", "Ethiopia", "France", "Georgia",
    "Germany", "Ghana", "Greece", "Haiti", "India", "Indonesia", "Iran", "Iraq", "Israel", "Italy", "Japan", "Jordan", "Kenya",
    "Lebanon", "Libya", "Mali", "Mexico", "Moldova", "Mozambique", "Myanmar", "Nepal", "Niger", "Nigeria", "North Korea",
    "Pakistan", "Palestine", "Gaza", "Peru", "Philippines", "Poland", "Russia", "Saudi Arabia", "Serbia", "Somalia",
    "South Africa", "South Korea", "Spain", "Sri Lanka", "Sudan", "South Sudan", "Syria", "Taiwan", "Thailand", "Tunisia",
    "Turkey", "Ukraine", "United Kingdom", "United States", "Venezuela", "Vietnam", "Yemen", "Kosovo", "Bolivia", "Ecuador",
]
ALIASES = {"US": "United States", "U.S.": "United States", "USA": "United States", "America": "United States", "UK": "United Kingdom",
           "Britain": "United Kingdom", "Russian": "Russia", "Ukrainian": "Ukraine", "Chinese": "China", "Israeli": "Israel",
           "Iranian": "Iran", "Indian": "India", "Pakistani": "Pakistan", "Syrian": "Syria", "Turkish": "Turkey", "Türkiye": "Turkey",
           "Palestinian": "Palestine", "Gaza": "Palestine", "DR Congo": "Congo", "DRC": "Congo", "Burma": "Myanmar",
           "Taiwanese": "Taiwan", "Japanese": "Japan", "Korean": "South Korea", "Pyongyang": "North Korea", "Kyiv": "Ukraine",
           "Moscow": "Russia", "Beijing": "China", "Tehran": "Iran", "Kremlin": "Russia", "Sudanese": "Sudan", "Yemeni": "Yemen",
           "Houthi": "Yemen", "Houthis": "Yemen", "Lebanese": "Lebanon", "Hezbollah": "Lebanon", "Venezuelan": "Venezuela"}
_CRX = re.compile(r"\b(" + "|".join(sorted({re.escape(c) for c in COUNTRIES} | {re.escape(a) for a in ALIASES}, key=len, reverse=True)) + r")\b")


def countries_in(text: str) -> set[str]:
    out = set()
    for m in _CRX.findall(text or ""):
        c = ALIASES.get(m, m)
        out.add("Palestine" if c == "Gaza" else c)
    return out


def theatre(lat: float, lon: float) -> str:
    for name, a0, a1, o0, o1 in THEATRES:
        if a0 <= lat <= a1 and o0 <= lon <= o1:
            return name
    return "Arctic / other"


def role(t: str) -> str:
    t = (t or "").upper()
    for name, rx in ROLES:
        if re.match(rx, t):
            return name
    return "other"


def parse_mil(payload: dict, fetched: float | None = None) -> dict:
    """fetched: when the answer came; with it every row gets fix_t, the time of its position."""
    rows, by_theatre, by_role, emerg = [], {}, {}, []
    for a in (payload or {}).get("ac") or []:
        lat, lon = a.get("lat"), a.get("lon")
        if lat is None or lon is None:
            continue
        on_ground = a.get("alt_baro") == "ground"
        rl, th = role(a.get("t")), theatre(lat, lon)
        sq = str(a.get("squawk") or "")
        em = EMERGENCY.get(sq) or (a.get("emergency") if a.get("emergency") not in (None, "none") else None)
        row = {"hex": a.get("hex"), "cs": (a.get("flight") or "").strip(), "reg": a.get("r"), "type": a.get("t"), "role": rl,
               "lat": round(lat, 4), "lon": round(lon, 4), "alt_ft": None if on_ground else a.get("alt_baro"),
               "gs_kt": a.get("gs"), "track": a.get("track"), "ground": on_ground, "theatre": th, "squawk": sq or None, "emergency": em}
        if fetched is not None and isinstance(a.get("seen_pos"), (int, float)):
            row["fix_t"] = round(fetched - a["seen_pos"], 1)
        rows.append(row)
        if not on_ground:
            by_theatre[th] = by_theatre.get(th, 0) + 1
            by_role[rl] = by_role.get(rl, 0) + 1
        if em:
            emerg.append(row)
    return {"rows": rows[:2500], "airborne": sum(1 for r in rows if not r["ground"]), "total": len(rows),
            "by_theatre": dict(sorted(by_theatre.items(), key=lambda kv: -kv[1])), "by_role": dict(sorted(by_role.items(), key=lambda kv: -kv[1])),
            "emergencies": emerg[:20], "server_time": (payload or {}).get("now")}


def parse_artlist(payload: dict) -> list[dict]:
    out = []
    for a in (payload or {}).get("articles") or []:
        t = re.sub(r"\s+", " ", a.get("title") or "").strip()
        u = a.get("url") or ""
        if not t or not u.startswith(("http://", "https://")):
            continue
        sd = a.get("seendate") or ""
        try:
            ts = time.mktime(time.strptime(sd, "%Y%m%dT%H%M%SZ")) - time.timezone
        except ValueError:
            ts = None
        out.append({"title": t[:220], "url": u, "domain": a.get("domain"), "country": a.get("sourcecountry"),
                    "lang": a.get("language"), "ts": ts, "mentions": sorted(countries_in(t))})
    return out


def surge(payload: dict) -> dict | None:
    """last-6h mean coverage ÷ mean of the rest of the window (GDELT timelinevolinfo, 15-min steps)."""
    tl = (payload or {}).get("timeline") or []
    pts = [p.get("value") for p in (tl[0].get("data") if tl else []) or [] if isinstance(p.get("value"), (int, float))]
    if len(pts) < 30:
        return None
    recent, base = pts[-24:], pts[:-24]
    b = sum(base) / len(base) if base else 0
    r = sum(recent) / len(recent)
    return {"ratio": round(r / b, 2) if b > 0 else None, "recent": round(r, 4), "baseline": round(b, 4), "points": len(pts),
            "spark": [round(v, 4) for v in pts[-96::4]]}


def _hav(a1, o1, a2, o2):
    p1, p2 = math.radians(a1), math.radians(a2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(o2 - o1) / 2) ** 2
    return 6371 * 2 * math.asin(min(1, math.sqrt(h)))


def cable_index(geo: dict) -> list[dict]:
    """per cable: name + sampled vertices (for distance checks) + bbox."""
    idx = []
    for f in (geo or {}).get("features") or []:
        g = f.get("geometry") or {}
        lines = g.get("coordinates") or []
        if g.get("type") == "LineString":
            lines = [lines]
        pts = [p for ln in lines for p in ln[::3] if isinstance(p, list) and len(p) >= 2]
        if not pts:
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        idx.append({"id": (f.get("properties") or {}).get("id"), "name": (f.get("properties") or {}).get("name"),
                    "pts": pts, "bbox": (min(xs), min(ys), max(xs), max(ys))})
    return idx


def cables_at_risk(idx: list[dict], events: list[dict], km: float = RISK_KM) -> list[dict]:
    out = []
    pad = km / 100
    for e in events:
        la, lo = e.get("lat"), e.get("lon")
        if la is None or lo is None:
            continue
        near = []
        for c in idx:
            x0, y0, x1, y1 = c["bbox"]
            if not (x0 - pad <= lo <= x1 + pad and y0 - pad <= la <= y1 + pad):
                continue
            d = min(_hav(la, lo, p[1], p[0]) for p in c["pts"])
            if d <= km:
                near.append((round(d), c["name"]))
        if near:
            near.sort()
            out.append({"event": e.get("title"), "severity": e.get("sev_label"), "source": e.get("source"), "lat": la, "lon": lo,
                        "time": e.get("time"), "cables": [{"name": n, "km": d} for d, n in near[:6]], "n_cables": len(near)})
    out.sort(key=lambda r: (-r["n_cables"], r["cables"][0]["km"]))
    return out[:15]


def mention_counts(pulse: dict) -> dict[str, dict[str, int]]:
    """{country: {topic: headline mentions}} from the current 24-h pulse."""
    out: dict[str, dict[str, int]] = {}
    for topic, d in (pulse or {}).items():
        for a in d.get("articles") or []:
            for c in a.get("mentions") or []:
                out.setdefault(c, {})
                out[c][topic] = out[c].get(topic, 0) + 1
    return out


def risk_index(pulse: dict, disasters: list[dict], baseline: dict | None = None) -> list[dict]:
    """Indicative 0–100 score per country, corrected for news-coverage bias (v9.5).

    English-language news mentions some countries far more than others every day. So headline
    pressure counts only CONFLICT (×3) and PROTEST (×2) mentions, scaled by how unusual today is:
      · with ≥3 days of history: today ÷ that country's own daily average (an anomaly, capped ×4)
      · before that: the conflict+protest share of the country's own headlines (a country that is
        only in the news for cyber or energy stories gets no headline pressure)
    Hard signals are not coverage-biased and count as they are: internet outages ×2, disaster
    alerts (≥ medium) ×1.5. Cyber / disaster / energy headlines add only ×0.3 each.

    v10: the scale is fixed. It used to be relative to the top country, so somebody was always at
    100 and HIGH, even on a day with one single alert. Now one alert is 7, one outage 10, eight
    conflict headlines about nothing else 70 (HIGH), and nothing reaches 100 by itself."""
    counts = mention_counts(pulse)
    base = baseline or {}
    acc: dict[str, dict] = {}
    for c, t in counts.items():
        cp = t.get("conflict", 0) + t.get("protest", 0)
        total = sum(t.values())
        r = acc.setdefault(c, {"country": c, "factors": {}, "raw": 0.0})
        if cp:
            hist = base.get(c)
            if hist and hist.get("days", 0) >= 3:
                usual = hist["cp_avg"]
                scale = min(4.0, (cp + 1) / (usual + 1))
                r["factors"][f"conflict/protest headlines {cp} (usual {usual:.1f}/day, ×{scale:.1f})"] = cp
            else:
                scale = cp / total
                r["factors"][f"conflict/protest headlines {cp} ({round(scale * 100)}% of its {total} headlines)"] = cp
            r["raw"] += (3.0 * t.get("conflict", 0) + 2.0 * t.get("protest", 0)) * scale
        soft = total - cp
        if soft:
            r["factors"][f"other headlines {soft}"] = soft
            r["raw"] += 0.3 * soft
    for it in disasters or []:
        txt = f"{it.get('title', '')} {it.get('detail', '')}"
        for c in countries_in(txt):
            r = acc.setdefault(c, {"country": c, "factors": {}, "raw": 0.0})
            if it.get("type") == "outage":
                r["factors"]["internet outages"] = r["factors"].get("internet outages", 0) + 1
                r["raw"] += 2.0
            elif it.get("category") == "physical" and (it.get("severity") or 0) >= 2:
                r["factors"]["disaster alerts (≥ medium)"] = r["factors"].get("disaster alerts (≥ medium)", 0) + 1
                r["raw"] += 1.5
    out = []
    for r in sorted((r for r in acc.values() if r["raw"] > 0), key=lambda r: -r["raw"])[:25]:
        score = round(100 * (1 - math.exp(-r["raw"] / RISK_SCALE)))
        out.append({"country": r["country"], "score": score, "level": "HIGH" if score >= 70 else "ELEVATED" if score >= 40 else "WATCH",
                    "factors": dict(sorted(r["factors"].items(), key=lambda kv: -kv[1]))})
    return out


def update_baseline(hist: dict, pulse: dict, day: str) -> dict:
    """hist = {"days": {YYYY-MM-DD: {country: conflict+protest count}}} — keep the day's maximum
    (the pulse is a rolling 24-h window); 14 days kept. Returns per-country averages."""
    days = hist.setdefault("days", {})
    today = days.setdefault(day, {})
    for c, t in mention_counts(pulse).items():
        today[c] = max(today.get(c, 0), t.get("conflict", 0) + t.get("protest", 0))
    for d in sorted(days)[:-14]:
        days.pop(d, None)
    past = [v for d, v in days.items() if d != day]
    avg: dict[str, dict] = {}
    for c in {c for v in past for c in v}:
        avg[c] = {"cp_avg": sum(v.get(c, 0) for v in past) / len(past), "days": len(past)}
    return avg


class Osint:
    def __init__(self, state: dict | None = None, fetch=None, now=time.time):
        self.state = state if state is not None else {}
        self._fetch, self.now = fetch, now
        self.demand = self.needed = 0.0
        self._mil_saved = 0.0
        self.mil: dict = {"status": "pending"}
        self.pulse: dict[str, dict] = {}
        self.pulse_meta: dict = {"status": "pending"}
        self.cables_geo: dict | None = None
        self.cable_idx: list[dict] = []
        self.cable_meta: dict = {"status": "pending"}
        self._gdelt_last = 0.0
        self._tries = 0
        self._task = None
        self.baseline_hist: dict = {}
        self.baseline: dict = {}
        self._load_state()

    # v9.5 · instant start: the last results are shown (with their age) while fresh data loads
    def _load_state(self) -> None:
        if self._fetch is not None:                                # made-up answers never mix with the kept picture
            return
        try:
            d = json.loads(STATE_CACHE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(d.get("pulse"), dict) and d["pulse"]:
            self.pulse = {k: {**v, "status": "cached"} for k, v in d["pulse"].items()}
            self.pulse_meta = {**(d.get("pulse_meta") or {}), "status": "cached"}
        if isinstance(d.get("mil"), dict) and d["mil"].get("fetched_at"):
            self.mil = {**d["mil"], "status": "cached"}
        self.baseline_hist = d.get("baseline") or {}
        if self.pulse:
            self.baseline = update_baseline(self.baseline_hist, {}, time.strftime("%Y-%m-%d"))

    def _save_state(self) -> None:
        if self._fetch is not None:
            return
        try:
            STATE_CACHE.parent.mkdir(parents=True, exist_ok=True)
            STATE_CACHE.write_text(json.dumps({"pulse": self.pulse, "pulse_meta": self.pulse_meta,
                                               "mil": {k: v for k, v in self.mil.items() if k != "status"},
                                               "baseline": self.baseline_hist}), encoding="utf-8")
        except OSError:
            pass

    async def _get(self, url: str, params: dict | None = None):
        if self._fetch:
            return await self._fetch(url, params)
        import httpx
        async with httpx.AsyncClient(timeout=30.0, headers={"User-Agent": UA}, follow_redirects=True) as c:
            r = await c.get(url, params=params)
            return r.status_code, (r.json() if "json" in r.headers.get("content-type", "") else r.text)

    def touch(self) -> None:
        """Somebody looks."""
        self.demand = self.now()

    def keep(self) -> None:
        """Another part of BUCS needs the feeds, but nobody looks at them."""
        self.needed = self.now()

    def looked(self) -> bool:
        return self.now() - self.demand < DEMAND_WINDOW

    def wanted(self) -> bool:
        return self.looked() or self.now() - self.needed < DEMAND_WINDOW

    @property
    def gate(self) -> adsbgate.AdsbGate:
        return adsbgate.of(self.state, self._fetch is not None, self.now)

    async def refresh_mil(self) -> None:
        try:
            code, d = await self.gate.ask("mil", MIL_URL, lambda head: self._fetch(MIL_URL, None) if self._fetch else adsbgate.fetch(MIL_URL, head, UA, 30.0), self.looked())
            if code != 200 or not isinstance(d, dict):
                raise RuntimeError(f"HTTP {code}")
            t = self.now()
            self.mil = {"status": "ok", "fetched_at": t, **parse_mil(d, t)}
            tracks.keep_adsb(self.state, "mil", d, t, {"": self.mil["airborne"], **{x[0]: 0 for x in THEATRES}, **self.mil["by_theatre"]})
            if t - self._mil_saved > 590:
                self._mil_saved = t
                self._save_state()
        except adsbgate.Wait as e:                             # not our turn: what is there stays, with its age
            if not self.mil.get("fetched_at"):
                self.mil = {**self.mil, "status": "error", "error": str(e)}
        except Exception as e:
            self.mil = {**self.mil, "status": "stale" if self.mil.get("fetched_at") else "error", "error": plain.why(e)}

    async def _gdelt(self, params: dict):
        wait = GDELT_GAP - (self.now() - self._gdelt_last)
        if wait > 0:
            await asyncio.sleep(wait)
        self._gdelt_last = self.now()
        code, d = await self._get(GDELT_URL, {**params, "format": "json"})
        for backoff in (30, 60):                          # honour the limit: back off, then retry
            if code != 429:
                break
            await asyncio.sleep(backoff)
            self._gdelt_last = self.now()
            code, d = await self._get(GDELT_URL, {**params, "format": "json"})
        if code != 200 or not isinstance(d, dict):
            raise RuntimeError(f"GDELT HTTP {code}")
        return d

    async def refresh_pulse(self, only: list | None = None) -> None:
        """Every topic, or only the ones that got no answer last time."""
        for key, label, q in TOPICS:
            if only and key not in only:
                continue
            entry = dict(self.pulse.get(key) or {"label": label})
            try:
                arts = parse_artlist(await self._gdelt({"query": q + " sourcelang:english", "mode": "artlist", "maxrecords": "30",
                                                        "timespan": "24h", "sort": "datedesc"}))
                entry.update(articles=arts, fetched_at=self.now(), status="ok", error=None)
                try:
                    entry["surge"] = surge(await self._gdelt({"query": q, "mode": "timelinevolinfo", "timespan": "3d"}))
                except Exception as e:
                    entry["surge_error"] = plain.why(e)[:80]
            except Exception as e:
                entry.update(status="stale" if entry.get("fetched_at") else "error", error=plain.why(e))
            self.pulse[key] = entry
        bad = [k for k, _, _ in TOPICS if (self.pulse.get(k) or {}).get("status") != "ok"]
        self._tries = self._tries + 1 if bad else 0
        self.pulse_meta = {"status": "ok" if len(bad) < len(TOPICS) else "error", "fetched_at": self.now(), "errors": len(bad), "failed": bad,
                           "oldest": min((v["fetched_at"] for v in self.pulse.values() if v.get("fetched_at")), default=None)}
        if bad:
            self.pulse_meta.update(error=f"{len(bad)} of {len(TOPICS)} topics got no answer ({self.pulse[bad[0]].get('error')})",
                                   next_try=self.now() + min(PULSE_RETRY * 2 ** (self._tries - 1), PULSE_TTL))
        if len(bad) < len(TOPICS):
            self.baseline = update_baseline(self.baseline_hist, self.pulse, time.strftime("%Y-%m-%d", time.localtime(self.now())))
        self._save_state()

    async def refresh_cables(self) -> None:
        try:
            if CABLE_CACHE.exists() and self.now() - CABLE_CACHE.stat().st_mtime < CABLE_TTL:
                geo = json.loads(CABLE_CACHE.read_text(encoding="utf-8"))
            else:
                code, geo = await self._get(CABLE_URL)
                if code != 200 or not isinstance(geo, dict) or not geo.get("features"):
                    raise RuntimeError(f"HTTP {code}")
                CABLE_CACHE.parent.mkdir(parents=True, exist_ok=True)
                CABLE_CACHE.write_text(json.dumps(geo), encoding="utf-8")
            self.cables_geo = geo
            self.cable_idx = cable_index(geo)
            self.cable_meta = {"status": "ok", "fetched_at": CABLE_CACHE.stat().st_mtime if CABLE_CACHE.exists() else self.now(),
                               "count": len(self.cable_idx)}
        except Exception as e:
            self.cable_meta = {**self.cable_meta, "status": "stale" if self.cable_idx else "error", "error": plain.why(e)}

    def _disasters(self) -> list[dict]:
        eng = self.state.get("disaster")
        try:
            return eng.items(None) if eng else []
        except Exception:
            return []

    def snapshot(self) -> dict:
        dis = self._disasters()
        # earthquakes count by MAGNITUDE (M6+), not by the feed's severity: small felt quakes near a coast
        # are "significant" to USGS but no threat to a cable
        severe = [i for i in dis if i.get("category") == "physical" and i.get("lat") is not None and
                  ((i.get("mag") or 0) >= 6 if i.get("type") == "earthquake" else (i.get("severity") or 0) >= 3)]
        risk = cables_at_risk(self.cable_idx, severe) if self.cable_idx else []
        heads = sorted((dict(a, topic=k) for k, v in self.pulse.items() for a in v.get("articles") or []), key=lambda a: -(a.get("ts") or 0))
        hot: dict[str, dict] = {}
        for a in heads:
            for c in a["mentions"]:
                h = hot.setdefault(c, {"country": c, "n": 0, "topics": {}})
                h["n"] += 1
                h["topics"][a["topic"]] = h["topics"].get(a["topic"], 0) + 1
        unread = [l.lower() for k, l, _ in TOPICS if k in ("conflict", "protest") and not (self.pulse.get(k) or {}).get("fetched_at")]
        return {
            "generated": self.now(),
            "military": {k: v for k, v in self.mil.items() if k != "rows"} | {"rows": self.mil.get("rows", [])[:1500],
                         "source": "adsb.lol (community ADS-B, ODbL)", "url": "https://adsb.lol/",
                         "note": "only aircraft that broadcast ADS-B are visible; many military flights do not"},
            "pulse": {k: {**{kk: vv for kk, vv in v.items() if kk != "articles"}, "articles": (v.get("articles") or [])[:12]} for k, v in self.pulse.items()},
            "pulse_meta": {**self.pulse_meta, "source": "GDELT Project DOC 2.0 API", "url": "https://www.gdeltproject.org/",
                           "topics": [{"key": k, "label": l} for k, l, _ in TOPICS]},
            "headlines": heads[:30],
            "hotspots": sorted(hot.values(), key=lambda h: -h["n"])[:20],
            "cables": {**self.cable_meta, "source": "TeleGeography Submarine Cable Map", "url": "https://www.submarinecablemap.com/",
                       "at_risk": risk, "risk_km": RISK_KM},
            "risk": {"countries": risk_index(self.pulse, dis, self.baseline),
                     "baseline_days": max((v.get("days", 0) for v in self.baseline.values()), default=0),
                     "unread": unread,                      # the headlines that weigh most are missing: the scores are too low then
                     "note": "BUCS indicative index from live public signals (24 h), corrected for news-coverage bias; not an official rating"
                             + (f". Without {' and '.join(unread)} news so far" if unread else "")},
            "tv": [{"name": n, "channel": c} for n, c in CHANNELS],
        }

    def summary(self) -> str:
        s = self.snapshot()
        m = s["military"]
        surges = [f"{v.get('label')} ×{v['surge']['ratio']}" for v in self.pulse.values() if (v.get("surge") or {}).get("ratio") and v["surge"]["ratio"] >= 1.3]
        top = ", ".join(f"{r['country']} {r['score']}" for r in s["risk"]["countries"][:3])
        mute = ", ".join(l.lower() for k, l, _ in TOPICS if k in (self.pulse_meta.get("failed") or []))      # no answer is not "no surge"
        if m.get("status") in ("ok", "stale"):
            air = f"{m.get('airborne', 0)} military aircraft airborne on ADS-B"
        elif m.get("status") == "cached" and m.get("fetched_at"):
            air = f"{m.get('airborne', 0)} military aircraft on ADS-B (saved {round((self.now() - m['fetched_at']) / 60)} min ago, refreshing)"
        else:
            air = "military air not fetched yet"
        return (f"OSINT: {air}"
                + (f", {len(m.get('emergencies') or [])} squawking emergency" if m.get("emergencies") else "")
                + (f"; news surges: {', '.join(surges)}" if surges else "; no news surges" if self.pulse_meta.get("status") == "ok" else "; news pulse still loading")
                + (f" (no answer yet for {mute})" if mute and self.pulse_meta.get("status") == "ok" else "")
                + (f"; top risk: {top}" if top else "") + (f"; {plain.many(len(s['cables']['at_risk']), 'event')} near submarine cables" if s["cables"]["at_risk"] else "") + ".")

    async def loop(self) -> None:
        last = {"pulse": 0.0, "cables": 0.0}
        await asyncio.sleep(10)
        while True:
            try:
                if self.wanted():
                    t = self.now()
                    if t - last["cables"] > CABLE_TTL or not self.cable_idx:
                        last["cables"] = t
                        await self.refresh_cables()
                    if self.gate.due("mil", self.looked()):
                        await self.refresh_mil()
                    if self._task is None or self._task.done():
                        if t - last["pulse"] > PULSE_TTL:
                            last["pulse"] = t
                            self._task = asyncio.ensure_future(self.refresh_pulse())
                        elif self.pulse_meta.get("next_try") and t >= self.pulse_meta["next_try"]:
                            self._task = asyncio.ensure_future(self.refresh_pulse(self.pulse_meta["failed"]))
            except Exception as e:
                print(f"[osint] {type(e).__name__}: {e}")
            await asyncio.sleep(10)


def _engine(ctx) -> Osint:
    st = ctx["state"]
    if "osint" not in st:
        st["osint"] = Osint(st)
    return st["osint"]


async def start(ctx) -> None:
    await _engine(ctx).loop()


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/osint")
    async def osint_get():
        e = _engine(ctx)
        e.touch()
        if e.mil.get("status") in ("pending", "cached"):      # first open: don't make the operator wait for the loop
            await e.refresh_mil()
        return e.snapshot()

    @r.get("/api/osint/cables")
    async def osint_cables():
        e = _engine(ctx)
        e.touch()
        if not e.cables_geo:
            await e.refresh_cables()
        if not e.cables_geo:
            return JSONResponse({"error": "cable map unavailable", **e.cable_meta}, status_code=503)
        return Response(json.dumps(e.cables_geo), media_type="application/json", headers={"Cache-Control": "max-age=86400"})

    return r
