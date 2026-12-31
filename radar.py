"""SITUATIONAL AWARENESS RADAR (v9.6, v9.8 tracking) — what is around the dashboard's location, right now.

Contacts, each with bearing and distance from the centre:
  aircraft   adsb.lol /v2/point — live ADS-B from community receivers (free, keyless, ODbL).
             Callsign, type, altitude, speed, heading; "inbound" when it is heading at the centre.
  events     the Disaster Response feeds already running in BUCS (USGS, GDACS, NASA EONET,
             NDMA SACHET…) that fall inside the radar range.
  zones      your own watch zones (stored only on this PC) inside the range.

Centre: the same location the Disaster panel uses (saved home > this browser's location > IP
city > weather config). Before it is sent to adsb.lol it is rounded to 0.1° (~11 km), so the
query never carries a precise position. Polled only while the panel is on screen (demand-driven),
and through the one daily allowance for adsb.lol (adsbgate.py): with fewer requests left the looks
come further apart, and the panel says when the next one is.
Nothing is simulated: a feed that fails says so, with its error.

v9.8 tracking (all derived from the real ADS-B reports, never invented):
  fix_t / seen_pos_s  when the position was actually received (adsb.lol `seen_pos`), so the scope can
                      say how old each position is; the browser dead-reckons from it (labelled projected).
  x_km / y_km         east / north of the centre, for the scope and the projection.
  trail               a short per-aircraft history kept across polls (bounded, expires after TRAIL_S).
  cpa_km / cpa_min    closest point of approach to the centre if it holds its current track and speed
                      (an ESTIMATE from the velocity vector; None when it is moving away or too slow).
  vrate_fpm / vtrend  baro_rate (or geom_rate): climbing / descending / level.
  alert               squawk 7500 / 7600 / 7700 or the transponder emergency field, spelled out.

  GET /api/radar?range_km=150[&lat=&lon=]
"""
import asyncio
import math
import time

from fastapi import APIRouter

import adsbgate
import disaster
import plain
import tracks
import travel

ADSB_POINT = "https://api.adsb.lol/v2/point/{lat}/{lon}/{nm}"
UA = "BUCS-Radar/1.0 (+local dashboard; read-only)"
RANGES = (25, 50, 100, 150, 250, 400)
AIR_TTL = 8.0               # s · one ADS-B query per range bucket per 8 s at most (browser polls every 10 s; adsbgate.py may ask for longer)
AIR_OLD = 180.0             # s · an answer older than this is not "around you" any more
MAX_NM = 250                # adsb.lol point-query cap
KM_PER_NM = 1.852
TRAIL_S = 240.0             # s · how long a track history point is kept
TRAIL_MAX_PTS = 30          # points per aircraft
TRAIL_MAX_AC = 800          # aircraft remembered at most (oldest-updated dropped first)
CPA_HORIZON_MIN = 60.0      # do not predict further ahead than this
PASS_KM = 15.0              # "inbound": its straight path passes within this distance of you
SQUAWKS = {"7500": "HIJACK · SQUAWK 7500", "7600": "RADIO FAILURE · SQUAWK 7600", "7700": "GENERAL EMERGENCY · SQUAWK 7700"}
EMERG = {"general": "GENERAL EMERGENCY", "lifeguard": "LIFEGUARD / MEDICAL", "minfuel": "MINIMUM FUEL",
         "nordo": "NO RADIO", "unlawful": "UNLAWFUL INTERFERENCE", "downed": "AIRCRAFT DOWNED", "reserved": "EMERGENCY"}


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


def squawk_alert(squawk, emergency=None) -> str | None:
    """7500 / 7600 / 7700, or the ADS-B emergency status, as a plain-language label (None = no alert)."""
    sq = str(squawk or "").strip()
    if sq in SQUAWKS:
        return SQUAWKS[sq]
    em = str(emergency or "").strip().lower()
    if em and em != "none":
        return EMERG.get(em, "EMERGENCY · " + em.upper()[:20])
    return None


def xy_km(clat: float, clon: float, lat: float, lon: float) -> tuple[float, float]:
    """(east, north) of the centre in km on the local tangent plane, from great-circle distance and bearing."""
    d, b = hav_km(clat, clon, lat, lon), math.radians(bearing(clat, clon, lat, lon))
    return d * math.sin(b), d * math.cos(b)


