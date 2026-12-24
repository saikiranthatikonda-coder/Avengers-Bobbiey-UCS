"""TRUTH ENGINE · live data accuracy (v9.13).

Every number on the dashboard comes from a feed. This module measures, right now, how
trustworthy each feed is:

* AGE: how old its latest successful reading is, against the refresh interval it should keep
  (its "freshness budget").
* LATENCY: how long BUCS took to answer for it, measured on this request.
* HEALTH: the feed's own status (ok / error / pending / not set up).
* CLOCK: the drift between this PC's clock and a public time reference (the HTTP Date header
  of Open-Meteo), because every timestamp above depends on it.

The TRUTH SCORE is plain arithmetic, shown with the result: each live feed scores 1 when
fresh, 0.5 when aging (between 1x and 3x its budget), 0 when stale, failing or silent;
the score is the average over the feeds that are set up, as a percentage. Feeds you have not
connected (e.g. Google) are listed as NOT SET UP, and on-demand feeds nobody has opened yet as
PENDING; both are left out of the score, never counted
as failures or as fresh.

Readings are taken through BUCS's own API, in-process (ASGI), so they are exactly what the
dashboard shows. Nothing is estimated."""

import asyncio
import time
from email.utils import parsedate_to_datetime

import httpx
from fastapi import APIRouter, Request
import plain

FRESH, AGING, STALE, DOWN, OFF, PENDING = "fresh", "aging", "stale", "down", "not set up", "pending"
CACHE_S = 10.0
CLOCK_CACHE_S = 300.0


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def grade(age_s, budget_s, status: str = "ok") -> str:
    """age_s: seconds since the last good reading (None = never)."""
    if status in (OFF,):
        return OFF
    if status in ("error", "down", "failed"):
        return DOWN
    if age_s is None:
        return PENDING if status in ("pending", "idle", "starting") else DOWN
    if age_s <= budget_s:
        return AGING if status == "partial" else FRESH          # v10: a feed with missing parts is never called fresh
    if age_s <= budget_s * 3:
        return AGING
    return STALE


SCORE = {FRESH: 1.0, AGING: 0.5, STALE: 0.0, DOWN: 0.0, PENDING: 0.0}


def truth_score(rows: list[dict]) -> dict:
    counted = [r for r in rows if r["grade"] not in (OFF, PENDING)]   # pending: on-demand, not asked for yet
    if not counted:
        return {"score": None, "counted": 0, "formula": "no live feeds yet"}
    total = sum(SCORE.get(r["grade"], 0.0) for r in counted)
    pct = round(100 * total / len(counted))
    n = {g: sum(1 for r in rows if r["grade"] == g) for g in (FRESH, AGING, STALE, DOWN, PENDING)}
    return {"score": pct, "counted": len(counted), "by_grade": n,
            "formula": f"({n[FRESH]} fresh × 1 + {n[AGING]} aging × 0.5) ÷ {len(counted)} live feeds = {pct}%"}


# ── feed readers: (json, now) -> list of rows ─────────────────────────
def _row(fid, name, group, source, ts=None, budget=600, status="ok", count=None, error=None, age=None, note=""):
    if age is None and ts is not None:
        t = _num(ts)
        if t and t > 1e11:                       # milliseconds
            t /= 1000
        age = max(0.0, time.time() - t) if t else None
    return {"id": fid, "name": name, "group": group, "source": source, "age_s": None if age is None else round(age, 1),
            "budget_s": budget, "status": status, "count": count, "error": (str(error)[:140] if error else None),
            "grade": grade(age, budget, status), "note": note}


def r_weather(d, now):
    if not isinstance(d, dict) or d.get("error"):
        return [_row("weather", "Weather · current", "ENVIRONMENT", "Open-Meteo", status="error",
                     error=(d or {}).get("error") if isinstance(d, dict) else "no answer")]
    return [_row("weather", "Weather · current", "ENVIRONMENT", d.get("source") or "Open-Meteo", d.get("fetched_at"),
                 budget=900, status="ok", note="last good reading kept while offline" if d.get("stale") else "")]


def r_disaster(d, now):
    rows = []
    for s in (d or {}).get("sources") or []:
        name = s.get("label") or s.get("name") or s.get("key") or "feed"
        st = s.get("status") or "ok"
        rows.append(_row("dis-" + str(s.get("key") or name).lower().replace(" ", "-"), f"Disasters · {name}", "HAZARDS",
                         name, s.get("last_ok") or s.get("fetched_at"), budget=900,
                         status="error" if st == "error" and not s.get("last_ok") else ("ok" if st in ("ok", "stale") else st),
                         count=s.get("count"), error=s.get("error")))
    return rows


