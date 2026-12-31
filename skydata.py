"""SKYDATA · v11.1: the one door to weather for all of BUCS, from official sources that are free for any use, also in a product that is sold.

Until v11.0 BUCS asked Open-Meteo, whose free access is for non-commercial use. Four public services take its place, none with a key or an account:

  forecast   NOAA's world model GFS, 7 days in steps of 3 hours on a grid of about 55 km, one request, served by PacIOOS (University of Hawaii):
             "The data may be used and redistributed for free" (the licence in the data set itself)
  right now  the measurement of the nearest airport (METAR), NOAA Aviation Weather Center, if one within 60 km reported in the last 100 minutes
  air        NASA GEOS-CF: fine and coarse dust, ozone and nitrogen dioxide for five days, worldwide on a grid of about 25 km. NASA's data are free for any use
  82 runs    the same days calculated 31 times by NOAA (GEFS) and 51 times by ECMWF, each run on its own, on a grid of about 25 km, from the open archive
             of dynamical.org, CC BY 4.0. They give the chance of rain, the gusts and the cloud, and the whole forecast when the first source is silent

What no source says is calculated here: "feels like" from heat, humidity and wind, the UV index from the height of the sun and the cloud, and, until the
runs are there, cloud from the radiation on the ground and the chance of rain from how much of the area around gets rain. Thunderstorms are not in these
data: they are said only when an airport reports one. A place without an answer gives an error, never a number.

Privacy: the forecast is asked for a box of two degrees, the runs for four degrees and more, the air by grid point, airports by a box: no service learns where exactly.

`answer(kind, params)` speaks the language its callers already spoke (hourly / daily / current with the same names), so every panel kept its own code.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path

GFS = "https://pae-paha.pacioos.hawaii.edu/erddap/griddap/ncep_global.csvp"
METAR = "https://aviationweather.gov/api/data/metar"
AIR = "https://opendap.nccs.nasa.gov/dods/gmao/geos-cf/v2/fcst/aqc_tavg_1hr_glo_L1440x721_slv.latest.ascii"
PAGES = {"forecast": ("NOAA GFS", "https://www.pacioos.hawaii.edu/metadata/ncep_global.html"), "now": ("NOAA airport reports (METAR)", "https://aviationweather.gov/data/metar/"),
         "air": ("NASA GEOS-CF", "https://gmao.gsfc.nasa.gov/gmao-products/geos-cf/"), "runs": ("NOAA GEFS and ECMWF, 82 runs", "https://dynamical.org/catalog/")}
UA = "BUCS-Weather/1.0 (+local dashboard; read-only)"
FORECAST_S, AIR_S, NOW_S = 2 * 3600, 6 * 3600, 600
SILENT_S = 45                                    # after a refusal nobody asks the same thing again for this long
MEASURED_KM, MEASURED_S = 60, 100 * 60
VARS = ("tmp2m", "rh2m", "ugrd10m", "vgrd10m", "pratesfc", "dswrfsfc", "dlwrfsfc")
SOLAR = 1098.0


class Silent(RuntimeError):
    """A weather service gave no usable answer. str() is a sentence for a person."""


# ── the sun ──────────────────────────────────────────────────────────────────

def sun(t: float, lat: float, lon: float) -> float:
    """Sine of the height of the sun (Astronomical Almanac's short formula, good to 0.01 degrees)."""
    n = (t - 946728000) / 86400
    g, q = math.radians((357.529 + .98560028 * n) % 360), 280.459 + .98564736 * n
    el, e = math.radians(q + 1.915 * math.sin(g) + .02 * math.sin(2 * g)), math.radians(23.439 - 3.6e-7 * n)
    dec, ra = math.asin(math.sin(e) * math.sin(el)), math.atan2(math.cos(e) * math.sin(el), math.cos(el))
    h = math.radians(((18.697374558 + 24.06570982441908 * n) % 24) * 15 + lon) - ra
    p = math.radians(lat)
    return math.sin(p) * math.sin(dec) + math.cos(p) * math.cos(dec) * math.cos(h)


EDGE = math.sin(math.radians(-.833))             # the upper edge on the horizon, with the usual refraction


def rise_set(day0: float, lat: float, lon: float) -> tuple[float | None, float | None]:
    """Sunrise and sunset within the 24 hours from day0. None for both where the sun does not cross the horizon that day."""
    up = down = None
    last = sun(day0, lat, lon) - EDGE
    for i in range(1, 145):
        t = day0 + i * 600
        now = sun(t, lat, lon) - EDGE
        if last * now < 0:
            a, b = t - 600, t
            for _ in range(12):
                m = (a + b) / 2
                a, b = (m, b) if (sun(m, lat, lon) - EDGE) * last > 0 else (a, m)
            if now > 0:
                up = up or b
            else:
                down = down or b
        last = now
    return up, down


def clear_light(a: float, b: float, lat: float, lon: float) -> float:
    """Mean sunlight on the ground under a clear sky between a and b, W/m2 (Haurwitz)."""
    n = 18
    s = 0.0
    for i in range(n):
        c = sun(a + (b - a) * (i + .5) / n, lat, lon)
        s += SOLAR * c * math.exp(-.057 / c) if c > .01 else 0
    return s / n


# ── numbers from numbers ─────────────────────────────────────────────────────

def vapour(t: float, rh: float) -> float:
    """Water vapour pressure in hPa."""
    return max(0.0, rh) / 100 * 6.105 * math.exp(17.27 * t / (237.7 + t))


def feels(t: float, rh: float, wind_kmh: float) -> float:
    """Apparent temperature in the shade (Steadman, as the Australian weather service calculates it)."""
    return t + .33 * vapour(t, rh) - .70 * wind_kmh / 3.6 - 4.0


def humidity(t: float, dew: float) -> float:
    return max(1.0, min(100.0, 100 * math.exp(17.625 * dew / (243.04 + dew) - 17.625 * t / (243.04 + t))))


def cloud(t: float, rh: float, down: float, light: float, clear: float) -> float:
    """Cloud cover in percent from the radiation on the ground: by day from the missing sunlight, by night from the warmth clouds send down."""
    if clear > 120:
        k = min(1.0, light / clear)
        return 100 * min(1.0, ((1 - k) / .75) ** (1 / 3.4)) if k < .93 else 0.0          # Kasten and Czeplak 1980
    k = 273.15 + t
    eps = 1.24 * (vapour(t, rh) / k) ** (1 / 7)
    return 100 * max(0.0, min(1.0, (down / (5.670374e-8 * k ** 4) - eps) / max(.05, 1 - eps)))


def uv(c: float, cloudy: float | None, lat: float) -> float:
    """UV index: Madronich's formula for a clear sky with the usual ozone of that latitude, dimmed by the cloud. An estimate, about 1 to 2 off."""
    if c <= .02:
        return 0.0
    ozone = 265 + min(60, abs(lat)) * 1.1
    return 12.5 * c ** 2.42 * (ozone / 300) ** -1.23 * (1 - .7 * ((cloudy or 0) / 100) ** 2.5)


def code_for(mm_h: float, cloudy: float | None, t: float) -> int:
    """The weather word's number (WMO), from rain per hour, cloud and temperature. Thunder and fog are not in the model, so never claimed."""
    if mm_h >= .1:
        i = 0 if mm_h < 2.5 else 1 if mm_h < 7.6 else 2
        return (71, 73, 75)[i] if t <= .5 else (61, 63, 65)[i]
    if cloudy is None:
        return 2
    return 0 if cloudy < 15 else 1 if cloudy < 35 else 2 if cloudy < 75 else 3


# US EPA breakpoints: fine dust of 2024 (ug/m3, 24 hours), ozone (ppb, 8 hours), nitrogen dioxide (ppb, 1 hour)
_AQI = (0, 50, 100, 150, 200, 300, 500)
_PM = (0, 9.0, 35.4, 55.4, 125.4, 225.4, 325.4)
_PM10 = (0, 54, 154, 254, 354, 424, 604)
_O3 = (0, 54, 70, 85, 105, 200, 600)
_NO2 = (0, 53, 100, 360, 649, 1249, 2049)


def aqi(v: float | None, steps: tuple) -> int | None:
    if v is None or v < 0:
        return None
    for i in range(1, 7):
        if v <= steps[i]:
            return round(_AQI[i - 1] + (_AQI[i] - _AQI[i - 1]) * (v - steps[i - 1]) / (steps[i] - steps[i - 1]))
    return 500


# ── which clock a place keeps ────────────────────────────────────────────────
_land: dict = {}
# names in the map's file → names in the time zone file, where they differ
_SAME = {"United States of America": "United States", "United Kingdom": "Britain (UK)", "Russia": "Russia", "South Korea": "Korea (South)", "North Korea": "Korea (North)", "Dem. Rep. Congo": "Congo (Dem. Rep.)",
         "Congo": "Congo (Rep.)", "Myanmar": "Myanmar (Burma)", "Czechia": "Czech Republic", "Bosnia and Herz.": "Bosnia & Herzegovina", "Dominican Rep.": "Dominican Republic", "Central African Rep.": "Central African Rep.",
         "Eq. Guinea": "Equatorial Guinea", "eSwatini": "Eswatini (Swaziland)", "Macedonia": "North Macedonia", "S. Sudan": "South Sudan", "W. Sahara": "Western Sahara", "Solomon Is.": "Solomon Islands", "Timor-Leste": "East Timor",
         "Trinidad and Tobago": "Trinidad & Tobago", "Papua New Guinea": "Papua New Guinea", "New Caledonia": "New Caledonia", "Côte d'Ivoire": "Côte d'Ivoire", "Fr. S. Antarctic Lands": "French S. Terr.", "Falkland Is.": "Falkland Islands",
         "Somaliland": "Somalia", "N. Cyprus": "Cyprus", "Kosovo": "Serbia", "Palestine": "Palestine", "Samoa": "Samoa (western)", "American Samoa": "Samoa (American)", "Cabo Verde": "Cape Verde", "Antigua and Barb.": "Antigua & Barbuda",
         "Marshall Is.": "Marshall Islands", "Cook Is.": "Cook Islands", "Fr. Polynesia": "French Polynesia", "Cayman Is.": "Cayman Islands", "Turks and Caicos Is.": "Turks & Caicos Is", "U.S. Virgin Is.": "Virgin Islands (US)",
         "British Virgin Is.": "Virgin Islands (UK)", "St. Kitts and Nevis": "St Kitts & Nevis", "St. Vin. and Gren.": "St Vincent", "São Tomé and Principe": "Sao Tome & Principe", "Saint Lucia": "St Lucia", "Faeroe Is.": "Faroe Islands",
         "N. Mariana Is.": "Northern Mariana Islands", "Vatican": "Vatican City", "Curaçao": "Curaçao", "Siachen Glacier": "India", "Baikonur": "Kazakhstan", "Åland": "Åland Islands"}


def _countries() -> dict:
    """Outlines (from the map that is on every PC with BUCS) and the cities of the time zone file, read once."""
    if _land:
        return _land
    import importlib.resources as res
    root = res.files("tzdata") / "zoneinfo"
    names = {ln.split("\t")[1]: ln.split("\t")[0] for ln in (root / "iso3166.tab").read_text(encoding="utf-8").splitlines() if ln and ln[0] != "#"}
    cities: dict[str, list] = {}
    for ln in (root / "zone.tab").read_text(encoding="utf-8").splitlines():
        if not ln or ln[0] == "#":
            continue
        cc, where, zone = ln.split("\t")[:3]
        m = re.fullmatch(r"([+-]\d{4,6})([+-]\d{5,7})", where)
        deg = lambda s, n: (1 if s[0] == "+" else -1) * (int(s[1:1 + n]) + int(s[1 + n:3 + n]) / 60)      # noqa: E731
        cities.setdefault(cc, []).append((deg(m[1], 2), deg(m[2], 3), zone))
    d = json.loads((Path(__file__).resolve().parent / "static" / "vendor" / "countries-50m.json").read_text(encoding="utf-8"))
    (sx, sy), (tx, ty) = d["transform"]["scale"], d["transform"]["translate"]
    arcs = []
    for a in d["arcs"]:
        x = y = 0
        pts = []
        for p in a:
            x, y = x + p[0], y + p[1]
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)
    shapes = []
    for g in d["objects"]["countries"]["geometries"]:
        polys = [g["arcs"]] if g["type"] == "Polygon" else g.get("arcs") or []
        cc = names.get(_SAME.get(g["properties"]["name"], g["properties"]["name"]))
        for poly in polys:
            ring = [p for i in poly[0] for p in (arcs[i] if i >= 0 else arcs[~i][::-1])]
            xs, ys = [p[0] for p in ring], [p[1] for p in ring]
            shapes.append((min(xs), min(ys), max(xs), max(ys), ring, cc))
    _land.update(shapes=shapes, cities=cities)
    return _land


