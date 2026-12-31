"""HORIZON · the next 24 hours (v9.13).

Lays your agenda over the hourly forecast for where you are (the location BUCS uses everywhere:
a pinned / travel location first, then the detected one) and finds what matters:

* every event's hours are checked for rain, very high UV, unhealthy air, strong gusts and heat
  or cold; each flag carries the measured numbers it came from;
* the best clear windows (dry, comfortable, breathable daylight) and the wet spells;
* sunrise and sunset.

Sources: Open-Meteo forecast + Open-Meteo Air Quality (CAMS). The position sent to them is
rounded to 0.01° (about 1 km), as for every third-party call. Thresholds are fixed and listed
in THRESHOLDS so a flag is never a judgement call. An optional AI line rephrases the measured
facts and is labelled as AI; with no AI connected the plain summary is shown instead."""

import asyncio
import time

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
import plain

FORECAST = "https://api.open-meteo.com/v1/forecast"
AIR = "https://air-quality-api.open-meteo.com/v1/air-quality"
CACHE_S = 600
SILENT_S = 60
HOURS = 24

THRESHOLDS = {
    "rain_prob": 50,        # % chance of precipitation in an hour
    "rain_mm": 1.0,         # mm in an hour
    "uv": 8,                # UV index ("very high" from 8)
    "aqi_bad": 151,         # US AQI: unhealthy for everyone
    "aqi_sensitive": 101,   # US AQI: unhealthy for sensitive groups
    "gust": 50,             # km/h
    "heat": 40,             # °C feels-like
    "cold": 5,              # °C feels-like
}
COMFORT = {"rain_prob_max": 20, "aqi_max": 100, "uv_max": 7, "feels_min": 16, "feels_max": 34}

WMO = {0: "clear", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog", 51: "light drizzle",
       53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain",
       67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 80: "showers", 81: "showers",
       82: "violent showers", 95: "thunderstorm", 96: "thunderstorm, hail", 99: "thunderstorm, hail"}


