"""TRAVEL MODE · SURROUNDINGS (v9.9)

When the operator works from somewhere else for a few days, the PC usually cannot tell:
public-IP geolocation follows the mobile carrier (often a city hundreds of km away) and
Windows location falls back to the same IP guess. Travel mode lets the operator say where
they are (browser GPS when it is precise, or a place search) and for how long. Until the trip
ends, every location-aware part of BUCS follows it: /api/geo, weather, disaster "near you",
the surroundings radar and the maps. The trip ends on its own when its days are up.

The SURROUNDINGS brief gathers live, sourced facts about the place. Nothing is invented and
every section names its source and fetch time; a source that cannot be reached says so.
  place       the time zone (skydata.py) + the place name the operator chose
  weather     NOAA: now + 3-day outlook, sunrise/sunset, UV, rain chance
  air         NASA GEOS-CF: US AQI, PM2.5, PM10
  essentials  OpenStreetMap data: hospitals/clinics, pharmacies, police, fuel, ATMs/banks,
              EV charging, rail and bus stations within 5 km, nearest first. Tried in order:
              Photon (komoot), Nominatim (osm.org, max 1 request/s), then the Overpass servers.
              Public map services are often busy; a source that fails its first lookup is skipped
  hazards     the Disaster module's live feeds (USGS, GDACS, NASA EONET, NDMA Sachet)
              filtered to 500 km of the trip location
  news        Google News RSS search for the place name

Privacy: the trip lives only in .update/travel.json (private, never committed). Coordinates
sent to third parties are rounded to 0.01° (~1 km); the news search sends only the place name.
"""

from __future__ import annotations

import asyncio
import html
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import quote_plus

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import disaster
from atomicio import atomic_write_text
import plain

STORE = Path(__file__).resolve().parent / ".update" / "travel.json"
UA = "BUCS-Travel/1.0 (+local dashboard; read-only)"
MAX_DAYS = 30
ROUND = 2                    # decimals for coordinates sent to third parties (~1.1 km)
ESSENTIALS_KM = 5
HAZARD_KM = 500
TTL = {"weather": 900, "air": 1800, "essentials": 6 * 3600, "news": 1800, "place": 24 * 3600}
HTTP_TIMEOUT = httpx.Timeout(20.0, connect=6.0)
# Overpass instances in order; the main one is often "at capacity", mirrors come and go. An answer that is not
# Overpass JSON (an HTML error page) counts as a failure and the next server is tried.
OVERPASS_URLS = ["https://overpass-api.de/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
                 "https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
OVERPASS_TIMEOUT = httpx.Timeout(30.0, connect=6.0)
PHOTON_URL = "https://photon.komoot.io/reverse"
PHOTON_LIMIT = 8
PHOTON_GAP = 0.35            # Photon refuses bursts: one category at a time, a short gap, one retry
PARTIAL_TTL = 120
SOURCE_TIMEOUT = httpx.Timeout(12.0, connect=5.0)
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_GAP = 1.1          # usage policy: at most one request per second
NOMINATIM_AMENITIES = {"medical": ["hospital", "clinic"], "pharmacy": ["pharmacy"], "police": ["police"], "fuel": ["fuel"],
                       "cash": ["atm", "bank"], "ev": ["charging_station"], "transit": ["bus_station"]}            # a brief with a failed category is retried soon instead of cached for hours
PHOTON_TAGS = {"medical": ["amenity:hospital", "amenity:clinic", "amenity:doctors"], "pharmacy": ["amenity:pharmacy"],
               "police": ["amenity:police"], "fuel": ["amenity:fuel"], "cash": ["amenity:atm", "amenity:bank"],
               "ev": ["amenity:charging_station"], "transit": ["railway:station", "amenity:bus_station"]}
_COORDS = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,; ]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
RECENT_MAX = 8