def r_radar(d, now):
    a = (d or {}).get("aircraft") or {}
    return [_row("adsb", "Aircraft around you (ADS-B)", "SKY", "adsb.lol", a.get("fetched_at"), budget=90,
                 status=a.get("status") or (d or {}).get("status") or "ok", count=len(a.get("rows") or []), error=a.get("error"))]


def r_osint(d, now):
    d = d or {}
    m, p, c = d.get("military") or {}, d.get("pulse_meta") or {}, d.get("cables") or {}
    return [
        _row("osint-mil", "Military aircraft by theatre", "WORLD", "adsb.lol", m.get("fetched_at"), budget=300,
             status=m.get("status") or "ok", count=len(m.get("rows") or []), error=m.get("error")),
        _row("osint-pulse", "News surges (GDELT)", "WORLD", "GDELT", p.get("oldest") or p.get("fetched_at") or p.get("last_ok"), budget=2400,
             status="partial" if p.get("failed") and p.get("status") == "ok" else p.get("status") or "ok", error=p.get("error"),
             note=p.get("error") or ""),                       # as old as its oldest topic; a full round takes a few minutes
        _row("osint-cables", "Submarine cables", "WORLD", "TeleGeography", c.get("fetched_at") or c.get("last_ok"), budget=86400,
             status=c.get("status") or "ok", error=c.get("error")),
    ]


OPENINTEL_NAMES = {"air": "Air quality stations", "who": "WHO outbreak news", "launches": "Space launches",
                   "neo": "Near-Earth objects", "markets": "Markets", "fx": "Currency rates", "holidays": "Public holidays",
                   "science": "Science & tech", "climate": "Climate", "health": "Health"}


def r_openintel(d, now):
    rows = []
    for k, s in ((d or {}).get("sources") or {}).items():
        if not isinstance(s, dict):
            continue
        budget = max(300.0, (_num(s.get("ttl")) or 1800.0) * 1.5)
        rows.append(_row("oi-" + k, s.get("label") or OPENINTEL_NAMES.get(k, k.title()), "OPEN DATA", s.get("label") or k,
                         s.get("last_ok") or s.get("fetched_at"), budget=budget, status=s.get("status") or "ok",
                         count=s.get("count"), error=s.get("error")))
    return rows


def r_globalmap(d, now):
    d = d or {}
    out = []
    for k, label, budget in (("satellite", "Live satellite imagery", 3600), ("radar", "Rain radar tiles", 900)):
        s = d.get(k) or {}
        if s:
            out.append(_row("map-" + k, label, "SKY", (s.get("attribution") or k).split("·")[-1].strip()[:40],
                            age=_num(s.get("age_s")), budget=budget, status="ok" if s.get("ok") else "error", error=s.get("error")))
    return out


def r_health(d, now):
    out = []
    for k, c in ((d or {}).get("checks") or {}).items():
        st = c.get("status") or "ok"
        out.append(_row("core-" + k, f"Core · {k.replace('_', ' ')}", "BUCS CORE", "self-healing watchdog", c.get("ts"),
                        budget=120, status=OFF if st == "idle" else ("error" if st == "fail" else "ok"),
                        error=c.get("detail") if st in ("fail", "warn") else None, note=c.get("detail") or ""))
    return out


def r_fleet(d, now):
    out = []
    for n in (d or {}).get("nodes") or []:
        age = _num(n.get("last_seen_sec"))
        out.append(_row("node-" + str(n.get("node_id") or n.get("name") or "node"), f"Fleet node · {n.get('name') or 'node'}",
                        "BUCS CORE", "fleet reports", age=age, budget=60, status="ok" if n.get("status") == "online" else "error"))
    return out


def r_connectors(d, now):
    out = []
    for c in (d or {}).get("connectors") or []:
        name = c.get("name") or c.get("label") or c.get("id") or "account"
        connected = bool(c.get("connected"))
        out.append(_row("conn-" + str(c.get("key") or name).lower(), f"Account · {name}", "YOUR ACCOUNTS", name,
                        c.get("last_sync"), budget=900, status="ok" if connected else OFF, error=c.get("error") if connected else None))
    return out


FEEDS = (
    ("/api/weather", r_weather), ("/api/disaster", r_disaster), ("/api/radar", r_radar), ("/api/osint", r_osint),
    ("/api/openintel/status", r_openintel), ("/api/globalmap/live", r_globalmap), ("/api/health", r_health),
    ("/api/fleet", r_fleet), ("/api/connectors", r_connectors),
)