def km(a: float, b: float, c: float, d: float) -> float:
    p, q = math.radians(a), math.radians(c)
    return 12742 * math.asin(min(1, math.sqrt(math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(d - b) / 2) ** 2)))


def country(lat: float, lon: float) -> str | None:
    for x0, y0, x1, y1, ring, cc in _countries()["shapes"]:
        if x0 <= lon <= x1 and y0 <= lat <= y1:
            hit, j = False, len(ring) - 1
            for i in range(len(ring)):
                (xi, yi), (xj, yj) = ring[i], ring[j]
                if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                    hit = not hit
                j = i
            if hit:
                return cc
    best = (60.0, None)                                                  # a beach town can lie just outside the outline: the land within 60 km
    for x0, y0, x1, y1, ring, cc in _countries()["shapes"]:
        if x0 - 1 <= lon <= x1 + 1 and y0 - 1 <= lat <= y1 + 1:
            for x, y in ring:
                if abs(x - lon) < 1 and abs(y - lat) < 1 and (d := km(lat, lon, y, x)) < best[0]:
                    best = (d, cc)
    return best[1]


def zone(lat: float, lon: float) -> str:
    """The time zone of a place: that of the nearest listed city in the same country, at sea the nearest one at all within 400 km. Close to a line
    between two zones of one large country this can be the neighbour's."""
    c = _countries()["cities"]
    cc = country(lat, lon)
    near = c.get(cc or "") or [x for v in c.values() for x in v]
    la, lo, name = min(near, key=lambda x: km(lat, lon, x[0], x[1]))
    if not c.get(cc or "") and km(lat, lon, la, lo) > 400:
        h = round(lon / 15)
        return f"Etc/GMT{-h:+d}" if h else "Etc/GMT"
    return name