def cpa(x: float, y: float, track, gs_kt) -> tuple[float | None, float | None]:
    """Closest point of approach to the centre (0, 0) for a contact at (x, y) km moving along `track`
    (degrees true) at `gs_kt`: (distance km, minutes from now). A straight-line ESTIMATE that assumes it
    holds track and speed. Moving away (CPA already passed) or too slow / unknown -> (None, None)."""
    if not isinstance(track, (int, float)) or not isinstance(gs_kt, (int, float)) or gs_kt < 30:
        return None, None
    v = gs_kt * KM_PER_NM / 60.0                                   # km per minute
    vx, vy = v * math.sin(math.radians(track)), v * math.cos(math.radians(track))
    t = -(x * vx + y * vy) / (v * v)
    if t <= 0 or t > CPA_HORIZON_MIN:
        return None, None
    return round(math.hypot(x + vx * t, y + vy * t), 1), round(t, 1)


def vtrend(rate) -> str | None:
    if not isinstance(rate, (int, float)):
        return None
    return "climb" if rate >= 300 else "descend" if rate <= -300 else "level"


def parse_aircraft(payload: dict, clat: float, clon: float, range_km: float, fetched_t: float | None = None) -> list[dict]:
    """`fetched_t`: when the payload arrived (unix s); with it every row gets fix_t = fetched_t - seen_pos."""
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
        sq = str(a.get("squawk") or "") or None
        seen_pos = a.get("seen_pos") if isinstance(a.get("seen_pos"), (int, float)) else \
            a.get("seen") if isinstance(a.get("seen"), (int, float)) else None
        x, y = xy_km(clat, clon, lat, lon)
        c_km, c_min = (None, None) if ground else cpa(x, y, trk, gs)
        # one meaning for the tile, the list, the picture and the spoken answer (v10.1); without a speed only the direction is known
        is_in = not ground and (c_km is not None and c_km <= PASS_KM if isinstance(gs, (int, float)) else inbound(b, trk))
        rate = a.get("baro_rate") if isinstance(a.get("baro_rate"), (int, float)) else \
            a.get("geom_rate") if isinstance(a.get("geom_rate"), (int, float)) else None
        alert = squawk_alert(sq, a.get("emergency"))
        out.append({"kind": "aircraft", "id": a.get("hex"), "label": (a.get("flight") or "").strip() or a.get("r") or a.get("hex"),
                    "type": a.get("t"), "reg": a.get("r"), "lat": round(lat, 4), "lon": round(lon, 4),
                    "km": round(d, 1), "brg": round(b), "dir": compass(b), "alt_ft": alt, "gs_kt": gs,
                    "track": trk, "ground": ground, "inbound": is_in, "eta_min": c_min if is_in else None, "squawk": sq,
                    "emergency": sq in ("7500", "7600", "7700") or (a.get("emergency") not in (None, "none")),
                    "military": bool((a.get("dbFlags") or 0) & 1), "seen_s": a.get("seen"),
                    # v9.8 tracking fields
                    "alert": alert, "x_km": round(x, 2), "y_km": round(y, 2),
                    "seen_pos_s": round(seen_pos, 1) if seen_pos is not None else None,
                    "fix_t": round(fetched_t - seen_pos, 2) if fetched_t is not None and seen_pos is not None else None,
                    "cpa_km": c_km, "cpa_min": c_min, "vrate_fpm": rate, "vtrend": None if ground else vtrend(rate),
                    "src": a.get("type"), "cat": a.get("category"), "stale": seen_pos is not None and seen_pos > 60})
    out.sort(key=lambda r: r["km"])
    return out


