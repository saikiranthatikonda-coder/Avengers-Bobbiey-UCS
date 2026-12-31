"""TACTICAL ANALYSIS (v11) · civil situational awareness: what changed, what matters, what you can do, what to press next.

It owns no feed. Every minute (and at once when somebody looks) it reads what the other sections already know, turns it into signals of one shape,
compares them with the picture before, and ranks them by a sum that is shown, not by a feeling.

  CHANGED      what is new, worse, better, closer or gone since you last looked, or in the last hour, day or week
  MATTERS      points for severity + nearness + whether it touches you + freshness + change - doubt, with every part of the sum
  OPTIONS      two or three ways to deal with it from a fixed table: what it costs, what nobody knows, whether it can be undone
  NEXT MOVES   ordinary sentences for /api/command, proposals of DECISION SUPPORT, tripwires. Nothing here acts by itself.

Rules: a silent source is named and never read as "all clear"; what was known from it stays, and is not reported as gone. No people are identified and
no person or vehicle is followed. Your own lines (agenda, zones, flights, cameras, tripwires) and distances from your place never go to an AI in the
cloud unless you ask for it. The AI is optional: it only rephrases numbered facts, and PROOF MODE (proof.py) strikes out every sentence that does
not stand in the fact it names.

RIVAL EXPLANATIONS follow the "analysis of competing hypotheses" of the CIA Tradecraft Primer (April 2009, public): the explanation with the
fewest pieces of evidence against it stands first, and evidence that fits everything says nothing.
https://www.cia.gov/resources/csi/static/955180a45afe3f5013772c313b16face/Tradecraft-Primer-apr09.pdf

  GET  /api/tactical?since=look|1h|24h|7d     the picture
  GET  /api/tactical/item/{id}                one signal: its sum, options, related signals
  GET  /api/tactical/rivals?case=             the matrix of one question
  POST /api/tactical/seen                     "I have looked" (commander)
  POST /api/tactical/explain                  the AI's words for the facts, checked (commander)
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import sys
import time
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import plain
from atomicio import atomic_write_text

STORE = Path(__file__).resolve().parent / ".update" / "tactical.json"
SEV = ("INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL")
CACHE_S, LOOP_S, WARM_S = 20.0, 60.0, 180.0
LOG_MOST, LOG_DAYS, HOLD_S = 800, 7, 86400
SINCE = {"1h": 3600, "24h": 86400, "7d": 7 * 86400}
WORLD, MINE = "world", "mine"


# ═══ small helpers ════════════════════════════════════════════════════════════
def _h(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:10]


def _n(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


AREA_KM = 500                                                        # what is nearer than this belongs to the operator's area: only for the commander, and in no prompt unasked


def _t(s, n=180) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def _url(u) -> str:
    u = str(u or "")
    return u if re.match(r"^https?://[^\s\"'<>\\]+$", u) and len(u) < 2000 else ""


def hm(t, now=None) -> str:
    a, b = time.localtime(t), time.localtime(now or time.time())
    return time.strftime("%H:%M" if a[:3] == b[:3] else "%a %H:%M", a)


def lasts(s: float) -> str:
    s = max(0.0, s)
    return ("under a minute" if s < 60 else plain.many(round(s / 60), "minute") if s < 5400 else plain.many(round(s / 3600), "hour") if s < 172800
            else plain.many(round(s / 86400), "day"))


def geo(lat1, lon1, lat2, lon2) -> tuple[float, int, str]:
    """(km, bearing, compass) from the first place to the second."""
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    b = (math.degrees(math.atan2(math.sin(dl) * math.cos(p2), math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl))) + 360) % 360
    return 6371 * 2 * math.asin(min(1.0, math.sqrt(h))), round(b) % 360, ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[int((b + 22.5) // 45) % 8]


def place_of(state: dict) -> dict | None:
    """Where "near" is measured from: the one place every section uses, and what a distance from it is worth."""
    import travel
    try:
        w = travel.dashboard_location(state)
    except Exception:
        w = None
    if w and _n(w.get("lat")) is not None and _n(w.get("lon")) is not None:
        src = w.get("source")
        trip = None
        try:
            trip = state["travel"].active() if src == "travel" and state.get("travel") else None
        except Exception:
            pass
        return {"lat": float(w["lat"]), "lon": float(w["lon"]), "name": _t(w.get("name"), 60) or "your place", "basis": travel.basis((trip or {}).get("source") if src == "travel" else src), "trip": src == "travel"}
    d = state.get("disaster")
    try:
        loc = d.location() if d is not None and hasattr(d, "location") else None
    except Exception:
        loc = None
    if loc and _n(loc.get("lat")) is not None:
        return {"lat": float(loc["lat"]), "lon": float(loc["lon"]), "name": _t(loc.get("label"), 60) or "your place", "basis": "centre" if loc.get("source") == "saved home" else "estimate", "trip": False}
    return None


# ═══ reading: every source as signals of one shape ════════════════════════════
def sig(src: str, sid: str, kind: str, title: str, sev: int, t=None, **kw) -> dict:
    """One signal. own: a thing of yours (needs no distance) · private: only for the commander · val/unit/step: a figure that can get worse."""
    return {"id": f"{src}:{sid}", "src": src, "kind": kind, "title": _t(title, 170), "sev": max(0, min(4, int(sev or 0))), "t": _n(t), "detail": "", "lat": None, "lon": None, "link": "",
            "own": False, "private": False, "touch": "", "conf": "", "val": None, "step": 0.0, "unit": "", "ahead": False, "quiet": False, **{k: v for k, v in kw.items() if v is not None}}


def said(state: str, why: str = "", rows=(), at=None, whole: bool = True, gap: str = "", unsure=(), blind=()) -> dict:
    """ok: it answers · old: its last answer · silent: it should answer and does not · rest: read only while its section is open · off: not set up.
    whole: False while nothing may be called gone · unsure: ids nobody can judge now · blind: beginnings of ids whose own feed has not answered."""
    return {"state": state, "why": why, "rows": list(rows), "at": at, "whole": whole and state == "ok", "gap": gap, "unsure": set(unsure), "blind": tuple(blind)}


def r_hazards(st, place, now) -> dict:
    d = st.get("disaster")
    if d is None:
        return said("off", "DISASTER RESPONSE is not running")
    import disaster
    if not disaster.known(st):
        return said("silent", "no hazard feed answers")
    near, rows, zs = getattr(d, "near_km", 500), [], _zones(st)
    for it in d.items(place):
        if it.get("muted") or it.get("type") == "vulnerability":
            continue
        sev, la, lo = int(it.get("severity") or 0), it.get("lat"), it.get("lon")
        km = it.get("distance_km")
        inside = la is not None and any(geo(z["lat"], z["lon"], la, lo)[0] <= z["radius_km"] for z in zs)
        if not (sev >= 3 or it.get("category") == "digital" and sev >= 2 or sev >= 1 and (inside or km is not None and km <= near)):
            continue
        det = _t(it.get("detail"), 200)
        move = _moving(it.get("track"), place)
        rows.append(sig("hazards", str(it.get("id")), str(it.get("type") or "hazard"), it.get("title"), sev, it.get("time"), detail=" · ".join(x for x in (det, move) if x), lat=_n(la), lon=_n(lo),
                        link=_url(it.get("link")), via=_t(it.get("source"), 40), val=_n(it.get("mag")), unit="magnitude", step=0.3, stale=bool(it.get("stale")) or None))
    feeds = dict(getattr(d, "cache", {}))
    oks = [c["last_ok"] for c in feeds.values() if c.get("last_ok")]
    return said("ok", rows=rows, at=min(oks) if oks else None, whole=bool(oks), gap=disaster.gap(st), blind=[f"hazards:{k}:" for k, c in feeds.items() if not c.get("last_ok")])      # the ids of an event begin with its feed


def _moving(track, place) -> str:
    """How the last two fixes of a storm lie to your place. A measured step, not a forecast."""
    pts = [p for p in track or [] if len(p) >= 3 and _n(p[2])]
    if len(pts) < 2 or not place:
        return ""
    (a, b), (la, lo) = pts[-2:], (place["lat"], place["lon"])
    d, hrs = geo(la, lo, a[0], a[1])[0] - geo(la, lo, b[0], b[1])[0], (b[2] - a[2]) / 3600
    return f"{abs(d):.0f} km {'closer to' if d > 0 else 'farther from'} your place in the {round(hrs)} h between its last two reports" if abs(d) >= 20 and 0 < hrs <= 48 else ""


def _zones(st) -> list[dict]:
    z = st.get("zones")
    return [x for x in list((getattr(z, "zones", None) or {}).values()) if all(_n(x.get(k)) is not None for k in ("lat", "lon", "radius_km"))] if z is not None else []


def r_incidents(st, place, now) -> dict:
    c = st.get("correlate")
    if c is None:
        return said("off", "WATCH ZONES & INCIDENTS is not running")
    if c.ran_at is None:
        return said("silent", "the first comparison has not run yet")
    s = c.snapshot()
    if not s.get("known", True):
        return said("silent", "no hazard feed answers, so nothing can be joined", at=c.ran_at)
    return said("ok", at=c.ran_at, gap=s.get("gap") or "", rows=[
        sig("incidents", i["id"], "incident", i["title"], i["severity"], i.get("first_seen"), lat=_n(i.get("lat")), lon=_n(i.get("lon")), conf=i.get("confidence") or "", via="correlation rules",
            detail=f"{plain.many(len(i.get('evidence') or []), 'piece')} of evidence: " + ", ".join(dict.fromkeys(_t(e.get("source"), 30) for e in i.get("evidence") or [])), rule=i.get("rule")) for i in s["open"]])


def r_zones(st, place, now) -> dict:
    z = st.get("zones")
    if z is None:
        return said("off", "watch zones are not running")
    if not z.zones:
        return said("off", "no watch zone is set")
    rows = []
    for a in list(z.alerts):
        if now - a["ts"] < 86400:
            rows.append(sig("zones", _h(a["zone_id"], a["channel"], re.sub(r"[\d.]+", "#", a["text"])), {"weather": "weather", "aircraft": "aircraft"}.get(a["channel"], a["channel"]), f"{a['zone']}: {a['text']}", a["severity"], a["ts"],
                            lat=_n(a.get("lat")), lon=_n(a.get("lon")), private=True, touch=f"inside your zone {a['zone']}", via=_t(a.get("source"), 40), link=_url(a.get("link")), says=a["text"]))
    return said("ok", rows=list({r["id"]: r for r in rows}.values()), at=now)


def r_radar(st, place, now) -> dict:
    """Only what the radar has fetched anyway: its feed has a daily allowance, so this section never asks it."""
    r = st.get("radar")
    hit = max((v for v in list(getattr(r, "air", {}).values()) if "payload" in v), key=lambda v: v["t"], default=None) if r is not None else None
    if hit is None or now - hit["t"] > 180 or not place:
        return said("rest", "aircraft are read while SURROUNDINGS RADAR is on the screen", at=hit["t"] if hit else None)
    import radar
    ac = radar.parse_aircraft(hit["payload"], place["lat"], place["lon"], 450, hit["t"])
    rows = [sig("radar", str(a["id"]), "aircraft", f"{a['label']} reports {str(a['alert']).lower()}", 2 if a.get("squawk") == "7600" else 3, a.get("fix_t"), lat=a["lat"], lon=a["lon"], via="adsb.lol",
                detail="Reported by the aircraft's own transponder.", quiet=True) for a in ac if a.get("alert")]
    return said("ok", rows=rows, at=hit["t"]) | {"dots": [[a["km"], a["brg"]] for a in ac if not a["ground"]][:60]}


def r_osint(st, place, now) -> dict:
    o = st.get("osint")
    if o is None:
        return said("off", "OSINT THEATRE is not running")
    mil, rows, at = getattr(o, "mil", {}) or {}, [], []
    if mil.get("status") == "ok" and mil.get("fetched_at"):
        at.append(mil["fetched_at"])
        rows += [sig("osint", "sq-" + str(e.get("hex")), "aircraft", f"Military aircraft {e.get('cs') or e.get('hex')} reports an emergency ({e.get('emergency')})", 3, mil["fetched_at"], lat=_n(e.get("lat")), lon=_n(e.get("lon")), via="adsb.lol", quiet=True)
                 for e in mil.get("emergencies") or []]
    for k, v in (getattr(o, "pulse", {}) or {}).items():
        if v.get("fetched_at"):
            at.append(v["fetched_at"])
        ratio = _n((v.get("surge") or {}).get("ratio"))
        if ratio and ratio >= 1.5:
            rows.append(sig("osint", "surge-" + k, "surge", f"News about {str(v.get('label') or k).lower()}: {ratio:g} times the usual amount", 2 if ratio >= 2.5 else 1, v.get("fetched_at"), via="GDELT", val=ratio, step=0.5, unit="times the usual",
                            detail="Coverage, not events: many reports about one thing also raise it.", topic=_t(v.get("label") or k, 40)))
    if not at:
        return said("silent", "the open sources have not answered yet")
    return said("ok" if now - min(at) < 5400 else "old", rows=rows, at=min(at), whole=mil.get("status") == "ok")


def r_movement(st, place, now) -> dict:
    """What MOVEMENT PATTERNS has worked out (movement.py): storms that changed, traffic unlike usual, and patterns within 500 km. Read from its
    memory only; no vehicle is followed from here."""
    kept = getattr(st.get("movement"), "_kept", None)
    if kept is None:
        return said("off", "MOVEMENT PATTERNS is not running")
    f, w = kept.get("found"), kept.get("storms")
    if f is None and w is None:
        return said("rest", "patterns are worked out when somebody looks")
    rows, at = [], max(x[0] for x in (f, w) if x)
    head, rest = lambda t: _t(t).split(". ")[0].rstrip("."), lambda t: _t(t, 500).partition(". ")[2]      # the first sentence is the line, the others stand under it
    for p in [*((f or (0, {}))[1].get("near") or []), *((f or (0, {}))[1].get("found") or [])]:
        far = geo(place["lat"], place["lon"], p["lat"], p["lon"])[0] if place and _n(p.get("lat")) is not None else None
        if far is not None and far <= 500 or str(p["id"]).startswith("count:"):
            rows.append(sig("movement", str(p["id"]), "movement", head(p["text"]), 1, p.get("ts"), detail=rest(p["text"]), lat=_n(p.get("lat")), lon=_n(p.get("lon")), via="MOVEMENT PATTERNS, adsb.lol", conf="LOW" if p.get("sure") == "possible" else "", quiet=True, private=p.get("src") == "air"))
    for s in (w or (0, {}))[1].get("storms") or []:
        for p in s.get("found") or [] if s.get("active") else []:
            rows.append(sig("movement", f"storm:{s['id']}:{p['kind']}", "movement", head(p["text"]), 2 if p["kind"] == "stronger" else 1, s.get("at"), detail=rest(p["text"]), lat=_n(s["pts"][-1][1]), lon=_n(s["pts"][-1][2]), via="NASA EONET"))
    return said("ok" if now - at < 3600 else "old", rows=rows[:20], at=at, whole=f is not None and w is not None)


def r_horizon(st, place, now) -> dict:
    """The forecast the HORIZON section keeps; it is fetched by horizon.py alone, at its own pace (see Tactical.warm)."""
    h = st.get("horizon")
    if not place:
        return said("silent", "no place is known")
    hit = getattr(h, "cache", {}).get(f"{place['lat']:.2f},{place['lon']:.2f}") if h is not None else None
    if hit is None:
        return said("rest", "the forecast is read when somebody looks")
    if now - hit[0] > 3 * 3600:
        return said("old", "the forecast is older than three hours", at=hit[0])
    import horizon
    hours = horizon.build_hours(hit[1], hit[2], now)
    a = horizon.analyse(hours, _events(st, now, 24), now)
    lvl, rows = {"high": 2, "medium": 1}, []
    for e in a["events"]:
        if not e["online"]:
            rows += [sig("horizon", f"{_h(e['title'], e['start_ts'])}-{f['kind']}", "weather", f"{f['text'].replace(', 0.0 mm', '')} during “{_t(e['title'], 60)}”", lvl.get(f["level"], 1), e["start_ts"], ahead=True, own=True, private=True,
                         touch=f"it falls into “{_t(e['title'], 40)}” at {hm(e['start_ts'], now)}", via="Open-Meteo", wx=f["kind"], event=e["title"], start=e["start_ts"], end=e["end_ts"]) for f in e["flags"]]
    told = {r["wx"] for r in rows}
    for f in horizon.flags_for([x for x in hours if x["t"] <= now + 12 * 3600]):
        if f["kind"] not in told:
            rows.append(sig("horizon", "day-" + f["kind"], "weather", f"{f['text'].replace(', 0.0 mm', '')}, in the next 12 hours", lvl.get(f["level"], 1), now, own=True, via="Open-Meteo", wx=f["kind"]))
    return said("ok", rows=rows, at=hit[0])


def _events(st, now, hours) -> list[dict]:
    ag = st.get("agenda")
    out = []
    for e in list(getattr(ag, "events", None) or []):
        try:
            t0 = e.start.timestamp()
        except (OSError, ValueError, AttributeError):
            continue
        if t0 + 60 * (e.duration_min or 30) > now and t0 < now + hours * 3600 and e.response != "declined":
            out.append({"title": e.title, "start_ts": t0, "duration_min": e.duration_min or 30, "location": e.location, "meet_link": e.meet_link, "source": e.calendar or "agenda"})
    return sorted(out, key=lambda e: e["start_ts"])


def r_agenda(st, place, now) -> dict:
    ag = st.get("agenda")
    if ag is None or getattr(ag, "source", "") == "disconnected" and not getattr(ag, "events", None):
        return said("off", "no calendar is connected")
    evs, rows = _events(st, now, 24), []
    for a, b in ((a, b) for i, a in enumerate(evs) for b in evs[i + 1:]):      # a long one can cover several
        if b["start_ts"] < a["start_ts"] + 60 * a["duration_min"] and b["start_ts"] > now:
            rows.append(sig("agenda", "clash-" + _h(a["title"], b["title"], b["start_ts"]), "clash", f"“{_t(a['title'], 60)}” and “{_t(b['title'], 60)}” overlap at {hm(b['start_ts'], now)}", 1, b["start_ts"], ahead=True, own=True, private=True, touch="you can't be in both",
                            twin=f"Schedule conflict: \"{a['title']}\" overlaps \"{b['title']}\""[:120]))                       # how threats.py names the same overlap
    for e in evs:
        if 0 < e["start_ts"] - now <= 3600:
            rows.append(sig("agenda", "soon-" + _h(e["title"], e["start_ts"]), "soon", f"“{_t(e['title'], 80)}” starts at {hm(e['start_ts'], now)}", 0, e["start_ts"], ahead=True, own=True, private=True, quiet=True,
                            detail="online" if e["meet_link"] else _t(e["location"], 80), event=e["title"], start=e["start_ts"]))
    for c in ag.recent_changes(since=now - 86400, limit=30) if hasattr(ag, "recent_changes") else []:
        if c["kind"] in ("moved", "cancelled", "new") and c.get("start_ts") and now < c["start_ts"] < now + 48 * 3600:
            rows.append(sig("agenda", "chg-" + _h(c["ts"], c["text"]), "agenda", c["text"], 1 if c["kind"] != "new" else 0, c["ts"], own=True, private=True, quiet=True, via=_t(c.get("source"), 40)))
    return said("ok", rows=rows, at=now)


def r_trips(st, place, now) -> dict:
    t = st.get("trips")
    if t is None:
        return said("off", "MY TRIPS is not running")
    rows = []
    for f in t.snapshot()["trips"]:
        lv, soon = f.get("live") or {}, f.get("when") is not None and -12 * 3600 < f["when"] - now < 36 * 3600
        if not soon and not lv.get("emergency"):
            continue
        det = {"airborne": "in the air", "on the ground": "on the ground", "not visible": "not visible to the open receivers", "error": "its position is unknown, the feed gives no answer"}.get(lv.get("status"), "not looked up yet")
        rows.append(sig("trips", f["callsign"], "flight", f"Your flight {f['flight']}" + (f" reports an emergency ({lv['emergency']})" if lv.get("emergency") else f" at {hm(f['when'], now)}"), 4 if lv.get("emergency") else 1, f.get("when") or lv.get("checked_at"),
                        ahead=bool(f.get("when") and f["when"] > now), own=True, private=True, touch="you are booked on it", detail=f"{f['airline']}: {det}", via="your calendar and mail, adsb.lol", quiet=True, flight=f["flight"]))
    return said("ok", rows=rows, at=now) if rows else said("off", "no flight in the next 36 hours")


def r_threats(st, place, now) -> dict:
    th = st.get("threats")
    if th is None:
        return said("off", "the threat monitor is not running")
    rows = {}
    for e in list(getattr(th, "events", [])):                         # not snapshot(): that moves the trend arrows of the threat panel
        sv = {"medium": 2, "high": 3, "critical": 4}.get(e.get("severity"), 0)
        ext = e.get("category") == "external"
        if sv < (3 if ext else 2) or now - e["ts"] > 6 * 3600 or th._stage(e) != "active":
            continue
        k = _h(e["category"], re.sub(r"\d+", "#", e["title"]))
        if k not in rows:
            rows[k] = sig("threats", k, {"system": "load", "operations": "clash"}.get(e["category"], "threat"), e["title"], sv, e["ts"], detail=_t(e.get("detail"), 200), own=not ext, link=_url(e.get("url")), via=_t(e.get("source"), 40))
    return said("ok", rows=rows.values(), at=now)


def r_sentinel(st, place, now) -> dict:
    s = st.get("doomsentinel")
    if s is None:
        return said("off", "DOOM SENTINEL is not running")
    d = s.defcon()
    rows = [sig("sentinel", "defcon", "defcon", f"DEFCON {d['level']}, {d['name'].lower()}: {(d['reasons'] or ['no reason given'])[0]}", 5 - d["level"], now, own=True, detail="; ".join(d["reasons"][1:4]), via="measured on this PC", standing=True)] if d["level"] < 5 else []
    return said("ok", rows=rows, at=now)


def r_mesh(st, place, now) -> dict:
    m = st.get("mesh")
    if m is None:
        return said("off", "DEVICE MESH is not running")
    rows, unsure = [], set()
    for i in m._items():
        if i["function"] in ("network", "thispc") or i["id"] == "phone":
            continue
        if i["online"] is None:
            unsure.add("mesh:" + i["id"])
        elif i["online"] is False:
            rows.append(sig("mesh", i["id"], "device", f"{_t(i['name'], 60)} does not answer", 2 if i["function"] in ("see", "compute") else 1, _ts(i.get("at")), own=True, via="DEVICE MESH", standing=True, name=_t(i["name"], 60)))
    for e in (e for v in list(getattr(m, "motion", {}).values()) for e in v[:3]):
        if now - e["ts"] < 3600:
            rows.append(sig("mesh", "motion-" + e["cam"], "motion", f"Motion on your camera {_t(e['camera'], 40)}" + (" while you are away" if e.get("away") else ""), 3 if e.get("away") else 1, e["ts"], own=True, private=True, quiet=True,
                            detail=f"{round((e.get('score') or 0) * 100)}% of the picture changed. Nobody is recognised.", via="your camera"))
    return said("ok", rows=list({r["id"]: r for r in rows[::-1]}.values())[::-1], at=now, unsure=unsure)


def _ts(v):
    if isinstance(v, str):
        try:
            return time.mktime(time.strptime(v[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            return None
    return _n(v)


def r_watch(st, place, now) -> dict:
    w = st.get("watchtower")
    ws = [x for x in list(getattr(w, "watches", []) or []) if x.get("on")]
    if not ws:
        return said("off", "WATCHTOWER watches nothing yet")
    rows = [sig("watch", x["id"], "site", f"{x['name'].removesuffix(' is up')} does not answer", 2, x.get("last"), own=True, private=True, detail=_t(x.get("now"), 120), via="WATCHTOWER", standing=True) for x in ws if x.get("down")]
    looked = [x["last"] for x in ws if x.get("last")]
    return said("ok" if looked else "silent", "" if looked else "the first look has not happened yet", rows, max(looked, default=None))


def r_wires(st, place, now) -> dict:
    w = st.get("tripwires")
    plans = [p for p in getattr(w, "plans", []) if p.get("state") == "armed"] if w is not None else []
    if not plans:
        return said("off", "no tripwire is armed")
    rows = [sig("wires", a["id"], "wire", f"{p['name']}: “{a['says']}” no longer holds", 3, a.get("since"), detail=_t(a.get("now"), 160), own=True, private=True, touch="an assumption of your plan", via=_t(a.get("source"), 60), plan=p["id"])
            for p in plans for a in p["wires"] if a["state"] == "broken"]
    blind = [a["says"] for p in plans for a in p["wires"] if a["state"] == "unknown"]
    return said("ok", rows=rows, at=max((a.get("checked") or 0 for p in plans for a in p["wires"]), default=0) or None, gap=f"{plain.many(len(blind), 'assumption')} can't be checked right now." if blind else "", unsure={"wires:" + a["id"] for p in plans for a in p["wires"] if a["state"] == "unknown"})


# key: name on the page, side of the picture, section it leads to, reader
SOURCES = {
    "hazards": ("DISASTER RESPONSE", WORLD, "disaster", r_hazards), "incidents": ("INCIDENTS", WORLD, "incidents", r_incidents), "zones": ("WATCH ZONES", WORLD, "zones", r_zones),
    "horizon": ("HORIZON", WORLD, "horizon", r_horizon), "radar": ("RADAR", WORLD, "radar", r_radar), "osint": ("OSINT THEATRE", WORLD, "osint", r_osint), "movement": ("MOVEMENT", WORLD, "movement", r_movement),
    "agenda": ("AGENDA", MINE, "agenda", r_agenda), "trips": ("MY TRIPS", MINE, "trips", r_trips), "wires": ("TRIPWIRES", MINE, "tripwires", r_wires), "threats": ("THREAT MONITOR", MINE, "threats", r_threats),
    "sentinel": ("DOOM SENTINEL", MINE, "sentinel", r_sentinel), "mesh": ("DEVICES", MINE, "mesh", r_mesh), "watch": ("WATCHTOWER", MINE, "watch", r_watch),
}


def read_all(state: dict, place, now) -> dict:
    out = {}
    for k, (name, _side, _go, fn) in SOURCES.items():
        for tries in (2, 1):
            try:
                out[k] = fn(state, place, now)
                break
            except RuntimeError as e:                                  # the owner changed it while this thread was reading: once more
                if tries == 1:
                    out[k] = said("silent", "its data could not be read")
                    print(f"[tactical] {k}: {type(e).__name__}: {e}")
            except Exception as e:
                out[k] = said("silent", "its data could not be read")
                print(f"[tactical] {k}: {type(e).__name__}: {e}")
                break
    return out


# ═══ the sum ══════════════════════════════════════════════════════════════════
NEAR = ((10, 25), (50, 22), (150, 18), (500, 12), (1500, 6), (4000, 3))
FRESH = ((3600, 10), (6 * 3600, 7), (86400, 4), (3 * 86400, 2))
WORD = ((60, "ACT"), (35, "WATCH"), (0, "KNOW"))
MOST = {"severity": 40, "nearness": 25, "yours": 20, "fresh": 10, "change": 5}


def score(s: dict, place: dict | None, now: float, change: str = "", old_source: bool = False) -> tuple[int, list[dict]]:
    """The rank of one signal: whole points, at most 100, and every part of the sum with its reason."""
    parts = [{"k": "severity", "pts": 10 * s["sev"], "why": f"{SEV[s['sev']]} severity"}]
    if s["own"]:
        parts.append({"k": "nearness", "pts": 25, "why": "it is here or your own"})
    elif s.get("km") is not None:
        p = next((v for km, v in NEAR if s["km"] <= km), 0)
        half = place and place["basis"] == "estimate"
        parts.append({"k": "nearness", "pts": p // 2 if half else p, "why": (f"{dist(s['km'])} {s['dir']} of {place['name']}" if s.get("dir") else f"within {dist(s['km'])} of {place['name']}") + (", counted half because your place is only an estimate" if half else "")})
    else:
        parts.append({"k": "nearness", "pts": 0, "why": "its place is not known" if place else "your place is not known"})
    parts.append({"k": "yours", "pts": 20 if s["touch"] else 0, "why": s["touch"] or "touches no zone, plan or trip of yours"})
    if s["t"] is None:
        parts.append({"k": "fresh", "pts": 0, "why": "its time is not known"})
    else:
        age = abs(s["t"] - now) if s["ahead"] and s["t"] > now else max(0.0, now - s["t"])
        parts.append({"k": "fresh", "pts": 10 if s.get("standing") else next((v for a, v in FRESH if age <= a), 0), "why": "it is so right now" if s.get("standing") else f"starts in {lasts(age)}" if s["ahead"] and s["t"] > now else f"{lasts(age)} old"})
    parts.append({"k": "change", "pts": 5 if change in ("new", "worse", "closer") else 0, "why": f"{change} since you last looked" if change in ("new", "worse", "closer") else "no change since you last looked"})
    doubt = (10 if s["conf"] == "LOW" else 0) + (5 if old_source or s.get("stale") else 0)
    total = sum(p["pts"] for p in parts)
    if doubt:
        parts.append({"k": "doubt", "pts": -min(doubt, total), "why": " and ".join(x for x in ("confidence is LOW" if s["conf"] == "LOW" else "", "its source is late" if old_source or s.get("stale") else "") if x)})
    return sum(p["pts"] for p in parts), parts


def dist(km: float) -> str:
    return "under 1 km" if km < 1 else f"{km:,.0f} km"


def word(total: int) -> str:
    return next(w for least, w in WORD if total >= least)


# ═══ what changed ═════════════════════════════════════════════════════════════
def _small(s: dict) -> dict:
    return {"title": s["title"], "src": s["src"], "sev": s["sev"], "val": s["val"], "km": s.get("km"), "t": s["t"], "p": s["private"], "q": s["quiet"], **({"ah": 1} if s["ahead"] else {})}


def step(last: dict, reads: dict, cur: dict[str, dict], now: float, whole: bool = True) -> tuple[dict, list[dict]]:
    """The picture before → (the picture to keep, what happened). Pure. `whole`: False right after BUCS started, when sources are still filling."""
    keep, log = {}, []
    for sid, s in cur.items():
        a, b = last.get(sid), _small(s)
        if a is None:
            log.append({"ts": now, "id": sid, "kind": "new", "a": None, "b": b})
        else:
            k = move(a, b, s["step"])
            if k:
                log.append({"ts": now, "id": sid, "kind": k, "a": a, "b": b})
            elif a["sev"] == b["sev"]:                                 # small steps add up: the next picture is compared with the last figure that was told
                b["val"] = a["val"] if a["val"] is not None else b["val"]
                if a.get("km") is not None and b["km"] is not None:
                    b["km"] = max(a["km"], b["km"])
        keep[sid] = b
    for sid, a in last.items():
        if sid in cur:
            continue
        r = reads.get(a["src"]) or said("off")
        if r["whole"] and whole and sid not in r["unsure"] and not sid.startswith(r["blind"] or "\n"):
            if not a.get("q") and not (a.get("ah") and (a.get("t") or 0) <= now):      # an appointment that is over is no news
                log.append({"ts": now, "id": sid, "kind": "gone", "a": a, "b": None})
        elif now - (a.get("held") or now) < HOLD_S:                     # nobody can say that it is over: it stays known, not shown as current
            keep[sid] = {**a, "held": a.get("held") or now}
    return keep, log


def move(a: dict, b: dict, step_: float = 0.0) -> str:
    if b["sev"] != a["sev"]:
        return "worse" if b["sev"] > a["sev"] else "better"
    if step_ and a.get("val") is not None and b.get("val") is not None and abs(b["val"] - a["val"]) >= step_ - 1e-9:
        return "worse" if b["val"] > a["val"] else "better"
    if a.get("km") is not None and b.get("km") is not None and b["km"] < 2000 and a["km"] - b["km"] >= max(25, 0.15 * a["km"]):
        return "closer"
    return ""


def net(log: list[dict], since: float) -> list[dict]:
    """Everything that happened to one signal since then, as the one thing that is different now."""
    by: dict[str, list] = {}
    for e in log:
        if e["ts"] > since:
            by.setdefault(e["id"], []).append(e)
    out = []
    for sid, es in by.items():
        es.sort(key=lambda e: e["ts"])
        a, b, k = es[0]["a"], es[-1]["b"], es[-1]["kind"]
        if sid.startswith("src:"):
            if es[0]["kind"] == "silent" and k == "back":
                continue
        elif a is None:
            k = "new" if b else "passed"
        elif b is None:
            k = "gone"
        else:
            k = move(a, b, 1e-6) or ("closer" if any(e["kind"] == "closer" for e in es) and (b.get("km") or 0) < (a.get("km") or 0) else "")
        if k:
            out.append({"id": sid, "kind": k, "a": a, "b": b, "s": b or a or es[-1]["a"], "ts": es[-1]["ts"], "steps": len(es)})
    return out


CHANGE_WORD = {"new": "NEW", "worse": "WORSE", "better": "BETTER", "closer": "CLOSER", "gone": "NO LONGER REPORTED", "passed": "CAME AND WENT", "silent": "SOURCE SILENT", "back": "SOURCE BACK"}
_ORDER = {"silent": 3.4, "worse": 3.2, "closer": 3.0, "new": 2.6, "back": 1, "passed": 1.2, "better": 1.5, "gone": 1.4}


def told(c: dict) -> dict:
    a, b = c["a"], c["b"]
    s = c["s"]
    how = ""
    if a and b:
        bits = []
        if a["sev"] != b["sev"]:
            bits.append(f"{SEV[a['sev']]} → {SEV[b['sev']]}")
        if a.get("val") is not None and b.get("val") is not None and a["val"] != b["val"]:
            bits.append(f"{a['val']:g} → {b['val']:g}")
        if c["kind"] == "closer":
            bits.append(f"{dist(a['km'])} → {dist(b['km'])}")
        how = ", ".join(bits)
    return {"id": c["id"], "kind": c["kind"], "word": CHANGE_WORD[c["kind"]], "title": s["title"], "how": how, "sev": s["sev"], "ts": c["ts"], "src": s["src"], "private": bool(s.get("p")), "live": b is not None and not c["id"].startswith("src:")}


# ═══ options: a fixed table, no model ═════════════════════════════════════════
def _o(title, cost, unknown, undo="yes", **do) -> dict:
    return {"title": title, "cost": cost, "unknown": unknown, "undo": undo, "do": do}


_LOAD = [(r"memory", "Close the program that takes the most memory"), (r"cpu|processor", "Close the program that keeps the processor busy"), (r"disk", "Make room on the disk"), (r"battery", "Plug it in")]
_NOW = {"flood": "Is there flooding near me?", "earthquake": "any earthquakes?"}


def options(s: dict, advice: dict, advice_from: str = "") -> list[dict]:
    """Two or three ways to deal with a signal. The last one is to let the code watch it, unless the signal is only news."""
    k, t = s["kind"], s["title"]
    go = SOURCES[s["src"]][2]
    short = _t(re.sub(r"[“”\"]", "", t), 90)
    out: list[dict] = []
    if s["src"] in ("hazards", "incidents", "zones") and k not in ("weather", "aircraft"):
        close = s["own"] or s["touch"] or (s.get("km") is not None and s["km"] <= 300)
        tips = advice.get(k) or []
        if close and tips:
            out.append(_o("Follow the official advice: " + tips[0], "your time, perhaps a changed day", "whether it reaches you: BUCS measures no impact, only reports", "yes", go=go, note=advice_from))
        if k in ("service", "outage"):
            out.append(_o("Use another way until it is back", "minutes to switch", "when it is repaired; only the provider knows", "yes", say=f"what is the status of {short}?"))
        out.append(_o("Read the source before you decide", "two minutes", "what the first reports have wrong", "yes", **({"link": s["link"]} if s["link"] else {"go": go})))
        if not close or len(out) < 2:
            out.append(_o("Ask what it means for you", "a minute", "what no feed reports yet", "yes", say=f"What does this mean for me: {short}"))
    elif k == "weather" and s.get("event"):
        out += [_o(f"Move “{_t(s['event'], 50)}” to a better hour", "a message to the others", "whether they have time", "yes", say="what is the best weather window in the next 24 hours?"),
                _o("Keep the time and move it indoors", "a room", "whether a room is free", "yes", go="agenda")]
    elif k == "weather":
        out += [_o("Plan around the hours", "a glance at the forecast", "local showers: a forecast is not a promise", "yes", go="horizon"), _o("Ask for the best window", "a minute", "changes after the next forecast run", "yes", say="what is the best weather window in the next 24 hours?")]
    elif k == "agenda":                                                 # new, moved or cancelled: nothing collides
        out += [_o("Look at the day again", "seconds", "last minute changes that are not synced yet", "yes", go="agenda"), _o("Hold it against the weather and the rest of the day", "a minute", "changes after the next forecast run", "yes", say="what is coming in the next 24 hours?")]
    elif k == "load":
        out += [_o(next((o for rx, o in _LOAD if re.search(rx, t, re.I)), "See what takes most"), "a minute", "whether it comes back", "save your work first", go="system"), _o("Ask how the computer is doing", "seconds", "what started it", "yes", say="how is my computer?")]
    elif k == "clash":
        out += [_o("Settle it in the agenda", "a message to one side", "which one matters more: only you know", "yes", go="agenda"), _o("Ask for a proposal", "a minute", "how flexible the others are", "yes", say="how can I solve the overlaps in my agenda?")]
    elif k == "soon":
        out += [_o("Get ready for it", "a few minutes", "what the others bring", "yes", say=f"brief me for {_t(s.get('event'), 60)}"), _o("Look at the agenda", "seconds", "last minute changes that are not synced yet", "yes", go="agenda")]
    elif k == "flight":
        out += [_o("Check it with the airline", "two minutes", "gates and delays: open receivers do not know them", "yes", say="how is my flight?"), _o("Look at the trip", "seconds", "its position where no receiver listens", "yes", go="trips")]
    elif k == "device":
        out += [_o("Check its power and cable first", "two minutes", "whether it or the network is the cause", "yes", rival="device:" + s["id"]), _o("Open its section", "seconds", "why it stopped", "yes", go="mesh")]
    elif k == "motion":
        out += [_o("Look at the saved picture", "seconds", "who or what it was: nobody is recognised", "yes", go="mesh"), _o("Ask somebody at the place", "a call", "what lies outside the picture", "yes")]
    elif k in ("threat", "defcon"):
        out += [_o("Open the finding and close the gap", "minutes", "whether it was used already", "ask before you change it", go=go), _o("Ask for the safest first step", "a minute", "what the scan does not see", "yes", say=f"What should I do first about this: {short}")]
    elif k == "site":
        out += [_o("Look at it yourself", "seconds", "whether it is down for everybody", "yes", go="watch"), _o("Compare with your own connection", "a minute", "the server's side", "yes", rival="internet")]
    elif k == "wire":
        out += [_o("Change the plan", "depends on the plan", "whether it recovers in time", "yes", go="tripwires"), _o("Keep the plan and accept it", "the risk you wrote down", "how far it will go", "yes", go="tripwires")]
    elif k == "surge":
        topic = s.get("topic") or short
        out += [_o("Read what is behind it", "five minutes", "whether it is one event told many times", "yes", say=f"scout {topic} for the last week"), _o("Open the theatre", "seconds", "what is not in the news", "yes", go="osint")]
    else:                                                               # aircraft, movement
        out += [_o("Look at it on the map", "seconds", "the reason: open data does not carry one", "yes", go=go), _o("Leave it to those in charge", "nothing", "how it ends", "yes")]
    if s["src"] != "wires" and s["sev"]:                                 # a plain piece of news can't get worse
        out = out[:2] + [_o("Let BUCS watch it and call out", "nothing", "what no source reports", "yes", wire=s["id"])]
    return out[:3]


# ═══ rival explanations ═══════════════════════════════════════════════════════
C, I, N = "C", "I", "N"                                              # consistent with it · speaks against it · says nothing about it


def ach(hyps: list[str], ev: list[dict]) -> dict:
    """Rank by what speaks against an explanation, not by what fits it. Pure; the page counts the same way when you change a cell."""
    rows = [{"i": i, "name": h, "against": sum(1 for e in ev if e["cells"][i] == I), "fits": sum(1 for e in ev if e["cells"][i] == C)} for i, h in enumerate(hyps)]
    rank = sorted(rows, key=lambda r: (r["against"], -r["fits"], r["i"]))
    for e in ev:
        e["mute"] = len(set(e["cells"])) == 1
    tie = len(rank) > 1 and rank[0]["against"] == rank[1]["against"]
    clear = [e for e in ev if not e["mute"]]
    says = ("There is nothing measured that tells them apart yet." if not clear else f"“{rank[0]['name']}” and “{rank[1]['name']}” can't be told apart with what is measured." if tie
            else f"Least contradicted: {rank[0]['name']}. {plain.many(rank[0]['against'], 'piece')} of {len(ev)} {'speaks' if rank[0]['against'] == 1 else 'speak'} against it.")
    return {"rank": rank, "says": says, "tie": tie, "top": [rank[0]["i"], rank[1]["i"]] if len(rank) > 1 else [0]}


def rivals(state: dict, sigs: list[dict], reads: dict, case: str, now: float) -> dict:
    if case == "internet":
        q, hyps, ev, checks = _r_internet(state, now)
    elif case.startswith("device:"):
        s = next((x for x in sigs if x["id"] == case[7:] and x["kind"] == "device"), None)
        if s is None:
            return {"ok": False, "error": "that device answers again, or it is not known"}
        q, hyps, ev, checks = _r_device(state, s, sigs, reads, now)
    elif case.startswith("incident:"):
        c = state.get("correlate")
        inc = next((i for i in list(getattr(c, "incidents", {}).values()) if i["id"] == case[9:]), None) if c is not None else None
        if inc is None:
            return {"ok": False, "error": "that incident is closed"}
        q, hyps, ev, checks = _r_incident(inc, now)
    else:
        return {"ok": False, "error": "unknown question"}
    ev = [e for e in ev if e]
    if len(ev) < 2:
        return {"ok": False, "error": "too little is measured for this question right now"}
    r = ach(hyps, ev)
    return {"ok": True, "case": case, "question": q, "hyps": hyps, "evidence": ev, **r, "checks": {"-".join(map(str, sorted(k))): v for k, v in checks.items()}, "ts": now,
            "note": "A fixed table joins each measurement with each explanation. Click a cell when you know better: the count follows you. It compares explanations, it proves none."}


def _e(text, source, at, *cells) -> dict:
    return {"text": text, "source": source, "at": at, "cells": list(cells)}


def _r_internet(st, now):
    hyps = ["Your Wi-Fi or router", "Your internet provider", "The service you use", "This PC is busy"]
    n, m, ev = st.get("net"), getattr(st.get("sysmon"), "latest", None) or {}, []
    at = _n(getattr(n, "probed_at", None))
    if n is not None and at and now - at < 300:
        lat, loss = n.last_latency_ms, n.loss_pct
        if lat is None:
            ev.append(_e("No probe on the internet answers", "network probe", at, C, C, I, N))
        else:
            ev.append(_e(f"Answers from the internet take {lat:.0f} ms", "network probe", at, *((C, C, I, C) if lat > 150 else (N, N, N, N) if lat > 80 else (I, I, C, N))))
        if loss is not None:
            ev.append(_e(f"{loss:g}% of the probes get lost", "network probe", at, *((C, C, I, N) if loss >= 2 else (I, I, C, N))))
        sp = n.speed or {}
        if sp.get("ok") and sp.get("ts") and now - sp["ts"] < 7200:
            low = sp["down_mbps"] < 10
            ev.append(_e(f"The last speed test measured {sp['down_mbps']:g} Mbit/s", "speed test", sp["ts"], *((C, C, I, C) if low else (I, I, C, N))))
    if _n(m.get("cpu")) is not None:
        ev.append(_e(f"The processor of this PC is at {m['cpu']:.0f}%", "this PC", now, N, N, N, C if m["cpu"] >= 85 else I))
    wifi = ((getattr(sys.modules.get("main"), "_conn_cache", None) or {}).get("data") or {}).get("wifi") or {}
    g = re.match(r"(\d+)", str(wifi.get("signal") or ""))
    if wifi.get("connected") and g:
        v = int(g[1])
        ev.append(_e(f"The Wi-Fi signal is at {v}%", "this PC", None, C if v < 45 else I if v >= 70 else N, N, N, N))
    d = st.get("disaster")
    status = (getattr(d, "cache", {}) or {}).get("status") or {}
    if status.get("last_ok") and now - status["last_ok"] < 3600 and status.get("services"):
        bad = [s["name"] for s in status["services"] if (s.get("severity") or 0) >= 2]
        ev.append(_e(f"{', '.join(bad)} {'reports' if len(bad) == 1 else 'report'} trouble" if bad else f"The status pages of {plain.many(len(status['services']), 'big service')} report no trouble", "status pages", status["last_ok"], N, N, C if bad else N, N))
    return "Why is the internet slow?", hyps, ev, {
        (0, 1): "Open the same page over your phone's mobile data: if that is fast and this PC is slow in the next room too, it is the provider; if it is only slow far from the router, it is the Wi-Fi.",
        (0, 2): "Open a second, different site: if both are slow it is your side.", (0, 3): "Try another device in the same Wi-Fi: if it is fast, it is this PC.",
        (1, 2): "Run the speed test: if it reaches your usual figure, it is the service.", (1, 3): "Close the busiest program and measure again.", (2, 3): "Open the same service on your phone: if it is slow there too, it is the service."}


def _r_device(st, s, sigs, reads, now):
    name = s.get("name") or "the device"
    hyps = ["It lost power or was switched off", "The network to it is broken", "It got a new address or name", "Something happens in the area"]
    m, ev = st.get("mesh"), []
    items = [i for i in (m._items() if m is not None else []) if i["function"] not in ("network", "thispc") and i["id"] != "phone"]
    on, off = sum(1 for i in items if i["online"]), sum(1 for i in items if i["online"] is False)
    if on + off > 1:
        ev.append(_e(f"{on} of {on + off} other and own devices answer" if on else "No other device answers either", "DEVICE MESH", now, *((C, I, C, I) if on and off == 1 else (N, C, N, C))))
    if s["t"]:
        long = now - s["t"] > 2 * 86400
        ev.append(_e(f"It was last checked {lasts(now - s['t'])} ago", "DEVICE MESH", s["t"], N, N, C if long else N, N))
    n = st.get("net")
    if n is not None and _n(getattr(n, "probed_at", None)) and now - n.probed_at < 300:
        ok = n.last_latency_ms is not None
        ev.append(_e("The internet answers this PC" if ok else "The internet does not answer this PC", "network probe", n.probed_at, *((N, I, N, N) if ok else (N, C, N, C))))
    if (reads.get("hazards") or {}).get("state") == "ok":
        near = [x for x in sigs if x["src"] == "hazards" and x["sev"] >= 2 and x.get("km") is not None and x["km"] <= 100]
        ev.append(_e(near[0]["title"] + " is close by" if near else "No hazard is reported within 100 km", "DISASTER RESPONSE", reads["hazards"]["at"], *((C, C, N, C) if near else (N, N, N, I))))
    return f"Why does {name} not answer?", hyps, ev, {
        (0, 1): f"Look at the lamp on {name}: if it is lit, it has power and the network is the cause.", (0, 2): "Switch it off and on, then let DEVICES look for it again.", (1, 2): "Look into the router's list of devices: if it stands there, it only has a new address.",
        (0, 3): "Ask a neighbour whether the power is out.", (1, 3): "Try another device in the same place.", (2, 3): "Ask a neighbour whether the power is out."}


def _r_incident(inc, now):
    hyps = ["One cause joins these reports", "They only happen at the same time", "One of the reports is wrong or old"]
    es = inc.get("evidence") or []
    ts, ev = sorted(x for x in (_ts(e.get("time")) for e in es) if x), []
    srcs = {_t(e.get("source"), 30).split(" (")[0] for e in es}
    ev.append(_e(f"{plain.many(len(srcs), 'independent source')}: " + ", ".join(sorted(srcs)), "correlation rules", None, *((C, N, I) if len(srcs) >= 3 else (N, C, C) if len(srcs) == 1 else (N, N, N))))
    if len(ts) >= 2:
        gap_ = ts[-1] - ts[0]
        ev.append(_e(f"{lasts(gap_)} between the first and the last report", "the reports' own times", ts[-1], *((C, N, N) if gap_ <= 3 * 3600 else (I, C, C) if gap_ > 86400 else (N, N, N))))
    if ts:
        old = now - ts[-1]
        ev.append(_e(f"The newest report is {lasts(old)} old", "the reports' own times", ts[-1], *((N, N, I) if old < 6 * 3600 else (N, N, C if old > 2 * 86400 else N))))
    rule = inc.get("rule")
    ev.append(_e("The rule compares the measured distance" if rule in ("cable-risk", "military-emergency") else "The rule compares only the country, and countries are large", "correlation rules", None, *((C, N, N) if rule in ("cable-risk", "military-emergency") else (N, C, N))))
    return f"What is behind this: {inc['title']}?", hyps, ev, {(0, 1): "Look for one report that names the cause: the operator of the cable, the network or the grid.", (0, 2): "Open the oldest source and see whether it was taken back.", (1, 2): "Compare the times: reports of the same hour are rarely both wrong."}


QUESTION = "What matters most in this situation picture, how do its lines belong together, and what is unknown?"


# ═══ the engine ═══════════════════════════════════════════════════════════════
class Tactical:
    def __init__(self, state: dict | None = None, store: Path = STORE, now=time.time) -> None:
        self.state, self.store, self.now = state if state is not None else {}, Path(store), now
        self.born = now()
        d = {}
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        d = d if isinstance(d, dict) else {}
        self.last: dict[str, dict] | None = d["last"] if isinstance(d.get("last"), dict) else None      # None: there has never been a picture
        self.log: list[dict] = [e for e in d.get("log") or [] if isinstance(e, dict) and _n(e.get("ts"))]
        self.src: dict[str, str] = d["src"] if isinstance(d.get("src"), dict) else {}
        self.seen, self.first, self.spot = _n(d.get("seen")), _n(d.get("first")), str(d.get("spot") or "")
        self.pic: dict | None = None
        self.looked = 0.0
        self.lock = asyncio.Lock()
        self.ai: dict[str, tuple[float, dict]] = {}
        self._ai_busy = self._dirty = False

    def _save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({"last": self.last, "log": self.log, "src": self.src, "seen": self.seen, "first": self.first, "spot": self.spot}, ensure_ascii=False))

    # ── one picture ──
    def build(self) -> dict:
        """Reads every source once and compares. Runs in a thread; no network."""
        now = self.now()
        place = place_of(self.state)
        reads = read_all(self.state, place, now)
        sigs = [s for r in reads.values() for s in r["rows"]]
        zs = _zones(self.state)
        for s in sigs:
            s["km"], s["brg"], s["dir"] = None, None, ""
            if s["lat"] is None or s["lon"] is None:
                continue
            if place:
                s["km"], s["brg"], s["dir"] = geo(place["lat"], place["lon"], s["lat"], s["lon"])
                s["km"] = round(s["km"], 1)
            hit = None if s["touch"] else next((z for z in zs if geo(z["lat"], z["lon"], s["lat"], s["lon"])[0] <= z["radius_km"]), None)
            if hit:
                s["touch"], s["zone"] = f"inside your zone {hit['name']}", True
            elif place and place["trip"] and s["km"] is not None and s["km"] <= 300 and not s["touch"]:
                s["touch"] = "near the place of your trip"
        sigs = self._join(sigs)
        cur = {s["id"]: s for s in sigs}
        young = now - self.born < WARM_S
        if self.last is None:
            if not young or all(r["state"] != "silent" for r in reads.values()):
                self.last, self.first, self._dirty = {k: _small(s) for k, s in cur.items()}, now, True
        else:
            spot = _h(round(place["lat"]), round(place["lon"])) if place else ""       # a mark, not the position
            if spot != self.spot:                                      # you moved, not the events
                self.last = {k: {**v, "km": None} for k, v in self.last.items()}
                self.spot = spot
            keep, log = step(self.last, reads, cur, now, whole=not young)
            for k, r in reads.items():
                was, is_ = self.src.get(k), r["state"]
                row = {"title": SOURCES[k][0], "src": k, "sev": 1, "val": None, "km": None, "t": now, "p": False, "q": False}
                if was == "ok" and is_ == "silent" and not young:
                    log.append({"ts": now, "id": "src:" + k, "kind": "silent", "a": row, "b": row})
                elif was == "silent" and is_ == "ok" and any(e["id"] == "src:" + k and e["kind"] == "silent" for e in self.log):
                    log.append({"ts": now, "id": "src:" + k, "kind": "back", "a": row, "b": row})
            if log or keep != self.last:
                self.log = [e for e in self.log + log if now - e["ts"] < LOG_DAYS * 86400][-LOG_MOST:]
                self._dirty = True
            self.last = keep
        for k, r in reads.items():
            if r["state"] in ("ok", "silent") and not (young and r["state"] == "silent"):
                self.src[k] = r["state"]
        if self._dirty:
            self._dirty = False
            self._save()
        return {"now": now, "place": place, "reads": reads, "sigs": sigs, "zones": zs}

    @staticmethod
    def _join(sigs: list[dict]) -> list[dict]:
        """The same thing told by two sections is one signal: a zone alert or an incident about a hazard that stands in the list itself."""
        haz = [s for s in sigs if s["src"] == "hazards"]
        out, clash = [], {s["twin"]: s for s in sigs if s.get("twin")}
        for s in sigs:
            h = None
            if s["src"] == "threats" and s["title"] in clash:
                clash[s["title"]].setdefault("also", []).append("THREAT MONITOR")
                continue
            if s["src"] == "zones" and s["kind"] in ("hazard", "incident"):
                h = next((x for x in haz + [i for i in sigs if i["src"] == "incidents"] if x["title"][:60] and str(s.get("says") or "").startswith(x["title"][:60])), None)
                if h is not None:
                    h["touch"], h["zone"] = h["touch"] or s["touch"], True
                    h.setdefault("also", []).append("WATCH ZONES")
                    continue
            elif s["src"] == "incidents":
                for h in (x for x in haz if x["title"][:40] and x["title"][:40] in s["title"]):
                    s.setdefault("rel", []).append(h["id"])
                    h.setdefault("rel", []).append(s["id"])
            out.append(s)
        return out

    async def fresh(self, max_age: float = CACHE_S) -> dict:
        """One picture for everybody who asks at the same time."""
        if self.pic is not None and 0 <= self.now() - self.pic["now"] < max_age:
            return self.pic
        async with self.lock:
            if self.pic is None or not 0 <= self.now() - self.pic["now"] < max_age:
                self.pic = await asyncio.to_thread(self.build)
        return self.pic

    async def warm(self) -> None:
        """Somebody looks: let HORIZON bring its own forecast up to date (one shared, cached call; the place is rounded to about 1 km there)."""
        p = place_of(self.state)
        try:
            import horizon
            if p is None:
                raise LookupError
            h = horizon.get(self.state)
            hit = h.cache.get(f"{p['lat']:.2f},{p['lon']:.2f}")
            if hit is None or self.now() - hit[0] > 1800:
                await h.hourly(p["lat"], p["lon"])
        except Exception:
            pass
        m = self.state.get("movement")
        if hasattr(m, "found"):
            try:
                await m.found()                                        # a computation over what it has kept; it asks nobody
            except Exception:
                pass

    # ── what the page gets ──
    def view(self, pic: dict, since: str = "look", full: bool = True) -> dict:
        now, place, reads = pic["now"], pic["place"], pic["reads"]
        t0 = now - SINCE[since] if since in SINCE else (self.seen or self.first or now)
        look = {c["id"]: c["kind"] for c in net(self.log, self.seen or self.first or now)}
        rows, hidden = [], 0
        shown = place if full or not place else {**place, "name": "the dashboard's place"}
        for s in pic["sigs"]:
            if not full and (s["private"] or s["km"] is not None and s["km"] <= AREA_KM):      # the name of a near event tells where the dashboard is, whatever is done to its distance
                hidden += 1
                continue
            if not full:                                                # a distance and a direction would tell where the dashboard is
                s = {**s, "touch": "" if s.get("zone") or place and place["trip"] else s["touch"], "brg": None, "dir": "", "km": next((k for k, _ in NEAR if s["km"] <= k), 20000) if s["km"] is not None else None,
                     "detail": "" if "your place" in s["detail"] else s["detail"]}
            total, parts = score(s, shown, now, look.get(s["id"], ""), reads[s["src"]]["state"] == "old")
            rows.append({**{k: s.get(k) for k in ("id", "src", "kind", "title", "detail", "sev", "t", "km", "brg", "dir", "link", "own", "private", "conf", "via", "ahead", "also", "rel")}, "sev_label": SEV[s["sev"]], "score": total, "word": word(total), "sum": parts,
                         "change": look.get(s["id"], ""), "go": SOURCES[s["src"]][2], "_s": s})
        rows.sort(key=lambda r: (-r["score"], -r["sev"], r["id"]))
        import disaster
        for i, r in enumerate(rows):
            r["n"] = i + 1
            s = r.pop("_s")
            if i < 24:
                r["options"] = options(s, disaster.PREPAREDNESS, disaster.PREPAREDNESS_SOURCE)
        raw = net(self.log, t0)
        open_ = [c for c in raw if full or not c["s"].get("p") and not (c["s"].get("km") is not None and c["s"]["km"] <= AREA_KM)]
        hidden_c = len(raw) - len(open_)
        changes = sorted((told(c) for c in open_), key=lambda c: (-(c["sev"] + _ORDER[c["kind"]]), -c["ts"]))
        n = {w: sum(1 for r in rows if r["word"] == w) for w in ("ACT", "WATCH", "KNOW")}
        srcs = [{"key": k, "name": v[0], "side": v[1], "go": v[2], "state": reads[k]["state"], "why": reads[k]["why"], "gap": reads[k]["gap"], "at": reads[k]["at"], "n": sum(1 for r in rows if r["src"] == k or v[0] in (r["also"] or ()))} for k, v in SOURCES.items()]
        ans, dark = sum(1 for s in srcs if s["state"] == "ok"), [s["name"] for s in srcs if s["state"] == "silent"]
        head = (f"{plain.many(n['ACT'], 'thing')} to act on, {n['WATCH']} to watch, {n['KNOW']} to know." if rows else
                "No source answers yet, so nothing is known." if not ans else f"Nothing stands out in {plain.many(ans, 'source')}, but {len(dark)} more {'is' if len(dark) == 1 else 'are'} silent." if dark else "Nothing near you or of yours stands out in what the sources report.")
        return {"ok": True, "generated": now, "place": {"name": shown["name"], "basis": shown["basis"], "trip": shown["trip"] and full} if shown else None, "head": head, "counts": n,
                "answering": ans, "dark": dark, "sources": srcs, "items": rows[:24], "more": max(0, len(rows) - 24), "changes": changes[:30], "changes_more": max(0, len(changes) - 30), "since": since, "since_t": t0, "seen": self.seen, "first": self.first,
                "record_from": min((e["ts"] for e in self.log), default=self.first), "moves": self.moves(rows, changes, full), "cases": self.cases(pic, full), "hidden": hidden + hidden_c,
                "zones": [self._ring(z, place) for z in pic["zones"]] if full and place else [], "dots": (reads["radar"].get("dots") or []) if full else [], "ai": self._ai_ready(), "full": full, "most": MOST}

    @staticmethod
    def _ring(z, place) -> dict:
        km, brg, _ = geo(place["lat"], place["lon"], z["lat"], z["lon"])
        return {"name": z["name"], "km": round(km, 1), "brg": brg, "r": z["radius_km"]}

    def cases(self, pic, full) -> list[dict]:
        if not full:                                                # GET /api/tactical/rivals refuses them, and the questions name your devices
            return []
        out = [{"key": "internet", "label": "Why is the internet slow?"}] if self.state.get("net") is not None else []
        out += [{"key": "device:" + s["id"], "label": f"Why does {s.get('name')} not answer?"} for s in pic["sigs"] if s["kind"] == "device"][:3]
        out += [{"key": "incident:" + s["id"].split(":", 1)[1], "label": "Is it one cause? " + s["title"][:70]} for s in pic["sigs"] if s["src"] == "incidents"][:3]
        return out

    def moves(self, rows, changes, full) -> list[dict]:
        """At most six buttons, in the order of the list. A sentence goes the ordinary way of every command; a proposal runs only by its own approval."""
        out: list[dict] = []

        def add(label, why, **do):
            if len(out) < 6 and not any(o["do"] == do or o["label"] == label for o in out):
                out.append({"label": label, "why": why, "do": do})
        dec = self.state.get("decisions")
        if full and dec is not None:
            for p in sorted(getattr(dec, "proposals", {}).values(), key=lambda p: -p["ts"])[:2]:
                add(_t(p["title"], 90), f"DECISION SUPPORT: {_t(p.get('rationale'), 120)}", decide=p["id"])
        for r in rows[:6]:
            if r["word"] == "KNOW" and len(out) >= 3:
                break
            o = next((o for o in r.get("options") or [] if "say" in o["do"] or "rival" in o["do"]), None) or next((o for o in r.get("options") or [] if "go" in o["do"]), None)
            if o:
                add(o["title"], f"for number {r['n']}: {r['title'][:90]}", **{k: v for k, v in o["do"].items() if k in ("say", "go", "rival")})
        if full and rows and not any(r["src"] == "wires" for r in rows) and rows[0]["score"] >= 35:
            add("Put a tripwire on number 1", "BUCS calls out when it gets worse", wire=rows[0]["id"])
        if len(changes) >= 4:
            add("Tell me what happened", "a summary of the TIME MACHINE", say="what happened overnight?")
        for label, why, do in (("What is coming in the next 24 hours?", "HORIZON: your agenda against the weather", {"say": "what is coming in the next 24 hours?"}), ("Brief me", "the SITUATION BRIEF, spoken", {"say": "brief me"}), ("Any disaster near me?", "asks every hazard feed", {"say": "any disaster near me?"}),
                               ("What needs my attention?", "SIDEKICK CORE reads every section", {"say": "what needs my attention?"}), ("Write down what my plan rests on", "TRIPWIRES", {"go": "tripwires"}), ("Look around", "SURROUNDINGS RADAR", {"go": "radar"})):
            add(label, why, **do)
        return out

    def mark(self, at: float | None = None) -> dict:
        """You have looked at the picture of `at`; what comes after it is new to you. Never backwards, never into the future."""
        now = self.now()
        self.seen = max(self.seen or 0, min(_n(at) or now, now))
        self._save()
        return {"ok": True, "seen": self.seen}

    # ── the AI ──
    def _ai_ready(self) -> dict:
        try:
            import proof
            e = proof.engine(self.state)
        except ImportError:
            return {"on": False, "here": False, "name": ""}
        return {"on": e["ready"], "here": e["here"], "name": e["name"]}

    @staticmethod
    def facts(view: dict, mine: bool) -> tuple[list[dict], int]:
        """Numbered facts for the AI. Without `mine` nothing in them says where you are or what you do."""
        out = []
        rows = [r for r in view["items"] if mine or not (r["private"] or r["own"] or r["km"] is not None and r["km"] <= AREA_KM)]      # what is near tells where you are, even without a name
        left = len(view["items"]) - len(rows)
        for r in rows[:12]:
            bits = [r["title"].rstrip("."), f"{r['sev_label'].lower()} severity"] + ([f"rank {r['score']} of 100"] if mine else [])
            if mine and r["km"] is not None and view["place"]:
                bits.append(f"{dist(r['km'])} {r['dir']} of {view['place']['name']}")
            bits += [r["detail"]] if r["detail"] and (mine or "your place" not in r["detail"]) else []
            bits += [f"{r['change']} since the last look"] if r["change"] else []
            bits += [f"confidence {r['conf'].lower()}"] if r["conf"] else []
            out.append({"text": ", ".join(bits), "source": r["via"] or r["src"], "sig": r["id"]})
        if view["dark"]:
            out.append({"text": f"Unknown because these sources are silent: {', '.join(view['dark'])}", "source": "TACTICAL ANALYSIS", "sig": ""})
        return out, left

    async def explain(self, mine: bool = False) -> dict:
        """The picture in the AI's words, each sentence checked against the line it names. The four columns never need it."""
        e = self._ai_ready()
        if not e["on"]:
            return {"ok": True, "ai": False, "note": "No AI is connected. The four columns are complete without one."}
        view = self.view(await self.fresh())
        facts, left = self.facts(view, mine or e["here"])
        note = f"{plain.many(left, 'line')} about your own day or your area stayed on this PC." if left else ""
        if not any(f["sig"] for f in facts):
            return {"ok": True, "ai": False, "note": f"{note} Nothing else is on the list. Tick the box to send them too, or read the columns." if left else "There is nothing to explain right now."}
        key = _h(e["name"], *(f["text"] for f in facts))
        hit = self.ai.get(key)
        if hit and self.now() - hit[0] < 600:
            return hit[1]
        if self._ai_busy:
            return {"ok": False, "error": "the AI is still writing the last answer"}
        self._ai_busy = True
        try:
            import proof
            r = await proof.answer(self.state, QUESTION, facts=[{"text": f["text"], "source": f["source"]} for f in facts], now=self.now)
        except Exception as x:
            return {"ok": False, "error": f"the AI gave no answer: {plain.why(x)}"}
        finally:
            self._ai_busy = False
        if not r.get("ok"):
            return {"ok": False, "error": r.get("error") or "the AI gave no answer"}
        ids = {f"S{i}": f["sig"] for i, f in enumerate(facts, 1)}
        num = {i["id"]: i["n"] for i in view["items"]}
        res = {"ok": True, "ai": True, "here": e["here"], "engine": e["name"], "note": note, "ts": self.now(), "limit": r.get("limit") or "",
               "lines": [{"text": x["text"], "refs": [{"id": ids[k], "n": num[ids[k]]} for k in x["ids"] if ids.get(k) in num]} for x in r["sentences"] if x["verdict"] == "sourced"][:8],
               "struck": [{"text": x["text"], "why": "; ".join(x["why"][:2])} for x in r["sentences"] if x["verdict"] == "struck"][:8]}
        self.ai = {key: (self.now(), res)}
        return res

    # ── words ──
    def say(self, view: dict, what: str = "all") -> str:
        """The spoken answer: short, with what is unknown."""
        dark = f" No answer from {_and([d.title() for d in view['dark']])}." if view["dark"] else ""
        top = view["items"]
        if what == "changed":
            c = view["changes"]
            when = f"since {hm(view['since_t'], view['generated'])}"
            if not c:
                return f"Nothing changed {when} in what the sources report." + dark
            return f"{plain.many(len(c), 'change')} {when}. " + " ".join(f"{x['word'].capitalize()}: {x['title'].rstrip('.')}" + (f", {x['how'].replace('→', 'to').lower()}" if x["how"] else "") + "." for x in c[:4]) + dark
        if what == "matters":
            if not top:
                return view["head"] + dark
            r = top[0]
            big = sorted((p for p in r["sum"] if p["pts"] > 0), key=lambda p: -p["pts"])[:3]
            return f"First: {r['title'].rstrip('.')}. {r['score']} of 100 points, because of {_and([p['why'] for p in big])}." + (f" Then: {top[1]['title'].rstrip('.')}." if len(top) > 1 else "") + dark
        if what == "options":
            if not top:
                return view["head"] + dark
            os_ = top[0]["options"]
            return f"For {top[0]['title'].rstrip('.')}: " + "; ".join(f"{('one', 'two', 'three')[i]}, {o['title'][0].lower() + o['title'][1:].rstrip('.')}" for i, o in enumerate(os_)) + ". You decide."
        if what == "moves":
            return "Next moves: " + "; ".join(m["label"].rstrip("?.") for m in view["moves"][:4]) + ". They are buttons in the section."
        return view["head"] + ((" First: " + "; ".join(r["title"].rstrip(".") for r in top[:3]) + ".") if top else "") + dark

    async def summary(self) -> str:
        return self.say(self.view(await self.fresh(60)))

    async def loop(self) -> None:
        """Keeps the record, so that "since you last looked" also knows what came and went meanwhile."""
        await asyncio.sleep(35)
        while True:
            try:
                if self.now() - self.looked < 300:
                    await self.warm()
                await self.fresh(LOOP_S - 5)
            except Exception as e:
                print(f"[tactical] {type(e).__name__}: {e}")
            await asyncio.sleep(LOOP_S)


