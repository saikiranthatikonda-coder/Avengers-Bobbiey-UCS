"""WATCH ZONES (v9.3) — the places you care about (home, office, family, a trip destination) as
circles on the map; every live feed is checked against them and you are alerted once per event.

Checked every 60 s against each zone:
  hazards      earthquakes, cyclones, floods, fires, volcanoes, NDMA / GDACS / EONET alerts inside the zone
  aircraft     military aircraft squawking an emergency inside the zone (adsb.lol)
  weather      the zone's current weather (skydata.py, every 15 min): heavy rain,
               dangerous heat or cold, storm-force wind, thunderstorms — thresholds shown with the alert
  incidents    correlated incidents (correlate.py) whose location falls inside the zone

Zones are private: stored in .update/zones.json (git-ignored), changed by the commander only.
The LIVE TRACK "you entered / left Home" notice is computed in the browser from your position and
the zone list, so your position still never leaves the browser.

  GET  /api/zones                    zones + live status + recent alerts
  POST /api/zones                    add {name, lat, lon, radius_km, channels?} (commander)
  POST /api/zones/{id}/remove        (commander)
"""

from __future__ import annotations

import asyncio
import json
import math
import secrets
import time
from collections import deque
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from atomicio import atomic_write_text
import plain

STORE = Path(__file__).resolve().parent / ".update" / "zones.json"
CHECK_EVERY = 60
WX_TTL = 900
MAX_ZONES = 20
UA = "BUCS-Zones/1.0 (+local dashboard; read-only)"
WX = {"rain_mm": 7.5, "heat_c": 40.0, "cold_c": -15.0, "wind_kmh": 62.0}
STORM_CODES = {95, 96, 99}


def hav(a1, o1, a2, o2) -> float:
    p1, p2 = math.radians(a1), math.radians(a2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(o2 - o1) / 2) ** 2
    return 6371 * 2 * math.asin(min(1, math.sqrt(h)))


def weather_alerts(wx: dict | None) -> list[tuple[str, str]]:
    """(key, text) for dangerous current conditions; thresholds named in the text."""
    if not wx:
        return []
    out = []
    if (wx.get("precipitation") or 0) >= WX["rain_mm"]:
        out.append(("rain", f"heavy rain {wx['precipitation']} mm/h (≥ {WX['rain_mm']})"))
    if (wx.get("temperature_2m") or -99) >= WX["heat_c"]:
        out.append(("heat", f"extreme heat {wx['temperature_2m']}°C (≥ {WX['heat_c']:g})"))
    if (wx.get("temperature_2m") if wx.get("temperature_2m") is not None else 99) <= WX["cold_c"]:
        out.append(("cold", f"extreme cold {wx['temperature_2m']}°C (≤ {WX['cold_c']:g})"))
    if (wx.get("wind_gusts_10m") or wx.get("wind_speed_10m") or 0) >= WX["wind_kmh"]:
        out.append(("wind", f"storm-force wind {wx.get('wind_gusts_10m') or wx.get('wind_speed_10m')} km/h (≥ {WX['wind_kmh']:g})"))
    if wx.get("weather_code") in STORM_CODES:
        out.append(("storm", "thunderstorm"))
    return out


