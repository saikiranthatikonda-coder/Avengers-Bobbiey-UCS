"""MOVEMENT PATTERNS (v11): how things moved, what in it is a pattern, and how far a straight line would have been wrong.

  SKY         military aircraft of the world and, for the commander at this PC, aircraft around the radar's place: a replay of the kept positions (tracks.py)
  STORMS      the paths NASA EONET publishes, with speed and direction between the last positions
  SATELLITES  computed in the browser from published orbit elements (static/movement.js)
  SHIPS       Fintraffic / digitraffic.fi: the Baltic around Finland. There is no free source for the whole world, and the page says so
  MY CAMERA   which part of the picture moves at which hour. Off until the commander switches it on; nine numbers a minute, never a picture
  MY RHYTHM   how many minutes of each hour the computer was used. Off until the commander switches it on; no keys, no programs, no names

A pattern is a rule with its numbers beside it. "possible" stands where the same track can mean something else; "estimate" where a straight line is drawn on.
Every such line is checked against what then happened (`errors`), and the measured error is what the page draws around it.
Camera, rhythm, place and the sky around the owner: commander at this PC only, never in a prompt unless the question asks for them (`facts`).

  GET  /api/movement                      what is known now: sources, patterns, errors, requests left
  GET  /api/movement/tracks?src=mil&hours=3   positions for the replay        GET /api/movement/track?src=mil&k=…   one object with everything about it
  GET  /api/movement/storms · /ships · /private
  POST /api/movement/settings {"camera": true, "rhythm": false} · /camera {"z": [9 numbers], "s": 60} · /forget {"what": "rhythm"}
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import time
from pathlib import Path
from statistics import median

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import adsbgate
import nethttp
import plain
import rights
import tracks as store
from atomicio import atomic_write_text
from radar import KM_PER_NM, bearing, compass, hav_km

HERE = Path(__file__).resolve().parent
PRIVATE = HERE / ".update" / "movement_private.json"
STORM_FILE = HERE / ".update" / "movement_storms.json"
UA = "BUCS-Movement/1.0 (+local dashboard; read-only)"
EONET = "https://eonet.gsfc.nasa.gov/api/v3/events?status=all&days=60&category=severeStorms"      # https://eonet.gsfc.nasa.gov/docs/v3
SHIP_POS = "https://meri.digitraffic.fi/api/ais/v1/locations"                                        # https://www.digitraffic.fi/en/marine-traffic/
SHIP_WHO = "https://meri.digitraffic.fi/api/ais/v1/vessels"
STORM_TTL, SHIP_TTL, WHO_TTL = 3600, 60, 6 * 3600
SHIP_BOX = (58.5, 17.0, 66.0, 30.0)         # where 98 of 100 of its ships were on 30 December 2026 (827 ships, own look): south, west, north, east
GAPS = {"air": 180, "mil": 1500, "ship": 900}      # s · a longer silence cuts a track in two
RHYTHM_DAYS, CAMERA_DAYS = 30, 14
SECTORS = ["TOP LEFT", "TOP", "TOP RIGHT", "LEFT", "CENTRE", "RIGHT", "LOW LEFT", "LOW", "LOW RIGHT"]

# How far a straight line was wrong: horizon in s → the time between the two positions that counts for it
BINS = {"air": {30: (20, 45), 60: (45, 90), 120: (90, 150), 180: (150, 240), 300: (240, 360)}, "mil": {300: (240, 420), 600: (480, 780), 1200: (1080, 1320), 1800: (1620, 1980)}, "ship": {120: (90, 180), 300: (240, 420), 600: (480, 780)}}
ENOUGH = 30                                 # comparisons before an error of our own is shown
# first figures until BUCS has its own: one look of 9.5 minutes at the traffic around London on 30 December 2026, km for one half / nine of ten positions
PRIOR = {("high", 60): (0.10, 0.61), ("high", 120): (0.25, 1.84), ("high", 180): (0.79, 4.22), ("high", 300): (2.97, 12.8),
         ("low", 30): (0.16, 1.52), ("low", 60): (0.50, 3.27), ("low", 120): (1.64, 8.36), ("low", 300): (11.5, 38.2)}
BANDS = {"high": "above 25,000 ft", "mid": "12,000 to 25,000 ft", "low": "below 12,000 ft", "sea": "ships", "mil": "military, all heights"}


# ═══ geometry ═══
def turn(a: float, b: float) -> float:
    """From direction a to b the short way: +90 = to the right."""
    return (b - a + 540) % 360 - 180


def onward(lat: float, lon: float, brg: float, km: float) -> tuple[float, float]:
    d, b, p, m = km / 6371.0, math.radians(brg), math.radians(lat), math.radians(lon)
    q = math.asin(math.sin(p) * math.cos(d) + math.cos(p) * math.sin(d) * math.cos(b))
    o = m + math.atan2(math.sin(b) * math.sin(d) * math.cos(p), math.cos(d) - math.sin(p) * math.sin(q))
    return math.degrees(q), (math.degrees(o) + 540) % 360 - 180


def mean_dir(ds: list[float]) -> float:
    return math.degrees(math.atan2(sum(math.sin(math.radians(d)) for d in ds), sum(math.cos(math.radians(d)) for d in ds))) % 360


def km(a, b) -> float:
    return hav_km(a[1], a[2], b[1], b[2])


def lasted(m: float) -> str:
    m = round(m)
    return plain.many(m, "minute") if m < 60 else plain.many(m // 60, "hour") + (f" {m % 60} min" if m % 60 else "")


def pctl(v: list[float], p: float) -> float:
    v = sorted(v)
    i = p * (len(v) - 1)
    lo = int(i)
    return v[lo] + (v[min(lo + 1, len(v) - 1)] - v[lo]) * (i - lo)


def clean(pts: list, gap: float) -> list[list]:
    """Positions (ts, lat, lon, alt, gs kt, trk) → stretches without a hole. A jump no vehicle can make (1.5 times its own speed) is left out;
    two of them in a row begin a new stretch."""
    out, cur, odd = [], [], 0
    for p in sorted(pts, key=lambda p: p[0]):
        if not cur:
            cur = [p]
            continue
        q = cur[-1]
        dt = p[0] - q[0]
        if dt <= 0:
            continue
        if dt > gap:
            out.append(cur)
            cur, odd = [p], 0
            continue
        top = max((x for x in (p[4], q[4]) if x is not None), default=800)
        if km(q, p) / KM_PER_NM / (dt / 3600) > max(1.5 * top, 60) and km(q, p) > 0.6:
            odd += 1
            if odd > 1:
                out.append(cur)
                cur, odd = [p], 0
            continue
        cur.append(p)
        odd = 0
    return [s for s in out + [cur] if s]


def project(p, secs: float, least: float = 30.0):
    """Where a straight line leads in `secs`. None when speed or direction is unknown, or it hardly moves."""
    if p[4] is None or p[5] is None or p[4] < least:
        return None
    return onward(p[1], p[2], p[5], p[4] * KM_PER_NM * secs / 3600)


def band(src: str, alt) -> str | None:
    if src != "air":
        return "mil" if src == "mil" else "sea"
    return None if alt is None else "low" if alt < 12000 else "mid" if alt <= 25000 else "high"


def errors(src: str, found: list[dict], most: int = 40000) -> dict:
    """Every kept position asked: where would a straight line from here have led, and where was it then really? {(band, horizon): [km, …]}"""
    out, n, least = {}, 0, 0.5 if src == "ship" else 30.0
    for o in found:
        for seg in clean(o["pts"], GAPS[src]):
            for i, p in enumerate(seg):
                b = band(src, p[3])
                if b is None or p[4] is None or p[5] is None or p[4] < least:
                    continue
                j, m = i + 1, len(seg)
                for h, (lo, hi) in BINS[src].items():
                    while j < m and seg[j][0] - p[0] < lo:
                        j += 1
                    if j < m and seg[j][0] - p[0] < hi:
                        x = project(p, seg[j][0] - p[0], least)
                        out.setdefault((b, h), []).append(hav_km(*x, seg[j][1], seg[j][2]))
                        n += 1
                if n > most:
                    return out
    return out


def graded(src: str, err: dict) -> list[dict]:
    """The errors as the page shows them. Too few of our own: the first figures, marked as such, or how many are missing."""
    out = []
    for b in {"air": ("high", "mid", "low"), "mil": ("mil",), "ship": ("sea",)}[src]:
        for h in BINS[src]:
            v = err.get((b, h), [])
            if len(v) >= ENOUGH:
                out.append({"src": src, "band": b, "name": BANDS[b], "s": h, "n": len(v), "p50": round(pctl(v, .5), 2), "p90": round(pctl(v, .9), 2), "own": True})
            elif (b, h) in PRIOR and src == "air":
                out.append({"src": src, "band": b, "name": BANDS[b], "s": h, "n": len(v), "p50": PRIOR[b, h][0], "p90": PRIOR[b, h][1], "own": False})
            else:
                out.append({"src": src, "band": b, "name": BANDS[b], "s": h, "n": len(v), "p50": None, "p90": None, "own": False})
    return out


# ═══ patterns of one track ═══
def circling(seg: list) -> dict | None:
    """At least one and a half turns in 12 minutes without getting anywhere. Needs a position every 45 s: at 3 degrees a second a longer step hides which way it turned."""
    best = None
    for part in clean(seg, 45):
        d = [p[5] if p[5] is not None else None for p in part]
        if len(part) < 8 or any(x is None for x in d):
            continue
        h, way = [0.0], [0.0]
        for a, b, x, y in zip(d, d[1:], part, part[1:]):
            h.append(h[-1] + turn(a, b))
            way.append(way[-1] + km(x, y))
        i = 0
        for j in range(len(part)):
            while part[j][0] - part[i][0] > 720:
                i += 1
            w = h[i:j + 1]
            k = i + (w.index(min(w)) if h[j] - min(w) >= max(w) - h[j] else w.index(max(w)))
            t, path = h[j] - h[k], way[j] - way[k]
            if abs(t) >= 540 and path > 0.5 and km(part[k], part[j]) / path < 0.35 and (best is None or abs(t) >= abs(best["turn"])):
                best = {"turn": t, "from": k, "to": j, "part": part, "km": path, "net": km(part[k], part[j])}
    if not best:
        return None
    p = best["part"][best["from"]:best["to"] + 1]
    alts = [x[3] for x in p if x[3] is not None]
    legs = straight_legs(p)
    held = bool(alts) and min(alts) > 3000 and max(alts) - min(alts) < 1000 and any(
        min(a["s"], b["s"]) / max(a["s"], b["s"]) >= 0.6 and abs(abs(turn(a["dir"], b["dir"])) - 180) <= 35 for a, b in zip(legs, legs[1:]))
    return {"turns": round(abs(best["turn"]) / 360, 1), "side": "right" if best["turn"] > 0 else "left", "min": round((p[-1][0] - p[0][0]) / 60, 1), "km": round(best["km"], 1), "net_km": round(best["net"], 1),
            "alt": (min(alts), max(alts)) if alts else None, "holding": held, "ts": p[-1][0], "since": p[0][0], "lat": sum(x[1] for x in p) / len(p), "lon": turn(0, p[0][2] + sum(turn(p[0][2], x[2]) for x in p) / len(p)), "legs": len(legs)}


def straight_legs(p: list) -> list[dict]:
    """Stretches of 30 s and more with less than one degree a second of turn."""
    out, cur = [], []
    for a, b in zip(p, p[1:]):
        if abs(turn(a[5], b[5])) / (b[0] - a[0]) < 1:
            cur = cur or [a]
            cur.append(b)
        else:
            out.append(cur)
            cur = []
    return [{"s": c[-1][0] - c[0][0], "dir": mean_dir([x[5] for x in c])} for c in out + [cur] if c and c[-1][0] - c[0][0] >= 30]


def staying(seg: list, r_km: float, least_s: float) -> dict | None:
    """The last stretch of the track that stays within r_km of its own middle although it flew far enough to leave."""
    if len(seg) < 5 or seg[-1][0] - seg[0][0] < least_s:
        return None
    if len(seg) > 90:                          # an hour of radar positions: every 40 seconds is plenty for an area
        n = math.ceil(len(seg) / 90)
        seg = seg[len(seg) % n:-1:n] + seg[-1:]
    best = None
    for i in range(len(seg) - 5, -1, -1):
        p = seg[i:]
        la, lo = sum(x[1] for x in p) / len(p), p[-1][2] + sum((x[2] - p[-1][2] + 540) % 360 - 180 for x in p) / len(p)
        r = max(hav_km(la, lo, x[1], x[2]) for x in p)
        if r > r_km:
            break
        best = (i, la, lo, r)
    if not best:
        return None
    i, la, lo, r = best
    p = seg[i:]
    secs = p[-1][0] - p[0][0]
    flown = sum(((a[4] or 0) + (b[4] or 0)) / 2 * KM_PER_NM * (b[0] - a[0]) / 3600 for a, b in zip(p, p[1:]))
    net = km(p[0], p[-1])
    if secs < least_s or flown < max(50, 3 * r) or net / flown >= 0.3:
        return None
    return {"min": round(secs / 60), "r_km": round(max(r, 1), 1), "km": round(flown), "net_km": round(net, 1), "lat": la, "lon": (lo + 540) % 360 - 180, "ts": p[-1][0], "since": p[0][0], "n": len(p)}


def turned_back(seg: list) -> dict | None:
    """Flew one way, then at least 3 minutes the opposite way (150 degrees or more), and the way back to its first position gets shorter."""
    if len(seg) < 5 or any(p[5] is None for p in seg):
        return None
    end = len(seg) - 1
    a = end
    while a > 0 and abs(turn(seg[end][5], seg[a - 1][5])) <= 30:
        a -= 1
    if a == 0 or a == end or seg[end][0] - seg[a][0] < 180:
        return None
    now = mean_dir([p[5] for p in seg[a:]])
    b = a - 1
    while b > 0 and abs(abs(turn(now, seg[b][5])) - 180) > 30:      # back over the curve itself
        b -= 1
        if seg[a][0] - seg[b][0] > 1800:
            return None
    c = b
    while c > 0 and abs(turn(seg[b][5], seg[c - 1][5])) <= 30:
        c -= 1
    if seg[b][0] - seg[c][0] < 180:
        return None
    before = mean_dir([p[5] for p in seg[c:b + 1]])
    far, left = max(km(seg[c], p) for p in seg[c:]), km(seg[c], seg[end])
    if abs(turn(before, now)) < 150 or far < 15 or far - left < 10 or circling(seg):
        return None
    return {"before": round(before), "now": round(now), "min": round((seg[end][0] - seg[a][0]) / 60), "far_km": round(far), "left_km": round(left), "ts": seg[end][0], "since": seg[b][0], "lat": seg[b][1], "lon": seg[b][2]}


def slow_ship(seg: list) -> dict | None:
    """Two hours and more at less than 2 knots on average (Global Fishing Watch calls 2 knots loitering, 20 miles off the coast; the coast is not checked here)."""
    p = [x for x in seg if x[4] is not None]
    if len(p) < 6 or p[-1][0] - p[0][0] < 7200:
        return None
    kt = sum((a[4] + b[4]) / 2 * (b[0] - a[0]) for a, b in zip(p, p[1:])) / (p[-1][0] - p[0][0])
    return {"kt": round(kt, 1), "min": round((p[-1][0] - p[0][0]) / 60), "ts": p[-1][0], "since": p[0][0], "lat": p[-1][1], "lon": p[-1][2]} if kt < 2 else None


# ═══ more or fewer than usual ═══
def odd_one(x: float, others: list[float]) -> dict:
    """Modified z-score, 0.6745 (x - median) / MAD; beyond 3.5 counts as out of the ordinary (Iglewicz and Hoaglin,
    https://www.itl.nist.gov/div898/handbook/eda/section3/eda35h.htm). The MAD has a floor, or three equal days would make every fourth one odd."""
    m = median(others)
    mad = max(median([abs(o - m) for o in others]), 0.03 * m, 1.0)
    z = 0.6745 * (x - m) / mad
    return {"now": x, "median": m, "z": round(z, 1), "days": len(others), "odd": abs(z) > 3.5}


def usual(counts: list[tuple[float, float]], now: float) -> dict:
    """The last 60 minutes against the same 60 minutes of the days before. Three such days are needed."""
    hour = lambda d: [n for t, n in counts if now - 3600 - d * 86400 < t <= now - d * 86400]      # noqa: E731
    x, others = hour(0), [median(v) for v in (hour(d) for d in range(1, 8)) if v]
    if not x or len(others) < 3:
        return {"now": median(x) if x else None, "days": len(others), "learning": True, "need": 3, "odd": False}
    return {**odd_one(median(x), others), "learning": False}


def by_hour(counts: list[tuple[float, float]], now: float) -> list[dict]:
    """The last 24 hours beside what the same hours were on the days before."""
    slot: dict[int, list] = {}
    for t, n in counts:
        slot.setdefault(int((now - t) // 3600), []).append(n)
    out = []
    for i in range(23, -1, -1):
        old = [median(slot[i + 24 * d]) for d in range(1, 8) if i + 24 * d in slot]
        out.append({"t": now - (i + 1) * 3600, "n": median(slot[i]) if i in slot else None, "median": median(old) if len(old) >= 3 else None, "days": len(old)})
    return out


# ═══ storms ═══
def parse_storms(payload: dict) -> list[dict]:
    import disaster
    out = []
    for e in (payload or {}).get("events") or []:
        pts = []
        for g in (e.get("geometry") or []) if isinstance(e, dict) else []:
            if not isinstance(g, dict):
                continue
            c, ts = g.get("coordinates"), disaster._iso_ts(g.get("date"))
            ll = disaster._valid_ll(c[1], c[0]) if g.get("type") == "Point" and isinstance(c, list) and len(c) >= 2 else None
            if ll and ts:
                kt = g.get("magnitudeValue") if str(g.get("magnitudeUnit") or "").lower() in ("kts", "kt") else None
                pts.append((ts, round(ll[0], 3), round(ll[1], 3), kt if isinstance(kt, (int, float)) else None))
        pts.sort(key=lambda p: (p[0], p[3] is None))            # of two positions at one time the one with a wind stays
        pts = [p for i, p in enumerate(pts) if i == 0 or p[0] > pts[i - 1][0]]
        if pts:
            src = next((s for s in e.get("sources") or [] if isinstance(s, dict) and disaster._url(s.get("url"))), {})
            out.append({"id": str(e.get("id"))[:40], "name": disaster._txt(e.get("title"), 80), "closed": disaster._iso_ts(e.get("closed")) if e.get("closed") else None, "pts": pts,
                        "by": disaster._txt(src.get("id"), 20) or "NASA EONET", "url": disaster._url(src.get("url")) or disaster._url(e.get("link"))})
    return sorted(out, key=lambda s: (s["closed"] is not None, -s["pts"][-1][0]))


def legs(pts: list) -> list[dict]:
    return [{"t": b[0], "h": (b[0] - a[0]) / 3600, "km": km(a, b), "kmh": km(a, b) / ((b[0] - a[0]) / 3600), "dir": bearing(a[1], a[2], b[1], b[2])} for a, b in zip(pts, pts[1:]) if b[0] > a[0]]


def storm_errors(storms: list[dict]) -> list[dict]:
    """Each storm asked at each position: if it had gone on as between the last two, how far off would that have been 6, 12 and 24 hours later?"""
    err: dict[int, list] = {6: [], 12: [], 24: []}
    for s in storms:
        p = s["pts"]
        for i in range(1, len(p)):
            h0 = (p[i][0] - p[i - 1][0]) / 3600
            if not 3 <= h0 <= 12:
                continue
            brg, v = bearing(p[i - 1][1], p[i - 1][2], p[i][1], p[i][2]), km(p[i - 1], p[i]) / h0
            for q in p[i + 1:]:
                dh = (q[0] - p[i][0]) / 3600
                if dh > 25:
                    break
                for h in err:
                    if abs(dh - h) <= 1:
                        err[h].append(hav_km(*onward(p[i][1], p[i][2], brg, v * dh), q[1], q[2]))
    return [{"h": h, "n": len(v), "p50": round(pctl(v, .5)) if len(v) >= 10 else None, "p90": round(pctl(v, .9)) if len(v) >= 10 else None} for h, v in err.items()]


def storm_facts(s: dict, now: float, err: list[dict]) -> dict:
    """What the last positions say, and the straight line onward while it is still followed."""
    p, L = s["pts"], legs(s["pts"])
    out = {**{k: s[k] for k in ("id", "name", "closed", "by", "url")}, "pts": p, "at": p[-1][0], "kt": p[-1][3], "top_kt": max((x[3] for x in p if x[3] is not None), default=None), "path_km": round(sum(x["km"] for x in L)),
           "active": s["closed"] is None and now - p[-1][0] < 36 * 3600, "kmh": None, "dir": None, "to": None, "found": [], "ahead": []}
    if not L:
        return out
    a = L[-1]
    out.update(kmh=round(a["kmh"]), dir=round(a["dir"]), to=compass(a["dir"]))
    say = out["found"].append
    if len(L) > 1:
        b = L[-2]
        t = turn(b["dir"], a["dir"])
        if abs(t) >= 30 and min(a["kmh"], b["kmh"]) >= 5:
            say({"kind": "turned", "title": "TURNED", "text": f"{s['name']} turned {'right' if t > 0 else 'left'} by {abs(t):.0f} degrees: before {compass(b['dir'])}, now {compass(a['dir'])}.", "numbers": [["before", f"{b['dir']:.0f}°"], ["now", f"{a['dir']:.0f}°"], ["speed", f"{a['kmh']:.0f} km/h"]]})
        if max(a["kmh"], b["kmh"]) >= 1.5 * min(a["kmh"], b["kmh"]) and abs(a["kmh"] - b["kmh"]) >= 8:
            up = a["kmh"] > b["kmh"]
            say({"kind": "faster" if up else "slower", "title": "FASTER" if up else "SLOWER", "text": f"{s['name']} moves {'faster' if up else 'more slowly'}: {b['kmh']:.0f} km/h before, {a['kmh']:.0f} km/h now.", "numbers": [["before", f"{b['kmh']:.0f} km/h"], ["now", f"{a['kmh']:.0f} km/h"]]})
    day = [x for x in p if x[3] is not None and 0 < (p[-1][0] - x[0]) <= 24 * 3600]
    if p[-1][3] is not None and day:
        low = min(day, key=lambda x: x[3])
        gain, h = p[-1][3] - low[3], (p[-1][0] - low[0]) / 3600
        if gain >= 30:                       # "at least 30 kt in a 24-h period": https://www.nhc.noaa.gov/aboutgloss.shtml
            say({"kind": "stronger", "title": "STRONGER FAST", "text": f"{s['name']} gained {gain:.0f} knots of wind in {h:.0f} hours. From 30 knots in a day on, the US hurricane centre calls that rapid intensification.", "numbers": [["before", f"{low[3]:.0f} kt"], ["now", f"{p[-1][3]:.0f} kt"], ["within", f"{h:.0f} h"]]})
    if out["active"] and L[-1]["h"] <= 12:
        by = {e["h"]: e for e in err}
        for h in (6, 12, 24):
            la, lo = onward(p[-1][1], p[-1][2], a["dir"], a["kmh"] * h)
            out["ahead"].append({"h": h, "lat": round(la, 2), "lon": round(lo, 2), "t": p[-1][0] + h * 3600, "p50": (by.get(h) or {}).get("p50"), "p90": (by.get(h) or {}).get("p90"), "n": (by.get(h) or {}).get("n", 0)})
    return out


# ═══ ships ═══
SHIP_KIND = {3: "special craft", 4: "fast craft", 5: "tug, pilot or rescue", 6: "passenger ship", 7: "cargo ship", 8: "tanker", 9: "other ship"}
NAV = {0: "under way", 1: "at anchor", 2: "not under command", 3: "restricted", 4: "deep in the water", 5: "moored", 6: "aground", 7: "fishing", 8: "under sail"}      # https://gpsd.gitlab.io/gpsd/AIVDM.html, table 7


TOO_FAST = 45                                       # knots · the fastest ferries sail about 40; what reports more has a wrong position or a wrong speed


def parse_ships(pos: dict, who: list, now: float) -> tuple[list[dict], int]:
    """Working ships heard in the last 30 minutes. Sailing and pleasure boats (types 36 and 37) and boats of unknown type are left out: those are people's own."""
    names = {v.get("mmsi"): v for v in who or [] if isinstance(v, dict)}
    out, left = [], 0
    for f in (pos or {}).get("features") or []:
        q, c = f.get("properties") or {}, (f.get("geometry") or {}).get("coordinates") or []
        ts = (q.get("timestampExternal") or 0) / 1000
        if len(c) < 2 or not (now - 1800 < ts <= now + 120) or not (abs(c[1]) <= 90 and abs(c[0]) <= 180):
            continue
        v = names.get(f.get("mmsi")) or {}
        t = v.get("shipType") or 0
        if t in (36, 37) or t < 30:
            left += 1
            continue
        sog, cog = q.get("sog"), q.get("cog")
        out.append({"k": str(f.get("mmsi")), "label": re.sub(r"\s+", " ", str(v.get("name") or f.get("mmsi"))).strip()[:40], "type": "fishing boat" if t == 30 else SHIP_KIND.get(t // 10, "other ship"), "lat": c[1], "lon": c[0], "ts": ts, "alt": None,
                    "gs": sog if isinstance(sog, (int, float)) and sog <= TOO_FAST else None, "odd": isinstance(sog, (int, float)) and TOO_FAST < sog < 102, "trk": cog if isinstance(cog, (int, float)) and cog < 360 else None, "nav": NAV.get(q.get("navStat"), "not said"), "to": re.sub(r"[^\w .,/>-]", "", str(v.get("destination") or ""))[:30].strip()})
    return out, left


def covered(place: dict | None) -> bool | None:
    if not place:
        return None
    s, w, n, e = SHIP_BOX
    return s <= place["lat"] <= n and w <= place["lon"] <= e


# ═══ the owner's own patterns ═══
def rhythm(days: dict, today: str, hour: int) -> dict:
    """days: {"2026-12-30": {"a": [24 minutes used], "r": [24 minutes BUCS was looking]}}. Nothing is said before three full days."""
    full = {d: v for d, v in days.items() if d != today and sum(v["r"]) >= 60 and sum(v["a"]) > 0}
    t = days.get(today) or {"a": [0] * 24, "r": [0] * 24}
    out = {"today_min": sum(t["a"]), "days": len(full), "learning": len(full) < 3, "need": 3}
    if out["learning"]:
        return out
    v = [full[d]["a"] for d in sorted(full)]
    first, last = [next(h for h in range(24) if x[h]) for x in v], [max(h for h in range(24) if x[h]) for x in v]
    mid = [median([x[h] for x in v]) for h in range(24)]
    totals = [sum(x) for x in v]
    miss = [abs(median(totals[:i]) - totals[i]) for i in range(3, len(totals))]      # what the median of the days before would have said, against what the day was
    return {**out, "hours": [round(m) for m in mid], "usual_min": round(median(totals)), "usual_by_now": round(median([sum(x[:hour]) for x in v])), "today_by_now": sum(t["a"][:hour]), "until": hour,
            "first": round(median(first)), "last": round(median(last)), "busiest": max(range(24), key=lambda h: mid[h]), "error_min": round(median(miss)) if len(miss) >= 3 else None, "error_n": len(miss)}


def camera(days: dict, today: str) -> dict:
    """days: {"2026-12-30": {"14": {"z": [9 sums], "s": seconds watched}}} → movement per watched minute for each hour and sector."""
    hours = []
    for h in range(24):
        cells = [d[str(h)] for d in days.values() if str(h) in d]
        s = sum(c["s"] for c in cells)
        hours.append({"h": h, "min": round(s / 60), "days": len(cells), "z": [round(sum(c["z"][i] for c in cells) / (s / 60), 1) if s else 0 for i in range(9)]})
    seen = [x for x in hours if x["min"] >= 5]
    out = {"hours": hours, "days": len(days), "min": sum(x["min"] for x in hours), "learning": len(seen) == 0, "found": []}
    if not seen or not any(sum(x["z"]) for x in seen):
        return out
    top = max(seen, key=lambda x: sum(x["z"]))
    i = max(range(9), key=lambda i: top["z"][i])
    out.update(top_hour=top["h"], top_sector=SECTORS[i], top_part=round(100 * top["z"][i] / sum(top["z"])))
    for h, c in (days.get(today) or {}).items():
        old = [sum(d[h]["z"]) / (d[h]["s"] / 60) for k, d in days.items() if k != today and h in d and d[h]["s"] >= 300]
        if len(old) >= 3 and c["s"] >= 300:
            o = odd_one(sum(c["z"]) / (c["s"] / 60), old)
            if o["odd"]:
                out["found"].append({"h": int(h), "more": o["z"] > 0, "now": round(o["now"], 1), "median": round(o["median"], 1), "days": o["days"]})
    return out


# ═══ the engine ═══
class Movement:
    def __init__(self, state: dict | None = None, private: Path | None = PRIVATE, storm_file: Path | None = STORM_FILE, now=time.time, fetch=None, idle=None):
        self.state = state if state is not None else {}
        self.now, self._fetch, self.idle = now, fetch, idle
        self.private, self.storm_file = private, storm_file
        self.mine = {"on": {"camera": False, "rhythm": False}, "camera": {}, "rhythm": {}, "since": {}}
        self.storm_raw: dict = {"t": 0.0, "tried": 0.0, "list": [], "error": None}
        self.ship_raw: dict = {"t": 0.0, "tried": 0.0, "rows": [], "error": None}
        self.who: dict = {"t": 0.0, "list": []}
        self._kept: dict = {}
        self._run: dict = {}
        self._camera_at = self._saved = 0.0
        self.no_idle = False
        self._load()

    # ── files ──
    def _load(self) -> None:
        for path, use in ((self.private, self._take_private), (self.storm_file, self._take_storms)):
            try:
                d = json.loads(path.read_text(encoding="utf-8")) if path else None
                if isinstance(d, dict):
                    use(d)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass

    def _take_private(self, d: dict) -> None:
        for k in ("camera", "rhythm"):
            self.mine["on"][k] = (d.get("on") or {}).get(k) is True
        self.mine["since"] = {k: v for k, v in (d.get("since") or {}).items() if isinstance(v, (int, float))}
        nums = lambda v, n: isinstance(v, list) and len(v) == n and all(isinstance(x, (int, float)) for x in v)      # noqa: E731
        self.mine["rhythm"] = {k: {"a": v["a"], "r": v["r"]} for k, v in (d.get("rhythm") or {}).items() if nums(v.get("a"), 24) and nums(v.get("r"), 24)}
        self.mine["camera"] = {k: {h: {"z": c["z"], "s": c["s"]} for h, c in v.items() if nums(c.get("z"), 9) and c.get("s", 0) > 0} for k, v in (d.get("camera") or {}).items()}

    def _take_storms(self, d: dict) -> None:
        self.storm_raw.update(t=float(d["t"]), list=[{**s, "pts": [tuple(p) for p in s["pts"]]} for s in d["list"]])

    async def save(self) -> None:
        if self.private is None:
            return
        text = json.dumps(self.mine)

        def work():
            self.private.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.private, text)
        self._saved = self.now()
        await asyncio.to_thread(work)

    # ── one computation for everybody who asks; an old answer is given while the new one is made ──
    async def cached(self, key: str, ttl: float, make):
        hit = self._kept.get(key)
        if hit and self.now() - hit[0] < ttl:
            return hit[1]
        t = self._run.get(key)
        if t is None:
            async def go():
                try:
                    v = await make()
                    self._kept[key] = (self.now(), v)
                    return v
                finally:
                    self._run.pop(key, None)
            t = self._run[key] = asyncio.get_running_loop().create_task(go())
            t.add_done_callback(lambda t: t.cancelled() or t.exception())
        return hit[1] if hit and self.now() - hit[0] < 5 * ttl + 60 else await asyncio.shield(t)      # hours later nobody wants the old one

    async def _get(self, url: str, headers: dict | None = None):
        if self._fetch:
            return await self._fetch(url)
        import httpx
        async with httpx.AsyncClient(timeout=25.0, headers={"User-Agent": UA, **(headers or {})}) as c:
            r = await c.get(url)
            try:                                  # EONET sends its JSON under another name
                return r.status_code, r.json()
            except ValueError:
                return r.status_code, None

    # ── storms ──
    async def storms(self) -> dict:
        async def make():
            r, t = self.storm_raw, self.now()
            if t - r["t"] > STORM_TTL and t - r["tried"] > 600:
                r["tried"] = t
                try:
                    code, d = await self._get(EONET)
                    if code != 200 or not isinstance(d, dict):
                        raise RuntimeError(f"HTTP {code}")
                    r.update(t=t, list=parse_storms(d), error=None)
                    if self.storm_file:
                        text = json.dumps({"t": t, "list": r["list"]})
                        await asyncio.to_thread(lambda: (self.storm_file.parent.mkdir(parents=True, exist_ok=True), atomic_write_text(self.storm_file, text)))
                except Exception as e:
                    r["error"] = plain.why(e)
            return await self._storm_list(r["error"])
        return await self.cached("storms", 120, make)

    async def _storm_list(self, error: str | None) -> dict:
        r, t = self.storm_raw, self.now()
        err = await asyncio.to_thread(storm_errors, r["list"])
        rows = [storm_facts(s, t, err) for s in r["list"]]
        return {"known": bool(r["t"]), "fetched_at": r["t"] or None, "error": error, "storms": rows, "errors": err, "active": sum(s["active"] for s in rows), "days": 60,
                "source": "NASA EONET (positions from JTWC, NOAA and others)", "url": "https://eonet.gsfc.nasa.gov/",
                "note": "The line onward only continues the last two positions. It is an estimate, not a forecast: the official warning of the weather service counts."}

    async def known_storms(self) -> dict:
        """For the STORMS tab: the kept list with its time after three seconds, or the first answer whenever it comes."""
        return await self._storms_soon(3) if self.storm_raw["t"] else await self.storms()

    # ── ships ──
    async def ships(self) -> dict:
        async def make():
            r, t, head = self.ship_raw, self.now(), {"Digitraffic-User": "BUCS"}
            if t - r["tried"] >= SHIP_TTL - 1:
                r["tried"] = t
                try:
                    if t - self.who["t"] > WHO_TTL:
                        code, d = await self._get(SHIP_WHO, head)
                        if code != 200 or not isinstance(d, list):
                            raise RuntimeError(f"HTTP {code}")
                        self.who.update(t=t, list=d)
                    code, d = await self._get(SHIP_POS, head)
                    if code != 200 or not isinstance(d, dict):
                        raise RuntimeError(f"HTTP {code}")
                    rows, left = await asyncio.to_thread(parse_ships, d, self.who["list"], t)
                    r.update(t=t, rows=rows, left=left, error=None)
                    keep = self.state.get("tracks")
                    if keep is not None:
                        keep.push("ship", rows)
                except Exception as e:
                    r["error"] = plain.why(e)
            old = t - r["t"] > 1800
            return {"known": bool(r["t"]) and not old, "fetched_at": r["t"] or None, "error": r["error"], "rows": [] if old else [{**{k: s[k] for k in ("k", "label", "type", "nav", "to")}, "lat": round(s["lat"], 4), "lon": round(s["lon"], 4), "ts": round(s["ts"]), "kt": s["gs"], "odd": s["odd"], "dir": s["trk"]} for s in r["rows"]],
                    "left_out": r.get("left", 0), "box": SHIP_BOX, "source": "Fintraffic / digitraffic.fi, license CC 4.0 BY", "url": "https://www.digitraffic.fi/en/marine-traffic/",
                    "note": "Covers the northern Baltic around Finland. No free source covers all seas. Sailing and pleasure boats are left out."}
        return await self.cached("ships", SHIP_TTL, make)

    # ── what the kept tracks say ──
    def _of_track(self, src: str, o: dict, now: float) -> list[dict]:
        out, segs = [], clean(o["pts"], GAPS[src])
        seg = segs[-1] if segs else []
        if not seg or now - seg[-1][0] > max(900, GAPS[src]):
            return []
        who = "A light aircraft" if o["light"] else f"{o['label']}{' (' + o['type'] + ')' if o['type'] else ''}"
        add = lambda kind, title, text, sure, numbers, r: out.append({"id": f"{src}:{o['k']}:{kind}", "view": "ships" if src == "ship" else "sky", "src": src, "k": o["k"], "kind": kind, "title": title, "text": text, "sure": sure,      # noqa: E731
                                                                     "numbers": numbers, "lat": round(r["lat"], 3), "lon": round(r["lon"], 3), "r_km": r.get("r_km"), "ts": r["ts"], "since": r["since"]})
        if src == "ship":
            r = slow_ship(seg)
            nav = next((s["nav"] for s in self.ship_raw["rows"] if s["k"] == o["k"]), None)
            if r and nav is not None and nav not in ("moored", "at anchor", "aground", "fishing"):
                add("slow", "POSSIBLE DRIFTING", f"{who} moved at {r['kt']} knots on average for {lasted(r['min'])} and does not report an anchor or a berth. How far the coast is was not checked.", "possible", [["average", f"{r['kt']} kt"], ["for", f"{r['min']} min"], ["reports", nav or "nothing"]], r)
            return out
        r = circling(seg)
        if r and now - r["ts"] < 900:
            hold = r["holding"]
            alt = "unknown" if not r["alt"] else f"{r['alt'][0]:,.0f} ft" if r["alt"][0] == r["alt"][1] else f"{r['alt'][0]:,.0f} to {r['alt'][1]:,.0f} ft"
            add("holding" if hold else "circling", "POSSIBLE HOLDING" if hold else "CIRCLING", f"{who} made {r['turns']} turns to the {r['side']} in {r['min']:.0f} minutes" + (", with straight legs at one height. That looks like a holding pattern, but nothing in the data says so." if hold else " and stayed in one place."),
                "possible" if hold else "measured", [["turns", f"{r['turns']} {r['side']}"], ["in", f"{r['min']:.0f} min"], ["flown", f"{r['km']:.0f} km"], ["height", alt]], r)
        else:
            r = staying(seg, *((150, 2700) if src == "mil" else (40, 900)))
            if r and now - r["ts"] < max(900, GAPS[src]):
                add("orbit", "POSSIBLE ORBIT", f"{who} has stayed within {r['r_km']:.0f} km for {lasted(r['min'])}.", "possible", [["flown", f"about {round(r['km'], -1):,} km"], ["start to end", f"{r['net_km']:.0f} km"], ["positions", str(r["n"])]], r)
            else:
                r = turned_back(seg)
                if r:
                    add("back", "POSSIBLE TURN BACK", f"{who} flew {compass(r['before'])}, now flies {compass(r['now'])} for {lasted(r['min'])}. It was {r['far_km']} km away from where BUCS first heard it, now {r['left_km']} km. Why is not known.", "possible", [["before", f"{r['before']}°"], ["now", f"{r['now']}°"], ["farthest", f"{r['far_km']} km"], ["now away", f"{r['left_km']} km"]], r)
        return out

    def _find(self) -> dict:
        """In a thread: all patterns of the sky and the sea, the errors of the straight line, the numbers by hour."""
        t, keep = self.now(), self.state.get("tracks")
        out = {"found": [], "near": [], "errors": [], "t": t, "sources": {}}
        if keep is None:
            return out
        for src, hours, most in (("mil", 6, 900), ("air", 1, 400), ("ship", 6, 900)):
            tr = keep.read(src, t - hours * 3600, t, most)
            hits = [p for o in tr for p in self._of_track(src, o, t)]
            hits.sort(key=lambda p: ({"holding": 0, "circling": 0, "back": 1, "orbit": 2}.get(p["kind"], 3), -p["ts"]))
            out["near" if src == "air" else "found"] += hits[:40]
            gaps = [b[0] - a[0] for o in tr for a, b in zip(o["pts"], o["pts"][1:])]
            out["sources"][src] = {"objects": len(tr), "every_s": round(median(gaps)) if gaps else None, "last": max((o["pts"][-1][0] for o in tr), default=None)}
        c = keep.counts("mil")
        out["hours"], out["usual"] = by_hour(c, t), usual(c, t)
        for a in ["", *keep.areas("mil")]:
            u = out["usual"] if not a else usual(keep.counts("mil", a), t)
            if u["odd"]:
                more = u["z"] > 0
                out["found"].insert(0, {"id": f"count:{a}", "view": "sky", "src": "mil", "k": None, "kind": "more" if more else "fewer", "title": ("MORE" if more else "FEWER") + " THAN USUAL", "sure": "measured", "lat": None, "lon": None, "r_km": None, "ts": t, "since": t - 3600,
                                        "text": f"{u['now']:.0f} military aircraft {'in the region ' + a if a else 'worldwide'} show themselves now; at this hour the median of the last {u['days']} days is {u['median']:.0f}. Many never transmit, so this counts transmitters, not flights.", "numbers": [["now", f"{u['now']:.0f}"], ["median", f"{u['median']:.0f}"], ["score", str(u["z"])], ["days", str(u["days"])]]})
        return out

    def _slow(self) -> dict:
        """In a thread, rarely: what needs all kept days."""
        t, keep = self.now(), self.state.get("tracks")
        if keep is None:
            return {"errors": [], "ways": {"air": [], "mil": []}, "store": None}
        err = [g for src, hours in (("air", 72), ("mil", 48), ("ship", 24)) for g in graded(src, errors(src, keep.read(src, t - hours * 3600, t, 1500)))]
        return {"errors": err, "ways": {"air": keep.ways("air", 0.25), "mil": keep.ways("mil", 1.0)}, "store": keep.stats()}

    async def found(self) -> dict:
        return await self.cached("found", 45, lambda: asyncio.to_thread(self._find))

    async def slow(self) -> dict:
        return await self.cached("slow", 900, lambda: asyncio.to_thread(self._slow))

    async def _storms_soon(self, wait: float) -> dict:
        """EONET may take 25 s to say nothing. Nobody waits for that: they get the kept list with its time, and the answer at the next question."""
        t = asyncio.ensure_future(self.storms())
        await asyncio.wait([t], timeout=wait)
        return t.result() if t.done() and not t.exception() else await self._storm_list("NASA EONET is still being asked")

    def place(self) -> dict | None:
        try:
            import travel
            p = travel.dashboard_location(self.state)
        except Exception:
            p = None
        return {"lat": round(p["lat"], 2), "lon": round(p["lon"], 2), "name": p.get("name") or ""} if p else None

    async def snapshot(self, mine: bool) -> dict:
        f, s, st = await self.found(), await self.slow(), await self._storms_soon(3)
        gate, osi, here = adsbgate.of(self.state).snapshot(), self.state.get("osint"), self.place() if mine else None
        mil = getattr(osi, "mil", None) or {}
        storm = [{"id": f"storm:{x['id']}:{p['kind']}", "view": "storms", "src": "storm", "k": x["id"], "sure": "measured", "lat": x["pts"][-1][1], "lon": x["pts"][-1][2], "r_km": None, "ts": x["at"], "since": x["at"], **p} for x in st["storms"] if x["active"] for p in x["found"]]
        store_ = s["store"]
        if store_ and not mine:
            store_ = {**store_, "by": {k: v for k, v in store_["by"].items() if k != "air"}}
        return {"generated": self.now(), "mine": mine, "place": here, "gate": gate, "patterns": (f["near"] if mine else []) + storm + f["found"], "errors": [e for e in s["errors"] if mine or e["src"] != "air"], "storm_errors": st["errors"],
                "ways": {"mil": s["ways"]["mil"], "air": s["ways"]["air"] if mine else []}, "hours": f.get("hours") or [], "usual": f.get("usual"), "sources": {k: v for k, v in f["sources"].items() if mine or k != "air"}, "store": store_,
                "mil": {"status": mil.get("status") or "off", "fetched_at": mil.get("fetched_at"), "airborne": mil.get("airborne"), "error": mil.get("error")}, "storms": {"active": st["active"], "known": st["known"], "fetched_at": st["fetched_at"], "error": st["error"]},
                "ships_cover": covered(here), "on": self.mine["on"] if mine else None, "computed_at": f["t"], "prior": "one look of 9.5 minutes at the traffic around London, 30 December 2026",
                "source": "adsb.lol (ADS-B, ODbL 1.0), NASA EONET, Fintraffic / digitraffic.fi (CC 4.0 BY)"}

    def _tracks(self, src: str, hours: float, k: str | None = None) -> dict:
        t, keep = self.now(), self.state.get("tracks")
        tr = keep.read(src, t - hours * 3600, t, 700, k) if keep is not None else []
        total = sum(len(o["pts"]) for o in tr)
        step, objs = 1 if k else max(1, math.ceil(total / 14000)), []
        for o in tr:
            segs = [[p for i, p in enumerate(s) if i % step == 0 or i == len(s) - 1] for s in clean(o["pts"], GAPS[src])]
            objs.append({"k": o["k"], "l": "LIGHT AIRCRAFT" if o["light"] else o["label"], "t": o["type"], "p": [[[p[0], round(p[1], 4), round(p[2], 4), *p[3:]] for p in s] for s in segs]})
        return {"src": src, "t0": t - hours * 3600, "t1": t, "gap": GAPS[src], "objs": objs, "positions": total, "every": step, "source": "Fintraffic / digitraffic.fi, license CC 4.0 BY" if src == "ship" else "adsb.lol, ODbL 1.0"}

    async def tracks(self, src: str, hours: float) -> dict:
        return await self.cached(f"tracks:{src}:{hours:g}", 20, lambda: asyncio.to_thread(self._tracks, src, hours))

    # ── camera and rhythm ──
    def _day(self) -> tuple[str, int]:
        x = time.localtime(self.now())
        return time.strftime("%Y-%m-%d", x), x.tm_hour

    def _only(self, what: str, days: int) -> None:
        d = self.mine[what]
        for k in sorted(d)[:-days]:
            del d[k]

    async def switch(self, body: dict) -> dict:
        for k in ("camera", "rhythm"):
            if isinstance(body.get(k), bool) and body[k] != self.mine["on"][k]:
                self.mine["on"][k] = body[k]
                if body[k]:
                    self.mine["since"][k] = self.now()
        await self.save()
        return self.mine["on"]

    async def saw(self, z, s) -> str | None:
        """Nine numbers for about a minute from the page that has the camera. Returns why not."""
        if not self.mine["on"]["camera"]:
            return "MY CAMERA is off."
        num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)      # noqa: E731
        if not (isinstance(z, list) and len(z) == 9 and all(num(x) and 0 <= x <= 1e6 for x in z) and num(s) and 5 <= s <= 180):
            return "These numbers cannot be used."
        if self.now() - self._camera_at < 20:
            return "Another page with the camera has just reported."
        self._camera_at = self.now()
        day, h = self._day()
        c = self.mine["camera"].setdefault(day, {}).setdefault(str(h), {"z": [0.0] * 9, "s": 0})
        c["z"], c["s"] = [round(a + b, 1) for a, b in zip(c["z"], z)], round(c["s"] + s)
        self._only("camera", CAMERA_DAYS)
        await self.save()
        return None

    async def minute(self) -> None:
        """Once a minute while MY RHYTHM is on: was the computer used in this minute?"""
        if not self.mine["on"]["rhythm"]:
            return
        used = await asyncio.to_thread(self.idle or _idle)
        if used is None:                      # this system doesn't say it: the camera's "active", when it runs
            p = (getattr(self.state.get("insights"), "presence", None) or {}).get("state")
            used = p == "active" if p in ("active", "idle", "away") else None
        self.no_idle = used is None
        if used is None:
            return
        day, h = self._day()
        d = self.mine["rhythm"].setdefault(day, {"a": [0] * 24, "r": [0] * 24})
        d["r"][h] = min(60, d["r"][h] + 1)
        d["a"][h] = min(60, d["a"][h] + bool(used))
        self._only("rhythm", RHYTHM_DAYS)
        if self.now() - self._saved >= 300:
            await self.save()

    def own(self) -> dict:
        day, h = self._day()
        return {"generated": self.now(), "today": day, "hour": h, "on": self.mine["on"], "since": self.mine["since"], "sectors": SECTORS, "keep": {"camera": CAMERA_DAYS, "rhythm": RHYTHM_DAYS}, "no_idle": self.no_idle,
                "camera": camera(self.mine["camera"], day), "rhythm": {**rhythm(self.mine["rhythm"], day, h), "grid": [{"d": d, **self.mine["rhythm"][d]} for d in sorted(self.mine["rhythm"])]},
                "source": "counted on this PC, kept only in this PC's own file"}

    async def forget(self, what: str) -> bool:
        keep = self.state.get("tracks")
        if what in ("camera", "rhythm"):
            self.mine[what], self.mine["since"] = {}, {k: v for k, v in self.mine["since"].items() if k != what}
            await self.save()
        elif what in ("air", "mil", "ship", "tracks") and keep is not None:
            await keep.settled()
            await asyncio.to_thread(keep.forget, None if what == "tracks" else what)
            if what in ("ship", "tracks"):
                self._kept.pop("ships", None)
        else:
            return False
        for k in [k for k in self._kept if k not in ("storms", "ships")]:
            self._kept.pop(k)
        return True

    # ── for the agents, the voice and the phone ──
    async def facts(self, question: str = "", mine: bool = False) -> dict:
        """The camera and the rhythm only when the question asks for them, and only for the commander."""
        import dashboard_context
        f = await self.found()
        jobs = [asyncio.ensure_future(x) for x in (self.storms(), self.slow())]                  # the net and the whole store may take longer than a question may wait: then without them
        await asyncio.wait(jobs, timeout=0.3)
        st, s = (j.result() if j.done() and not j.exception() else d for j, d in zip(jobs, ({"known": False, "storms": []}, {"errors": []})))
        g, u = adsbgate.of(self.state), f.get("usual") or {}
        out = {"source": "MOVEMENT PATTERNS (adsb.lol, NASA EONET, Fintraffic), computed on this PC", "as_of": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(f["t"])),
               "patterns": [{"title": p["title"], "text": p["text"], "sure": p["sure"]} for p in f["found"][:6]] or "none found in what was kept", "military_now": u.get("now"),
               "military_usual_at_this_hour": u["median"] if not u.get("learning", True) else f"still learning, {u.get('days', 0)} of 3 days",
               "storms": [{"name": x["name"], "moves": f"{x['to']} at {x['kmh']} km/h" if x["kmh"] is not None else "one position so far", "wind_kt": x["kt"], "at": time.strftime("%d %b %H:%M", time.localtime(x["at"]))} for x in st["storms"] if x["active"]][:6] if st["known"] else "NASA EONET gives no answer" if jobs[0].done() else "NASA EONET is still being asked",
               "adsb_requests": g.line(), "note": "A pattern describes a track, never a purpose. Straight lines onward are estimates."}
        own = [e for e in s["errors"] if e["own"] and e["src"] == "mil"]
        if own:
            out["straight_line_error"] = [f"after {e['s'] // 60} min: half within {e['p50']} km, nine of ten within {e['p90']} km ({e['n']} comparisons)" for e in own]
        if mine and re.search(rf"\b(?:{dashboard_context.MY_RHYTHM}\b|{dashboard_context.MY_HOURS})", question or "", re.I):
            r = self.own()["rhythm"]
            out["my_rhythm"] = {k: v for k, v in r.items() if k != "grid"} if self.mine["on"]["rhythm"] or r["days"] else "MY RHYTHM is off"
        if mine and re.search(r"\bmy camera\b|\bcamera\b.{0,30}\b(sector|heat|moves?|movement)\b", question or "", re.I):
            c = self.own()["camera"]
            out["my_camera"] = {k: c[k] for k in ("top_hour", "top_sector", "top_part", "min", "days", "found") if k in c} if self.mine["on"]["camera"] or c["min"] else "MY CAMERA is off"
        return out

    async def summary(self) -> str:
        f, st = await self.found(), await self._storms_soon(2)
        p, u = f["found"], f.get("usual") or {}
        bits = [f"{plain.many(len(p), 'pattern')} in the kept tracks. {p[0]['text']}" if p else "No pattern stands out in the kept tracks."]
        if u.get("now") is not None and not u.get("odd"):
            bits.append(f"{u['now']:.0f} military aircraft transmit" + (f", and {u['median']:.0f} are usual at this hour." if not u["learning"] else f". What is usual I know after three days; {plain.many(u['days'], 'day')} so far."))
        act = [x for x in st["storms"] if x["active"]]
        bits.append("NASA gives no answer about storms." if not st["known"] else "No storm is followed right now." if not act else "Storms: " + "; ".join(f"{x['name']} moves {x['to']} at {x['kmh']} kilometres an hour" if x["kmh"] is not None else x["name"] for x in act[:3]) + ".")
        if st["known"] and st["error"]:
            bits.append(f"That list is from {time.strftime('%d %b %H:%M' if self.now() - st['fetched_at'] > 72000 else '%H:%M', time.localtime(st['fetched_at']))}; NASA does not answer now.")
        return " ".join(bits)

    def _note(self, found: list[dict], storms: list[dict]) -> None:
        """Into the TIME MACHINE: only what is rare. Circling happens at every airport all day."""
        tm = self.state.get("timemachine")
        if tm is None:
            return
        day = int(self.now() // 86400)
        for p in found:
            if p["kind"] in ("more", "fewer"):
                tm.record("movement", p["kind"], p["text"], 1, None, None, "adsb.lol", f"mv:{p['id']}:{p['kind']}:{day}")
        for s in storms:
            for p in s["found"] if s["active"] else []:
                tm.record("movement", p["kind"], p["text"], 2 if p["kind"] == "stronger" else 1, s["pts"][-1][1], s["pts"][-1][2], s["by"], f"mv:{s['id']}:{p['kind']}:{int(s['at'])}", {"link": s["url"]})

    async def loop(self) -> None:
        await asyncio.sleep(30)
        n = 0
        while True:
            try:
                await self.minute()
                if n % 15 == 2:
                    f, st = await self.found(), await self.storms()
                    await asyncio.to_thread(self._note, f["found"], st["storms"])
            except Exception as e:
                print(f"[movement] {type(e).__name__}: {e}")
            n += 1
            await asyncio.sleep(60)


def _idle() -> bool | None:
    """Were mouse or keyboard touched in the last minute? None: this system doesn't tell."""
    import frontwin
    return frontwin.idle_ms() < 60_000 if frontwin.WIN else None


def of(state: dict) -> Movement:
    if "movement" not in state:
        state["movement"] = Movement(state)
    return state["movement"]


async def start(ctx) -> None:
    await of(ctx["state"]).loop()


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]
    store.of(st)                                  # the feeds keep their positions from the first look on

    def mine(request) -> bool:
        return bool(ctx["commander"]() and ctx["host_only"](request)) and not rights.device()[0]      # nor for a phone that a page at the PC presses for

    def no(text="Only the commander at this PC can do that.", code=403):
        return JSONResponse({"ok": False, "error": text}, status_code=code)

    async def body(request) -> dict:
        try:
            b = await request.json()
        except Exception:
            b = None
        return b if isinstance(b, dict) else {}

    async def note(action, detail=""):
        try:
            await ctx["audit"](action, detail)
        except Exception:
            pass

    @r.get("/api/movement")
    async def get(request: Request):
        o = st.get("osint")
        if o is not None:
            o.touch()                             # somebody looks at the military picture
        return nethttp.quick_json(await of(st).snapshot(mine(request)))

    @r.get("/api/movement/tracks")
    async def tracks_get(request: Request, src: str = "mil", hours: float = 3):
        if src not in GAPS or src == "air" and not mine(request):
            return no("The sky around you is kept for the commander at this PC.") if src == "air" else no("No such tracks.", 404)
        h = next((x for x in (1, 3, 6, 12, 24, 72, 168) if hours <= x), 168)
        return nethttp.quick_json(await of(st).tracks(src, h))

    @r.get("/api/movement/track")
    async def track_get(request: Request, src: str = "mil", k: str = "", hours: float = 24):
        if src not in GAPS or src == "air" and not mine(request) or not re.fullmatch(r"[0-9a-zA-Z]{1,20}", k):
            return no("No such track.", 404)
        return nethttp.quick_json(await asyncio.to_thread(of(st)._tracks, src, max(1.0, min(168.0, hours)), k))

    @r.get("/api/movement/storms")
    async def storms_get():
        return nethttp.quick_json(await of(st).known_storms())

    @r.get("/api/movement/ships")
    async def ships_get():
        return nethttp.quick_json(await of(st).ships())

    @r.get("/api/movement/private")
    async def private_get(request: Request):
        return of(st).own() if mine(request) else no("Camera and rhythm are for the commander at this PC.")

    @r.post("/api/movement/settings")
    async def settings_post(request: Request):
        if not mine(request):
            return no()
        on = await of(st).switch(await body(request))
        await note("movement.settings", ", ".join(f"{k} {'on' if v else 'off'}" for k, v in on.items()))
        return {"ok": True, "on": on}

    @r.post("/api/movement/camera")
    async def camera_post(request: Request):
        if not mine(request):
            return no()
        b = await body(request)
        why = await of(st).saw(b.get("z"), b.get("s"))
        return no(why, 409) if why else {"ok": True}

    @r.post("/api/movement/forget")
    async def forget_post(request: Request):
        if not mine(request):
            return no()
        what = str((await body(request)).get("what") or "")
        if not await of(st).forget(what):
            return no("There is nothing of that name to delete.", 400)
        await note("movement.forget", what)
        return {"ok": True, "what": what}
    return r
