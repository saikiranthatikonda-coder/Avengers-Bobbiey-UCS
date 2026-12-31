"""HEALTH LINK (v11): the operator's own readings from rings, watches, scales and phones, kept on this PC and nowhere else.

  /api/healthlink              what is kept: last value with its time, the last 14 days, one week against the week before
  /api/healthlink/live         a Bluetooth device that a page of this PC is connected to (static/smartgear.js)
  /api/healthlink/in           the write-only address for a phone: it takes readings and never answers with one
  /api/healthlink/phone        the same for the BUCS app on a remembered phone
  /healthlink/setup            the page a phone opens after scanning the code; it holds no data

Rules this file keeps:
  · nothing is stored until the operator switches KEEP on; the file does not even exist before
  · only the commander at this PC, or their phone with FULL CONTROL, reads a figure; agents only from sources the operator allowed
  · every reading has a value inside a possible range, a known unit, a source and the time it was measured; what does not is refused and counted
  · sums and averages of what was sent, nothing else: no diagnosis, no "normal", no advice
  · two sources are never added together
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import csv
import hashlib
import io
import json
import math
import re
import secrets
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

import nethttp
import plain
from atomicio import atomic_write_text

FOLDER = Path(__file__).resolve().parent / ".update"
RAW_DAYS, DAY_DAYS = 60, 730                       # single readings, then one line a day
MOST_ROWS, MOST_AT_ONCE, MOST_BYTES = 400_000, 20_000, 3 * 1024 * 1024
LIVE_FOR = 15                                      # seconds: a live value older than this is no longer "now"
MOST_ADDRESSES = 4

# key: (label, unit, lowest, highest a person can have, how a day is made, other units → factor, a unit has to be named)
TYPES: dict[str, tuple] = {
    "heart_rate": ("Heart rate", "bpm", 20, 250, "mean", {"count/min": 1, "counts/min": 1, "/min": 1, "beats/min": 1, "beats per minute": 1}, False),
    "resting_heart_rate": ("Resting heart rate", "bpm", 20, 150, "mean", {"count/min": 1, "counts/min": 1, "/min": 1, "beats/min": 1}, False),
    "hrv_rmssd": ("Heart rate variability (RMSSD)", "ms", 1, 400, "mean", {"s": 1000}, False),
    "hrv_sdnn": ("Heart rate variability (SDNN)", "ms", 1, 400, "mean", {"s": 1000}, False),
    "hrv": ("Heart rate variability", "ms", 1, 400, "mean", {"s": 1000}, False),
    "spo2": ("Blood oxygen", "%", 50, 100, "mean", {"percent": 1}, False),
    "respiratory_rate": ("Breathing rate", "/min", 3, 70, "mean", {"count/min": 1, "counts/min": 1, "breaths/min": 1, "rpm": 1}, False),
    "bp_sys": ("Blood pressure, upper", "mmHg", 50, 280, "mean", {"kpa": 7.50062}, False),
    "bp_dia": ("Blood pressure, lower", "mmHg", 25, 200, "mean", {"kpa": 7.50062}, False),
    "glucose": ("Glucose", "mg/dL", 20, 700, "mean", {"mmol/l": 18.0156}, True),
    "body_temperature": ("Body temperature", "°C", 30, 45, "mean", {"degc": 1, "c": 1, "degf": "f", "°f": "f", "f": "f"}, True),
    "skin_temperature": ("Skin temperature", "°C", 10, 45, "mean", {"degc": 1, "c": 1, "degf": "f", "°f": "f", "f": "f"}, True),
    "weight": ("Weight", "kg", 2, 450, "mean", {"lb": 0.45359237, "lbs": 0.45359237, "st": 6.35029318, "g": 0.001}, True),
    "body_fat": ("Body fat", "%", 2, 75, "mean", {"percent": 1}, False),
    "steps": ("Steps", "steps", 0, 150_000, "sum", {"count": 1, "step": 1}, False),
    "distance": ("Distance on foot", "km", 0, 400, "sum", {"m": 0.001, "mi": 1.609344, "ft": 0.0003048}, True),
    "energy": ("Active energy", "kcal", 0, 20_000, "sum", {"cal": 1, "kj": 1 / 4.184}, True),
    "sleep": ("Sleep", "min", 0, 1440, "sleep", {"h": 60, "hr": 60, "hrs": 60, "hour": 60, "hours": 60, "s": 1 / 60, "sec": 1 / 60, "seconds": 1 / 60}, True),
    "in_bed": ("Time in bed", "min", 0, 1440, "sleep", {"h": 60, "hr": 60, "hrs": 60, "hour": 60, "hours": 60, "s": 1 / 60, "sec": 1 / 60, "seconds": 1 / 60}, True),
    "vo2_max": ("VO2 max", "ml/kg/min", 8, 100, "mean", {"ml/(kg·min)": 1, "ml/(kg*min)": 1, "ml/min·kg": 1, "ml/min*kg": 1}, False),
    "sleep_score": ("Sleep score of the maker", "points", 0, 100, "mean", {}, False),
    "recovery": ("Recovery score of the maker", "points", 0, 100, "mean", {}, False),
    "stress": ("Stress score of the maker", "points", 0, 100, "mean", {}, False),
}
FRACTION = {"spo2", "body_fat"}                    # some apps write 0.97 for 97 %
NAMES = {**{k: k for k in TYPES}, "heartrate": "heart_rate", "hr": "heart_rate", "pulse": "heart_rate", "heart_rate_variability": "hrv", "heart_rate_variability_sdnn": "hrv_sdnn",
         "blood_oxygen": "spo2", "oxygen_saturation": "spo2", "blood_oxygen_saturation": "spo2", "step_count": "steps", "step": "steps", "weight_body_mass": "weight", "body_mass": "weight",
         "body_fat_percentage": "body_fat", "walking_running_distance": "distance", "active_energy_burned": "energy", "active_energy": "energy", "active_calories": "energy", "blood_glucose": "glucose",
         "apple_sleeping_wrist_temperature": "skin_temperature", "wrist_temperature": "skin_temperature", "vo2max": "vo2_max", "cardio_fitness": "vo2_max", "sleep_duration": "sleep"}
SOURCES = {"bluetooth": "Bluetooth device", "iphone": "iPhone", "android": "Android phone", "app": "BUCS app on the phone", "ultrahuman": "Ultrahuman", "garmin": "Garmin", "home": "Home Assistant"}
ORDER = list(TYPES)


class Bad(Exception):
    """Said to the operator as it is."""


# ── reading what comes in ──
def number(x, sum_type: bool = False) -> float | None:
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)):
        try:
            return float(x) if math.isfinite(x) else None
        except OverflowError:                          # JSON knows no largest number
            return None
    m = re.match(r"^\s*(-?\d[\d.,\u00a0\u202f ]*)", str(x)[:60])
    if not m:
        return None
    s = re.sub(r"[\s\u00a0\u202f]", "", m[1]).rstrip(".,")
    if "," in s and "." in s:
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(,\d{3})+", s) and sum_type:
        s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


_WHEN = re.compile(r"^(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d)(?:[.,](\d{1,9}))?)?\s*(Z|[+-]\d\d:?\d\d)?)?$")


def when(x) -> float | None:
    """ISO 8601 with or without a zone, or seconds or milliseconds since 1970. A time without a zone is this PC's own."""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)):
        v = number(x)
        return v / (1000 if v > 1e11 else 1) if v and v > 0 else None
    s = str(x).strip()[:40]
    if re.fullmatch(r"\d{10}(?:\d{3})?(?:\.\d+)?", s):
        return when(float(s))
    m = _WHEN.match(s)
    if not m:
        return None
    try:
        d = datetime(int(m[1]), int(m[2]), int(m[3]), int(m[4] or 0), int(m[5] or 0), int(m[6] or 0), int(((m[7] or "0") + "000000")[:6]))
        if m[8]:
            z = m[8].replace(":", "")
            off = 0 if z == "Z" else (1 if z[0] == "+" else -1) * (int(z[1:3]) * 60 + int(z[3:5]))
            return d.replace(tzinfo=timezone(timedelta(minutes=off))).timestamp()
        return d.timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def named(x) -> str | None:
    return NAMES.get(re.sub(r"[^a-z0-9]+", "_", str(x or "").lower()).strip("_"))


def convert(kind: str, v: float, unit) -> float:
    _, own, lo, hi, _, others, must = TYPES[kind]
    u = re.sub(r"\s+", " ", str(unit or "").strip()).lower().replace("₂", "2")
    if not u and must:
        raise Bad("no unit named")
    if u and u != own.lower():
        f = others.get(u)
        if f is None:
            raise Bad("a unit BUCS doesn't know")
        v = (v - 32) / 1.8 if f == "f" else v * f
    if kind in FRACTION and 0 < v <= 1:
        v *= 100
    if not lo <= v <= hi:
        raise Bad("a value no person has")
    return v


def sample(kind, value, unit="", t=None, t0=None, dev="", lo=None, hi=None, tag="at") -> dict:
    return {"type": kind, "value": value, "unit": unit, "time": t, "start": t0, "device": dev, "min": lo, "max": hi, "tag": tag}