def _and(xs: list[str]) -> str:
    return ", ".join(xs[:-1]) + " and " + xs[-1] if len(xs) > 1 else xs[0] if xs else ""


def get(state: dict) -> Tactical:
    if state.get("tactical") is None:
        state["tactical"] = Tactical(state)
    return state["tactical"]


# ═══ spoken orders ════════════════════════════════════════════════════════════
_LEAD = re.compile(r"^(?:(?:hey |ok )?(?:jarvis|bucs)[, ]+|please |can you |could you )+", re.I)
_ASKS = [
    ("changed", re.compile(r"^(?:what(?:'s| has| is)? (?:changed|new|different) since (?:i |my )?(?:last (?:looked|look|visit|time)|looked last|was (?:last )?here)|what did i miss since (?:i |my )?last (?:looked|look|time))$", re.I)),
    ("matters", re.compile(r"^(?:what matters (?:most|now|most now|right now|most right now)|what is the most important thing (?:right )?now)$", re.I)),
    ("options", re.compile(r"^(?:what are my )?tactical options(?: (?:now|right now|here))?$", re.I)),
    ("moves", re.compile(r"^(?:what(?:'s| is| are) (?:my|the) )?next tactical moves?$", re.I)),
    ("all", re.compile(r"^(?:(?:give me |run |do |show me )?(?:a |the |my )?tactical (?:analysis|picture|report|summary|overview|situation)|how is the tactical (?:situation|picture))$", re.I)),
]