class Zones:
    def __init__(self, state: dict | None = None, store: Path = STORE, fetch=None, now=time.time):
        self.state = state if state is not None else {}
        self.store, self._fetch, self.now = store, fetch, now
        self.zones: dict[str, dict] = {}
        self.alerts: deque = deque(maxlen=200)
        self.fired: dict[str, float] = {}
        self.wx: dict[str, dict] = {}
        self.wx_at = 0.0
        self._load()

    def _load(self) -> None:
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
            self.zones = {z["id"]: z for z in d.get("zones", []) if isinstance(z, dict) and z.get("id")}
            self.fired = {k: v for k, v in (d.get("fired") or {}).items() if self.now() - v < 7 * 86400}
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({"zones": list(self.zones.values()), "fired": self.fired}, indent=1))

    def add(self, name: str, lat, lon, radius_km, channels=None) -> dict:
        try:
            lat, lon, radius_km = float(lat), float(lon), float(radius_km)
        except (TypeError, ValueError):
            return {"ok": False, "error": "latitude, longitude and radius must be numbers"}
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0.2 <= radius_km <= 2000):
            return {"ok": False, "error": "radius must be 0.2–2000 km and coordinates valid"}
        if len(self.zones) >= MAX_ZONES:
            return {"ok": False, "error": f"up to {MAX_ZONES} zones"}
        ch = [c for c in (channels or ["hazards", "aircraft", "weather", "incidents"]) if c in ("hazards", "aircraft", "weather", "incidents")]
        z = {"id": secrets.token_hex(4), "name": (str(name).strip() or "Zone")[:40], "lat": round(lat, 5), "lon": round(lon, 5),
             "radius_km": round(radius_km, 2), "channels": ch, "created": self.now()}
        self.zones[z["id"]] = z
        self._save()
        self.wx_at = 0
        return {"ok": True, "zone": z}

    def remove(self, zid: str) -> dict:
        ok = self.zones.pop(zid, None) is not None
        self.fired = {k: v for k, v in self.fired.items() if not k.startswith(zid + ":")}
        self._save()
        return {"ok": ok}

    def inside(self, z: dict, lat, lon) -> float | None:
        if lat is None or lon is None:
            return None
        d = hav(z["lat"], z["lon"], lat, lon)
        return d if d <= z["radius_km"] else None

    async def _weather(self) -> None:
        if not self.zones or self.now() - self.wx_at < WX_TTL:
            return
        self.wx_at = self.now()
        zs = list(self.zones.values())
        params = {"latitude": ",".join(str(z["lat"]) for z in zs), "longitude": ",".join(str(z["lon"]) for z in zs),
                  "current": "temperature_2m,precipitation,weather_code,wind_speed_10m,wind_gusts_10m", "wind_speed_unit": "kmh"}
        try:
            if self._fetch:
                d = await self._fetch("forecast", params)
            else:
                import skydata
                d = await asyncio.gather(*(skydata.answer("forecast", {**params, "latitude": z["lat"], "longitude": z["lon"]}, 20.0) for z in zs), return_exceptions=True)
                if all(isinstance(x, BaseException) for x in d):
                    raise d[0]
                d = [None if isinstance(x, BaseException) else x for x in d]
            rows = d if isinstance(d, list) else [d]
            for z, row in zip(zs, rows):
                cur = (row or {}).get("current")
                if cur:
                    self.wx[z["id"]] = {**cur, "fetched_at": self.now()}
        except Exception as e:
            for z in zs:
                self.wx.setdefault(z["id"], {})["error"] = type(e).__name__

    def _fire(self, z: dict, key: str, channel: str, text: str, severity: int, lat=None, lon=None, source: str = "", link=None) -> None:
        fk = f"{z['id']}:{key}"
        if fk in self.fired:
            return
        self.fired[fk] = self.now()
        a = {"ts": self.now(), "zone": z["name"], "zone_id": z["id"], "channel": channel, "text": text[:220], "severity": severity,
             "lat": lat, "lon": lon, "source": source, "link": link}
        self.alerts.append(a)
        tm = self.state.get("timemachine")
        if tm is not None:
            tm.record("zone", channel, f"{z['name']}: {text}", severity, lat, lon, source, "zone:" + fk)
        hub = self.state.get("hub")
        if hub is not None:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(hub.broadcast({"type": "alert", "severity": "critical" if severity >= 3 else "warning",
                                                "title": f"Watch zone {z['name']}: {text}"[:140], "detail": f"Source: {source}. Only alerted once.",
                                                "source": "watch zones", "action": "Open WATCH ZONES & INCIDENTS on the dashboard."}))
                loop.create_task(hub.broadcast({"type": "zone-alert", **a}))
            except RuntimeError:
                pass

    async def check(self) -> None:
        if not self.zones:
            return
        await self._weather()
        dis = self.state.get("disaster")
        try:
            items = dis.items(None) if dis else []
        except Exception:
            items = []
        osi = self.state.get("osint")
        mil = (getattr(osi, "mil", {}) or {}).get("emergencies") or [] if osi else []
        cor = self.state.get("correlate")
        incidents = list((getattr(cor, "incidents", {}) or {}).values()) if cor else []
        for z in list(self.zones.values()):
            ch = set(z.get("channels") or [])
            if "hazards" in ch:
                for it in items:
                    if it.get("category") != "physical" or it.get("muted"):
                        continue
                    d = self.inside(z, it.get("lat"), it.get("lon"))
                    if d is not None:
                        self._fire(z, "ev:" + str(it.get("id")), "hazard", f"{it.get('title')} ({round(d)} km from the centre)",
                                   max(1, it.get("severity") or 0), it.get("lat"), it.get("lon"), it.get("source", ""), it.get("link"))
            if "aircraft" in ch:
                for e in mil:
                    d = self.inside(z, e.get("lat"), e.get("lon"))
                    if d is not None:
                        self._fire(z, f"sq:{e.get('hex')}:{int(self.now() // 3600)}", "aircraft",
                                   f"military {e.get('cs') or e.get('hex')} squawking {e.get('emergency')} {round(d)} km away", 3,
                                   e.get("lat"), e.get("lon"), "adsb.lol")
            if "weather" in ch:
                for key, text in weather_alerts(self.wx.get(z["id"])):
                    self._fire(z, f"wx:{key}:{int(self.now() // 21600)}", "weather", text, 2, z["lat"], z["lon"], "NOAA")
            if "incidents" in ch:
                for inc in incidents:
                    d = self.inside(z, inc.get("lat"), inc.get("lon"))
                    if d is not None:
                        self._fire(z, "inc:" + inc["id"], "incident", inc["title"], inc.get("severity", 2), inc.get("lat"), inc.get("lon"), "Correlation engine")
        self._save()

    def snapshot(self) -> dict:
        zs = []
        recent = list(self.alerts)
        for z in self.zones.values():
            w = self.wx.get(z["id"]) or {}
            zs.append({**z, "weather": {k: w.get(k) for k in ("temperature_2m", "precipitation", "wind_speed_10m", "wind_gusts_10m", "weather_code", "fetched_at", "error")},
                       "alerts_24h": sum(1 for a in recent if a["zone_id"] == z["id"] and self.now() - a["ts"] < 86400)})
        return {"zones": zs, "alerts": recent[-40:][::-1], "thresholds": WX,
                "privacy": "Zones are stored only on this PC (.update/zones.json). LIVE TRACK enter/leave notices are computed in your browser."}

    def summary(self) -> str:
        s = self.snapshot()
        if not s["zones"]:
            return "No watch zones are set."
        day = [a for a in s["alerts"] if self.now() - a["ts"] < 86400]
        return (f"{plain.many(len(s['zones']), 'watch zone')}: " + ", ".join(z["name"] for z in s["zones"]) + ". "
                + (f"{plain.many(len(day), 'alert')} in 24 h, latest: {day[0]['zone']}: {day[0]['text']}." if day else "No zone alerts in 24 h."))

    async def loop(self) -> None:
        await asyncio.sleep(25)
        while True:
            try:
                await self.check()
            except Exception as e:
                print(f"[zones] {type(e).__name__}: {e}")
            await asyncio.sleep(CHECK_EVERY)