class Radar:
    def __init__(self, state: dict | None = None, fetch=None, now=time.time):
        self.state = state if state is not None else {}
        self._fetch, self.now = fetch, now
        self.air: dict = {}                       # (lat1, lon1, nm) -> {"t", "payload"|"error"}
        self.tracks: dict = {}                    # hex -> {"seen": t, "pts": [(fix_t, lat, lon, alt_ft), ...]}
        self._lock = asyncio.Lock()

    @property
    def gate(self) -> adsbgate.AdsbGate:
        return adsbgate.of(self.state, self._fetch is not None, self.now)

    async def _get(self, url: str):
        return await self.gate.ask("radar", url, lambda head: self._fetch(url) if self._fetch else adsbgate.fetch(url, head, UA, 15.0))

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
        if w is not None and getattr(w, "chosen", True) and getattr(w, "lat", None) is not None:
            return {"lat": float(w.lat), "lon": float(w.lon), "label": getattr(w, "city", None) or "configured",
                    "source": "weather config"}
        return None

    def basis(self, source: str | None) -> str:
        """What a distance from the centre is worth (travel.basis): "exact" is you, "centre" the middle of a place, "estimate" a guess."""
        if source == "travel":
            t = self.state.get("travel")
            trip = t.active() if t is not None else None
            return travel.basis((trip or {}).get("source"))
        return ("exact" if source in ("device GPS", "dashboard") else
                "centre" if source in ("set on the dashboard", "saved home", "weather config") else "estimate")

    def _remember(self, payload: dict, fetched_t: float) -> None:
        """Add each aircraft's position fix to its short history (only when the fix is new)."""
        for a in (payload or {}).get("ac") or []:
            hx, lat, lon = a.get("hex"), a.get("lat"), a.get("lon")
            if not hx or lat is None or lon is None:
                continue
            sp = a.get("seen_pos") if isinstance(a.get("seen_pos"), (int, float)) else a.get("seen")
            ft = fetched_t - (sp if isinstance(sp, (int, float)) else 0.0)
            alt = a.get("alt_baro") if isinstance(a.get("alt_baro"), (int, float)) else None
            tr = self.tracks.setdefault(hx, {"seen": fetched_t, "pts": []})
            tr["seen"] = fetched_t
            pts = tr["pts"]
            if pts and (ft - pts[-1][0] < 1.0 or (abs(pts[-1][1] - lat) < 1e-5 and abs(pts[-1][2] - lon) < 1e-5)):
                continue                                           # same fix as last time
            pts.append((round(ft, 2), float(lat), float(lon), alt))
            if len(pts) > TRAIL_MAX_PTS:
                del pts[:len(pts) - TRAIL_MAX_PTS]
        self.prune_tracks(fetched_t)

    def prune_tracks(self, now: float | None = None) -> None:
        """Drop history points older than TRAIL_S, aircraft not reported for TRAIL_S, and cap the count."""
        now = self.now() if now is None else now
        for hx in list(self.tracks):
            tr = self.tracks[hx]
            tr["pts"] = [p for p in tr["pts"] if now - p[0] <= TRAIL_S]
            if not tr["pts"] or now - tr["seen"] > TRAIL_S:
                del self.tracks[hx]
        if len(self.tracks) > TRAIL_MAX_AC:
            for hx in sorted(self.tracks, key=lambda h: self.tracks[h]["seen"])[:len(self.tracks) - TRAIL_MAX_AC]:
                del self.tracks[hx]

    def trail(self, hx, clat: float, clon: float) -> list:
        """[[x_km, y_km, fix_t, alt_ft], ...] oldest first, relative to this centre."""
        tr = self.tracks.get(hx)
        if not tr:
            return []
        out = []
        for t, la, lo, alt in tr["pts"]:
            x, y = xy_km(clat, clon, la, lo)
            out.append([round(x, 2), round(y, 2), t, alt])
        return out

    async def aircraft(self, clat: float, clon: float, range_km: float) -> dict:
        qlat, qlon = round(clat, 1), round(clon, 1)                  # never send a precise position
        nm = min(MAX_NM, max(5, math.ceil((range_km + 15) / KM_PER_NM)))
        key = (qlat, qlon, nm)
        async with self._lock:
            # an answer for a wider circle around the same point holds this one, too: changing the range costs no request
            hit = max((v for k, v in self.air.items() if k[:2] == key[:2] and k[2] >= nm), key=lambda v: v["t"], default=None)
            old = not hit or self.now() - hit["t"] > AIR_TTL
            if old and not self.gate.due("radar"):
                if not hit or self.now() - hit["t"] > AIR_OLD:
                    hit = {"t": hit["t"] if hit else None, "error": self.gate.why("radar"), "waits": self.gate.next_at("radar")}
            elif old:
                last = hit
                try:
                    code, body = await self._get(ADSB_POINT.format(lat=qlat, lon=qlon, nm=nm))
                    hit = {"t": self.now(), "payload": body} if code == 200 and isinstance(body, dict) \
                        else {"t": self.now(), "error": f"HTTP {code}"}
                    if "payload" in hit:
                        self._remember(hit["payload"], hit["t"])
                        tracks.keep_adsb(self.state, "air", hit["payload"], hit["t"])
                except Exception as e:
                    hit = {"t": self.now(), "error": plain.why(e)}
                if "error" in hit and last and "payload" in last and self.now() - last["t"] <= AIR_OLD:
                    hit = {**last, "gap": hit["error"]}             # one lost answer does not empty the sky; its positions carry their age
                self.air = {k: v for k, v in self.air.items() if self.now() - v["t"] < AIR_OLD}
                self.air[key] = hit
        if "error" in hit:
            return {"status": "error", "error": hit["error"], "rows": [], "fetched_at": hit["t"], "next_look": hit.get("waits") or self.gate.next_at("radar")}
        rows = parse_aircraft(hit["payload"], clat, clon, range_km, hit["t"])[:300]
        self.prune_tracks()
        for r in rows:
            r["trail"] = self.trail(r["id"], clat, clon)
            r["stale"] = r["stale"] or r["fix_t"] is not None and self.now() - r["fix_t"] > 60
        return {"status": "ok", "rows": rows, "fetched_at": hit["t"], "query_nm": nm, "poll_s": max(AIR_TTL, round(self.gate.interval("radar"))),
                "trail_s": TRAIL_S, "next_look": self.gate.next_at("radar"), **({"error": hit["gap"]} if hit.get("gap") else {})}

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
                    "note": "No place is known yet: set one in TRAVEL MODE, or allow the location in the browser."}
        clat, clon = float(c["lat"]), float(c["lon"])
        air = await self.aircraft(clat, clon, rng)
        ev, zs = self.events(clat, clon, rng), self.zones(clat, clon, rng)
        rows = air["rows"]
        airborne = [r for r in rows if not r["ground"]]
        inb = sorted((r for r in airborne if r["inbound"]), key=lambda r: r["km"])
        low = [r for r in airborne if isinstance(r["alt_ft"], (int, float)) and r["alt_ft"] < 3000 and r["km"] < 20]
        alerts = []
        for r in rows:
            if r["emergency"]:
                alerts.append(f"{r.get('alert') or 'Emergency squawk ' + (r['squawk'] or '')} · {r['label']} {r['dir']} {r['km']:.0f} km")
        for e in ev:
            if (e.get("severity") or 0) >= 2:
                alerts.append(f"{(e.get('sev_label') or '').upper()} {e.get('type')} · {e['label'][:70]} · {e['dir']} {e['km']:.0f} km")
        nearest = rows[0] if rows else None
        return {
            "status": "ok", "generated": self.now(), "range_km": rng, "ranges": RANGES,
            "hazards_known": disaster.known(self.state), "hazards_gap": disaster.gap(self.state),
            "centre": {"label": c.get("label"), "source": c.get("source"), "basis": self.basis(c.get("source")), "lat": round(clat, 2), "lon": round(clon, 2)},
            "aircraft": air, "events": ev, "zones": zs,
            "summary": {"aircraft": len(airborne), "on_ground": len(rows) - len(airborne), "inbound": len(inb),
                        "low_near": len(low), "events": len(ev), "zones": len(zs),
                        "military": sum(1 for r in rows if r["military"]),
                        "emergency": sum(1 for r in rows if r["emergency"]),
                        "climbing": sum(1 for r in airborne if r.get("vtrend") == "climb"),
                        "descending": sum(1 for r in airborne if r.get("vtrend") == "descend"),
                        "next_cpa": min(({k: r[k] for k in ("id", "label", "cpa_km", "cpa_min", "dir", "km")}
                                         for r in airborne if r.get("cpa_km") is not None and r["cpa_km"] <= PASS_KM),
                                        key=lambda r: r["cpa_min"], default=None),
                        "nearest": {k: nearest[k] for k in ("label", "km", "dir", "alt_ft")} if nearest else None,
                        "closing": [{k: r[k] for k in ("label", "km", "dir", "alt_ft", "eta_min")} for r in inb[:5]]},
            "alerts": alerts[:8],
            "sources": [{"name": "adsb.lol", "what": f"live ADS-B (community receivers, ODbL), {self.gate.line()}", "url": "https://adsb.lol/",
                         "status": air["status"], "error": air.get("error"), "fetched_at": air.get("fetched_at"),
                         "privacy": "queried around the centre rounded to 0.1° (~11 km)"},
                        {"name": "Disaster Response feeds", "what": "USGS · GDACS · NASA EONET · NDMA SACHET (already running in BUCS)",
                         "status": "off" if self.state.get("disaster") is None else "ok" if disaster.known(self.state) else "no answer"}],
        }

    def summary_text(self, snap: dict) -> str:
        if snap.get("status") != "ok":
            return snap.get("note") or "The radar has no location yet."
        s, c = snap["summary"], snap["centre"]
        bits = [f"Within {snap['range_km']} kilometres of {c.get('label') or 'you'}:"]
        if snap["aircraft"]["status"] != "ok":
            bits.append(f"the aircraft feed is unavailable: {(snap['aircraft'].get('error') or 'no reason given').replace(' (', ', ').replace(')', '')}.")
        else:
            bits.append(f"{s['aircraft']} aircraft airborne" + (f", {s['inbound']} heading this way" if s["inbound"] else "") + ".")
            if s["nearest"]:
                n = s["nearest"]
                alt = f" at {int(n['alt_ft']):,} feet" if isinstance(n.get("alt_ft"), (int, float)) else ""
                bits.append(f"Nearest is {n['label']}, {n['km']:.0f} kilometres {n['dir']}{alt}.")
        if s["events"]:
            bits.append(f"{s['events']} hazard event{'s' if s['events'] != 1 else ''} in range.")
        elif snap.get("hazards_known", True):
            bits.append("No hazard events in range.")
        if snap.get("hazards_gap"):
            bits.append(snap["hazards_gap"])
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