async def intent(ctx: dict, text: str, low: str) -> dict | None:
    """"tactical analysis", "what changed since I last looked", "what matters most now", "what are my tactical options", "what is my next tactical move".
    Without the word tactical the last two belong to the talk with an agent ("my flight was cancelled", "what are my options?"). Reads only."""
    s = _LEAD.sub("", re.sub(r"\s+", " ", text.replace("’", "'")).strip(" .!?"))
    what = next((k for k, rx in _ASKS if rx.match(s)), None)
    if what is None:
        return None
    ui = [{"type": "dash-cmd", "target": "tactical"}]
    import rights
    full = rights.own(ctx)

    async def read(_p=None):
        e = get(ctx)
        return e.say(e.view(await e.fresh(), "look", full=full), what)
    return {"say": None, "slow": True, "run": read, "agent": "widow", "ui": ui, "action": {"name": "tactical.report"}, "intent": "tactical", "private": rights.OWN, "no_ai": full}


# ═══ routes ═══════════════════════════════════════════════════════════════════
class Seen(BaseModel):
    at: float | None = None


class Explain(BaseModel):
    mine: bool = False


def _full(ctx) -> bool:
    """The commander at this PC, or on a phone with full control. Others see the public part."""
    import rights
    return bool(ctx["commander"]()) and bool(rights.ORIGIN.get()[2])


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]
    no = lambda: JSONResponse({"ok": False, "error": "commander only"}, status_code=403)

    @r.get("/api/tactical")
    async def picture(since: str = "look"):
        e = get(st)
        fresh = e.now() - e.looked > 120
        e.looked = e.now()
        if fresh:
            asyncio.get_running_loop().create_task(e.warm())
        return e.view(await e.fresh(), since if since in SINCE else "look", _full(ctx))

    @r.get("/api/tactical/item/{iid:path}")
    async def item(iid: str):
        e = get(st)
        v = e.view(await e.fresh(), full=_full(ctx))
        it = next((i for i in v["items"] if i["id"] == iid), None)
        if it is None:
            return JSONResponse({"ok": False, "error": "it is no longer in the picture"}, status_code=404)
        return {"ok": True, "item": it, "related": [i for i in v["items"] if i["id"] in (it["rel"] or [])], "generated": v["generated"]}

    @r.get("/api/tactical/rivals")
    async def rival(case: str = "internet"):
        if not _full(ctx):
            return no()
        e = get(st)
        p = await e.fresh()
        return await asyncio.to_thread(rivals, st, p["sigs"], p["reads"], case[:200], e.now())

    @r.post("/api/tactical/seen")
    async def seen(b: Seen):
        return get(st).mark(b.at) if _full(ctx) else no()

    @r.post("/api/tactical/explain")
    async def explain(b: Explain):
        if not _full(ctx):
            return no()
        res = await get(st).explain(b.mine)
        if res.get("ai"):
            await ctx["audit"]("tactical.explain", ("own lines included" if b.mine else "public lines only") + (", on this PC" if res["here"] else ", cloud AI"))
        return res

    return r


async def start(ctx) -> None:
    await get(ctx["state"]).loop()