def _key(q: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", (q or "").lower())).strip()


def place_lookup(q: str, recent: list | None = None) -> list[dict]:
    """Exact coordinates ("17.38, 78.48"), or places you set before (kept only in the private trip file, so a new
    development the public geocoders don't list yet can be found again by name). [] means: ask the geocoder."""
    q = (q or "").strip()
    m = _COORDS.match(q)
    if m:
        ll = _ll(m.group(1), m.group(2))
        if ll:
            return [{"name": f"{ll[0]:.5f}, {ll[1]:.5f}", "lat": ll[0], "lon": ll[1], "note": "exact coordinates you entered"}]
    k = _key(q)
    if len(k) < 3:
        return []
    out = []
    for r in recent or []:
        n = _key(r.get("name", ""))
        if n and (n.startswith(k) or k in n) and _ll(r.get("lat"), r.get("lon")):
            out.append({"name": r["name"], "lat": r["lat"], "lon": r["lon"], "note": "a place you set before"})
    return out


BG_WAIT = 6.0               # a slow section (nearby places) is awaited this long, then finishes in the background

AQI_BANDS = [(50, "GOOD", "Air quality is good."),
             (100, "MODERATE", "Acceptable; unusually sensitive people should limit long outdoor effort."),
             (150, "UNHEALTHY FOR SENSITIVE", "Sensitive groups should reduce long or heavy outdoor effort."),
             (200, "UNHEALTHY", "Everyone should reduce long or heavy outdoor effort."),
             (300, "VERY UNHEALTHY", "Avoid long outdoor effort; consider a mask outdoors."),
             (10_000, "HAZARDOUS", "Stay indoors where possible.")]

# category key -> (label, Overpass filters)
ESSENTIALS = [
    ("medical", "HOSPITALS & CLINICS", ['["amenity"~"^(hospital|clinic|doctors)$"]']),
    ("pharmacy", "PHARMACIES", ['["amenity"="pharmacy"]']),
    ("police", "POLICE", ['["amenity"="police"]']),
    ("fuel", "FUEL", ['["amenity"="fuel"]']),
    ("cash", "ATMS & BANKS", ['["amenity"~"^(atm|bank)$"]']),
    ("ev", "EV CHARGING", ['["amenity"="charging_station"]']),
    ("transit", "RAIL & BUS", ['["railway"="station"]', '["amenity"="bus_station"]']),
]

Fetcher = Callable[[str, str, dict | None, Any], Awaitable[tuple[int, Any]]]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _ll(lat, lon) -> tuple[float, float] | None:
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(la) and math.isfinite(lo)) or not (-90 <= la <= 90 and -180 <= lo <= 180):
        return None
    if la == 0 and lo == 0:
        return None
    return la, lo


def rounded(lat: float, lon: float) -> tuple[float, float]:
    return round(lat, ROUND), round(lon, ROUND)


def aqi_band(aqi) -> dict | None:
    if aqi is None:
        return None
    for top, label, advice in AQI_BANDS:
        if aqi <= top:
            return {"label": label, "advice": advice}
    return None


def basis(source: str | None) -> str:
    """What distances from this place are worth. "exact": GPS or typed coordinates. "centre": a place by its name, so its middle.
    "estimate": where your internet address seems to be, which can be another town."""
    return "exact" if source in ("gps", "coords") else "estimate" if source in ("ip-geo", "last-known", "detected") else "centre"


def _clean(s, n=120) -> str:
    s = re.sub(r"\s+", " ", html.unescape(str(s or ""))).strip()
    return s[:n]


def overpass_query(lat: float, lon: float, km: float = ESSENTIALS_KM) -> str:
    m = int(km * 1000)
    parts = []
    for _k, _l, filters in ESSENTIALS:
        for f in filters:
            parts.append(f"nwr(around:{m},{lat},{lon}){f};")
    return "[out:json][timeout:25];(" + "".join(parts) + ");out center tags 400;"


def _category(tags: dict) -> str | None:
    a, rw = tags.get("amenity"), tags.get("railway")
    if a in ("hospital", "clinic", "doctors"):
        return "medical"
    if a == "pharmacy":
        return "pharmacy"
    if a == "police":
        return "police"
    if a == "fuel":
        return "fuel"
    if a in ("atm", "bank"):
        return "cash"
    if a == "charging_station":
        return "ev"
    if rw == "station" or a == "bus_station":
        return "transit"
    return None


