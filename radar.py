"""SITUATIONAL AWARENESS RADAR (v9.6) — what is around the dashboard's location, right now.

Contacts, each with bearing and distance from the centre:
  aircraft   adsb.lol /v2/point — live ADS-B from community receivers (free, keyless, ODbL).
             Callsign, type, altitude, speed, heading; "inbound" when it is heading at the centre.
  events     the Disaster Response feeds already running in BUCS (USGS, GDACS, NASA EONET,
             NDMA SACHET…) that fall inside the radar range.
  zones      your own watch zones (stored only on this PC) inside the range.

Centre: the same location the Disaster panel uses (saved home > this browser's location > IP
city > weather config). Before it is sent to adsb.lol it is rounded to 0.1° (~11 km), so the
query never carries a precise position. Polled only while the panel is on screen (demand-driven).
Nothing is simulated: a feed that fails says so, with its error.

  GET /api/radar?range_km=150[&lat=&lon=]
"""
import asyncio
import math
import time

from fastapi import APIRouter

ADSB_POINT = "https://api.adsb.lol/v2/point/{lat}/{lon}/{nm}"
UA = "BUCS-Radar/1.0 (+local dashboard; read-only)"
RANGES = (25, 50, 100, 150, 250, 400)
AIR_TTL = 12.0              # s · one ADS-B query per range bucket per 12 s at most
MAX_NM = 250                # adsb.lol point-query cap
KM_PER_NM = 1.852


