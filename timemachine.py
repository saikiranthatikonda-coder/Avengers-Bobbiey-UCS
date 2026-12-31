"""TIME MACHINE (v9.3) — a local 7-day memory of everything the dashboard saw, so you can replay it.

Every 5 minutes (and on every notable event) BUCS writes to .update/timemachine.db (SQLite, never
uploaded, git-ignored with the rest of .update/):
  events   first sighting of each disaster / outage / OSINT emergency, DEFCON changes, device-mesh
           pulse, agenda changes, correlated incidents, watch-zone alerts, camera motion
  metrics  numbers worth a sparkline: DEFCON, military aircraft airborne, active hazards,
           incidents, privacy / cyber scores, devices online

Nothing is invented: rows are copies of what the live engines reported, with their source.

  GET /api/timeline?hours=24                    hourly buckets per channel + metric series
  GET /api/timeline/events?from=&to=&channel=   the events in a window (newest first)
  GET /api/timeline/summary?hours=12            "what happened" in plain language (also for agents)
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import time
from pathlib import Path

from fastapi import APIRouter

DB = Path(__file__).resolve().parent / ".update" / "timemachine.db"
KEEP_DAYS = 7
SAMPLE_EVERY = 300
CHANNELS = {"hazard": "Hazards", "outage": "Internet outages", "osint": "OSINT", "security": "Security",
            "mesh": "Device mesh", "agenda": "Agenda", "incident": "Incidents", "zone": "Watch zones", "camera": "Camera motion", "movement": "Movement patterns", "tactical": "Tripwires"}


class TimeMachine:
    def __init__(self, state: dict | None = None, db: Path = DB, now=time.time):
        self.state = state if state is not None else {}
        self.now = now
        self.db_path = db
        db.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(str(db), check_same_thread=False)
        self.conn.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts REAL, channel TEXT, kind TEXT, title TEXT,
                severity INTEGER, lat REAL, lon REAL, source TEXT, ref TEXT UNIQUE, data TEXT);
            CREATE INDEX IF NOT EXISTS ev_ts ON events(ts);
            CREATE TABLE IF NOT EXISTS metrics (ts REAL, key TEXT, value REAL);
            CREATE INDEX IF NOT EXISTS m_ts ON metrics(ts, key);
        """)
        self._seen_pulse: dict[str, float] = {}
        self._last_defcon = None

    # ── writing ──
    def record(self, channel: str, kind: str, title: str, severity: int = 0, lat=None, lon=None,
               source: str = "", ref: str | None = None, data: dict | None = None, ts: float | None = None) -> bool:
        """Store one event. ref makes it idempotent (the same hazard is recorded once)."""
        with self.lock:
            try:
                cur = self.conn.execute("INSERT OR IGNORE INTO events (ts, channel, kind, title, severity, lat, lon, source, ref, data) "
                                        "VALUES (?,?,?,?,?,?,?,?,?,?)",
                                        (ts or self.now(), channel, kind, str(title)[:240], int(severity or 0), lat, lon, str(source)[:80],
                                         ref, json.dumps(data)[:4000] if data else None))
                self.conn.commit()
                return cur.rowcount > 0
            except sqlite3.Error:
                return False

    def metric(self, key: str, value, ts: float | None = None) -> None:
        if value is None:
            return
        with self.lock:
            self.conn.execute("INSERT INTO metrics VALUES (?,?,?)", (ts or self.now(), key, float(value)))
            self.conn.commit()

    def prune(self) -> None:
        cut = self.now() - KEEP_DAYS * 86400
        with self.lock:
            self.conn.execute("DELETE FROM events WHERE ts < ?", (cut,))
            self.conn.execute("DELETE FROM metrics WHERE ts < ?", (cut,))
            self.conn.commit()

    # ── sampling the live engines ──
    def sample(self) -> None:
        st = self.state
        dis = st.get("disaster")
        try:
            items = dis.items(None) if dis else []
        except Exception:
            items = []
        for it in items:
            if it.get("muted"):
                continue
            if it.get("type") == "outage":
                self.record("outage", "outage", it.get("title"), it.get("severity", 0), None, None, it.get("source", ""), "ev:" + str(it.get("id")),
                            {"detail": it.get("detail"), "link": it.get("link")}, ts=None)
            elif it.get("category") == "physical" and (it.get("severity") or 0) >= 2:
                self.record("hazard", it.get("type") or "hazard", it.get("title"), it.get("severity", 0), it.get("lat"), it.get("lon"),
                            it.get("source", ""), "ev:" + str(it.get("id")), {"detail": it.get("detail"), "link": it.get("link")})
        self.metric("hazards_active", sum(1 for i in items if i.get("category") == "physical" and (i.get("severity") or 0) >= 2))
        os_ = st.get("osint")
        if os_ is not None:
            m = getattr(os_, "mil", {}) or {}
            if m.get("status") == "ok":
                self.metric("military_airborne", m.get("airborne"))
                for e in m.get("emergencies") or []:
                    self.record("osint", "squawk", f"Military {e.get('cs') or e.get('hex')} ({e.get('type') or '?'}) squawking {e.get('emergency')}",
                                3, e.get("lat"), e.get("lon"), "adsb.lol", f"sq:{e.get('hex')}:{int(self.now() // 3600)}")
            for k, v in (getattr(os_, "pulse", {}) or {}).items():
                r = (v.get("surge") or {}).get("ratio")
                if r:
                    self.metric("surge_" + k, r)
                    if r >= 1.5:
                        self.record("osint", "surge", f"News surge: {v.get('label')} ×{r}", 2, None, None, "GDELT", f"surge:{k}:{int(self.now() // 21600)}")
        sn = st.get("doomsentinel")
        if sn is not None:
            try:
                d = sn.defcon()
                self.metric("defcon", d["level"])
                if self._last_defcon is not None and d["level"] != self._last_defcon:
                    self.record("security", "defcon", f"DEFCON {self._last_defcon} → {d['level']} ({d['name']})" + (f": {d['reasons'][0]}" if d["reasons"] else ""),
                                4 - min(3, d["level"] - 1) if d["level"] < self._last_defcon else 0, source="DOOM Sentinel")
                self._last_defcon = d["level"]
            except Exception:
                pass
        for key, getter in (("privacy_score", lambda: st["privacy"].snapshot().get("score")),
                            ("cyber_score", lambda: st["secagent"].snapshot().get("score"))):
            try:
                self.metric(key, getter())
            except Exception:
                pass
        mesh = st.get("mesh")
        if mesh is not None:
            try:
                t = mesh.snapshot()["totals"]
                self.metric("devices_online", t["online"])
            except Exception:
                pass
            for p in list(getattr(mesh, "pulse", []))[-30:]:
                ref = f"mesh:{p['ts']}:{p['text']}"
                self.record("mesh", p["kind"], p["text"], 2 if p["kind"] == "offline" else 0, source="Device Mesh", ref=ref, ts=p["ts"])
        ag = st.get("agenda")
        if ag is not None and hasattr(ag, "recent_changes"):
            for c in ag.recent_changes(limit=40):
                self.record("agenda", c["kind"], c["text"], 1, source=c["source"], ref=f"ag:{c['ts']}:{c['text']}", ts=c["ts"])
        cor = st.get("correlate")
        if cor is not None:
            self.metric("incidents_open", len(getattr(cor, "incidents", {}) or {}))

    # ── reading ──
    def buckets(self, hours: int = 24) -> dict:
        hours = max(1, min(int(hours), KEEP_DAYS * 24))
        end = self.now()
        start = end - hours * 3600
        step = 3600 if hours <= 72 else 3 * 3600
        n = int((end - start) // step) + 1
        out = {ch: [0] * n for ch in CHANNELS}
        with self.lock:
            rows = self.conn.execute("SELECT ts, channel, severity FROM events WHERE ts >= ?", (start,)).fetchall()
            mrows = self.conn.execute("SELECT ts, key, value FROM metrics WHERE ts >= ? ORDER BY ts", (start,)).fetchall()
        for ts, ch, _sev in rows:
            if ch in out:
                out[ch][min(n - 1, int((ts - start) // step))] += 1
        series: dict[str, list] = {}
        for ts, k, v in mrows:
            series.setdefault(k, []).append([round(ts), round(v, 3)])
        for k in series:                                     # thin to ≤200 points
            s = series[k]
            if len(s) > 200:
                series[k] = s[:: len(s) // 200 + 1]
        return {"start": start, "end": end, "step": step, "channels": CHANNELS, "counts": out, "series": series,
                "total": len(rows), "keep_days": KEEP_DAYS}

    def events(self, t0: float, t1: float, channel: str | None = None, limit: int = 200) -> list[dict]:
        q = "SELECT ts, channel, kind, title, severity, lat, lon, source, data FROM events WHERE ts BETWEEN ? AND ?"
        args: list = [t0, t1]
        if channel in CHANNELS:
            q += " AND channel = ?"
            args.append(channel)
        q += " ORDER BY ts DESC LIMIT ?"
        args.append(max(1, min(limit, 1000)))
        with self.lock:
            rows = self.conn.execute(q, args).fetchall()
        return [{"ts": r[0], "channel": r[1], "kind": r[2], "title": r[3], "severity": r[4], "lat": r[5], "lon": r[6], "source": r[7],
                 "data": json.loads(r[8]) if r[8] else None} for r in rows]

    def kept(self, t0: float, t1: float) -> list[dict]:
        """Every event from t0 up to t1, oldest first and without a limit: whoever counts needs all of them (dayfilm.py)."""
        with self.lock:
            rows = self.conn.execute("SELECT ts, channel, title, severity FROM events WHERE ts >= ? AND ts < ? ORDER BY ts, id", (t0, t1)).fetchall()
        return [{"ts": r[0], "channel": r[1], "title": r[2] or "", "severity": r[3] or 0} for r in rows]

    def awake(self, t0: float, t1: float) -> set[int]:
        """The quarters of an hour (counted since 1970) in which BUCS was running: it takes a sample every five minutes."""
        with self.lock:
            return {int(r[0]) for r in self.conn.execute("SELECT DISTINCT CAST(ts / 900 AS INTEGER) FROM metrics WHERE ts >= ? AND ts < ?", (t0, t1))}

    def summary(self, hours: float = 12) -> str:
        ev = self.events(self.now() - hours * 3600, self.now(), limit=500)
        if not ev:
            return f"Nothing notable was recorded in the last {hours:g} hours."
        by: dict[str, list] = {}
        for e in ev:
            by.setdefault(e["channel"], []).append(e)
        parts = []
        for ch in ("incident", "zone", "security", "hazard", "outage", "osint", "camera", "mesh", "agenda"):
            es = by.get(ch)
            if not es:
                continue
            top = sorted(es, key=lambda e: (-e["severity"], -e["ts"]))[:2]
            parts.append(f"{CHANNELS[ch]}: {len(es)}" + (f" (e.g. {'; '.join(e['title'] for e in top)})" if top else ""))
        return f"In the last {hours:g} hours: " + " · ".join(parts) + "."

    async def loop(self) -> None:
        await asyncio.sleep(30)
        n = 0
        while True:
            try:
                await asyncio.to_thread(self.sample)
                if n % 12 == 0:
                    await asyncio.to_thread(self.prune)
            except Exception as e:
                print(f"[timemachine] {type(e).__name__}: {e}")
            n += 1
            await asyncio.sleep(SAMPLE_EVERY)


def _engine(ctx) -> TimeMachine:
    st = ctx["state"]
    if "timemachine" not in st:
        st["timemachine"] = TimeMachine(st)
    return st["timemachine"]


async def start(ctx) -> None:
    await _engine(ctx).loop()


def build_router(ctx) -> APIRouter:
    r = APIRouter()
    _engine(ctx)

    @r.get("/api/timeline")
    async def timeline(hours: int = 24):
        return _engine(ctx).buckets(hours)

    @r.get("/api/timeline/events")
    async def timeline_events(frm: float | None = None, to: float | None = None, channel: str | None = None, limit: int = 200):
        e = _engine(ctx)
        t1 = to or e.now()
        return {"events": e.events(frm or (t1 - 86400), t1, channel, limit)}

    @r.get("/api/timeline/summary")
    async def timeline_summary(hours: float = 12):
        return {"text": _engine(ctx).summary(max(0.5, min(hours, KEEP_DAYS * 24)))}

    return r