def state_rows(st) -> list[dict]:
    """Feeds read straight from server objects (no endpoint exposes their time)."""
    out = []
    news = st.get("news")
    if news is not None:
        last = _num(getattr(news, "last_ok", 0.0)) or None
        out.append(_row("news", "World headlines", "WORLD", getattr(news, "source", "") or "news feeds", last, budget=1200,
                        status="ok" if last else "pending", count=len(getattr(news, "recent", []) or [])))
    net = st.get("net")
    if net is not None:
        snap = {}
        try:
            snap = net.snapshot() or {}
        except Exception:
            pass
        ts = getattr(net, "probed_at", None)
        out.append(_row("net", "Internet latency probe", "BUCS CORE", "network probe", ts, budget=60,
                        status="ok" if snap.get("latency_ms") is not None else "pending",
                        note=f"{snap.get('latency_ms')} ms" if snap.get("latency_ms") is not None else ""))
    return out


class Truth:
    def __init__(self, st) -> None:
        self.st = st
        self.cache: tuple[float, dict] | None = None
        self.clock: tuple[float, dict] | None = None
        self.lock = asyncio.Lock()

    async def _clock(self) -> dict:
        if self.clock and time.time() - self.clock[0] < CLOCK_CACHE_S:
            return self.clock[1]
        res = {"ok": False, "error": "no time reference reached"}
        for url in ("https://api.open-meteo.com/v1/forecast?latitude=0&longitude=0&current=temperature_2m",
                    "https://www.google.com/generate_204"):
            try:
                t0 = time.time()
                async with httpx.AsyncClient(timeout=6.0) as c:
                    r = await c.head(url) if "generate_204" in url else await c.get(url)
                t1 = time.time()
                ref = parsedate_to_datetime(r.headers["date"]).timestamp()
                drift = ((t0 + t1) / 2) - ref               # + = this PC is ahead
                res = {"ok": True, "drift_s": round(drift, 2), "rtt_ms": round((t1 - t0) * 1000),
                       "reference": url.split("/")[2], "resolution_s": 1.0,
                       "grade": FRESH if abs(drift) <= 2 else AGING if abs(drift) <= 30 else STALE}
                break
            except Exception as e:
                res = {"ok": False, "error": plain.why(e)}
        self.clock = (time.time(), res)
        return res

    async def snapshot(self, app, force: bool = False) -> dict:
        async with self.lock:
            if not force and self.cache and time.time() - self.cache[0] < CACHE_S:
                return self.cache[1]
            transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 0))
            rows: list[dict] = []
            lat: dict[str, float] = {}
            async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", timeout=25.0) as c:
                async def one(path, reader):
                    t0 = time.perf_counter()
                    try:
                        r = await c.get(path)
                        ms = (time.perf_counter() - t0) * 1000
                        data = r.json() if r.status_code == 200 else None
                        got = reader(data, time.time()) if data is not None else []
                        if data is None:
                            got = [{**_row(path.strip("/").replace("/", "-"), path, "BUCS CORE", "BUCS API", status="error",
                                           error=f"HTTP {r.status_code}")}]
                    except Exception as e:
                        ms = (time.perf_counter() - t0) * 1000
                        got = [_row(path.strip("/").replace("/", "-"), path, "BUCS CORE", "BUCS API", status="error", error=plain.why(e))]
                    for g in got:
                        g["latency_ms"] = round(ms)
                    lat[path] = round(ms)
                    return got
                parts = await asyncio.gather(*(one(p, f) for p, f in FEEDS), self._clock())
            for p in parts[:-1]:
                rows.extend(p)
            for r in state_rows(self.st):
                r["latency_ms"] = 0
                rows.append(r)
            clock = parts[-1]
            order = {DOWN: 0, STALE: 1, AGING: 2, PENDING: 3, FRESH: 4, OFF: 5}
            rows.sort(key=lambda r: (order.get(r["grade"], 9), r["group"], r["name"]))
            snap = {"ok": True, "generated": time.time(), "feeds": rows, "clock": clock, "latency_ms": lat,
                    **truth_score(rows),
                    "grades": {"fresh": "within its refresh budget", "aging": "up to 3× its budget old",
                               "stale": "older than 3× its budget", "down": "failing right now",
                               "pending": "on-demand or starting, no reading yet: left out of the score", "not set up": "not connected: left out of the score"}}
            self.cache = (time.time(), snap)
            return snap


def get(st) -> Truth:
    t = st.get("truth")
    if t is None:
        t = st["truth"] = Truth(st)
    return t


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/truth")
    async def truth(request: Request, force: bool = False):
        return await get(ctx["state"]).snapshot(request.app, force=force)

    return r