def hav_km(a1: float, o1: float, a2: float, o2: float) -> float:
    p1, p2 = math.radians(a1), math.radians(a2)
    dp, dl = p2 - p1, math.radians(o2 - o1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def bearing(a1: float, o1: float, a2: float, o2: float) -> float:
    p1, p2, dl = math.radians(a1), math.radians(a2), math.radians(o2 - o1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def compass(deg: float) -> str:
    return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[int(((deg % 360) + 22.5) // 45) % 8]


def nearest_range(km) -> int:
    try:
        km = float(km)
    except (TypeError, ValueError):
        return 150
    return min(RANGES, key=lambda r: abs(r - km))


def inbound(brg_from_centre: float, track) -> bool:
    """Heading at the centre: its track points within 25° of the reverse bearing."""
    if track is None:
        return False
    back = (brg_from_centre + 180) % 360
    d = abs((float(track) - back + 180) % 360 - 180)
    return d <= 25


def parse_aircraft(payload: dict, clat: float, clon: float, range_km: float) -> list[dict]:
    out = []
    for a in (payload or {}).get("ac") or []:
        lat, lon = a.get("lat"), a.get("lon")
        if lat is None or lon is None:
            continue
        d = hav_km(clat, clon, lat, lon)
        if d > range_km:
            continue
        b = bearing(clat, clon, lat, lon)
        ground = a.get("alt_baro") == "ground"
        alt = None if ground else a.get("alt_baro") if isinstance(a.get("alt_baro"), (int, float)) else a.get("alt_geom")
        trk = a.get("track") if isinstance(a.get("track"), (int, float)) else a.get("true_heading")
        gs = a.get("gs")
        eta = None
        is_in = (not ground) and inbound(b, trk)
        if is_in and isinstance(gs, (int, float)) and gs > 40:
            eta = round(d / (gs * KM_PER_NM) * 60, 1)              # minutes to overhead at this speed
        sq = str(a.get("squawk") or "") or None
        out.append({"kind": "aircraft", "id": a.get("hex"), "label": (a.get("flight") or "").strip() or a.get("r") or a.get("hex"),
                    "type": a.get("t"), "reg": a.get("r"), "lat": round(lat, 4), "lon": round(lon, 4),
                    "km": round(d, 1), "brg": round(b), "dir": compass(b), "alt_ft": alt, "gs_kt": gs,
                    "track": trk, "ground": ground, "inbound": is_in, "eta_min": eta, "squawk": sq,
                    "emergency": sq in ("7500", "7600", "7700") or (a.get("emergency") not in (None, "none")),
                    "military": bool((a.get("dbFlags") or 0) & 1), "seen_s": a.get("seen")})
    out.sort(key=lambda r: r["km"])
    return out


class Radar:
    def __init__(self, state: dict | None = None, fetch=None, now=time.time):
        self.state = state if state is not None else {}
        self._fetch, self.now = fetch, now
        self.air: dict = {}                       # (lat1, lon1, nm) -> {"t", "payload"|"error"}
        self._lock = asyncio.Lock()

    async def _get(self, url: str):
        if self._fetch:
            return await self._fetch(url)
        import httpx
        async with httpx.AsyncClient(timeout=15.0, headers={"User-Agent": UA}, follow_redirects=True) as c:
            r = await c.get(url)
            return r.status_code, (r.json() if "json" in r.headers.get("content-type", "") else r.text)

    def centre(self, lat=None, lon=None) -> dict | None:
        d = self.state.get("disaster")
        if d is not None and hasattr(d, "location"):
            try:
                loc = d.location(lat, lon)
                if loc:
                    return loc
            except Exception:
                pass
        w = self.state.get("weather")
        if w is not None and getattr(w, "lat", None) is not None:
            return {"lat": float(w.lat), "lon": float(w.lon), "label": getattr(w, "city", None) or "configured",
                    "source": "weather config"}
        return None

    async def aircraft(self, clat: float, clon: float, range_km: float) -> dict:
        qlat, qlon = round(clat, 1), round(clon, 1)                  # never send a precise position
        nm = min(MAX_NM, max(5, math.ceil((range_km + 15) / KM_PER_NM)))
        key = (qlat, qlon, nm)
        async with self._lock:
            hit = self.air.get(key)
            if not hit or self.now() - hit["t"] > AIR_TTL:
                try:
                    code, body = await self._get(ADSB_POINT.format(lat=qlat, lon=qlon, nm=nm))
                    hit = {"t": self.now(), "payload": body} if code == 200 and isinstance(body, dict) \
                        else {"t": self.now(), "error": f"HTTP {code}"}
                except Exception as e:
                    hit = {"t": self.now(), "error": type(e).__name__}
                self.air = {k: v for k, v in self.air.items() if self.now() - v["t"] < 120}
                self.air[key] = hit
        if "error" in hit:
            return {"status": "error", "error": hit["error"], "rows": [], "fetched_at": hit["t"]}
        rows = parse_aircraft(hit["payload"], clat, clon, range_km)
        return {"status": "ok", "rows": rows[:300], "fetched_at": hit["t"], "query_nm": nm}

    def events(self, clat: float, clon: float, range_km: float) -> list[dict]:
        d = self.state.get("disaster")
        if d is None:
            return []
        try:
            items = d.items(None)
        except Exception:
            return []
        out = []
        for it in items:
            if it.get("lat") is None or it.get("lon") is None or it.get("muted"):
                continue
            km = hav_km(clat, clon, it["lat"], it["lon"])
            if km > range_km:
                continue
            b = bearing(clat, clon, it["lat"], it["lon"])
            out.append({"kind": "event", "id": it.get("id"), "label": it.get("title"), "type": it.get("type"),
                        "severity": it.get("severity"), "sev_label": it.get("sev_label"), "source": it.get("source"),
                        "url": it.get("url"), "time": it.get("time"), "lat": it["lat"], "lon": it["lon"],
                        "km": round(km, 1), "brg": round(b), "dir": compass(b)})
        out.sort(key=lambda r: (-(r.get("severity") or 0), r["km"]))
        return out[:80]

    def zones(self, clat: float, clon: float, range_km: float) -> list[dict]:
        z = self.state.get("zones")
        if z is None or not hasattr(z, "zones"):
            return []
        out = []
        for zz in list(z.zones.values()):
            try:
                km = hav_km(clat, clon, float(zz["lat"]), float(zz["lon"]))
            except (KeyError, TypeError, ValueError):
                continue
            if km - float(zz.get("radius_km") or 0) > range_km:
                continue
            b = bearing(clat, clon, float(zz["lat"]), float(zz["lon"]))
            out.append({"kind": "zone", "id": zz.get("id"), "label": zz.get("name"), "radius_km": zz.get("radius_km"),
                        "km": round(km, 1), "brg": round(b), "dir": compass(b), "lat": zz["lat"], "lon": zz["lon"]})
        return out

    async def snapshot(self, range_km=150, lat=None, lon=None) -> dict:
        rng = nearest_range(range_km)
        c = self.centre(lat, lon)
        if not c:
            return {"status": "no-location", "range_km": rng, "ranges": RANGES,
                    "note": "No location yet: allow location in the browser, or set a home in Disaster Response settings."}
        clat, clon = float(c["lat"]), float(c["lon"])
        air = await self.aircraft(clat, clon, rng)
        ev, zs = self.events(clat, clon, rng), self.zones(clat, clon, rng)
        rows = air["rows"]
        airborne = [r for r in rows if not r["ground"]]
        inb = sorted((r for r in airborne if r["inbound"] and r["km"] <= max(30, rng * 0.35)), key=lambda r: r["km"])
        low = [r for r in airborne if isinstance(r["alt_ft"], (int, float)) and r["alt_ft"] < 3000 and r["km"] < 20]
        alerts = []
        for r in rows:
            if r["emergency"]:
                alerts.append(f"Emergency squawk {r['squawk'] or ''} · {r['label']} {r['dir']} {r['km']:.0f} km")
        for e in ev:
            if (e.get("severity") or 0) >= 2:
                alerts.append(f"{(e.get('sev_label') or '').upper()} {e.get('type')} · {e['label'][:70]} · {e['dir']} {e['km']:.0f} km")
        nearest = rows[0] if rows else None
        return {
            "status": "ok", "generated": self.now(), "range_km": rng, "ranges": RANGES,
            "centre": {"label": c.get("label"), "source": c.get("source"), "lat": round(clat, 2), "lon": round(clon, 2)},
            "aircraft": air, "events": ev, "zones": zs,
            "summary": {"aircraft": len(airborne), "on_ground": len(rows) - len(airborne), "inbound": len(inb),
                        "low_near": len(low), "events": len(ev), "zones": len(zs),
                        "military": sum(1 for r in rows if r["military"]),
                        "nearest": {k: nearest[k] for k in ("label", "km", "dir", "alt_ft")} if nearest else None,
                        "closing": [{k: r[k] for k in ("label", "km", "dir", "alt_ft", "eta_min")} for r in inb[:5]]},
            "alerts": alerts[:8],
            "sources": [{"name": "adsb.lol", "what": "live ADS-B (community receivers, ODbL)", "url": "https://adsb.lol/",
                         "status": air["status"], "error": air.get("error"), "fetched_at": air.get("fetched_at"),
                         "privacy": "queried around the centre rounded to 0.1° (~11 km)"},
                        {"name": "Disaster Response feeds", "what": "USGS · GDACS · NASA EONET · NDMA SACHET (already running in BUCS)",
                         "status": "ok" if self.state.get("disaster") is not None else "off"}],
        }

    def summary_text(self, snap: dict) -> str:
        if snap.get("status") != "ok":
            return snap.get("note") or "The radar has no location yet."
        s, c = snap["summary"], snap["centre"]
        bits = [f"Within {snap['range_km']} kilometres of {c.get('label') or 'you'}:"]
        if snap["aircraft"]["status"] != "ok":
            bits.append(f"the aircraft feed is unavailable ({snap['aircraft'].get('error')}).")
        else:
            bits.append(f"{s['aircraft']} aircraft airborne" + (f", {s['inbound']} heading toward you" if s["inbound"] else "") + ".")
            if s["nearest"]:
                n = s["nearest"]
                alt = f" at {int(n['alt_ft']):,} feet" if isinstance(n.get("alt_ft"), (int, float)) else ""
                bits.append(f"Nearest is {n['label']}, {n['km']:.0f} kilometres {n['dir']}{alt}.")
        bits.append(f"{s['events']} hazard event{'s' if s['events'] != 1 else ''} in range." if s["events"] else "No hazard events in range.")
        if snap["alerts"]:
            bits.append("Alert: " + snap["alerts"][0] + ".")
        return " ".join(bits)


def _engine(ctx) -> Radar:
    st = ctx["state"]
    if "radar" not in st:
        st["radar"] = Radar(st)
    return st["radar"]


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/radar")
    async def radar_get(range_km: float = 150, lat: float | None = None, lon: float | None = None):
        return await _engine(ctx).snapshot(range_km, lat, lon)

    return r