def parse_overpass(payload: dict, lat: float, lon: float, per_cat: int = 4) -> dict:
    """Group OSM elements by category; nearest first. Distances are from the rounded point."""
    groups: dict[str, list] = {k: [] for k, _l, _f in ESSENTIALS}
    seen = set()
    for el in (payload or {}).get("elements") or []:
        tags = el.get("tags") or {}
        cat = _category(tags)
        if not cat:
            continue
        la = el.get("lat", (el.get("center") or {}).get("lat"))
        lo = el.get("lon", (el.get("center") or {}).get("lon"))
        if _ll(la, lo) is None:
            continue
        name = _clean(tags.get("name:en") or tags.get("name") or tags.get("operator") or tags.get("brand"), 80)
        key = (cat, name.lower(), round(la, 3), round(lo, 3))
        if key in seen:
            continue
        seen.add(key)
        sub = tags.get("amenity") or ("railway station" if tags.get("railway") == "station" else "")
        groups[cat].append({
            "name": name or f"unnamed {sub.replace('_', ' ')}".strip(),
            "kind": sub.replace("_", " "),
            "km": round(haversine_km(lat, lon, la, lo), 1),
            "lat": round(la, 5), "lon": round(lo, 5),
            "open_24_7": tags.get("opening_hours") == "24/7",
            "emergency": tags.get("emergency") == "yes",
            "phone": _clean(tags.get("phone") or tags.get("contact:phone"), 40) or None,
            "osm": f"https://www.openstreetmap.org/{el.get('type', 'node')}/{el.get('id')}",
        })
    out = []
    for k, label, _f in ESSENTIALS:
        rows = sorted(groups[k], key=lambda r: r["km"])
        out.append({"key": k, "label": label, "count": len(rows), "nearest": rows[:per_cat]})
    return {"radius_km": ESSENTIALS_KM, "categories": out}


def parse_photon(features: list, lat: float, lon: float, km: float = ESSENTIALS_KM, per_cat: int = 4) -> tuple[int, list]:
    """Photon reverse results for one category → (count within km, nearest rows). Distances from the rounded point."""
    rows, seen = [], set()
    for f in features or []:
        pr = (f or {}).get("properties") or {}
        co = ((f or {}).get("geometry") or {}).get("coordinates") or []
        if len(co) < 2 or _ll(co[1], co[0]) is None:
            continue
        la, lo = float(co[1]), float(co[0])
        d = haversine_km(lat, lon, la, lo)
        if d > km:
            continue
        name = _clean(pr.get("name"), 80)
        key = (name.lower(), round(la, 3), round(lo, 3))
        if key in seen:
            continue
        seen.add(key)
        kind = str(pr.get("osm_value") or "").replace("_", " ")
        typ = {"N": "node", "W": "way", "R": "relation"}.get(pr.get("osm_type"), "node")
        rows.append({"name": name or f"unnamed {kind}".strip(), "kind": kind, "km": round(d, 1), "lat": round(la, 5), "lon": round(lo, 5),
                     "open_24_7": False, "emergency": False, "phone": None,
                     "osm": f"https://www.openstreetmap.org/{typ}/{pr.get('osm_id')}" if pr.get("osm_id") else None})
    rows.sort(key=lambda r: r["km"])
    return len(rows), rows[:per_cat]


def parse_nominatim(rows: list, lat: float, lon: float, km: float = ESSENTIALS_KM) -> list:
    """Nominatim search rows → Photon-shaped features so one parser handles both."""
    out = []
    for r in rows or []:
        try:
            la, lo = float(r.get("lat")), float(r.get("lon"))
        except (TypeError, ValueError):
            continue
        out.append({"geometry": {"coordinates": [lo, la]},
                    "properties": {"name": r.get("name") or "", "osm_value": r.get("type"), "osm_id": r.get("osm_id"),
                                   "osm_type": {"node": "N", "way": "W", "relation": "R"}.get(r.get("osm_type"), "N")}})
    return out


def parse_weather(d: dict) -> dict:
    cur = (d or {}).get("current") or {}
    daily = (d or {}).get("daily") or {}
    days = []
    for i, day in enumerate(daily.get("time") or []):
        def g(k):
            v = daily.get(k) or []
            return v[i] if i < len(v) else None
        days.append({"date": day, "code": g("weather_code"), "max_c": g("temperature_2m_max"), "min_c": g("temperature_2m_min"),
                     "rain_pct": g("precipitation_probability_max"), "rain_mm": g("precipitation_sum"),
                     "uv": g("uv_index_max"), "sunrise": g("sunrise"), "sunset": g("sunset"),
                     "wind_kmh": g("wind_speed_10m_max")})
    return {"temp_c": cur.get("temperature_2m"), "feels_c": cur.get("apparent_temperature"),
            "humidity": cur.get("relative_humidity_2m"), "wind_kmh": cur.get("wind_speed_10m"),
            "code": cur.get("weather_code"), "is_day": cur.get("is_day"), "days": days[:4],
            "timezone": d.get("timezone"), "utc_offset_s": d.get("utc_offset_seconds"), "elevation_m": d.get("elevation")}


def parse_air(d: dict) -> dict:
    cur = (d or {}).get("current") or {}
    aqi = cur.get("us_aqi")
    return {"us_aqi": aqi, "pm2_5": cur.get("pm2_5"), "pm10": cur.get("pm10"),
            "ozone": cur.get("ozone"), "no2": cur.get("nitrogen_dioxide"), "band": aqi_band(aqi)}


