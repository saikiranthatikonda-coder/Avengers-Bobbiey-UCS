"""TRACK STORE (v11): where public broadcasts said something was, kept for a week. It never asks anybody: it only keeps what the radar (radar.py), the military
picture (osint.py) and the ship layer (movement.py) have fetched anyway.

What is kept: one line per position (time of the position itself, place, height, speed, direction), at most one per object in GAP seconds.
What is not kept: positions without their own time or older than a minute · aircraft on the ground · aircraft whose owner asked not to be shown (the PIA and LADD marks
of the feed) · pleasure boats. Light aircraft are kept for one day only and without their callsign, registration or address: they are mostly private people.
A gap stays a gap: nothing is filled in.

SQLite in .update/tracks.db. Everything here may take longer than 50 ms, so it is called through asyncio.to_thread (`push`, `aread`).
"""
from __future__ import annotations

import asyncio
import hashlib
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from atomicio import drop_aside, put_aside

DB = Path(__file__).resolve().parent / ".update" / "tracks.db"
KEEP_DAYS, LIGHT_DAYS = 7, 1
MAX_ROWS = 1_500_000                          # about 60 MB; a day of military aircraft is about 60,000
GAP = {"air": 12, "mil": 60, "ship": 100}      # s · closer positions of the same object are left out
OLD_FIX = 60.0                                 # s · an older position is not where it is now
LIGHT = {"A1", "B1", "B2", "B3", "B4", "B6"}   # ADS-B emitter category: light aircraft, glider, balloon, parachutist, ultralight, drone
HIDDEN = 4 | 8                                 # dbFlags: PIA = 4, LADD = 8 (https://github.com/wiedehopf/readsb/blob/dev/README-json.md)
_SALT = secrets.token_bytes(16)                # new at every start and never written down


def _nameless(hx: str) -> str:
    """The 24-bit address of an aircraft leads to its registration and so to its owner. This keeps its positions together without it."""
    return "L" + hashlib.blake2b(hx.encode(), key=_SALT, digest_size=6).hexdigest()


