"""PLACES · v10.1: one place finder for all of BUCS: weather and time "in Goa", TRAVEL MODE by voice, "show me … on the map", the search boxes
of TRAVEL MODE and the weather card, and the agents' weather tool.

Until v10.0 these five took the first hit of a list of towns that knows no Indian or US states and no older names: "Goa" became Genoa in
Italy, "Bangalore" a quarter of Karachi, "California" a town in Missouri. OpenStreetMap's Nominatim knows them all and rates how important
each hit is. That number also tells a place from an ordinary word ("the temperature in summer").

Sent to the service: only the name that was typed or said. Never where you are; your own country only changes the order on this computer.
"""
from __future__ import annotations

import asyncio
import difflib
import re
import time
import unicodedata

import httpx

NOMINATIM = "https://nominatim.openstreetmap.org/search"
PHOTON = "https://photon.komoot.io/api/"
OPEN_METEO = "https://geocoding-api.open-meteo.com/v1/search"
UA = "BUCS-Places/1.0 (+local dashboard; read-only)"
GAP = 1.1                    # Nominatim's rule: at most one request per second, for everything BUCS asks there
KEEP = 24 * 3600
TIMEOUT = httpx.Timeout(6.0, connect=3.0)
AGAIN = 1.5                  # no answer after this long: a second try beside the first. Now and then one connection hangs while the next answers at once.
BIG = {"country", "state", "region", "province", "territory", "state_district", "island", "archipelago", "city", "town", "municipality", "county", "district"}
SMALL = {"village", "suburb", "borough", "city_district", "hamlet"}
# words that follow "in" and "for" in a question about the weather or the time, and are no places there
NOT_A_PLACE = set("general space theory detail short celsius fahrenheit english hindi telugu words summer winter autumn spring monsoon january february march april "
                  "may june july august september october november december advance future past total bed school office car room kitchen house garden "
                  "second seconds minute minutes hour hours day days week weeks month months year years milliseconds utc gmt ist".split())


class Unreachable(RuntimeError):
    """No place service answered. That is not the same as "there is no such place"."""


_last = 0.0
_lock: asyncio.Lock | None = None
_cache: dict[tuple, tuple[float, list]] = {}