def _own(xs: list) -> list[dict]:
    return [{"type": x.get("type"), "value": x.get("value"), "unit": x.get("unit"), "time": x.get("time") or x.get("end") or x.get("date"), "start": x.get("start"), "device": x.get("device") or x.get("source"),
             "min": x.get("min"), "max": x.get("max"), "tag": "at"} for x in xs if isinstance(x, dict)]


def _apple(metrics: list) -> list[dict]:
    """Health Auto Export: https://help.healthyapps.dev/en/health-auto-export/export-format/health-metrics (read 30 Dec 2026)."""
    out = []
    for m in metrics:
        if not isinstance(m, dict):
            continue
        name, unit, pieces = str(m.get("name") or ""), m.get("units"), []
        for d in m.get("data") or []:
            if not isinstance(d, dict):
                continue
            t, dev = d.get("date"), d.get("source")
            if name == "blood_pressure":
                out += [sample("bp_sys", d.get("systolic"), unit, t, None, dev), sample("bp_dia", d.get("diastolic"), unit, t, None, dev)]
            elif name == "heart_rate":
                out.append(sample("heart_rate", d.get("Avg", d.get("qty")), unit, t, None, dev, d.get("Min"), d.get("Max")))
            elif name == "sleep_analysis":
                if "totalSleep" in d:
                    out.append(sample("sleep", d.get("totalSleep"), unit, d.get("sleepEnd") or t, d.get("sleepStart"), dev))
                    if d.get("inBed"):
                        out.append(sample("in_bed", d["inBed"], unit, d.get("inBedEnd") or t, d.get("inBedStart"), dev))
                elif str(d.get("value")) in ("Core", "Deep", "REM", "Asleep", "Unspecified"):
                    pieces.append(sample("sleep", d.get("qty"), unit, d.get("end") or d.get("endDate"), d.get("start") or d.get("startDate"), dev))
            elif name == "heart_rate_variability":              # Apple Health keeps this one as SDNN
                out.append(sample("hrv_sdnn", d.get("qty"), unit, t, None, dev))
            else:
                k = named(name)
                how = TYPES[k][4] if k else ""
                out.append(sample(k or name, d.get("qty"), unit, d.get("end") or t, d.get("start") or (t if how == "sum" else None), dev))
        out += _nights(pieces)
    return out


NIGHT_GAP = 3 * 3600                                                   # awake for longer: the next piece is another sleep


def _nights(pieces: list[dict]) -> list[dict]:
    """The phases of a night, sent one by one → one sleep from falling asleep to waking up. Otherwise the part before midnight would count for the day before, and the "last sleep" would be its last phase."""
    out, rows = [], []
    for x in pieces:
        a, b, v = when(x["start"]), when(x["time"]), number(x["value"])
        rows.append((str(x["device"] or ""), a, b, v, x)) if a and b and v is not None and b > a else out.append(x)      # one without its times is judged alone
    now = None
    for dev, a, b, v, x in sorted(rows, key=lambda r: (r[0], r[1], -r[2])):
        if now is None or now["device"] != x["device"] or a - now["time"] > NIGHT_GAP:
            now = {**x, "value": v, "start": a, "time": b}
            out.append(now)
        elif a >= now["time"] - 1:                                      # what overlaps is counted once
            now.update(value=now["value"] + v, time=b)
    return out


# Health Connect to Webhook: https://github.com/mcnaveen/health-connect-webhook/blob/main/docs/webhook.md (read 30 Dec 2026). array: (type, field, unit)
_HC = {"heart_rate": ("heart_rate", "bpm", "bpm"), "resting_heart_rate": ("resting_heart_rate", "bpm", "bpm"), "heart_rate_variability": ("hrv_rmssd", "rmssd_millis", "ms"), "oxygen_saturation": ("spo2", "percentage", "%"),
       "respiratory_rate": ("respiratory_rate", "rate", "/min"), "body_temperature": ("body_temperature", "celsius", "°C"), "blood_glucose": ("glucose", "mmol_per_liter", "mmol/L"), "weight": ("weight", "kilograms", "kg"),
       "body_fat": ("body_fat", "percentage", "%"), "vo2_max": ("vo2_max", "ml_per_kg_per_min", "ml/kg/min"), "steps": ("steps", "count", "steps"), "distance": ("distance", "meters", "m"), "active_calories": ("energy", "calories", "kcal")}


def _connect(d: dict) -> list[dict]:
    out = []
    for key, xs in d.items():
        if not isinstance(xs, list):
            continue
        for x in xs:
            if not isinstance(x, dict):
                continue
            meta = x.get("metadata") if isinstance(x.get("metadata"), dict) else {}
            dv = meta.get("device") if isinstance(meta.get("device"), dict) else {}
            dev = " ".join(str(dv.get(k) or "") for k in ("manufacturer", "model")).strip() or str(meta.get("data_origin") or "")
            if key in _HC:
                kind, field, unit = _HC[key]
                out.append(sample(kind, x.get("avg", x.get(field)), unit, x.get("end_time") or x.get("time"), x.get("start_time"), dev, x.get("min"), x.get("max")))
            elif key == "blood_pressure":
                out += [sample("bp_sys", x.get("systolic"), "mmHg", x.get("time"), None, dev), sample("bp_dia", x.get("diastolic"), "mmHg", x.get("time"), None, dev)]
            elif key == "sleep":
                end, total = when(x.get("session_end_time")), number(x.get("duration_seconds"))
                stages = [(str(s.get("stage") or "").lower(), number(s.get("duration_seconds"))) for s in x.get("stages") or [] if isinstance(s, dict)]
                asleep = sum(n or 0 for s, n in stages if not re.search(r"awake|out_of_bed|unknown|^[0137]$", s))
                start = end - total if end and total else None
                if asleep:
                    out.append(sample("sleep", asleep, "s", end, start, dev))
                if total:
                    out.append(sample("in_bed", total, "s", end, start, dev))      # without stages nobody knows how much of it was sleep
    return out


def _lists(d: dict) -> list[dict]:
    """An Apple Shortcut: one type, and its values and dates as lists or as one text with a line each."""
    def lines(x):
        return x if isinstance(x, list) else [y for y in str("" if x is None else x).splitlines() if y.strip()]
    vals, ts, starts, units = lines(d.get("values")), lines(d.get("dates")), lines(d.get("starts")), lines(d.get("unit") or d.get("units"))
    if len(vals) != len(ts):
        raise Bad(f"the message has {plain.many(len(vals), 'value')} but {plain.many(len(ts), 'date')}")
    starts = starts if len(starts) == len(vals) else []
    days = [date.fromtimestamp(t) for x in ts if (t := when(x))]
    if TYPES.get(named(d.get("type")) or "", ("",) * 5)[4] == "sum" and not starts and len(set(days)) < len(days):      # the phone's and the watch's pieces lie side by side
        raise Bad("several pieces of one day can't be added up, because the phone and the watch count the same steps; set Group By to Day in the Shortcut")
    unit = lambda i: units[i] if len(units) == len(vals) else units[0] if units else _tail(vals[i])                        # noqa: E731
    return [sample(d.get("type"), vals[i], unit(i), ts[i], starts[i] if starts else None, str(d.get("device") or "")) for i in range(len(vals))]


def _tail(v) -> str:
    m = re.match(r"^\s*-?[\d.,]+\s*(\D{1,14})$", str(v))
    return m[1].strip() if m else ""


def understand(body: bytes) -> tuple[list[dict], bool]:
    """Whatever a phone sends → (samples, was it only a test)."""
    try:
        return _understand(body)
    except (TypeError, ValueError, AttributeError, KeyError, RecursionError):
        raise Bad("this message has a form that BUCS doesn't know") from None


def _understand(body: bytes) -> tuple[list[dict], bool]:
    text = body.decode("utf-8", "replace").strip()
    if not text:
        return [], True
    try:
        d = json.loads(text)
    except ValueError:
        rows = [r.split(";") if ";" in r else r.split(",") for r in text.splitlines() if r.strip()]
        if rows and all(3 <= len(r) <= 4 for r in rows):                        # type;value;unit;time
            return [sample(r[0], r[1], r[2] if len(r) == 4 else "", r[-1]) for r in rows], False
        raise Bad("BUCS could not read this message; it has to be JSON") from None
    if isinstance(d, list):
        return _own(d), False
    if not isinstance(d, dict):
        raise Bad("BUCS could not read this message")
    if d.get("test") is True:
        return [], True
    data = d.get("data") if isinstance(d.get("data"), dict) else {}
    if isinstance(data.get("metrics"), list):
        return _apple(data["metrics"]), False
    if isinstance(d.get("samples"), list):
        return _own(d["samples"]), False
    if "values" in d and "dates" in d:
        return _lists(d), False
    return _connect(d), False


# ── words ──
def show(kind: str, v: float | None) -> str:
    if v is None:
        return "–"
    how = TYPES[kind][4]
    if how == "sleep":
        m = int(round(v))
        return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"
    digits = 1 if kind in ("weight", "body_temperature", "skin_temperature", "body_fat", "distance", "vo2_max") else 0
    return f"{v:,.{digits}f}"