def parse_news(xml_text: str, limit: int = 6) -> list[dict]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    out = []
    for it in root.iter("item"):
        title = _clean(it.findtext("title"), 180)
        link = (it.findtext("link") or "").strip()
        if not title or not link.startswith("http"):
            continue
        src = it.find("source")
        out.append({"title": title, "url": link, "source": _clean(src.text if src is not None else "", 60) or None,
                    "published": _clean(it.findtext("pubDate"), 40) or None})
        if len(out) >= limit:
            break
    return out



def dashboard_location(state: dict | None) -> dict | None:
    """Where BUCS thinks you are: ONE rule for every panel and every agent (v9.17).
    1. TRAVEL MODE (a trip or a pin)  2. the place set on the weather card  3. the detected location.
    Returns {lat, lon, name, source: travel|set|<detected source>, pinned} or None."""
    st = state if state is not None else {}
    try:                                       # v9.18: GPS first, this device's own fix
        import devicefix
        f = devicefix.winning(st)
    except Exception:
        f = None
    if f:
        return {"lat": f["lat"], "lon": f["lon"], "name": f.get("name") or "", "source": "gps", "pinned": False,
                "accuracy_m": f.get("accuracy")}
    t = st.get("travel")
    try:
        trip = t.active() if t is not None else None
    except Exception:
        trip = None
    if trip:
        return {"lat": trip["lat"], "lon": trip["lon"], "name": trip.get("name") or "", "source": "travel",
                "pinned": bool(trip.get("pinned"))}
    cs = st.get("corestore")
    loc = (getattr(cs, "data", None) or {}).get("weather_location") if cs is not None else None
    if isinstance(loc, dict) and loc.get("lat") is not None and loc.get("lon") is not None:
        return {"lat": loc["lat"], "lon": loc["lon"], "name": loc.get("name") or "", "source": "set", "pinned": True}
    g = st.get("geo")
    if isinstance(g, dict) and g.get("lat") is not None and g.get("lon") is not None:
        name = ", ".join(x for x in (g.get("city"), g.get("region"), g.get("country")) if x)
        return {"lat": g["lat"], "lon": g["lon"], "name": name, "source": g.get("source") or "detected", "pinned": False}
    return None


async def dashboard_weather(state: dict | None) -> dict | None:
    """The weather of the place the dashboard is set to, under that place's name; None when the service is silent. (Until v10.0 the instant
    answers, the big screens and the agents' weather tool gave the weather of the installation's default city.)"""
    w = (state or {}).get("weather")
    if w is None:
        return None
    here = dashboard_location(state)
    if here is None and not getattr(w, "chosen", True):
        return None                                            # no place is known: no weather of some example city as if it were yours
    d = await (w.get(lat=here["lat"], lon=here["lon"]) if here else w.get())
    if not d or d.get("error"):
        return None
    return {**d, "city": here["name"]} if here and here.get("name") else d