def _f(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def build_hours(fc: dict, aq: dict | None, now: float, n: int = HOURS + 1) -> list[dict]:
    h = (fc or {}).get("hourly") or {}
    times = h.get("time") or []
    aqi = {}
    if aq:
        ah = aq.get("hourly") or {}
        for t, v in zip(ah.get("time") or [], ah.get("us_aqi") or []):
            aqi[int(t)] = v
    out = []
    start = now - 3600
    for i, t in enumerate(times):
        t = int(t)
        if t < start:
            continue
        if len(out) >= n:
            break
        g = lambda k: (h.get(k) or [None] * len(times))[i] if i < len(h.get(k) or []) else None
        out.append({"t": t, "temp": _f(g("temperature_2m")), "feels": _f(g("apparent_temperature")),
                    "rain_prob": _f(g("precipitation_probability")), "rain_mm": _f(g("precipitation")),
                    "code": g("weather_code"), "sky": WMO.get(g("weather_code"), ""), "wind": _f(g("wind_speed_10m")),
                    "gust": _f(g("wind_gusts_10m")), "uv": _f(g("uv_index")), "day": bool(g("is_day")),
                    "cloud": _f(g("cloud_cover")), "aqi": _f(aqi.get(t))})
    return out


def flags_for(hours: list[dict]) -> list[dict]:
    """Measured problems across a span of hours (each flag names its numbers)."""
    if not hours:
        return []
    T = THRESHOLDS
    out = []
    mx = lambda k: max((x[k] for x in hours if x.get(k) is not None), default=None)
    mn = lambda k: min((x[k] for x in hours if x.get(k) is not None), default=None)
    rp, rmm = mx("rain_prob"), sum(x["rain_mm"] or 0 for x in hours)
    if (rp is not None and rp >= T["rain_prob"]) or rmm >= T["rain_mm"]:
        out.append({"kind": "rain", "icon": "☂", "level": "high" if (rp or 0) >= 80 or rmm >= 5 else "medium",
                    "text": f"{'Rain likely' if rp >= T['rain_prob'] else 'Some rain possible'}: up to {rp:.0f}% chance, {rmm:.1f} mm" if rp is not None else f"Rain: {rmm:.1f} mm"})
    uv = max((x["uv"] for x in hours if x.get("uv") is not None and x.get("day")), default=None)
    if uv is not None and uv >= T["uv"]:
        out.append({"kind": "uv", "icon": "☀", "level": "high" if uv >= 11 else "medium", "text": f"Very high UV: index {uv:.0f}"})
    aq = mx("aqi")
    if aq is not None and aq >= T["aqi_sensitive"]:
        out.append({"kind": "air", "icon": "😷", "level": "high" if aq >= T["aqi_bad"] else "medium",
                    "text": f"{'Unhealthy' if aq >= T['aqi_bad'] else 'Unhealthy for sensitive groups'} air: US AQI {aq:.0f}"})
    gu = mx("gust")
    if gu is not None and gu >= T["gust"]:
        out.append({"kind": "wind", "icon": "🌬", "level": "high" if gu >= 70 else "medium", "text": f"Strong gusts: {gu:.0f} km/h"})
    hi, lo = mx("feels"), mn("feels")
    if hi is not None and hi >= T["heat"]:
        out.append({"kind": "heat", "icon": "🔥", "level": "high", "text": f"Heat: feels like {hi:.0f}°C"})
    if lo is not None and lo <= T["cold"]:
        out.append({"kind": "cold", "icon": "❄", "level": "medium", "text": f"Cold: feels like {lo:.0f}°C"})
    storm = [x for x in hours if (x.get("code") or 0) >= 95]
    if storm:
        out.append({"kind": "storm", "icon": "⛈", "level": "high", "text": f"Thunderstorm forecast ({storm[0]['sky']})"})
    return out


def spans(hours: list[dict], ok) -> list[dict]:
    res, cur = [], None
    for x in hours:
        if ok(x):
            if cur is None:
                cur = {"from": x["t"], "to": x["t"] + 3600, "hours": 1}
            else:
                cur["to"] = x["t"] + 3600
                cur["hours"] += 1
        elif cur:
            res.append(cur)
            cur = None
    if cur:
        res.append(cur)
    return res


def comfortable(x: dict) -> bool:
    C = COMFORT
    return (x.get("day") and (x.get("rain_prob") or 0) <= C["rain_prob_max"] and (x.get("rain_mm") or 0) < 0.2
            and (x.get("aqi") is None or x["aqi"] <= C["aqi_max"]) and (x.get("uv") or 0) <= C["uv_max"]
            and x.get("feels") is not None and C["feels_min"] <= x["feels"] <= C["feels_max"] and (x.get("code") or 0) < 51)


def wet(x: dict) -> bool:
    return (x.get("rain_prob") or 0) >= THRESHOLDS["rain_prob"] or (x.get("rain_mm") or 0) >= THRESHOLDS["rain_mm"]


def analyse(hours: list[dict], events: list[dict], now: float) -> dict:
    end = now + HOURS * 3600
    evs = []
    for e in events or []:
        st = _f(e.get("start_ts"))
        if st is None or st > end:
            continue
        en = st + 60 * (_f(e.get("duration_min")) or 30)
        if en < now:
            continue
        span = [x for x in hours if x["t"] + 3600 > st and x["t"] < en]
        evs.append({"title": e.get("title") or "event", "start_ts": st, "end_ts": en, "location": e.get("location") or "",
                    "source": e.get("source") or "", "online": bool(e.get("meet_link")), "flags": flags_for(span),
                    "temp": span[0]["temp"] if span else None, "sky": span[0]["sky"] if span else ""})
    clear = sorted((s for s in spans([x for x in hours if x["t"] >= now - 3600], comfortable) if s["hours"] >= 2),
                   key=lambda s: -s["hours"])[:3]
    rain = spans(hours, wet)
    flagged = [e for e in evs if e["flags"] and not e["online"]]
    return {"events": evs, "clear_windows": clear, "wet_spells": rain, "day_flags": flags_for(hours),
            "summary": summary(hours, evs, clear, rain, now)}


def _hm(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


def summary(hours, evs, clear, rain, now) -> list[str]:
    lines = []
    if hours:
        temps = [x["temp"] for x in hours if x["temp"] is not None]
        if temps:
            lines.append(f"Next 24 h: {min(temps):.0f}–{max(temps):.0f}°C.")
    if rain:
        r = rain[0]
        lines.append(f"Wet spell {_hm(r['from'])}–{_hm(r['to'])}." + (f" {len(rain) - 1} more later." if len(rain) > 1 else ""))
    else:
        lines.append("No wet spell forecast.")
    if clear:
        c = clear[0]
        lines.append(f"Best clear window: {_hm(c['from'])}–{_hm(c['to'])} ({c['hours']} h).")
    hit = [e for e in evs if e["flags"]]
    if evs:
        lines.append(f"{len(evs)} event{'s' if len(evs) != 1 else ''} ahead" + (
            f", {len(hit)} with weather to plan for: " + "; ".join(f"{e['title'][:40]} at {_hm(e['start_ts'])} ({e['flags'][0]['text'].split(':')[0].lower()})" for e in hit[:3]) + "."
            if hit else ", none affected by the weather."))
    return lines


class Horizon:
    def __init__(self, st) -> None:
        self.st = st
        self.cache: dict[str, tuple[float, dict, dict | None]] = {}
        self.silent: dict[str, float] = {}                     # place → when the service last did not answer
        self.ai: dict[str, tuple[float, dict]] = {}

    async def _where(self, app) -> dict:
        transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 0))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", timeout=20.0) as c:
            try:
                g = (await c.get("/api/geo")).json()
            except Exception:
                g = {}
            try:
                ag = (await c.get("/api/agenda")).json()
            except Exception:
                ag = {}
        return {"geo": g if isinstance(g, dict) else {}, "agenda": ag if isinstance(ag, dict) else {}}

    async def hourly(self, lat: float, lon: float):
        """(forecast, air quality, when read, error) of a place for two days; cached."""
        key = f"{lat:.2f},{lon:.2f}"
        hit = self.cache.get(key)
        if hit and time.time() - hit[0] < CACHE_S:
            return hit[1], hit[2], hit[0], None
        if time.monotonic() - self.silent.get(key, -1e9) < SILENT_S:      # just now it did not answer: not everybody waits for that again
            return (hit[1], hit[2], hit[0], "forecast service unreachable") if hit else (None, None, None, "forecast service unreachable")
        params = {"latitude": round(lat, 2), "longitude": round(lon, 2), "timezone": "auto", "timeformat": "unixtime",
                  "forecast_days": 2, "hourly": "temperature_2m,apparent_temperature,precipitation_probability,precipitation,"
                  "weather_code,wind_speed_10m,wind_gusts_10m,uv_index,is_day,cloud_cover", "daily": "sunrise,sunset"}
        err = None
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0)) as c:
            fr, ar = await asyncio.gather(
                c.get(FORECAST, params=params),
                c.get(AIR, params={"latitude": round(lat, 2), "longitude": round(lon, 2), "timezone": "auto",
                                   "timeformat": "unixtime", "forecast_days": 2, "hourly": "us_aqi"}),
                return_exceptions=True)
        fc = fr.json() if isinstance(fr, httpx.Response) and fr.status_code == 200 else None
        aq = ar.json() if isinstance(ar, httpx.Response) and ar.status_code == 200 else None
        if fc is None:
            err = "forecast service unreachable"
            self.silent[key] = time.monotonic()
            if hit:                                   # last good forecast, marked by its age
                return hit[1], hit[2], hit[0], err
            return None, None, None, err
        self.silent.pop(key, None)
        self.cache[key] = (time.time(), fc, aq)
        return fc, aq, time.time(), None

    async def snapshot(self, app) -> dict:
        w = await self._where(app)
        g = w["geo"]
        lat, lon = _f(g.get("lat")), _f(g.get("lon"))
        if lat is None or lon is None:
            return {"ok": False, "error": "no location yet: set one in TRAVEL MODE or allow location"}
        fc, aq, fetched, err = await self.hourly(lat, lon)
        if fc is None:
            return {"ok": False, "error": err}
        now = time.time()
        hours = build_hours(fc, aq, now)
        events = (w["agenda"].get("events") or [])
        res = analyse(hours, events, now)
        d = (fc.get("daily") or {})
        suns = []
        for a, b in zip(d.get("sunrise") or [], d.get("sunset") or []):
            for kind, t in (("sunrise", a), ("sunset", b)):
                if now - 3600 <= t <= now + HOURS * 3600:
                    suns.append({"kind": kind, "t": t})
        place = g.get("city") or g.get("name") or ""
        return {"ok": True, "generated": now, "fetched_at": fetched, "stale_note": err, "place": place,
                "pinned": g.get("source") in ("travel", "set"), "hours": hours, "sun": suns, **res,
                "air_available": aq is not None, "agenda_source": (w["agenda"].get("source") or ""),
                "thresholds": THRESHOLDS, "comfort": COMFORT,
                "sources": [{"name": "Open-Meteo forecast", "url": "https://open-meteo.com/"},
                            {"name": "Open-Meteo Air Quality (CAMS)", "url": "https://open-meteo.com/en/docs/air-quality-api"},
                            {"name": "your agenda", "url": ""}]}

    async def ai_line(self, app) -> dict:
        snap = await self.snapshot(app)
        if not snap.get("ok"):
            return {"ok": False, "error": snap.get("error")}
        brain = self.st.get("brain")
        mode = getattr(brain, "mode", "offline") if brain else "offline"
        facts = " ".join(snap["summary"])
        for e in snap["events"][:6]:
            if e["flags"]:
                facts += f" Event '{e['title'][:60]}' at {_hm(e['start_ts'])}: " + "; ".join(f["text"] for f in e["flags"]) + "."
        key = facts
        hit = self.ai.get(key)
        if hit and time.time() - hit[0] < CACHE_S:
            return hit[1]
        if brain is None or mode not in ("llm", "local-llm"):
            res = {"ok": True, "ai": False, "text": facts, "engine": "plain summary (no AI connected)"}
        else:
            txt = await brain.think(
                "Advise me in at most 2 short sentences on how to plan the next 24 hours, using ONLY these measured facts "
                "(do not add numbers that are not here): " + facts,
                system="You are JARVIS. Practical, specific, no fluff. Plain text.", agent="thor", fast=True, timeout=40)
            txt = (txt or "").strip()
            res = ({"ok": True, "ai": True, "text": txt[:400], "engine": mode} if txt and not txt.startswith("[brain")
                   else {"ok": True, "ai": False, "text": facts, "engine": "plain summary (AI did not answer)"})
        self.ai[key] = (time.time(), res)
        return res


def get(st) -> Horizon:
    h = st.get("horizon")
    if h is None:
        h = st["horizon"] = Horizon(st)
    return h


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/horizon")
    async def horizon(request: Request):
        try:
            return await get(ctx["state"]).snapshot(request.app)
        except Exception as e:
            return JSONResponse({"ok": False, "error": f"HORIZON has no answer: {plain.why(e)}"}, status_code=200)

    @r.get("/api/horizon/advice")
    async def horizon_advice(request: Request):
        return await get(ctx["state"]).ai_line(request.app)

    return r