def _n(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def from_adsb(payload: dict, fetched: float, mil: bool = False) -> list[dict]:
    """An answer of adsb.lol → what may be kept of it."""
    out = []
    for a in (payload or {}).get("ac") or []:
        hx, lat, lon, seen = str(a.get("hex") or ""), _n(a.get("lat")), _n(a.get("lon")), _n(a.get("seen_pos"))
        if not hx or hx.startswith("~") or lat is None or lon is None or seen is None or seen > OLD_FIX or a.get("alt_baro") == "ground":
            continue                               # "~" = no aircraft address of its own
        flags = int(_n(a.get("dbFlags")) or 0)
        if flags & HIDDEN:                         # a military aircraft with such a mark is left out too
            continue
        light = not mil and not flags & 1 and (a.get("category") in LIGHT or not a.get("category"))
        out.append({"k": _nameless(hx) if light else hx, "label": "" if light else (a.get("flight") or "").strip() or a.get("r") or hx, "type": a.get("t") or "", "light": light, "ts": fetched - seen, "lat": lat, "lon": lon,
                    "alt": _n(a.get("alt_baro")) if _n(a.get("alt_baro")) is not None else _n(a.get("alt_geom")), "gs": _n(a.get("gs")), "trk": _n(a.get("track"))})
    return out


class Tracks:
    def __init__(self, db: Path = DB, now=time.time):
        self.db, self.now, self.lock = Path(db), now, threading.Lock()
        self.db.parent.mkdir(parents=True, exist_ok=True)
        self.aside: int | None = None                           # when a damaged store was put aside: the page says why the tracks begin anew
        try:
            self._open()
        except sqlite3.DatabaseError as e:
            if type(e) is not sqlite3.DatabaseError:            # locked, no room: the file itself is fine
                raise
            self.conn.close()
            put_aside(self.db)
            self.aside = int(now())
            self._open()
        self.ids: dict = {}                       # (src, k) → [id, time of the last position kept]
        self._tasks: set = set()
        self._pruned = 0.0

    def _open(self) -> None:
        self.conn = sqlite3.connect(str(self.db), check_same_thread=False)
        self.conn.executescript("""
            PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA secure_delete=ON;
            CREATE TABLE IF NOT EXISTS obj (id INTEGER PRIMARY KEY, src TEXT, k TEXT, label TEXT, type TEXT, light INTEGER, seen INTEGER, UNIQUE(src, k));
            CREATE INDEX IF NOT EXISTS obj_seen ON obj(src, seen);
            CREATE TABLE IF NOT EXISTS pos (o INTEGER, ts INTEGER, lat INTEGER, lon INTEGER, alt INTEGER, gs INTEGER, trk INTEGER, PRIMARY KEY(o, ts)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS cnt (src TEXT, area TEXT, ts INTEGER, n INTEGER, PRIMARY KEY(src, area, ts)) WITHOUT ROWID;
        """)

    # ── writing ──
    def add(self, src: str, rows: list[dict]) -> int:
        """Keep what is new. Returns how many positions were added."""
        gap, objs, pos, cut = GAP.get(src, 60), {}, [], self.now() - KEEP_DAYS * 86400
        with self.lock:
            for r in rows[:6000]:
                ts = int(r["ts"])
                if not (-90 <= r["lat"] <= 90 and -180 <= r["lon"] <= 180) or ts < cut or ts > self.now() + 60:
                    continue
                key = (src, str(r["k"])[:20])
                hit = self.ids.get(key)
                if hit is None:
                    q = self.conn.execute("SELECT id, seen FROM obj WHERE src=? AND k=?", key).fetchone()
                    if q is None:
                        q = (self.conn.execute("INSERT INTO obj (src, k, label, type, light, seen) VALUES (?,?,?,?,?,0)", (*key, str(r.get("label") or "")[:40], str(r.get("type") or "")[:24], int(bool(r.get("light"))))).lastrowid, 0)
                    hit = self.ids[key] = list(q)
                if ts - hit[1] < gap:
                    continue
                hit[1] = ts
                objs[hit[0]] = (str(r.get("label") or "")[:40], str(r.get("type") or "")[:24], ts, hit[0])
                num = lambda v, f=1: None if v is None else round(v * f)      # noqa: E731
                pos.append((hit[0], ts, round(r["lat"] * 1e5), round(r["lon"] * 1e5), num(r.get("alt")), num(r.get("gs"), 10), num(r.get("trk"), 10)))
            self.conn.executemany("INSERT OR IGNORE INTO pos VALUES (?,?,?,?,?,?,?)", pos)
            self.conn.executemany("UPDATE obj SET label=?, type=?, seen=? WHERE id=?", objs.values())
            self.conn.commit()
        if self.now() - self._pruned > 3600:
            self.prune()
        return len(pos)

    def count(self, src: str, areas: dict[str, int], ts: float) -> None:
        """How many there were at this look, per area ("" = all): the base for "more than usual"."""
        with self.lock:
            self.conn.executemany("INSERT OR IGNORE INTO cnt VALUES (?,?,?,?)", [(src, a[:40], int(ts), int(n)) for a, n in areas.items()])
            self.conn.commit()

    def push(self, src: str, rows: list[dict], areas: dict | None = None, ts: float | None = None) -> None:
        """From the event loop: keep it, without waiting for the disk."""
        def work():
            try:
                self.add(src, rows)
                if areas:
                    self.count(src, areas, ts or self.now())
            except sqlite3.Error as e:
                print(f"[tracks] {type(e).__name__}")
        t = asyncio.get_running_loop().create_task(asyncio.to_thread(work))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def settled(self) -> None:
        while self._tasks:
            await asyncio.gather(*list(self._tasks))

    def prune(self) -> None:
        t = self._pruned = self.now()
        with self.lock:
            c = self.conn
            c.execute("DELETE FROM pos WHERE ts < ?", (int(t - KEEP_DAYS * 86400),))
            c.execute("DELETE FROM pos WHERE ts < ? AND o IN (SELECT id FROM obj WHERE light=1)", (int(t - LIGHT_DAYS * 86400),))
            c.execute("DELETE FROM cnt WHERE ts < ?", (int(t - (KEEP_DAYS + 1) * 86400),))
            n = c.execute("SELECT COUNT(*) FROM pos").fetchone()[0]
            if n > MAX_ROWS:                       # the oldest go first
                edge = c.execute("SELECT ts FROM pos ORDER BY ts LIMIT 1 OFFSET ?", (n - MAX_ROWS,)).fetchone()[0]
                c.execute("DELETE FROM pos WHERE ts < ?", (edge,))
            c.execute("DELETE FROM obj WHERE seen < ? OR (light=1 AND seen < ?)", (int(t - KEEP_DAYS * 86400), int(t - LIGHT_DAYS * 86400)))
            c.commit()
            self.ids = {k: v for k, v in self.ids.items() if v[1] >= t - LIGHT_DAYS * 86400}

    def forget(self, src: str | None = None) -> None:
        with self.lock:
            c = self.conn
            if src:
                c.execute("DELETE FROM pos WHERE o IN (SELECT id FROM obj WHERE src=?)", (src,))
                c.execute("DELETE FROM obj WHERE src=?", (src,))
                c.execute("DELETE FROM cnt WHERE src=?", (src,))
            else:
                for table in ("pos", "obj", "cnt"):
                    c.execute(f"DELETE FROM {table}")
            c.commit()
            self.ids.clear()
            c.execute("VACUUM")
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()      # or the deleted lines stay readable in tracks.db-wal
            drop_aside(self.db)                                                # nobody can say which positions are in it, so it goes with any of them
            self.aside = None

    # ── reading ──
    def read(self, src: str, t0: float, t1: float, objs: int = 400, k: str | None = None) -> list[dict]:
        """[{k, label, type, light, pts: [(ts, lat, lon, alt, gs, trk), …]}], the ones heard last first."""
        with self.lock:
            q = self.conn.execute("SELECT id, k, label, type, light FROM obj WHERE src=? AND seen>=?" + (" AND k=?" if k else "") + " ORDER BY seen DESC LIMIT ?",
                                  (src, int(t0), *((k,) if k else ()), objs)).fetchall()
            out = []
            for i, key, label, typ, light in q:
                p = self.conn.execute("SELECT ts, lat, lon, alt, gs, trk FROM pos WHERE o=? AND ts BETWEEN ? AND ? ORDER BY ts", (i, int(t0), int(t1))).fetchall()
                if p:
                    out.append({"k": key, "label": label, "type": typ, "light": bool(light),
                                "pts": [(ts, la / 1e5, lo / 1e5, al, None if gs is None else gs / 10, None if tr is None else tr / 10) for ts, la, lo, al, gs, tr in p]})
        return out

    async def aread(self, *a, **k) -> list[dict]:
        return await asyncio.to_thread(self.read, *a, **k)

    def ways(self, src: str, cell: float = 0.25, least: int = 6, days: int = 2, top: int = 60) -> list[dict]:
        """Cells of the map where many different aircraft flew the same way (one of eight directions) on several days."""
        size = round(cell * 1e5)
        with self.lock:
            q = self.conn.execute("""SELECT (p.lat + 9000000) / :s, (p.lon + 18000000) / :s, ((p.trk + 225) / 450) % 8 AS d, COUNT(DISTINCT p.o) AS n, COUNT(DISTINCT p.ts / 86400) AS days, MIN(p.ts), MAX(p.ts)
                                     FROM pos p JOIN obj b ON b.id = p.o WHERE b.src = :src AND p.trk IS NOT NULL GROUP BY 1, 2, 3 HAVING n >= :n AND days >= :d ORDER BY n DESC LIMIT :top""",
                                  {"s": size, "src": src, "n": least, "d": days, "top": top}).fetchall()
        return [{"lat": round((a + .5) * cell - 90, 3), "lon": round((o + .5) * cell - 180, 3), "dir": d * 45, "n": n, "days": dd, "from": t0, "to": t1} for a, o, d, n, dd, t0, t1 in q]

    def counts(self, src: str, area: str = "") -> list[tuple[int, int]]:
        with self.lock:
            return self.conn.execute("SELECT ts, n FROM cnt WHERE src=? AND area=? ORDER BY ts", (src, area)).fetchall()

    def areas(self, src: str) -> list[str]:
        with self.lock:
            return [a for (a,) in self.conn.execute("SELECT DISTINCT area FROM cnt WHERE src=? AND area<>'' ORDER BY area", (src,))]

    def stats(self) -> dict:
        with self.lock:
            q = self.conn.execute("SELECT b.src, COUNT(*), COUNT(DISTINCT p.o), MIN(p.ts), MAX(p.ts) FROM pos p JOIN obj b ON b.id=p.o GROUP BY b.src").fetchall()
        size = sum(f.stat().st_size for f in (self.db, self.db.with_name(self.db.name + "-wal")) if f.exists())
        return {"by": {s: {"positions": n, "objects": o, "from": a, "to": b} for s, n, o, a, b in q}, "positions": sum(r[1] for r in q), "mb": round(size / 1e6, 1), "aside": self.aside if self.aside and self.now() - self.aside < KEEP_DAYS * 86400 else None, "keep_days": KEEP_DAYS, "light_days": LIGHT_DAYS}

    def close(self) -> None:
        with self.lock:
            self.conn.close()


def of(state: dict) -> Tracks:
    if "tracks" not in state:
        state["tracks"] = Tracks()
    return state["tracks"]


def keep_adsb(state: dict | None, src: str, payload: dict, fetched: float, areas: dict | None = None) -> None:
    """For the feeds: does nothing where there is no store (tests, a BUCS without this part)."""
    t = (state or {}).get("tracks")
    if t is not None:
        t.push(src, from_adsb(payload, fetched, src == "mil"), areas, fetched)