class Travel:
    def __init__(self, state: dict | None = None, store: Path | None = STORE,
                 now: Callable[[], float] = time.time, fetch: Fetcher | None = None) -> None:
        self.state = state if state is not None else {}
        self.store, self.now, self._fetch = store, now, fetch
        self.trip: dict | None = None
        self.recent: list[dict] = []
        self.cache: dict[str, dict] = {}
        self._lock = asyncio.Lock()
        self._bg: dict[str, asyncio.Task] = {}
        self._loc_key = None
        self._load()

    # ── persistence
    def _load(self) -> None:
        if not self.store:
            return
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
            t = d.get("trip")
            self.recent = [r for r in (d.get("recent") or []) if isinstance(r, dict) and _ll(r.get("lat"), r.get("lon"))][:RECENT_MAX]
            if isinstance(t, dict) and _ll(t.get("lat"), t.get("lon")):
                self.trip = t
        except Exception:
            self.trip = None

    def _save(self) -> None:
        if not self.store:
            return
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({"trip": self.trip, "recent": self.recent}, indent=1))

    # ── trip
    def active(self) -> dict | None:
        t = self.trip
        if t and t.get("until") is not None and self.now() >= float(t.get("until") or 0):
            self.trip, self.cache = None, {}
            self._save()
            return None
        return t

    def start(self, name: str, lat, lon, days: float = 3, source: str = "search", accuracy_m=None) -> dict:
        ll = _ll(lat, lon)
        if not ll:
            return {"ok": False, "error": "that is not a valid position"}
        try:
            days = float(days)
        except (TypeError, ValueError):
            return {"ok": False, "error": "days must be a number"}
        if not 0 <= days <= MAX_DAYS:      # 0 = pinned until changed
            return {"ok": False, "error": f"a trip can last 1 to {MAX_DAYS} days (or 0 to pin it until you change it)"}
        name = _clean(name, 80) or f"{ll[0]:.2f}, {ll[1]:.2f}"
        src = source if source in ("gps", "search", "voice", "coords") else "search"
        now = self.now()
        self.trip = {"name": name, "lat": round(ll[0], 5), "lon": round(ll[1], 5), "source": src,
                     "accuracy_m": round(float(accuracy_m)) if isinstance(accuracy_m, (int, float)) and accuracy_m > 0 else None,
                     "started": now, "until": now + days * 86400 if days else None, "days": days, "pinned": not days}
        self.cache = {}
        if not re.match(r"^-?\d", name):            # remember named places (not bare coordinates) for search
            self.recent = [{"name": name, "lat": self.trip["lat"], "lon": self.trip["lon"]}] +                           [r for r in self.recent if _key(r.get("name", "")) != _key(name)]
            self.recent = self.recent[:RECENT_MAX]
        self._save()
        return {"ok": True, "trip": self.public()}

    def extend(self, days: float) -> dict:
        t = self.active()
        if not t:
            return {"ok": False, "error": "no trip is active"}
        if t.get("until") is None:
            return {"ok": False, "error": "this location is pinned until you change it; set it again with a number of days to make it a trip"}
        try:
            days = float(days)
        except (TypeError, ValueError):
            return {"ok": False, "error": "days must be a number"}
        new_until = float(t["until"]) + days * 86400
        if days == 0 or new_until <= self.now() or (new_until - float(t["started"])) / 86400 > MAX_DAYS:
            return {"ok": False, "error": f"a trip can last 1 to {MAX_DAYS} days"}
        t["until"] = new_until
        t["days"] = round((new_until - float(t["started"])) / 86400, 2)
        self._save()
        return {"ok": True, "trip": self.public()}

    def end(self) -> dict:
        had = self.trip is not None
        self.trip, self.cache = None, {}
        self._save()
        return {"ok": True, "ended": had}

    def public(self) -> dict | None:
        t = self.active()
        if not t:
            return None
        if t.get("until") is None:
            return {**t, "pinned": True, "left_s": None, "left_label": "pinned until you change it"}
        left = max(0.0, float(t["until"]) - self.now())
        return {**t, "pinned": False, "left_s": round(left), "left_label": self._left_label(left)}

    @staticmethod
    def _left_label(s: float) -> str:
        d, h = int(s // 86400), int((s % 86400) // 3600)
        return f"{d} day{'s' if d != 1 else ''} {h} h left" if d else f"{h} h {int((s % 3600) // 60)} min left"

    def geo(self) -> dict | None:
        """The trip in /api/geo's shape, or None when at home."""
        t = self.active()
        if not t:
            return None
        parts = [p.strip() for p in t["name"].split(",")]
        return {"city": parts[0], "region": parts[1] if len(parts) > 2 else None,
                "country": parts[-1] if len(parts) > 1 else None, "lat": t["lat"], "lon": t["lon"],
                "isp": None, "ip": None, "source": "travel", "trip": self.public()}

    # ── HTTP (injectable for tests)
    async def _get(self, kind: str, url: str, params: dict | None = None, data: Any = None, timeout=None) -> tuple[int, Any]:
        if self._fetch:
            return await self._fetch(kind, url, params, data)
        if kind in ("weather", "air"):
            import skydata
            return 200, await skydata.answer(url, params, 12.0)
        async with httpx.AsyncClient(timeout=timeout or HTTP_TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True) as c:
            r = await (c.post(url, data=data) if data is not None else c.get(url, params=params))
            ct = r.headers.get("content-type", "")
            return r.status_code, (r.json() if "json" in ct else r.text)

    async def _section(self, key: str, source: str, link: str | None, fn, force: bool, background: bool = False) -> dict:
        c = self.cache.get(key)
        if c and not force and c["status"] == "ok" and                 self.now() - c["fetched_at"] < (PARTIAL_TTL if isinstance(c.get("data"), dict) and c["data"].get("partial") else TTL.get(key, 900)):
            return c
        if background:
            loc = self._loc_key
            t = self._bg.get(key)
            if t is None or t.done():
                t = asyncio.create_task(self._fill(key, source, link, fn, loc))
                self._bg[key] = t
            done, _ = await asyncio.wait({t}, timeout=BG_WAIT)
            if done:
                return self.cache.get(key) or {"status": "unavailable", "data": None, "source": source, "link": link,
                                               "fetched_at": self.now(), "error": "no answer"}
            prev = self.cache.get(key)
            return {**(prev or {"data": None, "fetched_at": None, "error": None}), "status": "loading", "source": source, "link": link}
        return await self._fill(key, source, link, fn, self._loc_key)

    async def _fill(self, key: str, source: str, link: str | None, fn, loc) -> dict:
        c = self.cache.get(key)
        try:
            data = await fn()
            c = {"status": "ok", "data": data, "source": source, "link": link, "fetched_at": self.now(), "error": None}
        except Exception as e:  # keep the last good copy, marked stale
            err = plain.why(e)
            if c and c.get("data") is not None:
                c = {**c, "status": "stale", "error": err}
            else:
                c = {"status": "unavailable", "data": None, "source": source, "link": link, "fetched_at": self.now(), "error": err}
        if loc == self._loc_key:            # the place changed while this was running: drop the old answer
            self.cache[key] = c
        return c

    async def resolve_name(self, lat: float, lon: float) -> str | None:
        """Reverse-geocode a GPS fix to a place name (OpenStreetMap Nominatim, rounded point)."""
        rl, ro = rounded(lat, lon)
        try:
            code, d = await self._get("reverse", "https://nominatim.openstreetmap.org/reverse",
                                      {"lat": rl, "lon": ro, "format": "jsonv2", "zoom": 12, "accept-language": "en"})
            if code != 200 or not isinstance(d, dict):
                return None
            a = d.get("address") or {}
            town = a.get("city") or a.get("town") or a.get("village") or a.get("suburb") or a.get("county")
            return ", ".join(x for x in (town, a.get("state"), a.get("country")) if x) or None
        except Exception:
            return None

    async def surroundings(self, force: bool = False) -> dict:
        t = self.active()
        if not t:
            g = await self._home_geo()
            if not g:
                return {"ok": False, "error": "no place is known yet: search one here, use GPS, or allow the location in the browser", "trip": None}
            lat, lon, name, mode, worth = g["lat"], g["lon"], g["name"], "home", g["basis"]
        else:
            lat, lon, name, mode, worth = t["lat"], t["lon"], t["name"], "travel", basis(t.get("source"))
        rl, ro = rounded(lat, lon)
        if self._loc_key != (rl, ro):
            self._loc_key, self.cache = (rl, ro), {}
        town = name.split(",")[0].strip()

        async def weather():
            code, d = await self._get("weather", "forecast", {
                "latitude": rl, "longitude": ro, "timezone": "auto", "forecast_days": 4,
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code,is_day",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,"
                         "uv_index_max,sunrise,sunset,wind_speed_10m_max"})
            if code != 200 or not isinstance(d, dict):
                raise RuntimeError(f"HTTP {code}")
            return parse_weather(d)

        async def air():
            code, d = await self._get("air", "air", {
                "latitude": rl, "longitude": ro, "current": "us_aqi,pm2_5,pm10,ozone,nitrogen_dioxide"})
            if code != 200 or not isinstance(d, dict):
                raise RuntimeError(f"HTTP {code}")
            return parse_air(d)

        async def by_category(name: str, fetch_one, gap: float, limit: int) -> dict:
            """One request per category, spaced out; a failure on the very first category skips the source."""
            res = []
            for i, (k, _l, _f) in enumerate(ESSENTIALS):
                x = None
                for attempt in (0, 1):
                    if (i or attempt) and not self._fetch:
                        await asyncio.sleep(gap * (1 + 2 * attempt))
                    try:
                        x = await fetch_one(k)
                        break
                    except Exception as e:
                        x = e
                        if i == 0:            # unreachable right now: don't spend a minute finding out 7 times
                            break
                if i == 0 and isinstance(x, Exception):
                    raise x
                res.append(x)
            cats = []
            for (k, label, _f), x in zip(ESSENTIALS, res):
                if isinstance(x, Exception):
                    cats.append({"key": k, "label": label, "count": None, "nearest": [], "error": type(x).__name__})
                else:
                    n, rows = x
                    cats.append({"key": k, "label": label, "count": n, "nearest": rows, "capped": n >= limit})
            return {"radius_km": ESSENTIALS_KM, "categories": cats, "server": name,
                    "partial": any(isinstance(x, Exception) for x in res)}

        async def photon_one(key):
            params = [("lat", rl), ("lon", ro), ("limit", PHOTON_LIMIT), ("radius", ESSENTIALS_KM)] + [("osm_tag", t) for t in PHOTON_TAGS[key]]
            code, d = await self._get("photon", PHOTON_URL, params, timeout=SOURCE_TIMEOUT)
            if code != 200 or not isinstance(d, dict):
                raise RuntimeError(f"HTTP {code}")
            return parse_photon(d.get("features"), rl, ro)

        async def nominatim_one(key):
            dl = round(ESSENTIALS_KM / 111.0, 3)
            feats = []
            for j, am in enumerate(NOMINATIM_AMENITIES[key]):
                if j and not self._fetch:
                    await asyncio.sleep(NOMINATIM_GAP)
                code, d = await self._get("nominatim", NOMINATIM_URL, {
                    "amenity": am, "format": "jsonv2", "limit": PHOTON_LIMIT, "bounded": 1,
                    "viewbox": f"{round(ro - dl, 3)},{round(rl + dl, 3)},{round(ro + dl, 3)},{round(rl - dl, 3)}"}, timeout=SOURCE_TIMEOUT)
                if code != 200 or not isinstance(d, list):
                    raise RuntimeError(f"HTTP {code}")
                feats += parse_nominatim(d, rl, ro)
            return parse_photon(feats, rl, ro)

        async def essentials():
            errs = []
            for name, one, gap in (("photon.komoot.io", photon_one, PHOTON_GAP), ("nominatim.openstreetmap.org", nominatim_one, NOMINATIM_GAP)):
                try:
                    return await by_category(name, one, gap, PHOTON_LIMIT)
                except Exception as e:
                    errs.append(f"{name}: {plain.why(e)}")
            for url in OVERPASS_URLS:
                host = url.split("/")[2]
                try:
                    code, d = await self._get("essentials", url, None, {"data": overpass_query(rl, ro)}, timeout=OVERPASS_TIMEOUT)
                except Exception as e:
                    errs.append(f"{host}: {plain.why(e)}")
                    continue
                if code == 200 and isinstance(d, dict) and isinstance(d.get("elements"), list):
                    return {**parse_overpass(d, rl, ro), "server": host}
                errs.append(f"{host}: HTTP {code}" if code != 200 else f"{host}: not Overpass data")
            say = {e.split(": ", 1)[-1] for e in errs}
            raise RuntimeError(f"no map service answers: {say.pop()}" if len(say) == 1 else "; ".join(errs))

        async def news():
            q = quote_plus(f'"{town}"')
            code, d = await self._get("news", f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en")
            if code != 200 or not isinstance(d, str):
                raise RuntimeError(f"HTTP {code}")
            return parse_news(d)

        import skydata
        async with self._lock:
            w, a, e, n = await asyncio.gather(
                self._section("weather", "NOAA", skydata.PAGES["forecast"][1], weather, force),
                self._section("air", "NASA GEOS-CF", skydata.PAGES["air"][1], air, force),
                self._section("essentials", "OpenStreetMap (Photon · Nominatim · Overpass)", f"https://www.openstreetmap.org/#map=14/{rl}/{ro}", essentials, force,
                              background=True),
                self._section("news", "Google News RSS", f"https://news.google.com/search?q={quote_plus(town)}", news, force))
        return {"ok": True, "mode": mode, "trip": self.public(), "place": {"name": name, "lat": lat, "lon": lon, "basis": worth,
                "rounded": [rl, ro], "timezone": (w.get("data") or {}).get("timezone"),
                "elevation_m": (w.get("data") or {}).get("elevation_m")},
                "weather": w, "air": a, "essentials": e, "news": n, "hazards": self.hazards(lat, lon),
                "privacy": f"third parties see the position rounded to {ROUND} decimals (~1 km); news sees only the place name",
                "generated": self.now()}

    def hazards(self, lat: float, lon: float) -> dict:
        d = self.state.get("disaster")
        if d is None or not hasattr(d, "items"):
            return {"status": "unavailable", "source": "Disaster Response", "error": "disaster feeds not running", "items": []}
        try:
            items = d.items({"lat": lat, "lon": lon})
        except Exception as e:
            return {"status": "unavailable", "source": "Disaster Response", "error": plain.why(e), "items": []}
        gap = disaster.gap(self.state)
        if not disaster.known(self.state):           # v10.1: an empty list from silent feeds is no all-clear
            return {"status": "unavailable", "source": "Disaster Response", "error": "no feed answers right now", "items": []}
        near = [i for i in items if i.get("category") == "physical" and i.get("distance_km") is not None
                and i["distance_km"] <= HAZARD_KM and not i.get("muted")]
        near.sort(key=lambda i: (-int(i.get("severity") or 0), i["distance_km"]))
        keep = ("id", "title", "type", "severity", "sev_label", "source", "distance_km", "lat", "lon", "url", "ts", "stale")
        return {"status": "ok", "source": "USGS · GDACS · NASA EONET · NDMA Sachet (Disaster Response)",
                "radius_km": HAZARD_KM, "items": [{k: i.get(k) for k in keep} for i in near[:8]], "count": len(near), "gap": gap}

    async def _home_geo(self) -> dict | None:
        """Without a trip: the place the dashboard is set to or has detected. (Until v10.0 always the installation's built-in city, so
        hospitals, weather and hazards "around you" could belong to another city.)"""
        here = dashboard_location(self.state)
        if here and _ll(here["lat"], here["lon"]):
            return {"lat": float(here["lat"]), "lon": float(here["lon"]), "name": here.get("name") or "home", "basis": basis(here.get("source"))}
        w = self.state.get("weather")
        if w is not None and getattr(w, "chosen", True) and _ll(getattr(w, "lat", None), getattr(w, "lon", None)):
            return {"lat": float(w.lat), "lon": float(w.lon), "name": getattr(w, "city", None) or "home", "basis": "centre"}
        return None


# ───────────────────────── wiring ─────────────────────────

def get(st: dict) -> Travel:
    if not isinstance(st.get("travel"), Travel):
        st["travel"] = Travel(st)
    return st["travel"]


class StartReq(BaseModel):
    name: str = ""
    lat: float
    lon: float
    days: float = 3
    source: str = "search"
    accuracy_m: float | None = None


class ExtendReq(BaseModel):
    days: float


def build_router(ctx) -> APIRouter:
    r = APIRouter()
    st = ctx["state"]

    def _gate(request: Request):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "travel mode can only be changed on this PC"}, status_code=403)
        return None

    async def _changed(what: str):
        hub = st.get("hub")
        if hub:
            try:
                await hub.broadcast({"type": "travel", "trip": get(st).public()})
                await hub.broadcast({"type": "log", "level": "info", "msg": f"[travel] {what}"})
            except Exception:
                pass

    @r.get("/api/travel")
    async def travel_state():
        return {"ok": True, "trip": get(st).public(), "max_days": MAX_DAYS}

    @r.post("/api/travel/start")
    async def travel_start(req: StartReq, request: Request):
        bad = _gate(request)
        if bad:
            return bad
        t = get(st)
        name = req.name.strip()
        if not name and req.source in ("gps", "coords"):
            name = await t.resolve_name(req.lat, req.lon) or ""
        res = t.start(name, req.lat, req.lon, req.days, req.source, req.accuracy_m)
        if res.get("ok"):
            try:                                # v9.18: a trip or pin you chose wins over GPS until "use my GPS"
                import devicefix
                devicefix.set_mode(st, "manual")
            except Exception:
                pass
            trip = res["trip"]
            span = "pinned until changed" if trip.get("pinned") else f"for {trip['days']:g} days"
            await _audit(ctx, "travel.start", f"{trip['name']} {span} ({trip['source']})")
            await _changed(f"location set: {trip['name']} {span}")
        return res

    @r.post("/api/travel/extend")
    async def travel_extend(req: ExtendReq, request: Request):
        bad = _gate(request)
        if bad:
            return bad
        res = get(st).extend(req.days)
        if res.get("ok"):
            await _audit(ctx, "travel.extend", f"{req.days:+g} days")
            await _changed(f"trip now ends in {res['trip']['left_label']}")
        return res

    @r.post("/api/travel/end")
    async def travel_end(request: Request):
        bad = _gate(request)
        if bad:
            return bad
        res = get(st).end()
        try:
            import devicefix
            devicefix.set_mode(st, "gps")
        except Exception:
            pass
        if res["ended"]:
            await _audit(ctx, "travel.end", "back home")
            await _changed("travel mode ended: back to the home location")
        return res

    @r.get("/api/travel/surroundings")
    async def travel_surroundings(force: bool = False):
        return await get(st).surroundings(force=force)

    return r


async def _audit(ctx, action: str, detail: str) -> None:
    a = ctx.get("audit")
    if a is None:
        return
    try:
        r = a(action, detail)
        if asyncio.iscoroutine(r):
            await r
    except Exception:
        pass


async def start(ctx) -> None:
    get(ctx["state"])