def _engine(ctx) -> Zones:
    st = ctx["state"]
    if "zones" not in st:
        st["zones"] = Zones(st)
    return st["zones"]


async def start(ctx) -> None:
    await _engine(ctx).loop()


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def denied():
        return JSONResponse({"ok": False, "error": "OBSERVER role: switch to COMMANDER to change watch zones."}, status_code=403)

    @r.get("/api/zones")
    async def zones_get():
        return _engine(ctx).snapshot()

    @r.post("/api/zones")
    async def zones_add(request: Request):
        if not ctx["commander"]():
            return denied()
        try:
            b = await request.json()
        except Exception:
            b = {}
        b = b if isinstance(b, dict) else {}
        res = _engine(ctx).add(b.get("name"), b.get("lat"), b.get("lon"), b.get("radius_km", 25), b.get("channels"))
        if res.get("ok"):
            try:
                await ctx["audit"]("zones.add", f"{res['zone']['name']} r={res['zone']['radius_km']} km")
            except Exception:
                pass
            asyncio.ensure_future(_engine(ctx).check())
        return res

    @r.post("/api/zones/{zid}/remove")
    async def zones_remove(zid: str):
        if not ctx["commander"]():
            return denied()
        res = _engine(ctx).remove(zid)
        try:
            await ctx["audit"]("zones.remove", zid)
        except Exception:
            pass
        return res

    return r