def ago(t: float, now: float) -> str:
    s, d0, d1 = max(0, now - t), date.fromtimestamp(t), date.fromtimestamp(now)
    if s < 60:
        return "just now"
    if s < 3600:
        return plain.many(int(s // 60), "minute") + " ago"
    if s < 6 * 3600:
        return plain.many(int(s // 3600), "hour") + " ago"
    at = time.strftime("%H:%M", time.localtime(t))
    return f"today at {at}" if d0 == d1 else f"yesterday at {at}" if (d1 - d0).days == 1 else f"on {d0.day} {d0:%B} at {at}"


# ── the store ──
class Health:
    def __init__(self, folder: Path | None = None, fetch=None, now=time.time) -> None:
        self.folder, self.now, self.fetch = Path(folder or FOLDER), now, fetch or self._get
        self.db_path, self.set_path = self.folder / "health.db", self.folder / "healthlink.json"
        self.lock, self._db, self.version = threading.RLock(), None, 0
        self.live: dict[str, dict] = {}                              # Bluetooth device → its last values, in memory only
        self.minute: dict[tuple, dict] = {}                          # (type, device) → the minute being collected
        self.status: dict[str, dict] = {}                            # ultrahuman, garmin → when asked, what came
        self.tokens: dict[str, tuple] = {}                           # Garmin's one-day token: never on the disk
        self.wrong: dict[str, list] = {}
        self._sum: tuple | None = None
        self._home_seen: dict[str, tuple] = {}
        self.set = {"keep": False, "agents": {}, "home": [], "keys": {}, "inbox": []}
        try:
            d = json.loads(self.set_path.read_text(encoding="utf-8"))
            self.set.update({k: d[k] for k in self.set if isinstance(d.get(k), type(self.set[k]))})
        except (OSError, ValueError):
            pass

    @property
    def keep(self) -> bool:
        return bool(self.set["keep"])

    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.set_path, json.dumps(self.set, ensure_ascii=False, indent=1))

    def db(self, make: bool = False) -> sqlite3.Connection | None:
        if self._db is None:
            if not make and not self.db_path.exists():
                return None
            self.folder.mkdir(parents=True, exist_ok=True)
            c = sqlite3.connect(self.db_path, check_same_thread=False, isolation_level=None)
            c.execute("PRAGMA secure_delete=ON")                     # what is deleted is overwritten, not only forgotten
            c.execute("CREATE TABLE IF NOT EXISTS sample(type TEXT, src TEXT, dev TEXT, t REAL, t0 REAL, v REAL, lo REAL, hi REAL, n INTEGER, tag TEXT, got REAL, PRIMARY KEY(type, src, dev, t)) WITHOUT ROWID")
            c.execute("CREATE TABLE IF NOT EXISTS daily(type TEXT, src TEXT, dev TEXT, day TEXT, v REAL, lo REAL, hi REAL, n INTEGER, PRIMARY KEY(type, src, dev, day)) WITHOUT ROWID")
            self._db = c
        return self._db

    def close(self) -> None:
        with self.lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def rows(self) -> int:
        with self.lock:
            c = self.db()
            return c.execute("SELECT (SELECT count(*) FROM sample) + (SELECT count(*) FROM daily)").fetchone()[0] if c else 0

    def add(self, samples: list[dict], src: str, dev: str = "") -> dict:
        """→ {"kept": n, "refused": n, "why": {reason: n}}. The same reading sent twice stays one."""
        if src not in SOURCES:
            raise ValueError(src)
        if not self.keep:
            raise Bad("BUCS does not keep readings now. Switch KEEP READINGS on in SMART DEVICES.")
        now, why, good = self.now(), {}, {}

        def no(reason):
            why[reason] = why.get(reason, 0) + 1
        for s in samples[:MOST_AT_ONCE]:
            kind = named(s.get("type"))
            if kind is None:
                no("a kind of reading BUCS doesn't keep")
                continue
            sums = TYPES[kind][4] == "sum"
            v, t, t0 = number(s.get("value"), sums), when(s.get("time")), when(s.get("start"))
            if v is None:
                no("no number")
            elif t is None:
                no("no usable time; the date format has to be ISO 8601")
            elif t > now + 300:
                no("measured in the future; check the clock of the device")
            elif t < now - (RAW_DAYS - 1) * 86400:
                no(f"older than {RAW_DAYS - 1} days")
            elif t0 is not None and not 0 <= t - t0 <= 2 * 86400:
                no("its start and end don't fit")
            else:
                try:
                    v = convert(kind, v, s.get("unit"))
                    ends = [number(s.get(k), sums) for k in ("min", "max")]
                    lo, hi = [None if x is None else convert(kind, x, s.get("unit")) for x in ends]
                except Bad as e:
                    no(str(e))
                    continue
                d = re.sub(r"\s+", " ", str(s.get("device") or dev or "")).strip()[:60]
                if sums and t0 is not None and t0 < t and time.localtime(t)[3:6] == (0, 0, 0):
                    t -= 1                                            # until midnight is still the day before
                t = round(t, 3)
                good[(kind, src, d, t)] = (kind, src, d, t, None if t0 is None else round(t0, 3), v, lo, hi, max(1, int(s.get("n") or 1)), str(s.get("tag") or "at")[:8], now)
        if len(samples) > MOST_AT_ONCE:
            why["too many at once"] = len(samples) - MOST_AT_ONCE
        if good:
            with self.lock:
                c = self.db(True)
                if c.execute("SELECT count(*) FROM sample").fetchone()[0] + len(good) > MOST_ROWS:
                    raise Bad("the store is full; delete a source or a kind of reading first")
                c.execute("BEGIN")
                try:
                    # a day's total or a night that is sent again with a later end replaces the earlier one
                    c.executemany("DELETE FROM sample WHERE type=? AND src=? AND dev=? AND t0=? AND t<>?", [(r[0], r[1], r[2], r[4], r[3]) for r in good.values() if r[4] is not None])
                    c.executemany("INSERT OR REPLACE INTO sample VALUES(?,?,?,?,?,?,?,?,?,?,?)", list(good.values()))
                    c.execute("COMMIT")
                except BaseException:
                    c.execute("ROLLBACK")
                    raise
                self.version += 1
        return {"kept": len(good), "refused": sum(why.values()), "why": why}

    # ── live values of a Bluetooth device ──
    def feed(self, dev: str, state: str, samples: list[dict], battery=None) -> dict:
        """A page of this PC tells what its device says now. Heart rate comes every second: one line a minute is kept, with lowest and highest."""
        with self.lock:
            return self._feed(re.sub(r"\s+", " ", str(dev or "")).strip()[:60] or "Bluetooth device", state, samples, battery)

    def _feed(self, dev: str, state: str, samples: list[dict], battery) -> dict:
        now = self.now()
        if dev not in self.live and len(self.live) >= 20:
            self.live.pop(next(iter(self.live)))
        d = self.live.setdefault(dev, {"values": {}, "battery": None})
        d.update(state=state if state in ("live", "lost", "off") else "live", at=now)
        if isinstance(battery, (int, float)) and 0 <= battery <= 100:
            d["battery"] = int(battery)
        single, seen = [], 0
        for s in samples[:600]:
            kind, t, v = named(s.get("type")), when(s.get("time")), number(s.get("value"))
            try:
                v = convert(kind, v, s.get("unit")) if kind and v is not None else None
            except Bad:
                v = None
            if v is None or t is None or not -300 <= now - t <= RAW_DAYS * 86400:
                continue
            seen += 1
            if t >= d["values"].get(kind, {"t": 0})["t"]:
                d["values"][kind] = {"v": v, "t": t}
            if s.get("one"):                                          # a scale, a cuff, a thermometer: every reading counts
                single.append({**s, "device": dev})
                continue
            key, m = (kind, dev), int(t // 60)
            b = self.minute.get(key)
            if b and b["m"] != m:
                self._minute_over(key, b)
                b = None
            if b is None:
                b = self.minute[key] = {"m": m, "sum": 0.0, "n": 0, "lo": v, "hi": v, "t": t}
            b.update(sum=b["sum"] + v, n=b["n"] + 1, lo=min(b["lo"], v), hi=max(b["hi"], v), t=max(b["t"], t))
        if state != "live":
            self.flush(all_of=dev)
        if single and self.keep:
            self.add(single, "bluetooth", dev)
        return {"ok": True, "seen": seen}

    def _minute_over(self, key: tuple, b: dict) -> None:
        self.minute.pop(key, None)
        if self.keep:
            unit = TYPES[key[0]][1]
            try:
                self.add([{**sample(key[0], b["sum"] / b["n"], unit, b["t"], None, key[1], b["lo"], b["hi"]), "n": b["n"]}], "bluetooth", key[1])
            except Bad:
                pass

    def flush(self, all_of: str | None = None) -> None:
        with self.lock:
            for key, b in list(self.minute.items()):
                if key[1] == all_of or self.now() - b["t"] > 90:
                    self._minute_over(key, b)

    def now_values(self) -> dict:
        out: dict[str, dict] = {}
        for dev, d in list(self.live.items()):
            for k, x in list(d["values"].items()):
                if d["state"] == "live" and self.now() - x["t"] <= LIVE_FOR and x["t"] > out.get(k, {"t": 0})["t"]:
                    out[k] = {**x, "dev": dev}
        return out

    # ── arithmetic ──
    def _days(self, c, kind: str, since: str, sources: set | None) -> dict:
        """(source, device) → {day: {"v", "lo", "hi", "n"}}"""
        how, out = TYPES[kind][4], {}

        def put(src, dev, day, **x):
            if sources is None or src in sources:
                out.setdefault((src, dev), {})[day] = x
        for src, dev, day, v, lo, hi, n in c.execute("SELECT src,dev,day,v,lo,hi,n FROM daily WHERE type=? AND day>=?", (kind, since)):
            put(src, dev, day, v=v, lo=lo, hi=hi, n=n)
        if how == "mean":
            for src, dev, day, v, lo, hi, n in c.execute(
                    "SELECT src,dev,date(t,'unixepoch','localtime') d,sum(v*n)/sum(n),min(coalesce(lo,v)),max(coalesce(hi,v)),sum(n) FROM sample WHERE type=? GROUP BY src,dev,d HAVING d>=?", (kind, since)):
                put(src, dev, day, v=v, lo=lo, hi=hi, n=n)
            return out
        at, end = None, 0.0                                            # spans that overlap are counted once: the longer one
        for src, dev, day, t0, t, v in c.execute("SELECT src,dev,date(t,'unixepoch','localtime') d,coalesce(t0,t) a,t,v FROM sample WHERE type=? AND d>=? ORDER BY src,dev,d,a,t DESC", (kind, since)):
            if at != (src, dev, day):
                at, end = (src, dev, day), 0.0
            if t0 < end - 1:
                continue
            end = t
            x = out.get((src, dev), {}).get(day)
            put(src, dev, day, v=v + (x["v"] if x else 0), lo=None, hi=None, n=(x["n"] if x else 0) + 1)
        return out

    def days(self, kind: str, back: int = 14, sources: set | None = None) -> dict:
        today = date.fromtimestamp(self.now())
        with self.lock:
            c = self.db()
            got = self._days(c, kind, str(today - timedelta(days=back - 1)), sources) if c else {}
        if not got:
            return {"from": None, "others": [], "days": []}
        best = max(got, key=lambda k: (len(got[k]), max(got[k])))      # one source, the one that knows most days; never a mixture
        return {"from": best, "others": [k for k in got if k != best], "days": [{"day": d, **x} for d, x in sorted(got[best].items())]}

    def seen(self, d: dict, kind: str) -> dict | None:
        """The newest reading of the source that days() took its figures from."""
        return self.last(kind, {d["from"][0]}) if d["from"] else None

    def today(self, kind: str, d: dict) -> tuple[dict | None, dict | None]:
        """(the day so far, the newest reading of its source). The source that knows most days can be silent today, and another one is not: a new phone, a new watch."""
        day = str(date.fromtimestamp(self.now()))
        x, new = next((x for x in d["days"] if x["day"] == day), None), self.last(kind)
        if x is None and TYPES[kind][4] != "mean" and new and str(date.fromtimestamp(new["t"])) == day:
            d = self.days(kind, 1, {new["src"]})
            x = next((x for x in d["days"] if x["day"] == day), None)
        return x, self.seen(d, kind) if x else None

    def trend(self, kind: str, sources: set | None = None) -> dict:
        """Seven full days against the seven before: an average of day values, and only where at least four days of each week exist."""
        today = date.fromtimestamp(self.now())
        d = self.days(kind, 15, sources)
        by = {x["day"]: x["v"] for x in d["days"]}
        week = lambda a, b: [by[d] for i in range(a, b) if (d := str(today - timedelta(days=i))) in by]                       # noqa: E731
        a, b = week(1, 8), week(8, 15)
        if min(len(a), len(b)) < 4:
            return {"ok": False, "need": 4, "have": [len(a), len(b)]}
        x, y = sum(a) / len(a), sum(b) / len(b)
        return {"ok": True, "now": x, "before": y, "days": [len(a), len(b)], "diff": x - y, "text": self.weeks(kind, x, y), "source": SOURCES.get(d["from"][0])}

    @staticmethod
    def weeks(kind: str, x: float, y: float) -> str:
        unit = "" if TYPES[kind][4] == "sleep" else " " + TYPES[kind][1]
        a, b = show(kind, x), show(kind, y)
        gap = show(kind, abs(x - y))
        words, per = (("higher", "lower"), "") if TYPES[kind][4] == "mean" else (("more", "less"), " a day")
        same = "the same" if a == b else "about the same" if gap == show(kind, 0) else f"{gap}{unit} {words[x < y]}"
        return f"{a}{unit}{per} on average in the last 7 full days, {b}{unit} in the 7 before: {same}."

    def last(self, kind: str, sources: set | None = None) -> dict | None:
        with self.lock:
            c = self.db()
            for r in c.execute("SELECT v,t,t0,src,dev,tag,got FROM sample WHERE type=? ORDER BY t DESC", (kind,)) if c else ():
                if sources is None or r[3] in sources:
                    return dict(zip(("v", "t", "t0", "src", "dev", "tag", "got"), r))
        return None

    def kinds(self) -> list[str]:
        with self.lock:
            c = self.db()
            have = {r[0] for r in c.execute("SELECT DISTINCT type FROM sample UNION SELECT DISTINCT type FROM daily")} if c else set()
        return [k for k in ORDER if k in have]

    def summary(self) -> dict:
        """What the page shows. Kept until something new comes or a minute passes."""
        key = (self.version, int(self.now() // 60))
        if self._sum is None or self._sum[0] != key:
            out, now = [], self.now()
            for k in self.kinds():
                l, d, t = self.last(k), self.days(k), self.trend(k)
                today, s = self.today(k, d)
                out.append({"key": k, "label": TYPES[k][0], "unit": "" if TYPES[k][4] == "sleep" else TYPES[k][1], "how": TYPES[k][4],
                            "last": None if l is None else {**l, "text": show(k, l["v"]), "ago": ago(l["t"], now), "source": SOURCES.get(l["src"], l["src"])},
                            "today": today and {**today, "text": show(k, today["v"]), "ago": ago(s["got"], now) if s else "", "source": SOURCES.get(s["src"], s["src"]) if s else ""}, "days": [{**x, "text": show(k, x["v"])} for x in d["days"]],
                            "from": d["from"] and {"src": d["from"][0], "source": SOURCES.get(d["from"][0]), "dev": d["from"][1]}, "others": len(d["others"]), "trend": t})
            self._sum = (key, out)
        return {"types": self._sum[1]}

    def sources(self) -> list[dict]:
        with self.lock:
            c, now = self.db(), self.now()
            got = {r[0]: (r[1], r[2]) for r in c.execute("SELECT src,count(*),max(t) FROM sample GROUP BY src")} if c else {}
        return [{"key": k, "name": n, "readings": got.get(k, (0, 0))[0], "last": got.get(k, (0, None))[1], "ago": ago(got[k][1], now) if k in got else "", "agents": bool(self.set["agents"].get(k))} for k, n in SOURCES.items() if k in got or self.set["agents"].get(k)]

    def fold(self) -> int:
        """Readings older than 60 days become one line a day; lines older than two years go."""
        today = date.fromtimestamp(self.now())
        cut = datetime.combine(today - timedelta(days=RAW_DAYS), datetime.min.time()).timestamp()
        with self.lock:
            c = self.db()
            if c is None:
                return 0
            n = c.execute("SELECT count(*) FROM sample WHERE t<?", (cut,)).fetchone()[0]
            if n:
                limit, rows = str(today - timedelta(days=RAW_DAYS)), []
                for (k,) in c.execute("SELECT DISTINCT type FROM sample WHERE t<?", (cut,)).fetchall():
                    for (src, dev), ds in self._days(c, k, "0000", None).items():
                        rows += [(k, src, dev, d, x["v"], x["lo"], x["hi"], x["n"]) for d, x in ds.items() if d < limit]
                c.execute("BEGIN")
                c.executemany("INSERT OR REPLACE INTO daily VALUES(?,?,?,?,?,?,?,?)", rows)
                c.execute("DELETE FROM sample WHERE t<?", (cut,))
                c.execute("COMMIT")
                self.version += 1
            c.execute("DELETE FROM daily WHERE day<?", (str(today - timedelta(days=DAY_DAYS)),))
            return n

    def delete(self, src: str = "", kind: str = "") -> int:
        with self.lock:
            for d in (self.live, self.minute):
                d.clear()
            c, self.version = self.db(), self.version + 1
            if c is None:
                return 0
            if not src and not kind:
                n = self.rows()
                self.close()
                self.db_path.unlink(missing_ok=True)
                return n
            kinds = ("bp_sys", "bp_dia") if kind in ("bp_sys", "bp_dia") else (kind,)
            q, a = [], []
            if src:
                q.append("src=?")
                a.append(src)
            if kind:
                q.append(f"type IN ({','.join('?' * len(kinds))})")
                a += kinds
            n = sum(c.execute(f"DELETE FROM {tab} WHERE {' AND '.join(q)}", a).rowcount for tab in ("sample", "daily"))
            c.execute("VACUUM")
            return n

    def export(self, form: str = "json") -> str:
        with self.lock:
            c = self.db()
            rows = c.execute("SELECT type,v,lo,hi,n,t0,t,src,dev,tag FROM sample ORDER BY t").fetchall() if c else []
            old = c.execute("SELECT type,day,v,lo,hi,n,src,dev FROM daily ORDER BY day").fetchall() if c else []
        iso = lambda t: datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds") if t else None                  # noqa: E731
        items = [{"type": r[0], "value": round(r[1], 4), "unit": TYPES[r[0]][1], "min": r[2], "max": r[3], "readings": r[4], "start": iso(r[5]), "time": iso(r[6]), "source": r[7], "device": r[8], "tag": r[9]} for r in rows if r[0] in TYPES]
        days = [{"type": r[0], "day": r[1], "value": round(r[2], 4), "unit": TYPES[r[0]][1], "min": r[3], "max": r[4], "readings": r[5], "source": r[6], "device": r[7]} for r in old if r[0] in TYPES]
        if form != "csv":
            return json.dumps({"made": iso(self.now()), "samples": items, "days": days}, ensure_ascii=False, indent=1)
        f = io.StringIO()
        w = csv.writer(f)
        w.writerow(["type", "value", "unit", "min", "max", "readings", "start", "time", "source", "device"])
        safe = lambda s: "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s                                          # noqa: E731  a spreadsheet would run it
        for x in items:
            w.writerow([x["type"], x["value"], x["unit"], x["min"], x["max"], x["readings"], x["start"] or "", x["time"], x["source"], safe(x["device"])])
        for x in days:
            w.writerow([x["type"], x["value"], x["unit"], x["min"], x["max"], x["readings"], "", x["day"], x["source"], safe(x["device"])])
        return f.getvalue()

    # ── the write-only address ──
    def new_address(self, name: str, kind: str) -> dict:
        if kind not in ("iphone", "android"):
            raise Bad("choose iPhone or Android")
        if len(self.set["inbox"]) >= MOST_ADDRESSES:
            raise Bad(f"{MOST_ADDRESSES} addresses are in use; remove one first")
        raw = secrets.token_urlsafe(24)
        self.set["inbox"].append({"id": secrets.token_hex(4), "name": " ".join(str(name or "").split())[:32] or SOURCES[kind], "kind": kind, "hash": _h(raw), "made": self.now(), "last": None, "n": 0, "said": ""})
        self.set["keep"] = True
        self.save()
        return {"id": self.set["inbox"][-1]["id"], "key": raw}

    def who(self, raw: str) -> dict | None:
        h = _h(raw or "")
        return next((x for x in self.set["inbox"] if secrets.compare_digest(x["hash"], h)), None)

    def locked(self, ip: str) -> bool:
        self.wrong = {k: w for k, ts in self.wrong.items() if (w := [t for t in ts if self.now() - t < 600])}
        return len(self.wrong.get(ip, [])) >= 10

    def take(self, x: dict, body: bytes) -> dict:
        samples, test = understand(body)
        if test:
            x.update(last=self.now(), said="test arrived")
            self.save()
            return {"ok": True, "test": True, "kept": 0}
        r = self.add(samples, x["kind"], "")
        x.update(last=self.now(), n=x["n"] + r["kept"], said=_told(r))
        self.save()
        return {"ok": True, **r}

    # ── what agents may read ──
    def allowed(self) -> set:
        return {k for k, v in self.set["agents"].items() if v}

    def withheld(self) -> bool:
        """Is there a reading, kept or live, of a source that agents may not read?"""
        try:
            with self.lock:
                c = self.db()
                have = {r[0] for r in c.execute("SELECT DISTINCT src FROM sample UNION SELECT DISTINCT src FROM daily")} if c else set()
        except sqlite3.Error:
            return True                                              # a damaged store: nobody can say whose readings are on the screen
        return bool((have | ({"bluetooth"} if any(d["values"] for d in list(self.live.values())) else set())) - self.allowed())      # also a strap that has just gone quiet: its last value still stands there

    def for_agents(self) -> dict:
        ok = self.allowed()
        if not ok:
            return {}
        out, now = {}, self.now()
        for k in self.kinds():
            l = self.last(k, ok)
            if l is None:
                continue
            t = self.trend(k, ok)
            unit = "" if TYPES[k][4] == "sleep" else " " + TYPES[k][1]
            d = self.days(k, 7, ok)                                  # its source can be another one than that of the last reading
            out[TYPES[k][0]] = {"last": f"{show(k, l['v'])}{unit}, {_when_said(l, now)}", "source": SOURCES.get(l["src"]), "last_days": {x["day"]: show(k, x["v"]) for x in d["days"]}, "last_days_source": SOURCES.get(d["from"][0]) if d["from"] else None,
                                **({"weeks": t["text"], "weeks_source": t["source"]} if t["ok"] else {})}
        return out

    # ── Ultrahuman and Garmin: one key each ──
    async def _get(self, method: str, url: str, headers: dict, params: dict | None = None) -> tuple[int, str]:
        import httpx
        async with httpx.AsyncClient(timeout=25, trust_env=False, follow_redirects=False) as c:
            r = await c.request(method, url, headers={"Accept": "application/json", "User-Agent": "BUCS", **headers}, params=params)
            return r.status_code, r.text[:8_000_000]

    async def connect(self, src: str, key: str) -> dict:
        key = str(key or "").strip()
        if src not in MAKERS:
            raise Bad("BUCS has no key connection for that")
        if not re.fullmatch(r"[\x21-\x7e]{12,4096}", key):
            raise Bad("that does not look like a key; copy it as a whole")
        old = (self.set["keys"].get(src), self.set["keep"])
        self.set["keys"][src], self.set["keep"] = {"key": key, "made": self.now()}, True
        self.tokens.pop(src, None)
        try:
            r = await self.sync(src)
        except Exception as e:
            if old[0]:
                self.set["keys"][src] = old[0]
            else:
                self.set["keys"].pop(src, None)
            self.set["keep"] = old[1]
            self.status.pop(src, None)
            raise Bad(str(e) if isinstance(e, Bad) else f"{SOURCES[src]}: {plain.why(e)}") from e
        self.save()
        return r

    async def sync(self, src: str) -> dict:
        k, st = self.set["keys"].get(src), self.status.setdefault(src, {"fails": 0})
        if not k:
            raise Bad(f"{SOURCES[src]} is not connected")
        st["asked"] = self.now()
        try:
            samples = await MAKERS[src][0](self, k["key"])
            r = await asyncio.to_thread(self.add, samples, src)
        except Exception as e:
            st.update(fails=st["fails"] + 1, error=str(e) if isinstance(e, Bad) else plain.why(e))
            raise
        st.update(fails=0, error="", came=self.now(), said=_told(r) if samples else f"{SOURCES[src]} answered, but with no figure BUCS knows")
        return {"ok": True, **r, "said": st["said"]}

    def due(self, src: str) -> bool:
        st = self.status.get(src) or {"fails": 0}
        pause = MAKERS[src][1] if not st["fails"] else min(6 * 3600, 600 * 2 ** (st["fails"] - 1))
        return self.now() - (st.get("asked") or 0) >= pause

    # ── Home Assistant: figures of the phone app, a scale, a watch, that the operator ticked ──
    def home_offers(self, home) -> list[dict]:
        out = []
        for e, s in list((getattr(home, "states", None) or {}).items()):
            kind = home_kind(e)
            unit, v = (s.get("a") or {}).get("unit_of_measurement"), number(s.get("s"))
            if kind is None:
                continue
            try:
                fine = v is not None and convert(kind, v, unit or ("" if TYPES[kind][6] else TYPES[kind][1])) is not None
            except Bad:
                fine = v is None and bool(unit)
            if fine or s.get("s") in ("unknown", "unavailable"):
                out.append({"id": e, "name": home.name(e), "type": kind, "label": TYPES[kind][0], "value": f"{s.get('s')} {unit or ''}".strip() if v is not None else "no value now", "on": e in self.set["home"]})
        return sorted(out, key=lambda x: (ORDER.index(x["type"]), x["name"]))[:60]

    def take_home(self, home) -> int:
        """Home Assistant's own time of the last update if homelink kept it ("at"); otherwise the time BUCS heard it, and it is labelled so."""
        n = 0
        for e in self.set["home"]:
            s = (getattr(home, "states", None) or {}).get(e)
            kind = home_kind(e)
            v = number(s.get("s")) if s else None
            if kind is None or v is None:
                continue
            t, tag, dev = s.get("at") or s.get("t"), "at" if s.get("at") else "heard", home.name(e)
            how, t0 = TYPES[kind][4], None
            if how != "mean":
                t0 = datetime.combine(date.fromtimestamp(t), datetime.min.time()).timestamp()
            if self._home_seen.get(e) == (v, t):
                continue
            if tag == "heard":                                        # after a restart an old value would look new
                with self.lock:
                    c = self.db()
                    r = c.execute("SELECT v FROM sample WHERE type=? AND src='home' AND dev=? ORDER BY t DESC LIMIT 1", (kind, dev)).fetchone() if c else None
                try:
                    if r and abs(r[0] - convert(kind, v, (s.get("a") or {}).get("unit_of_measurement") or "")) < 1e-6:
                        continue
                except Bad:
                    continue
            self._home_seen[e] = (v, t)
            n += self.add([sample(kind, v, (s.get("a") or {}).get("unit_of_measurement") or "", t, t0, dev, tag="day" if t0 else tag)], "home", dev)["kept"]
        return n


def _h(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _told(r: dict) -> str:
    s = plain.many(r["kept"], "reading") + " kept"
    return s + (f", {r['refused']} refused: " + "; ".join(f"{n} × {w}" for w, n in sorted(r["why"].items(), key=lambda x: -x[1])[:3]) if r["refused"] else "")


def _when_said(l: dict, now: float) -> str:
    if l["tag"] == "day" or l["t0"] and l["t"] - l["t0"] > 20 * 3600:
        d = date.fromtimestamp(l["t0"] or l["t"])
        return f"for {d.day} {d:%B}"
    return ("reported " if l["tag"] == "heard" else "measured ") + ago(l["t"], now)


# the names come from https://companion.home-assistant.io/docs/core/sensors/ and the Withings integration (read 30 Dec 2026)
_HOME = [(re.compile(p), k) for p, k in (
    (r"resting_heart_rate$", "resting_heart_rate"), (r"heart_rate_variability$", "hrv"), (r"(?<!walking_)heart_rate$|heart_pulse$", "heart_rate"), (r"(?:blood_oxygen|oxygen_saturation|spo2)$", "spo2"), (r"respiratory_rate$", "respiratory_rate"),
    (r"(?:systolic_blood_pressure|blood_pressure_systolic)$", "bp_sys"), (r"(?:diastolic_blood_pressure|blood_pressure_diastolic)$", "bp_dia"), (r"blood_glucose$", "glucose"), (r"(?<!basal_)body_temperature$", "body_temperature"), (r"(?:^|_)weight$", "weight"),
    (r"body_fat(?:_percentage)?$", "body_fat"), (r"vo2_max$", "vo2_max"), (r"(?:daily|health)_steps$|steps_today$", "steps"), (r"(?:daily_distance|walking_running_distance)$", "distance"), (r"sleep_duration$", "sleep"))]


def home_kind(entity: str) -> str | None:
    if not entity.startswith("sensor."):
        return None
    return next((k for p, k in _HOME if p.search(entity[7:])), None)


def _answer(status: int, text: str, who: str):
    if status in (401, 403):
        raise Bad(f"{who} refused this key. Make a new one and paste it here.")
    if status == 404 and who == "Ultrahuman":
        raise Bad("Ultrahuman does not know this key or it may not read your data.")
    if status == 429:
        raise Bad(f"{who} asks to wait: too many questions.")
    if status != 200:
        raise Bad(f"{who} has a problem of its own (HTTP {status}).")
    try:
        return json.loads(text) if text.strip() else None
    except ValueError:
        raise Bad(f"{who}'s answer could not be read.") from None


async def ultrahuman(h: Health, key: str) -> list[dict]:
    """https://www.ultrahuman.com/developers/api/ (read 30 Dec 2026): the token goes into Authorization without "Bearer"; one question covers 7 days at most."""
    now = h.now()
    status, text = await h.fetch("GET", "https://partner.ultrahuman.com/api/v1/partner/daily_metrics", {"Authorization": key}, {"start_epoch": int(now - 6.9 * 86400), "end_epoch": int(now)})
    d = _answer(status, text, "Ultrahuman")
    days = ((d or {}).get("data") or {}).get("metrics") if isinstance(d, dict) else None
    if not isinstance(days, dict):
        raise Bad("Ultrahuman's answer has another form than its documentation says.")
    out = []
    lists = {"hr": ("heart_rate", "bpm"), "hrv": ("hrv", "ms"), "spo2": ("spo2", "%"), "temp": ("skin_temperature", "°C"), "glucose": ("glucose", "mg/dL")}
    ones = {"recovery_index": ("recovery", "points"), "recovery": ("recovery", "points"), "vo2_max": ("vo2_max", "")}
    for day, xs in days.items():
        for x in xs if isinstance(xs, list) else []:
            o = x.get("object") if isinstance(x, dict) and isinstance(x.get("object"), dict) else {}
            kind, vals = x.get("type") if isinstance(x, dict) else None, [v for v in o.get("values") or [] if isinstance(v, dict)]
            a = when(o.get("day_start_timestamp")) or when(day)
            whole = min(now, a + 86399) if a else None
            if kind in lists:
                out += [sample(lists[kind][0], v.get("value"), lists[kind][1], v.get("timestamp")) for v in vals if v.get("value")]
            elif kind == "steps" and o.get("total") is not None and a:
                out.append(sample("steps", o["total"], "steps", whole, a, tag="day"))
            elif kind == "night_rhr" and o.get("avg") and a:
                out.append(sample("resting_heart_rate", o["avg"], "bpm", whole, a, tag="day"))
            elif kind == "total_sleep" and o.get("value") and a:
                out.append(sample("sleep", o["value"], o.get("unit") or "s", whole, a, tag="day"))
            elif kind == "sleep" and o.get("score") and a:
                out.append(sample("sleep_score", o["score"].get("value") if isinstance(o["score"], dict) else o["score"], "points", whole, a, tag="day"))
            elif kind in ones and o.get("value") and a:
                out.append(sample(ones[kind][0], o["value"], ones[kind][1], whole, a, tag="day"))
    return out


GARMIN = "https://personal.connectapi.garmin.com"        # host and paths: https://github.com/garmin/connect-personal-api-python (Apache-2.0, read 30 Dec 2026; no code taken)
# Garmin publishes the paths but not the form of the answers, so each figure is looked for by the names Garmin uses for it, and nothing is guessed
_G = (("/usersummary-service/v2/dailysummaries", {"startDate": "a", "endDate": "b"}, (("steps", "steps", ("totalSteps", "steps")), ("resting_heart_rate", "bpm", ("restingHeartRate",)), ("spo2", "%", ("averageSpo2", "averageSpO2")))),
      ("/sleep-service/sleep/dailySleepSummariesByDate", {"startDate": "a", "endDate": "b"}, (("sleep", "s", ("sleepTimeSeconds", "totalSleepSeconds", "sleepTimeInSeconds")),)),
      ("/hrv-service/hrv/daily/{a}/{b}", {}, (("hrv", "ms", ("lastNightAvg",)),)),
      ("/usersummary-service/stats/stress/daily/{a}/{b}", {}, (("stress", "points", ("overallStressLevel", "averageStressLevel", "avgStressLevel")),)),
      ("/metrics-service/metrics/maxmet/daily/{a}/{b}", {}, (("vo2_max", "", ("vo2MaxPreciseValue", "vo2MaxValue")),)),
      ("/weight-service/weight/range/{a}/{b}", {"includeAll": "true"}, (("weight", "g", ("weight",)),)))
_DAY = ("calendarDate", "summaryDate", "date")


def garmin_days(data) -> list[tuple[str, dict]]:
    """Every part of the answer that belongs to one day, as (day, part)."""
    out, todo = [], [data]
    while todo:
        x = todo.pop()
        if isinstance(x, list):
            todo += x
        elif isinstance(x, dict):
            day = next((x[k] for k in _DAY if isinstance(x.get(k), str) and re.match(r"\d{4}-\d\d-\d\d", x[k])), None)
            out += [(day[:10], x)] if day else []
            todo += [] if day else [v for v in x.values() if isinstance(v, (dict, list))]
    return out


def garmin_value(part: dict, names: tuple) -> float | None:
    todo = [part]
    while todo:
        x = todo.pop(0)
        for k in names:
            if isinstance(x.get(k), (int, float)) and not isinstance(x.get(k), bool) and x[k] > 0:
                return float(x[k])
        todo += [v for v in x.values() if isinstance(v, dict)]
    return None


async def garmin(h: Health, key: str) -> list[dict]:
    now, tok = h.now(), h.tokens.get("garmin")
    if tok is None or tok[1] - now < 3600:                                # the day-long token is kept: its address is slow and refuses frequent callers
        status, text = await h.fetch("POST", GARMIN + "/personalapitoken-service/personal-api/personal-api-key/token", {"Accept": "*/*", "Authorization": f"ApiKey {key}"})
        if status != 200:
            _answer(status, "", "Garmin")
        raw = text.strip().strip('"')
        try:
            part = raw.split(".")[1]
            end = float(json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["exp"])
        except (IndexError, ValueError, KeyError, TypeError):
            raise Bad("Garmin's answer to the key could not be read.") from None
        tok = h.tokens["garmin"] = (raw, end)
    b = date.fromtimestamp(now)
    a, out, bad = b - timedelta(days=6), [], []
    for path, params, wants in _G:
        status, text = await h.fetch("GET", GARMIN + path.format(a=a, b=b), {"Authorization": f"Bearer {tok[0]}"}, {k: {"a": str(a), "b": str(b)}.get(v, v) for k, v in params.items()} or None)
        if status == 401:
            h.tokens.pop("garmin", None)
        if status == 204:
            continue
        try:
            data = _answer(status, text, "Garmin")
        except Bad as e:
            bad.append(e)
            if status in (401, 429):
                break
            continue
        for day, part in garmin_days(data):
            t0 = when(day)
            for kind, unit, names in wants:
                v = garmin_value(part, names)
                if v is not None and t0 and t0 <= now:
                    out.append(sample(kind, v, unit, min(now, t0 + 86399), t0, tag="day"))
    if bad and not out:
        raise bad[0]
    return out


MAKERS = {"ultrahuman": (ultrahuman, 3600), "garmin": (garmin, 2 * 3600)}


# ── who may, and the routes ──
def get(state: dict) -> Health:
    if "healthlink" not in state:
        state["healthlink"] = Health()
    return state["healthlink"]


class Feed(BaseModel):
    device: str = ""
    state: str = "live"
    battery: float | None = None
    samples: list = []


class Set(BaseModel):
    keep: bool | None = None
    agents: dict | None = None
    home: list | None = None


class Key(BaseModel):
    source: str
    key: str = ""


class Address(BaseModel):
    name: str = ""
    kind: str = "iphone"


class One(BaseModel):
    id: str


class Gone(BaseModel):
    source: str = ""
    type: str = ""
    all: bool = False


class Phone(BaseModel):
    samples: list = []


PRIVATE = {"ok": False, "private": True, "error": "Health readings are shown to the commander at this PC, and on a phone with FULL CONTROL over the encrypted address."}


async def body_of(request: Request, most: int = MOST_BYTES) -> bytes:
    buf = bytearray()
    async for part in request.stream():
        buf += part
        if len(buf) > most:
            raise Bad("the message is too big; send fewer days at once")
    return bytes(buf)


async def address(ctx) -> str | None:
    """This PC's encrypted address in the operator's own Tailscale, or None."""
    fn = ctx.get("links")
    if fn is None:
        import mobile
        fn = mobile.links
    best = next((x for x in (await fn())["links"] if x.get("secure")), None)
    return best["url"][:-2] if best else None


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]
    hands = ctx.get("hands") or ctx["host_only"]

    def mine(request: Request) -> bool:
        return bool(ctx["commander"]() and hands(request))

    def here(request: Request):
        """Switches, keys and deleting stay at the PC."""
        if not ctx["commander"]() or not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "This is done at the PC itself, by the commander."}, status_code=403)
        return None

    async def news():
        if st.get("hub"):
            await st["hub"].broadcast({"type": "gear"})                    # that something changed, never what

    def status(h: Health) -> dict:
        now = h.now()
        k = {s: {"name": SOURCES[s], "on": s in h.set["keys"], **{x: (h.status.get(s) or {}).get(x) for x in ("came", "error", "said")}} for s in MAKERS}
        return {"keep": h.keep, "readings": h.rows(), "keys": k, "inbox": [{**{y: x[y] for y in ("id", "name", "kind", "made", "last", "n", "said")}, "ago": ago(x["last"], now) if x["last"] else ""} for x in h.set["inbox"]],
                "home": len(h.set["home"]), "sources": h.sources(), "live": {k: {**x, "ago": ago(x["t"], now)} for k, x in h.now_values().items()}, "raw_days": RAW_DAYS}

    @r.get("/api/healthlink")
    async def show_all(request: Request):
        if not mine(request):
            return JSONResponse(PRIVATE, status_code=403)
        h = get(st)
        s = await asyncio.to_thread(lambda: {**status(h), **h.summary()})
        return nethttp.quick_json({"ok": True, **s, "here": ctx["host_only"](request)})

    @r.get("/api/healthlink/type/{kind}")
    async def one_type(kind: str, request: Request, days: int = 60):
        if not mine(request):
            return JSONResponse(PRIVATE, status_code=403)
        if kind not in TYPES:
            return JSONResponse({"ok": False, "error": "no such reading"}, status_code=404)
        h = get(st)

        def look():
            d = h.days(kind, max(7, min(DAY_DAYS, days)))
            with h.lock:
                c = h.db()
                rows = c.execute("SELECT t0,t,v,lo,hi,src,dev,tag FROM sample WHERE type=? ORDER BY t DESC LIMIT 40", (kind,)).fetchall() if c else []
            return {"days": [{**x, "text": show(kind, x["v"])} for x in d["days"]], "last": [{"t0": x[0], "t": x[1], "text": show(kind, x[2]), "lo": x[3], "hi": x[4], "source": SOURCES.get(x[5]), "dev": x[6], "tag": x[7]} for x in rows]}
        return nethttp.quick_json({"ok": True, "key": kind, "label": TYPES[kind][0], "unit": TYPES[kind][1], "how": TYPES[kind][4], **await asyncio.to_thread(look)})

    @r.post("/api/healthlink/live")
    async def live(req: Feed, request: Request):
        if not mine(request):
            return JSONResponse(PRIVATE, status_code=403)
        h = get(st)
        if not h.keep:
            return {"ok": True, "seen": 0, "keep": False}
        try:
            return {**await asyncio.to_thread(h.feed, req.device, req.state, [s for s in req.samples if isinstance(s, dict)], req.battery), "keep": True}
        except Bad as e:
            return {"ok": False, "error": str(e)}

    @r.post("/api/healthlink/settings")
    async def settings(req: Set, request: Request):
        if g := here(request):
            return g
        h = get(st)
        if req.keep is not None:
            h.set["keep"] = req.keep
            if not req.keep:
                h.live.clear()
                h.minute.clear()
        if req.agents is not None:
            h.set["agents"].update({k: bool(v) for k, v in req.agents.items() if k in SOURCES})
        if req.home is not None:
            h.set["home"] = [str(e) for e in req.home if home_kind(str(e))][:60]
            h.set["keep"] = h.set["keep"] or bool(h.set["home"])
        await asyncio.to_thread(h.save)
        await ctx["audit"]("health.settings", "readings are " + ("kept" if h.keep else "not kept") + "; agents may read " + (plain.many(len(h.allowed()), "source") if h.allowed() else "nothing"))      # which ones stands in the section: the audit is open to everybody who is signed in
        await news()
        return {"ok": True, **await asyncio.to_thread(status, h)}

    @r.post("/api/healthlink/key")
    async def key(req: Key, request: Request):
        if g := here(request):
            return g
        try:
            res = await get(st).connect(req.source, req.key)
        except Bad as e:
            return {"ok": False, "error": str(e)}
        await ctx["audit"]("health.connect", "a source was connected")
        await news()
        return res

    @r.post("/api/healthlink/key/remove")
    async def key_off(req: Key, request: Request):
        if g := here(request):
            return g
        h = get(st)
        if h.set["keys"].pop(req.source, None) is None:
            return {"ok": False, "error": "it is not connected"}
        h.tokens.pop(req.source, None)
        h.status.pop(req.source, None)
        await asyncio.to_thread(h.save)
        await ctx["audit"]("health.disconnect", "a source was taken away")
        await news()
        return {"ok": True}

    @r.post("/api/healthlink/sync")
    async def sync(req: Key, request: Request):
        if not mine(request):
            return JSONResponse(PRIVATE, status_code=403)
        h = get(st)
        if req.source not in MAKERS:
            return {"ok": False, "error": "there is nothing to fetch from"}
        last = (h.status.get(req.source) or {}).get("asked") or 0
        if h.now() - last < 60:
            return {"ok": False, "error": "asked less than a minute ago"}
        try:
            res = await h.sync(req.source)
        except Exception as e:
            return {"ok": False, "error": str(e) if isinstance(e, Bad) else f"{SOURCES[req.source]}: {plain.why(e)}"}
        await news()
        return res

    @r.post("/api/healthlink/address")
    async def make(req: Address, request: Request):
        if g := here(request):
            return g
        base = await address(ctx)
        if base is None:
            return {"ok": False, "need": "mobile", "error": "This PC has no encrypted address yet, and health data is never taken over an open one. MOBILE COMMAND shows the two steps with Tailscale."}
        h = get(st)
        try:
            n = h.new_address(req.name, req.kind)
        except Bad as e:
            return {"ok": False, "error": str(e)}
        await ctx["audit"]("health.address", f"a write-only address for {req.kind}")
        await news()
        import qr
        link = f"{base}/healthlink/setup#{req.kind[0]}.{n['key']}"
        return JSONResponse({"ok": True, "id": n["id"], "key": n["key"], "url": f"{base}/api/healthlink/in", "link": link, "qr": qr.svg(link)}, headers={"Cache-Control": "no-store"})

    @r.post("/api/healthlink/address/remove")
    async def unmake(req: One, request: Request):
        if g := here(request):
            return g
        h = get(st)
        left = [x for x in h.set["inbox"] if x["id"] != req.id]
        if len(left) == len(h.set["inbox"]):
            return {"ok": False, "error": "no such address"}
        h.set["inbox"] = left
        await asyncio.to_thread(h.save)
        await ctx["audit"]("health.address", "a write-only address was removed")
        await news()
        return {"ok": True}

    @r.post("/api/healthlink/in")
    async def intake(request: Request):
        h, ip = get(st), request.client.host if request.client else ""
        if request.url.scheme != "https" and not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "Only over the encrypted address (https)."}, status_code=403)
        if h.locked(ip):
            return JSONResponse({"ok": False, "error": "Too many wrong keys. Wait ten minutes."}, status_code=429, headers={"Retry-After": "600"})
        a = request.headers.get("authorization", "")
        x = h.who((a[7:] if a.lower().startswith("bearer ") else request.headers.get("x-bucs-key", "")).strip())
        if x is None:
            h.wrong.setdefault(ip, []).append(h.now())
            return JSONResponse({"ok": False, "error": "This key is not known. Make a new address in SMART DEVICES."}, status_code=403)
        try:
            res = await asyncio.to_thread(h.take, x, await body_of(request))
        except Bad as e:
            x.update(last=h.now(), said=str(e))
            return JSONResponse({"ok": False, "error": str(e)}, status_code=409 if not h.keep else 422)
        await news()
        return res

    @r.post("/api/healthlink/phone")
    async def phone(req: Phone, request: Request):
        """The BUCS app on a remembered phone. {"samples": [{"type", "value", "unit", "time", "start"?, "device"?}]}"""
        p = ctx["auth"].phone(request.cookies.get("bucs_phone", "")) if ctx.get("auth") else None
        if p is None or request.url.scheme != "https" and not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "Only a remembered phone, over the encrypted address."}, status_code=403)
        h = get(st)
        try:
            res = await asyncio.to_thread(h.add, _own(req.samples), "app", p.get("name") or "phone")
        except Bad as e:
            return JSONResponse({"ok": False, "keep": h.keep, "error": str(e)}, status_code=409)
        await news()
        return {"ok": True, **res}

    @r.get("/api/healthlink/export")
    async def export(request: Request, form: str = "json"):
        if g := here(request):
            return g
        form = "csv" if form == "csv" else "json"
        text = await asyncio.to_thread(get(st).export, form)
        await ctx["audit"]("health.export", form)
        return Response(text.encode("utf-8-sig" if form == "csv" else "utf-8"), media_type="text/csv" if form == "csv" else "application/json",
                        headers={"Content-Disposition": f'attachment; filename="bucs-health-{date.today()}.{form}"', "Cache-Control": "no-store"})

    @r.post("/api/healthlink/delete")
    async def delete(req: Gone, request: Request):
        if g := here(request):
            return g
        if not req.all and req.source not in SOURCES and req.type not in TYPES:
            return {"ok": False, "error": "say what to delete"}
        n = await asyncio.to_thread(get(st).delete, "" if req.all else req.source, "" if req.all else req.type)
        await ctx["audit"]("health.delete", "all readings" if req.all else "the readings of one source" if req.source in SOURCES else "the readings of one kind")
        await news()
        return {"ok": True, "deleted": n}

    @r.get("/healthlink/setup")
    def setup():
        return HTMLResponse(SETUP, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                                            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'"})

    return r


async def turn(h: Health, st: dict, folded, home=None):
    """One round. Each part for itself: a full store or a refused key must not keep the rest from working. → the day of the last folding"""
    async def news():
        if st.get("hub"):
            await st["hub"].broadcast({"type": "gear"})

    today = date.fromtimestamp(h.now())
    with contextlib.suppress(Exception):
        await asyncio.to_thread(h.flush)
    if folded != today:                                                  # first, because it makes room
        with contextlib.suppress(Exception):
            await asyncio.to_thread(h.fold)
            folded = today
    if h.keep and h.set["home"]:
        with contextlib.suppress(Exception):
            if home is None:
                import homelink
                home = homelink.first
            if (ha := home()) is not None and await asyncio.to_thread(h.take_home, ha):
                await news()
    for src in list(h.set["keys"]) if h.keep else ():
        if src in MAKERS and h.due(src):
            with contextlib.suppress(Exception):                          # the reason is on the card (status[…]["error"])
                await h.sync(src)
                await news()
    return folded


async def start(ctx) -> None:
    h, folded = get(ctx["state"]), None
    while True:
        folded = await turn(h, ctx["state"], folded)
        await asyncio.sleep(30)


SETUP = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="robots" content="noindex"><title>BUCS · HEALTH LINK</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:radial-gradient(120% 60% at 50% 0,#0b2540,#02060d 60%);background-color:#02060d;color:#c8e6ff;font:500 17px/1.5 system-ui,sans-serif;padding:max(22px,env(safe-area-inset-top)) 18px 40px}
main{max-width:560px;margin:0 auto}h1{font-size:22px;letter-spacing:.08em;color:#00d9ff;margin:0 0 4px}h2{font-size:14px;letter-spacing:.14em;color:#ff9a3d;margin:26px 0 8px}p{margin:6px 0}small{color:#7fa6c4}
.b{display:flex;gap:8px;align-items:center;border:1px solid #14507c;border-radius:12px;background:rgba(6,18,31,.8);padding:10px 12px;margin:8px 0}.b code{flex:1;min-width:0;overflow-wrap:anywhere;font:500 14px/1.4 ui-monospace,monospace}
button{min-height:44px;padding:0 16px;border-radius:10px;border:1px solid #00d9ff;background:rgba(0,217,255,.12);color:#dff6ff;font:700 13px system-ui,sans-serif;letter-spacing:.08em}button.w{width:100%;margin-top:10px}ol{padding-left:22px;margin:6px 0}li{margin:8px 0}b{color:#fff}
#say{min-height:24px;font-weight:600}.ok{color:#50fa7b}.bad{color:#ffb86c}details{border:1px solid #0d3a5a;border-radius:12px;padding:10px 12px;margin:10px 0}summary{font-weight:700;cursor:pointer;min-height:30px}</style></head><body><main>
<h1>HEALTH LINK</h1><p id="lead">This phone gets an address that can only hand readings in. It can never read anything from your PC.</p>
<div id="has" hidden><h2>1 · ADDRESS AND KEY</h2><div class="b"><code id="url"></code><button type="button" data-c="url">COPY</button></div><div class="b"><code id="key"></code><button type="button" data-c="key">COPY</button></div>
<button type="button" class="w" id="test">TEST THE CONNECTION</button><p id="say" role="status"></p>
<div id="i" hidden><h2>2 · APPLE HEALTH</h2><details open><summary>Free: with the Shortcuts app</summary><ol><li>Open <b>Shortcuts</b>, press <b>+</b>, add <b>Find Health Samples</b>. Type: <b>Heart Rate</b>. Add the filter <b>Start Date is in the last 1 day</b>, and a limit of 500.</li>
<li>Add <b>Get Contents of URL</b> and paste the address above. Open its arrow: Method <b>POST</b>.</li><li>Headers: add <b>Authorization</b> with the text <b>Bearer</b>, a space, and your key.</li>
<li>Request Body <b>JSON</b>, four text fields:<br><b>type</b> = heart_rate<br><b>values</b> = Health Samples, then tap it and choose <b>Value</b><br><b>dates</b> = Health Samples, choose <b>Start Date</b>, date format <b>ISO 8601</b> with the time<br><b>unit</b> = count/min</li>
<li>Press play once and allow the access. The answer says how many readings were kept.</li><li>Under <b>Automation</b> let it run at a time of day, or when you open an app you use often. An iPhone that is locked keeps its health data closed, so a run may wait until you unlock it.</li></ol>
<p><small>Other types: resting_heart_rate, blood_oxygen, step_count, weight (unit kg or lb), respiratory_rate, blood_glucose (unit mg/dL or mmol/L). Copy the shortcut and change type and unit.</small></p><p><small>Steps are a sum: for step_count also set <b>Group By</b> to <b>Day</b>, and choose one <b>Source</b>, your watch or your iPhone. Otherwise both count the same steps.</small></p></details>
<details><summary>Paid app: Health Auto Export</summary><ol><li>New automation, type <b>REST API</b>, paste the address.</li><li>Under HTTP Headers: key <b>Authorization</b>, value <b>Bearer</b>, a space, and your key.</li><li>Format <b>JSON</b>, version 2. Choose the metrics, then <b>Run Now</b>.</li></ol></details></div>
<div id="a" hidden><h2>2 · HEALTH CONNECT</h2><p>Oura, Samsung Health, Fitbit, Garmin Connect, Withings and others write into Health Connect on your phone. Switch that on in the maker's app first.</p><details open><summary>With the app HC Webhook</summary><ol>
<li>Install <b>HC Webhook</b> (by Naveen Mathivanan, not by BUCS; a paid app on Google Play, and free as a package on its GitHub page) and allow the kinds of data you want.</li><li>Webhooks, <b>+</b>: paste the address. Format <b>JSON</b>.</li><li>Custom header: name <b>Authorization</b>, value <b>Bearer</b>, a space, and your key.</li><li>Interval 30 or 60 minutes, save, then <b>Sync Now</b>.</li></ol></details>
<details><summary>With the Home Assistant app</summary><p>If you use Home Assistant: in its phone app under Settings, Companion app, Manage sensors, switch the Health Connect sensors on. Then tick them in SMART DEVICES. No key is needed.</p></details></div></div>
<p id="none" class="bad" hidden>This page needs the code from SMART DEVICES on your PC. Scan it again.</p></main><script>
const h=location.hash.slice(1),k=h.slice(2),$=i=>document.getElementById(i),ok=/^[ia]\\.[\\w-]{20,60}$/.test(h);history.replaceState(null,"",location.pathname);
if(ok){$("has").hidden=false;$(h[0]).hidden=false;$("url").textContent=location.origin+"/api/healthlink/in";$("key").textContent=k}else $("none").hidden=false;
const say=(t,c)=>{$("say").textContent=t;$("say").className=c};
document.addEventListener("click",async e=>{const c=e.target.dataset&&e.target.dataset.c;if(c){try{await navigator.clipboard.writeText($(c).textContent);e.target.textContent="COPIED"}catch(x){const r=document.createRange();r.selectNodeContents($(c));getSelection().removeAllRanges();getSelection().addRange(r);e.target.textContent="MARKED"}setTimeout(()=>e.target.textContent="COPY",1800)}
if(e.target.id==="test"){say("One moment…","");try{const r=await fetch("/api/healthlink/in",{method:"POST",headers:{"content-type":"application/json",authorization:"Bearer "+k},body:'{"test":true}'}),d=await r.json();say(d.ok?"It works. Your PC takes readings from this phone.":d.error||"Your PC refused it.",d.ok?"ok":"bad")}catch(x){say("Your PC does not answer. Is Tailscale on, on both?","bad")}}});
</script></body></html>"""