def offset(name: str, t: float) -> int:
    from zoneinfo import ZoneInfo
    return int(datetime.fromtimestamp(t, ZoneInfo(name)).utcoffset().total_seconds())


# ── asking ───────────────────────────────────────────────────────────────────
_cache: dict[tuple, tuple[float, object]] = {}
_flying: dict[tuple, asyncio.Task] = {}
_silent: dict[tuple, tuple[float, str]] = {}
gone: dict[str, float] = {}                      # servers that took no connection, and when
heard: dict[str, float] = {}                     # when each source last answered (for the pages that show the state of sources)


async def _get(url: str, timeout: float, more: dict):
    """PacIOOS leaves about one connection in twenty without any answer (measured on 31 Dec 2026); the next one gets through at once."""
    import httpx
    for left in (2, 1, 0):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=4), headers={"User-Agent": UA, **more}, follow_redirects=True) as c:
                r = await c.get(url)
            gone.pop(httpx.URL(url).host, None)
            return r
        except httpx.ConnectTimeout:
            gone[httpx.URL(url).host] = time.time()
            if not left:
                raise


async def _text(url: str, timeout: float = 20.0) -> str:
    """One GET. Tests put their own function here; nothing else in this file talks to the network except runs()."""
    r = await _get(url, timeout, {})
    if r.status_code == 204:
        return ""
    if r.status_code != 200:
        raise Silent("The weather service gets too many questions right now." if r.status_code in (403, 429) else "The weather service gave no usable answer.")
    return r.text


async def _once(key: tuple, keep: float, make, wait: float | None = None):
    """The answer from memory, or one shared request for everybody who asks the same thing. With `wait` the asker leaves after that time and the request goes on."""
    hit = _cache.get(key)
    now = time.time()
    if hit and now - hit[0] < keep:
        return hit[1]
    no = _silent.get(key)
    if no and now - no[0] < SILENT_S:
        if hit and now - hit[0] < keep * 4:
            return hit[1]
        raise Silent(no[1])
    task = _flying.get(key)
    if task is None or task.done() or task.get_loop() is not asyncio.get_running_loop():
        async def go():
            import plain
            try:
                v = await make()
            except Exception as e:
                _silent[key] = (time.time(), str(e) if isinstance(e, Silent) else plain.why(e))
                raise Silent(_silent[key][1]) from None
            _cache[key] = (time.time(), v)
            _silent.pop(key, None)
            while len(_cache) > 160:
                _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
            return v
        task = _flying[key] = asyncio.ensure_future(go())
        task.add_done_callback(lambda t: (_flying.pop(key, None), t.cancelled() or t.exception()))
    done, _ = await asyncio.wait({task}, timeout=wait)
    if not done:
        if hit and now - hit[0] < keep * 4:
            return hit[1]
        raise Silent("The answer is still on its way.")
    try:
        return task.result()
    except Silent:
        if hit and now - hit[0] < keep * 4:
            return hit[1]                        # the last good one; its times say how old it is
        raise


# ── the forecast ─────────────────────────────────────────────────────────────

def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def unmix(times: list[int], row: list) -> list:
    """Rain and radiation come as means since the last run of the model: 3 hours at 3, 9, 15, 21 h UTC, and 6 hours at 0, 6, 12, 18. This gives the mean of
    each 3 hours. (Checked on 31 Dec 2026 against the sunlight the sun can give: 579 W/m2 at 12 h is the mean of six hours, not of three.)"""
    out = []
    for i, (t, v) in enumerate(zip(times, row)):
        if v is not None and t % 21600 == 0:
            v = max(0.0, 2 * v - row[i - 1]) if i and row[i - 1] is not None and times[i - 1] == t - 10800 else None
        out.append(v)
    return out


def read_grid(text: str) -> dict:
    """The table of the forecast → {(lat, lon): {"t": [...], variable: [...]}}, rain and radiation already in slots of 3 hours."""
    rows = csv.reader(io.StringIO(text))
    head = [h.split(" ")[0] for h in next(rows, [])]
    if head[:3] != ["time", "latitude", "longitude"]:
        raise Silent("The weather service gave no usable answer.")
    out: dict = {}
    for r in rows:
        if len(r) != len(head):
            continue
        g = out.setdefault((float(r[1]), (float(r[2]) + 180) % 360 - 180), {"t": [], **{k: [] for k in head[3:]}})
        g["t"].append(int(datetime.fromisoformat(r[0].replace("Z", "+00:00")).timestamp()))
        for k, v in zip(head[3:], r[3:]):
            try:
                x = float(v)
            except ValueError:
                x = math.nan
            g[k].append(None if math.isnan(x) else x)
    for g in out.values():
        for k in ("pratesfc", "dswrfsfc", "dlwrfsfc"):
            if k in g:
                g[k] = unmix(g["t"], g[k])
    if not out:
        raise Silent("The weather service has no forecast for that time.")
    return out