def key(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return re.sub(r"[^a-z0-9]+", "", "".join(c for c in s if not unicodedata.combining(c)).lower())


async def slot() -> None:
    """Wait for BUCS's turn at Nominatim."""
    global _last, _lock
    if _lock is None or getattr(_lock, "_loop", None) not in (None, asyncio.get_running_loop()):
        _lock = asyncio.Lock()
    async with _lock:
        wait = _last + GAP - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _last = time.monotonic()


async def _once(url: str, params: dict):
    if url == NOMINATIM:
        await slot()
    async with httpx.AsyncClient(timeout=TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True) as c:
        r = await c.get(url, params=params)
        r.raise_for_status()
        return r.json()


async def _get(url: str, params: dict):
    tries = {asyncio.ensure_future(_once(url, params))}
    try:
        done, _ = await asyncio.wait(tries, timeout=AGAIN)
        if not done:
            tries.add(asyncio.ensure_future(_once(url, params)))
        left, err = set(tries), None
        while left:
            done, left = await asyncio.wait(left, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                err = t.exception()
                if err is None:
                    return t.result()
        raise err
    finally:
        for t in tries:
            t.cancel()


def _row(short, state, country, lat, lon, kind, weight, source) -> dict:
    return {"name": ", ".join(dict.fromkeys(x for x in (short, state, country) if x))[:80], "short": short, "country": country or "",
            "lat": float(lat), "lon": float(lon), "kind": kind or "", "weight": round(float(weight or 0), 3), "source": source}


async def _nominatim(q: str) -> list[dict]:
    out = []
    for p in await _get(NOMINATIM, {"q": q, "format": "jsonv2", "limit": 10, "accept-language": "en", "addressdetails": 1}):
        a = p.get("address") or {}
        out.append(_row(p.get("name") or str(p.get("display_name") or q).split(",")[0], a.get("state"), a.get("country"), p["lat"], p["lon"],
                        p.get("addresstype"), p.get("importance"), "OpenStreetMap"))
    return out


async def _photon(q: str) -> list[dict]:
    """Forgives a spelling mistake ("vijaywada"), which Nominatim does not."""
    d = await _get(PHOTON, {"q": q, "limit": 5, "lang": "en", "layer": ["city", "state", "country", "county", "district"]})
    out = []
    for f in d.get("features") or []:
        p, (lon, lat) = f.get("properties") or {}, (f.get("geometry") or {}).get("coordinates") or (None, None)
        if lat is not None and p.get("name") and difflib.SequenceMatcher(None, key(q), key(p["name"])).ratio() >= .8:
            out.append(_row(p["name"], p.get("state"), p.get("country"), lat, lon, p.get("osm_value"), .5, "OpenStreetMap"))
    return out


async def _towns(q: str) -> list[dict]:
    """The old list of towns: only when OpenStreetMap does not answer, and only a hit with exactly this name."""
    d = await _get(OPEN_METEO, {"name": q, "count": 10, "language": "en", "format": "json"})
    rows = [p for p in d.get("results") or [] if p.get("latitude") is not None and key(p.get("name")) == key(q)]
    rows.sort(key=lambda p: -(p.get("population") or 0))
    return [_row(p["name"], p.get("admin1"), p.get("country"), p["latitude"], p["longitude"],
                 "country" if str(p.get("feature_code")).startswith("PCL") else "city", .5 if (p.get("population") or 0) >= 1e5 else .3, "Open-Meteo") for p in rows]


async def search(q: str, home: str = "") -> list[dict]:
    """Every fitting place, the likeliest first. `home` is the operator's own country: a place there wins over a namesake abroad."""
    q = re.sub(r"^the (?=us$|usa$|uk$|uae$)", "", re.sub(r"\s+", " ", q or "").strip()[:80], flags=re.I)
    if len(key(q)) < 2:
        return []
    hit = _cache.get((key(q), home))
    if hit and time.time() < hit[0]:
        return hit[1]
    rows, silent = [], set()
    for ask in (_nominatim, _photon, _towns):
        try:
            rows += await ask(q)
        except Exception:
            silent.add(ask)
            continue
        if any(_good(q, p) for p in rows):                     # a road or a shop of that name does not end the search for the town
            break
    if not rows and _nominatim in silent:                      # the other two know no "Ooty": only OpenStreetMap can say that a place does not exist
        raise Unreachable("the place search doesn't answer right now")
    rows.sort(key=lambda p: (not _good(q, p), not _named(q, p), -(p["weight"] + (.2 if home and p["country"] == home else 0))))
    out = []
    for p in rows:                                             # a city and its district of the same name are one place to a person
        if not any(o["name"] == p["name"] and abs(o["lat"] - p["lat"]) < .6 and abs(o["lon"] - p["lon"]) < .6 for o in out):
            out.append(p)
    _cache[(key(q), home)] = (time.time() + (300 if silent else KEEP), out)
    while len(_cache) > 300:
        _cache.pop(next(iter(_cache)))
    return out


def _named(q: str, p: dict) -> bool:
    """This name, or another name of the same place (Bombay is Mumbai). "General" is not General Santos, "Python" not Saint-Python."""
    a, b = key(q.split(",")[0]), key(p["short"])
    return a == b or a not in b or p["kind"] in ("country", "state", "region") or p["weight"] >= .7      # .7: Greater London is London


def _good(q: str, p: dict) -> bool:
    return _named(q, p) and (p["kind"] in BIG | SMALL or p["weight"] >= .3)


async def find(q: str, home: str = "", sure: bool = False) -> dict | None:
    """The place meant by `q`, or None. With `sure`, `q` was cut out of a sentence, so it must really be the name of a known place."""
    if sure and (key(q) in NOT_A_PLACE or re.match(r"(?:the |my |your |our |his |her |their |this |that |an? )", q) and not re.match(r"the (?:us|usa|uk|uae|netherlands|hague|"
                 r"philippines|maldives|bahamas|gambia|vatican|united )", q)):
        return None
    for p in await search(q, home):
        if not sure or _named(q, p) and p["weight"] >= (.25 if p["kind"] in BIG else .4 if p["kind"] in SMALL else 9):
            return {**p, "short": q.title()} if key(q) != key(p["short"]) and key(q) in key(p["short"]) else p      # "London", not "Greater London"
    return None


def home_country(state: dict | None) -> str:
    try:
        from travel import dashboard_location
        return ((dashboard_location(state) or {}).get("name") or "").split(",")[-1].strip()
    except Exception:
        return ""