async def grid(south: float, north: float, west: float, east: float, a: float, b: float, step: int = 1, names=VARS, wait: float | None = None) -> dict:
    """The model's grid points of a box. One request (two when the box lies across Greenwich, where this grid begins)."""
    a, b = int(a // 10800) * 10800, int(-(-b // 10800)) * 10800
    snap = lambda x, f: f(x * 2) / 2                                     # noqa: E731
    s, n = max(-90.0, snap(south, math.floor)), min(90.0, snap(north, math.ceil))
    w, e = snap(west, math.floor) % 360, snap(east, math.ceil) % 360
    parts = [(w, e)] if w <= e else [(w, 359.5), (0.0, e)]
    end = "last" if b > time.time() + 5 * 86400 else f"({_iso(b)})"      # how far it reaches changes with every run of the model; a time behind its end is an error there

    async def one(p):
        q = ",".join(f"{v}[({_iso(a)}):1:{end}][({s}):{step}:({n})][({p[0]}):{step}:({p[1]})]" for v in names)
        d = await asyncio.to_thread(read_grid, await _text(f"{GFS}?{q}".replace("[", "%5B").replace("]", "%5D").replace("(", "%28").replace(")", "%29"), 25))
        heard["forecast"] = time.time()
        return d

    async def make():
        out: dict = {}
        for d in await asyncio.gather(*(one(p) for p in parts)):
            out |= d
        return out
    return await _once(("grid", s, n, w, e, a, b, step, names), FORECAST_S, make, wait)


def _mix(cells: dict, lat: float, lon: float) -> dict:
    """The four grid points around a place, the nearer the heavier; the chance of rain from all of them."""
    near = sorted(((max(.02, math.hypot(la - lat, ((lo - lon + 180) % 360 - 180) * math.cos(math.radians(lat)))), g) for (la, lo), g in cells.items()), key=lambda x: x[0])
    four, times = near[:4], near[0][1]["t"]
    out = {"t": times}
    for k in near[0][1]:
        if k == "t":
            continue
        row = []
        for i in range(len(times)):
            got = [(1 / d ** 2, g[k][i]) for d, g in four if i < len(g[k]) and g[k][i] is not None]
            row.append(sum(w * v for w, v in got) / sum(w for w, _ in got) if got else None)
        out[k] = row
    share = []
    for i in range(len(times)):
        got = [g["pratesfc"][i] for _, g in near if i < len(g["pratesfc"]) and g["pratesfc"][i] is not None]
        share.append(100 * sum(v * 10800 >= .2 for v in got) / len(got) if len(got) >= 9 else None)
    out["wet_share"] = share
    return out


def hours_of(p: dict, lat: float, lon: float) -> list[dict]:
    """One place's 3-hour steps → one entry per hour. A value at 15:00 for rain, cloud and their kind stands for 14:00 to 15:00."""
    t3, out = p["t"], []
    for i in range(1, len(t3)):
        a, b = t3[i - 1], t3[i]
        if b - a != 10800:
            continue
        if any(p[k][j] is None for k in ("tmp2m", "rh2m", "ugrd10m", "vgrd10m") for j in (i - 1, i)):
            continue
        rate = p["pratesfc"][i]
        rh3, tc3 = (p["rh2m"][i - 1] + p["rh2m"][i]) / 2, (p["tmp2m"][i - 1] + p["tmp2m"][i]) / 2 - 273.15
        cl = None if p["dswrfsfc"][i] is None or p["dlwrfsfc"][i] is None else cloud(tc3, rh3, p["dlwrfsfc"][i], p["dswrfsfc"][i], clear_light(a, b, lat, lon))
        for h in (1, 2, 3):
            t, f = a + h * 3600, h / 3
            mix = lambda k: p[k][i - 1] * (1 - f) + p[k][i] * f          # noqa: E731, B023
            tc, rh, u, v = mix("tmp2m") - 273.15, max(1.0, min(100.0, mix("rh2m"))), mix("ugrd10m"), mix("vgrd10m")
            wind, mm = 3.6 * math.hypot(u, v), None if rate is None else rate * 3600
            c = sun(t, lat, lon)
            share = p["wet_share"][i]
            out.append({"t": t, "temperature_2m": round(tc, 1), "relative_humidity_2m": round(rh), "apparent_temperature": round(feels(tc, rh, wind), 1), "wind_speed_10m": round(wind, 1),
                        "wind_direction_10m": round(math.degrees(math.atan2(-u, -v)) % 360), "wind_gusts_10m": None, "precipitation": None if mm is None else round(mm, 2),
                        "precipitation_probability": None if share is None else 5 * round(max(share, 60 if (mm or 0) >= .5 else 0) / 5), "cloud_cover": None if cl is None else round(cl),
                        "weather_code": None if mm is None else code_for(mm, cl, tc), "uv_index": round(uv(c, cl, lat), 1), "is_day": int(c > EDGE)})
    return out


async def hours(lat: float, lon: float, a: float, b: float, wait: float | None = None) -> list[dict]:
    """Hour by hour for one place, from the grid within a degree around it. The box follows the grid, so the question does not tell the place."""
    la, lo = round(lat * 2) / 2, round(lon * 2) / 2
    a = a // 21600 * 21600 - 10800                                       # one earlier step, to take the means of six hours apart
    cells = await grid(la - 1, la + 1, lo - 1, lo + 1, a, b, wait=wait)
    return [h for h in await asyncio.to_thread(lambda: hours_of(_mix(cells, lat, lon), lat, lon)) if h["t"] > a + 10800]


# ── right now, measured ──────────────────────────────────────────────────────
_WX = ((r"TS", 95), (r"FZRA|FZDZ", 66), (r"\+(?:SH)?RA", 65), (r"SHRA", 80), (r"-RA", 61), (r"RA", 63), (r"DZ", 53), (r"\+SN", 75), (r"-SN", 71), (r"SN|SG|PL", 73), (r"(?<!MI)(?<!BC)(?<!PR)\bFG|FZFG", 45))
_SKY = {"CAVOK": 0, "CLR": 0, "SKC": 0, "NSC": 1, "NCD": 0, "FEW": 1, "SCT": 2, "BKN": 3, "OVC": 3, "OVX": 3}
_COVER = {"CAVOK": 5, "CLR": 0, "SKC": 0, "NSC": 10, "NCD": 0, "FEW": 20, "SCT": 45, "BKN": 75, "OVC": 100, "OVX": 100}


def read_metar(m: dict, now: float) -> dict | None:
    """One airport's report in the words of the forecast. None when it is old or has no temperature."""
    try:
        t, tc, la, lo = float(m["obsTime"]), float(m["temp"]), float(m["lat"]), float(m["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not -600 < now - t < MEASURED_S or not -75 < tc < 60:
        return None
    num = lambda k: float(m[k]) if isinstance(m.get(k), (int, float)) else None      # noqa: E731
    dew, w, g = num("dewp"), num("wspd"), num("wgst")
    rh, wind = None if dew is None else humidity(tc, dew), None if w is None else w * 1.852
    wx, cover = str(m.get("wxString") or ""), str(m.get("cover") or "")
    code = next((c for rx, c in _WX if re.search(rx, wx)), _SKY.get(cover))
    return {"t": int(t), "lat": la, "lon": lo, "station": str(m.get("icaoId") or ""), "name": str(m.get("name") or "").split(",")[0].replace(" Intl", " International").strip(),
            "temperature_2m": round(tc, 1), "relative_humidity_2m": None if rh is None else round(rh), "wind_speed_10m": None if wind is None else round(wind, 1),
            "wind_direction_10m": num("wdir"), "wind_gusts_10m": None if g is None else round(g * 1.852, 1), "weather_code": code, "cloud_cover": _COVER.get(cover),
            "apparent_temperature": None if rh is None or wind is None else round(feels(tc, rh, wind), 1)}


async def airports(south: float, north: float, west: float, east: float, wait: float | None = None) -> list[dict]:
    box = (math.floor(south * 2) / 2, math.floor(west * 2) / 2, math.ceil(north * 2) / 2, math.ceil(east * 2) / 2)

    async def make():
        s = await _text(f"{METAR}?bbox={','.join(f'{x:g}' for x in box)}&format=json", 12)
        try:
            d = json.loads(s) if s.strip() else []
        except ValueError:
            raise Silent("The airport service gave no usable answer.") from None
        heard["now"] = time.time()
        return d if isinstance(d, list) else []
    raw = await _once(("metar", *box), NOW_S, make, wait)
    now = time.time()
    return [x for x in (read_metar(m, now) for m in raw if isinstance(m, dict)) if x]


def nearest(found: list[dict], lat: float, lon: float, model: dict | None = None) -> dict | None:
    """The airport that speaks for a place. One whose temperature is far from the model's lies on another height: then the model answers."""
    near = sorted(((km(lat, lon, x["lat"], x["lon"]), -x["t"], i) for i, x in enumerate(found)))
    for d, _, i in near:
        if d > MEASURED_KM:
            return None
        if model is None or abs(found[i]["temperature_2m"] - model["temperature_2m"]) <= 9:
            return {**found[i], "km": round(d)}
    return None


# ── the air ──────────────────────────────────────────────────────────────────

def read_air(text: str, every: int = 1) -> tuple[dict, dict]:
    """OPeNDAP's plain text → ({(time index, lat index, lon index): value}, {axis: values}). `every`: hours from one time to the next.
    Single hours in this archive carry a date of months ago (seen 31 Dec 2026): their values are dropped, not shown as today's."""
    vals, axes, name, prefix = {}, {}, None, ()
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        m = re.match(r"([a-z][\w]*), ((?:\[\d+\])+)$", ln)
        if m:
            name, n = m[1], m[2].count("[")
            prefix = n
            continue
        if name is None:
            raise Silent("The air quality service gave no usable answer.")
        if prefix == 1:
            axes[name] = [float(x) for x in ln.split(",")]
            continue
        m = re.match(r"((?:\[\d+\])+), (.*)$", ln)
        if m:
            i = [int(x) for x in re.findall(r"\d+", m[1])]
            for j, v in enumerate(m[2].split(",")):
                x = float(v)
                vals[(i[0], i[-1], j)] = None if x > 1e14 or x < 0 else x
    if not vals or "time" not in axes:
        raise Silent("The air quality service gave no usable answer.")
    ts = [math.ceil((t - 719164) * 24 - .01) * 3600 for t in axes["time"]]                 # days since 1-1-1 in this server's calendar; the middle of an hour → its end
    first = sorted(t - i * every * 3600 for i, t in enumerate(ts))[len(ts) // 2]
    axes["time"] = [first + i * every * 3600 for i in range(len(ts))]
    bad = {i for i, t in enumerate(ts) if t != axes["time"][i]}
    if len(bad) * 2 > len(ts):
        raise Silent("The air quality service gave no usable answer.")
    if bad:
        vals = {k: None if k[0] in bad else v for k, v in vals.items()}
    return vals, axes


async def _air(var: str, a: tuple, b: tuple, times: str, every: int = 1) -> tuple[dict, dict]:
    d = await asyncio.to_thread(read_air, await _text(f"{AIR}?{var}[{times}][0][{a[0]}:{a[1]}:{a[2]}][{b[0]}:{b[1]}:{b[2]}]".replace("[", "%5B").replace("]", "%5D"), 90), every)
    heard["air"] = time.time()
    return d


def _mean(row: list, i: int, n: int) -> float | None:
    got = [v for v in row[max(0, i - n + 1):i + 1] if v is not None]
    return sum(got) / len(got) if len(got) >= min(n, 6) else None              # a day needs six hours to say anything


async def air(lat: float, lon: float, wait: float | None = 9.0) -> list[dict]:
    """The air hour by hour, up to four days. The service needs up to half a minute the first time, so whoever asks leaves after `wait` and finds it later."""
    i, j = round((lat + 90) * 4), round((lon + 180) * 4) % 1440

    async def make():
        got = await asyncio.gather(*(_air(v, (i, 1, i), (j, 1, j), "0:1:95") for v in ("pm25_rh35", "pm10_rh35", "o3", "no2")))
        times = got[0][1]["time"]
        pm, pm10, o3, no2 = ([g[0].get((k, 0, 0)) for k in range(len(times))] for g in got)
        out = []
        for k, t in enumerate(times):
            day, eight, now = _mean(pm, k, 24), _mean(o3, k, 8), no2[k]
            parts = [aqi(day, _PM), aqi(_mean(pm10, k, 24), _PM10), aqi(None if eight is None else eight * 1e9, _O3), aqi(None if now is None else now * 1e9, _NO2)]
            if parts[0] is None:
                continue
            out.append({"t": t, "us_aqi": max(x for x in parts if x is not None), "pm2_5": None if pm[k] is None else round(pm[k], 1), "pm10": None if pm10[k] is None else round(pm10[k], 1), "ozone": None if o3[k] is None else round(o3[k] * 1.96e9),
                        "nitrogen_dioxide": None if no2[k] is None else round(no2[k] * 1.88e9, 1)})
        if not out:
            raise Silent("The air quality service has no values for this place.")
        return out
    return await _once(("air", i, j), AIR_S, make, wait)


async def air_box(points: list[tuple], wait: float | None = 9.0) -> list[dict | None]:
    """The air right now for many places at once: the mean fine dust of the last day, every third hour, on a grid of one degree or finer."""
    la, lo = [p[0] for p in points], [p[1] for p in points]
    step = 4 if max(la) - min(la) > 8 else 1
    a = (math.floor((min(la) + 90) * 4 / step) * step, step, math.ceil((max(la) + 90) * 4 / step) * step)
    b = (math.floor((min(lo) + 180) * 4 / step) * step, step, math.ceil((max(lo) + 180) * 4 / step) * step)

    async def make():
        start = await _air("pm25_rh35", (a[0], 1, a[0]), (b[0], 1, b[0]), "0:1:8")
        k = max(0, min(119, int((time.time() - start[1]["time"][0]) // 3600)))
        return await _air("pm25_rh35", a, b, f"{k % 3 if k < 21 else k - 21}:3:{k}", 3)
    vals, axes = await _once(("airbox", a, b), AIR_S / 2, make, wait)
    out = []
    for p in points:
        y, x = min(range(len(axes["lat"])), key=lambda i: abs(axes["lat"][i] - p[0])), min(range(len(axes["lon"])), key=lambda i: abs(axes["lon"][i] - p[1]))
        got = [v for t in range(len(axes["time"])) if (v := vals.get((t, y, x))) is not None]
        out.append({"t": axes["time"][max(t for t in range(len(axes["time"])) if vals.get((t, y, x)) is not None)], "us_aqi": aqi(sum(got) / len(got), _PM), "pm2_5": round(got[-1], 1)} if got else None)
    return out


# ── many runs of the same days ────────────────────────────────────────────────
STORE_URL = "https://data.dynamical.org/"
MODELS = {"noaa": {"name": "NOAA GEFS", "n": 31, "days": 15, "path": "noaa/gefs/forecast-35-day/latest.zarr", "first": 1601510400, "leads": (81, 6, 181),
                   "vars": {"temperature_2m": "temperature_2m", "precipitation": "precipitation_surface", "wind_gusts_10m": "wind_gust_surface", "cloud_cover": "total_cloud_cover_atmosphere",
                            "relative_humidity_2m": "relative_humidity_2m", "u": "wind_u_10m", "v": "wind_v_10m"}},
          "ecmwf": {"name": "ECMWF", "n": 51, "days": 15, "path": "ecmwf/ifs-ens/forecast-15-day-0-25-degree/latest.zarr", "first": 1711929600, "leads": (49, 6, 85),
                    "vars": {"temperature_2m": "temperature_2m", "precipitation": "precipitation_surface", "wind_gusts_10m": "wind_gust_10m", "cloud_cover": "total_cloud_cover_atmosphere"}}}
_unpacking = asyncio.Semaphore(1)                # one at a time: it is plain Python and shares the processor with everything else


def lead_hours(model: str, i: int) -> int:
    n, step, _ = MODELS[model]["leads"]
    return 3 * i if i < n else 3 * (n - 1) + step * (i - n + 1)


async def _raw(url: str, rng: str = "") -> bytes | None:
    """One file of the archive, or a part of it. None: not there (yet). Tests put their own function here."""
    r = await _get(url, 30, {"Range": "bytes=" + rng} if rng else {})
    if r.status_code == 404:
        return None
    if r.status_code != (206 if rng else 200):
        raise Silent("The archive of the weather runs gives no usable answer.")
    return r.content


async def _plan(model: str) -> dict:
    """How the archive is cut into pieces right now, read from its own description (every two hours): so a new day is seen, and a changed layout is refused instead of misread."""
    async def make():
        b = await _raw(STORE_URL + MODELS[model]["path"] + "/zarr.json")
        try:
            m = json.loads(b)["consolidated_metadata"]["metadata"]
            out = {}
            for k, v in MODELS[model]["vars"].items():
                x = m[v]
                c = x["codecs"][0]["configuration"]
                dims, inner = x["dimension_names"], c["codecs"]
                if sorted(dims) != ["ensemble_member", "init_time", "latitude", "lead_time", "longitude"] or dims[0] != "init_time" or x["data_type"] != "float32" or inner[-1]["name"] != "blosc" \
                        or inner[-1]["configuration"]["cname"] != "zstd" or c["index_location"] != "end" or x["shape"][dims.index("lead_time")] != MODELS[model]["leads"][2] or x["shape"][dims.index("latitude")] != 721 or x["shape"][dims.index("longitude")] != 1440:
                    raise KeyError(k)
                out[k] = {"var": v, "dims": dims, "shape": x["shape"], "shard": x["chunk_grid"]["configuration"]["chunk_shape"], "chunk": c["chunk_shape"], "units": x["attributes"]["units"]}
            if out["temperature_2m"]["units"] != "degree_Celsius" or out["precipitation"]["units"] != "kg m-2 s-1" or out["cloud_cover"]["units"] != "percent" or out["wind_gusts_10m"]["units"] != "m s-1":
                raise KeyError("units")
            return out
        except (KeyError, TypeError, ValueError, IndexError):
            raise Silent("The archive of the weather runs has changed its form; BUCS needs an update to read it.") from None
    return await _once(("plan", model), 7200, make)


def _series(piece: bytes, pl: dict, y: int, x: int) -> list[list]:
    """One place out of a piece: [run][step]."""
    import array
    import sys
    import unzstd
    a = array.array("f")
    a.frombytes(unzstd.blosc(piece))
    if sys.byteorder == "big":
        a.byteswap()
    dims, c = pl["dims"], pl["chunk"]
    if len(a) != math.prod(c):
        raise ValueError("another size")
    at, w = {}, 1
    for d, n in zip(reversed(dims), reversed(c)):
        at[d] = w
        w *= n
    base = y % c[dims.index("latitude")] * at["latitude"] + x % c[dims.index("longitude")] * at["longitude"]
    return [[None if (v := a[base + m * at["ensemble_member"] + s * at["lead_time"]]) != v else round(v, 7) for s in range(c[dims.index("lead_time")])] for m in range(pl["shape"][dims.index("ensemble_member")])]


async def _cut(model: str, name: str, init: int, lead: int, y: int, x: int) -> list[list] | None:
    """The runs of one quantity at one grid point, for the piece of time that holds step `lead`. None: that day is not there."""
    pl = (await _plan(model))[name]
    d, sh, ch = pl["dims"], pl["shard"], pl["chunk"]
    want = {"init_time": init, "lead_time": lead, "ensemble_member": 0, "latitude": y, "longitude": x}
    pos = [want[k] for k in d]

    async def make():
        url = f"{STORE_URL}{MODELS[model]['path']}/{pl['var']}/c/" + "/".join(str(v // s) for v, s in zip(pos, sh))
        per = [s // c for s, c in zip(sh, ch)]
        at = 0
        for v, s, c, n in zip(pos, sh, ch, per):
            at = at * n + v % s // c
        size = math.prod(per) * 16 + 4
        ind = await _raw(url, f"-{size}")
        if ind is None:
            return []
        if len(ind) != size:
            raise Silent("The archive of the weather runs gives no usable answer.")
        off, n = (int.from_bytes(ind[at * 16 + k:at * 16 + k + 8], "little") for k in (0, 8))
        if off == n == 2 ** 64 - 1:
            return []
        if n > 40 << 20:
            raise Silent("The archive of the weather runs gives no usable answer.")
        b = await _raw(url, f"{off}-{off + n - 1}")
        async with _unpacking:
            try:
                out = await asyncio.to_thread(_series, b or b"", pl, y, x)
            except ValueError:
                raise Silent("The archive of the weather runs gives no usable answer.") from None
        heard["runs"] = time.time()
        return out
    return await _once(("cut", model, name, init, lead // ch[d.index("lead_time")], y, x), 12 * 3600, make) or None


def spread(model: str, name: str, row: list, steps: list[int], run: float) -> dict[int, float | None]:
    """One run's steps → a value per hour. Rain and gusts at 15:00 stand for the hour before."""
    out = {}
    for i in range(1, len(steps)):
        a, b, u, v = steps[i - 1], steps[i], row[i - 1], row[i]
        if name == "cloud_cover" and model == "noaa" and b % 6 == 0 and b - a == 3 and v is not None:      # the mean since the last run, here of 6 hours
            v = None if u is None else max(0.0, min(100.0, 2 * v - u))
        for h in range(a + 1, b + 1):
            f = (h - a) / (b - a)
            if name == "precipitation":
                x = None if v is None else max(0.0, v) * 3600
            elif name == "cloud_cover" and model == "noaa":
                x = v
            else:
                x = None if v is None or u is None else u * (1 - f) + v * f
                x = x * 3.6 if x is not None and name in ("wind_gusts_10m", "u", "v") else x
            out[int(run) + h * 3600] = None if x is None else round(x, 3)
    return out


async def runs(model: str, lat: float, lon: float, start: float, end: float, names: tuple, wait: float | None = None) -> dict:
    """All runs of one weather centre for a place and a time: {"hourly": {"time": [...], name: [...], name_member01: [...]}, "run": when the model began, "read"}.
    The archive takes in a new day some hours after midnight UTC; until all its values are there, the day before answers."""
    M = MODELS[model]
    y, x = round((90 - lat) * 4), round((lon + 180) * 4) % 1440
    leads = [lead_hours(model, i) for i in range(M["leads"][2])]

    async def make():
        pl = await _plan(model)
        newest = pl["precipitation"]["shape"][0] - 1
        for back in range(3):
            init = newest - back
            run = M["first"] + init * 86400
            if start < run:
                continue
            i0 = max(0, max(i for i, h in enumerate(leads) if run + h * 3600 <= start) - (1 if model == "noaa" else 0))
            i1 = next((i for i, h in enumerate(leads) if run + h * 3600 >= end), None)
            if i1 is None:
                break
            i1 = max(i1, i0 + 1)
            size = pl["precipitation"]["chunk"][pl["precipitation"]["dims"].index("lead_time")]

            async def whole(name):
                rows = [[] for _ in range(M["n"])]
                for c in range(i0 // size, i1 // size + 1):
                    got = await _cut(model, name, init, c * size, y, x)
                    if got is None:
                        return None
                    for r, g in zip(rows, got):
                        r += g
                return rows
            got = await asyncio.gather(*(whole(n) for n in names))
            lo = i0 // size * size
            steps = leads[lo:lo + size * (i1 // size + 1 - i0 // size)]
            if any(g is None or sum(r[i] is not None for r in g for i in range(i0 - lo + 1, i1 - lo + 1)) < .99 * M["n"] * (i1 - i0) for g in got):
                continue
            h: dict = {}
            for name, g in zip(names, got):
                for m, r in enumerate(g):
                    s = spread(model, name, r[i0 - lo:i1 - lo + 1], steps[i0 - lo:i1 - lo + 1], run)
                    keep = [t for t in s if start - 3600 <= t <= end + 3600]
                    h.setdefault("time", keep)
                    h[name + (f"_member{m:02d}" if m else "")] = [s[t] for t in keep]
            return {"hourly": h, "run": run, "read": time.time()}
        raise Silent(f"{M['name']} has no complete runs for that time yet.")
    a, b = int(start // 3600) * 3600, int(-(-end // 3600)) * 3600
    start, end = a, b
    return await _once(("runs", model, y, x, a, b, tuple(names)), 3600, make, wait)


def rows_of(h: dict, name: str) -> list[list]:
    keys = [k for k in h if k == name or re.fullmatch(re.escape(name) + r"_member\d+", k)]
    return [h[k] for k in sorted(keys, key=lambda k: (len(k), k))]


def middle(row) -> float | None:
    s = sorted(v for v in row if v is not None)
    return None if len(s) < 3 else s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2


async def past(lat: float, lon: float, start: float, end: float, names: tuple) -> dict:
    """What NOAA calculated for hours that are over: the middle of its 31 runs begun on the same day. A model's picture, no rain gauge."""
    out: dict = {"time": [], **{n: [] for n in names}}
    day = int(start // 86400) * 86400
    M, y, x = MODELS["noaa"], round((90 - lat) * 4), round((lon + 180) * 4) % 1440
    while day < end:
        init = (day - M["first"]) // 86400
        got = [await _cut("noaa", n, init, 0, y, x) for n in names]
        if any(g is None for g in got):
            raise Silent("The past hours are not in the archive yet.")
        steps = [lead_hours("noaa", i) for i in range(9)]
        cols = [[spread("noaa", n, r[:9], steps, day) for r in g] for n, g in zip(names, got)]
        for t in range(day + 3600, day + 90000, 3600):
            if start - 3600 <= t <= end + 3600:
                out["time"].append(t)
                for n, c in zip(names, cols):
                    out[n].append(middle([m.get(t) for m in c]))
        day += 86400
    return out


async def counted(lat: float, lon: float, a: float, b: float, names: tuple, wait: float | None = None) -> dict[int, dict]:
    """The 31 runs of NOAA as one line per hour: the middle of the runs, and for rain how many of them have any."""
    d = (await runs("noaa", lat, lon, a, min(b, time.time() + 13 * 86400), names, wait))["hourly"]
    out: dict = {t: {} for t in d["time"]}
    for n in names:
        for i, t in enumerate(d["time"]):
            col = [r[i] for r in rows_of(d, n)]
            out[t][n] = middle(col)
            if n == "precipitation":
                got = [v for v in col if v is not None]
                out[t]["precipitation_probability"] = round(100 * sum(v >= .1 for v in got) / len(got)) if len(got) > 9 else None
                out[t][n] = round(sum(got) / len(got), 2) if got else None
    return out


async def alone(lat: float, lon: float, a: float, b: float, wait: float | None = None) -> list[dict]:
    """The forecast from the 31 runs only: for the hours in which the smaller first source is silent."""
    d = await counted(lat, lon, a, b, ("temperature_2m", "relative_humidity_2m", "u", "v", "precipitation", "wind_gusts_10m", "cloud_cover"), wait)
    out = []
    for t, r in d.items():
        if any(r[k] is None for k in ("temperature_2m", "relative_humidity_2m", "u", "v")):
            continue
        wind, c = math.hypot(r["u"], r["v"]), sun(t, lat, lon)
        out.append({"t": t, "temperature_2m": round(r["temperature_2m"], 1), "relative_humidity_2m": round(r["relative_humidity_2m"]), "apparent_temperature": round(feels(r["temperature_2m"], r["relative_humidity_2m"], wind), 1),
                    "wind_speed_10m": round(wind, 1), "wind_direction_10m": round(math.degrees(math.atan2(-r["u"], -r["v"])) % 360), "uv_index": round(uv(c, r["cloud_cover"], lat), 1), "is_day": int(c > EDGE), **_seen(r, r["temperature_2m"])})
    return out


def _seen(r: dict, t: float) -> dict:
    p, g, c = r["precipitation"], r["wind_gusts_10m"], r["cloud_cover"]
    wet = p if (r["precipitation_probability"] or 0) >= 40 else min(p or 0, .09)      # a rain word needs more than a few of the runs
    return {"precipitation": p, "precipitation_probability": r["precipitation_probability"], "wind_gusts_10m": None if g is None else round(g, 1), "cloud_cover": None if c is None else round(c), "weather_code": code_for(wet or 0, c, t)}


# ── the questions of the panels ──────────────────────────────────────────────

def _stamp(t: float, off: int, unix: bool):
    return int(t) if unix else time.strftime("%Y-%m-%dT%H:%M", time.gmtime(t + off))


def _day(rows: list[dict], day0: float, lat: float, lon: float) -> dict:
    get = lambda k: [r[k] for r in rows if r.get(k) is not None]         # noqa: E731
    mm, up, down = get("precipitation"), *rise_set(day0, lat, lon)
    codes, temps = get("weather_code"), get("temperature_2m")
    light = [r["weather_code"] for r in rows if r.get("weather_code") is not None and r["is_day"]] or codes
    wet = [c for c in codes if c > 3]
    code = max(wet) if sum(mm) >= .5 and wet else sorted(light)[len(light) // 2] if light else None
    top = lambda k: max(get(k), default=None)                            # noqa: E731
    return {"weather_code": min(code, 3) if code is not None and sum(mm) < .5 else code, "temperature_2m_max": max(temps, default=None), "temperature_2m_min": min(temps, default=None), "precipitation_probability_max": top("precipitation_probability"),
            "precipitation_sum": round(sum(mm), 1) if mm else None, "uv_index_max": top("uv_index"), "sunrise": up, "sunset": down, "wind_speed_10m_max": top("wind_speed_10m")}


SOON = 4.0                                                               # seconds the first source has for itself


async def forecast(lat: float, lon: float, p: dict, wait: float | None = None) -> dict:
    now, unix = time.time(), p.get("timeformat") == "unixtime"
    name = await asyncio.to_thread(zone, lat, lon) if p.get("timezone") == "auto" else "Etc/GMT"
    off = offset(name, now)
    day0 = (now + off) // 86400 * 86400 - off
    if p.get("start_hour"):
        at = lambda s: datetime.strptime(s, "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc).timestamp()      # noqa: E731
        a, b = at(p["start_hour"]), at(p["end_hour"])
    else:
        a, b = day0, day0 + 86400 * int(p.get("forecast_days") or (7 if p.get("daily") else 1))
        a = min(a, now - 3600)
        b = max(b, now + 7200)
    want = asyncio.ensure_future(airports(lat - .6, lat + .6, lon - .6, lon + .6, 5.0)) if p.get("current") else None
    names = ("precipitation", "wind_gusts_10m", "cloud_cover")
    more = asyncio.ensure_future(counted(lat, lon, a, b, names, 6.0 if wait is None else min(wait, 6.0))) if p.get("runs", True) else None
    for t in (want, more):
        if t is not None:
            t.add_done_callback(lambda t: t.cancelled() or t.exception())      # looked at below, or not needed any more
    by = PAGES["forecast"][0]
    first = asyncio.ensure_future(hours(lat, lon, a, min(b, now + 7.2 * 86400), wait))
    first.add_done_callback(lambda t: t.cancelled() or t.exception())
    await asyncio.wait({first}, timeout=0.05 if time.time() - gone.get(GFS.split("/")[2], 0) < 120 else SOON)                            # after that the second source starts beside the first
    if first.done() and not first.exception():
        rows = first.result()
    else:
        second = asyncio.ensure_future(alone(lat, lon, a, b, wait))
        second.add_done_callback(lambda t: t.cancelled() or t.exception())
        left = {first, second}
        rows = None
        while left and rows is None:
            done, left = await asyncio.wait(left, return_when=asyncio.FIRST_COMPLETED)
            for t in (first, second):
                if t in done and rows is None and not t.exception():
                    rows, by = t.result(), by if t is first else MODELS["noaa"]["name"]
        if rows is None:
            if not isinstance(e := first.exception(), Silent):
                raise e
            if want is None:
                raise e
            rows = []                                                    # the airport alone still says what it is like now
    if more is not None:
        try:
            got = await more
            rows = [{**r, **_seen(x, r["temperature_2m"])} if (x := got.get(r["t"])) and x["precipitation"] is not None and x["cloud_cover"] is not None else r for r in rows]
            by += "" if by == MODELS["noaa"]["name"] else " and GEFS"
        except Silent:
            pass                                                         # the estimates stay until the runs are there
    out = {"latitude": lat, "longitude": lon, "utc_offset_seconds": off, "timezone": name, "by": by}
    if p.get("hourly"):
        keep = [r for r in rows if a <= r["t"] < b or p.get("start_hour") and r["t"] == b]
        out["hourly"] = {"time": [_stamp(r["t"], off, unix) for r in keep], **{k: [r.get(k) for r in keep] for k in p["hourly"].split(",")}}
    if p.get("daily"):
        out["daily"] = d = {"time": [], **{k: [] for k in p["daily"].split(",")}}
        for i in range(int(p.get("forecast_days") or 7)):
            a0 = day0 + i * 86400
            today = [r for r in rows if a0 < r["t"] <= a0 + 86400]
            if len(today) < 20 and (i or not today):
                break                                                    # half a day has no highest and lowest
            x = _day(today, a0, lat, lon)
            d["time"].append(int(a0) if unix else time.strftime("%Y-%m-%d", time.gmtime(a0 + off)))
            for k in d:
                if k != "time":
                    d[k].append(_stamp(x[k], off, unix) if k in ("sunrise", "sunset") and x[k] else x.get(k))
    if want is not None:
        model = min(rows, key=lambda r: abs(r["t"] - now), default=None)
        try:
            m = nearest(await want, lat, lon, model)
        except Silent:
            m = None
        if model is None and m is None:
            raise Silent("Neither the forecast nor an airport nearby answers right now.")
        c = {**(model or {"is_day": int(sun(now, lat, lon) > EDGE), "precipitation": None})}
        if m:
            c |= {k: v for k, v in m.items() if v is not None and k in c or k in ("temperature_2m", "relative_humidity_2m", "wind_speed_10m", "weather_code", "wind_gusts_10m", "apparent_temperature") and v is not None}
        out["current"] = {"time": _stamp(m["t"] if m else now, off, unix), **{k: c.get(k) for k in p["current"].split(",")}}
        out["measured"] = {"station": m["station"], "name": m["name"], "km": m["km"], "at": m["t"]} if m else None
    return out


async def many(points: list[tuple], p: dict, wait: float | None = None) -> list[dict]:
    """What it is like now at many places: one request for the grid, one for all airports in the box."""
    now, la, lo = time.time(), [x[0] for x in points], [x[1] for x in points]
    if max(la) - min(la) > 60 or max(lo) - min(lo) > 60:                 # places all over the world: each on its own
        return list(await asyncio.gather(*(forecast(*x, p, wait) for x in points)))
    step = 2 if max(la) - min(la) > 8 or max(lo) - min(lo) > 8 else 1
    a = now // 21600 * 21600 - 10800
    cells, found = await asyncio.gather(grid(min(la) - step / 2, max(la) + step / 2, min(lo) - step / 2, max(lo) + step / 2, a, now + 10800, step, wait=wait),
                                        airports(min(la) - .5, max(la) + .5, min(lo) - .5, max(lo) + .5, 8.0), return_exceptions=True)
    found = [] if isinstance(found, BaseException) else found
    if isinstance(cells, BaseException):
        if not found:
            raise cells
        cells = {}                                                       # the airports alone still say what they measured; the other places stay empty

    def work():
        out = []
        for y, x in points:
            box = {k: v for k, v in cells.items() if abs(k[0] - y) <= step and abs(k[1] - x) <= step}
            rows = hours_of(_mix(box, y, x), y, x) if box else []
            model = min(rows, key=lambda r: abs(r["t"] - now), default=None)
            m = nearest(found, y, x, model)
            c = {**(model or {}), **({k: v for k, v in m.items() if v is not None} if m else {})}
            out.append({"latitude": y, "longitude": x, "current": {"time": _stamp(m["t"] if m else now, 0, False), "station": m["name"] if m else None, **{k: c.get(k) for k in p["current"].split(",")}} if c else None,
                        "measured": {"station": m["station"], "name": m["name"], "km": m["km"], "at": m["t"]} if m else None})
        return out
    return await asyncio.to_thread(work)


async def quality(lat: float, lon: float, p: dict, wait: float | None = 9.0) -> dict:
    now, unix = time.time(), p.get("timeformat") == "unixtime"
    name = await asyncio.to_thread(zone, lat, lon) if p.get("timezone") == "auto" else "Etc/GMT"
    off, rows = offset(name, now), await air(lat, lon, wait)
    out = {"latitude": round(lat * 4) / 4, "longitude": round(lon * 4) / 4, "utc_offset_seconds": off, "timezone": name, "current_units": {"pm2_5": "μg/m³", "pm10": "μg/m³", "ozone": "μg/m³", "nitrogen_dioxide": "μg/m³", "us_aqi": "USAQI"}}
    if p.get("hourly"):
        out["hourly"] = {"time": [_stamp(r["t"], off, unix) for r in rows], **{k: [r.get(k) for r in rows] for k in p["hourly"].split(",")}}
    if p.get("current"):
        c = min(rows, key=lambda r: abs(r["t"] - now))
        if abs(c["t"] - now) > 3 * 3600:
            raise Silent("The air quality forecast is too old.")
        out["current"] = {"time": _stamp(c["t"], off, unix), **{k: c.get(k) for k in p["current"].split(",")}}
    return out


async def answer(kind: str, p: dict, wait: float | None = None) -> dict | list:
    """A question in the words the panels use. kind: "forecast" or "air". Several places: "latitude": "18.5,17.4"."""
    la, lo = ([float(x) for x in str(p[k]).split(",")] for k in ("latitude", "longitude"))
    pts = list(zip(la, lo))
    if kind == "air":
        if len(pts) == 1:
            return await quality(*pts[0], p, 9.0 if wait is None else wait)
        now = time.time()
        return [{"latitude": y, "longitude": x, "current": {"time": _stamp(r["t"], 0, False), **{k: r.get(k) for k in p["current"].split(",")}} if r and now - r["t"] < 5 * 3600 else None}
                for (y, x), r in zip(pts, await air_box(pts, 12.0 if wait is None else wait))]
    return await forecast(*pts[0], p, wait) if len(pts) == 1 else await many(pts, p, wait)
