"""EVERYDAY THINGS (v11): the things at home that are not smart, and what makes each of them connectable all the same.

  its remote control   an infrared box learns it              drv_ir.py, ircodes.py
  its plug             what the watts say                      powersense.py
  its meter            read by a person, or from a photo that a person confirms
  its label            a QR or NFC sticker that opens its card labels.py
  its chores           what has to be done now and then, and when it was done last

One thing, one card. The list is in .update/things.json on this PC. What BUCS notices (a run that ended, something left on) reaches other viewers only as "look":
the words are read by the commander's page itself. It is said aloud or sent to connections only when the owner switches that on."""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import json
import re
import secrets
import statistics
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

import devdrive
import devicesafe
import drv_ir
import ircodes
import labels
import plain
import powersense
import rights
from atomicio import atomic_write_text
from devdrive import Trouble

STORE = Path(__file__).resolve().parent / ".update" / "things.json"
MOST, JOBS, LOG, READINGS, NEWS = 200, 12, 30, 400, 30
UNITS = {"electricity": "kWh", "water": "m³", "gas": "m³", "other": ""}
MAX_PHOTO = 12 * 1024 * 1024
IDEAS = {"ac": [("Clean the filter", 30), ("Have it serviced", 365)], "washer": [("Clean the lint filter", 30), ("Run it empty and hot", 60)], "fridge": [("Clean the condenser", 180)], "purifier": [("Change the filter", 180)],
         "geyser": [("Have it checked and descaled", 365)], "fan": [("Wipe the blades", 60)], "alarm": [("Press its test button", 30)], "pump": [("Check for leaks", 90)], "gas": [("Check the hose", 180)], "cooker": [("Clean the hood filter", 60)]}


def _text(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


class Things:
    def __init__(self, state: dict | None = None, store: Path | None = None, now=time.time) -> None:
        self.state, self.store, self.now = state if state is not None else {}, store or STORE, now
        self.all: dict[str, dict] = {}
        self.tell = {"voice": False, "alerts": False}
        self.news: list[dict] = []
        self.power: powersense.Sense | None = None
        with contextlib.suppress(OSError, ValueError, AttributeError, TypeError, KeyError):
            d = json.loads(self.store.read_text(encoding="utf-8"))
            self.all = {t["id"]: t for t in d["things"] if t.get("id") and t.get("name")}
            self.tell = {k: bool((d.get("tell") or {}).get(k)) for k in self.tell}
            self.news = [n for n in d.get("news") or [] if n.get("text")][:NEWS]

    def save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({"things": list(self.all.values()), "tell": self.tell, "news": self.news}, separators=(",", ":")))

    def today(self) -> dt.date:
        return dt.date.fromtimestamp(self.now())

    def get(self, tid) -> dict:
        t = self.all.get(str(tid))
        if t is None:
            raise Trouble("That thing is not in the list any more.")
        return t

    # ── the card ──
    def put(self, b: dict, tid: str = "") -> dict:
        """A new thing, or the changed fields of one."""
        old = self.get(tid) if tid else None
        t = dict(old) if old else {"id": "t" + secrets.token_hex(4), "added": self.now(), "jobs": [], "log": [], "label": labels.new_code({x["label"] for x in self.all.values()})}
        if old is None and len(self.all) >= MOST:
            raise Trouble(f"BUCS keeps at most {MOST} things.")
        if "name" in b or old is None:
            t["name"] = _text(b.get("name"), 40)
            if not t["name"]:
                raise Trouble("Give it a name, for example Washing machine.")
            if any(x["name"].lower() == t["name"].lower() and x["id"] != t["id"] for x in self.all.values()):
                raise Trouble("There is a thing with this name already.")
        if "load" in b or old is None:
            load = str(b.get("load") or "other")
            if load not in devicesafe.LOADS:
                raise Trouble("Choose what kind of thing it is.")
            if old and load != old["load"] and old.get("remote") and devicesafe.LOADS[load][1] == "read":
                raise Trouble(f"BUCS never switches {devicesafe.LOADS[load][0]}. Remove its remote control first.")
            t["load"] = load
        for k, n in (("place", 40), ("model", 60)):
            if k in b:
                t[k] = _text(b[k], n)
        if "notes" in b:
            t["notes"] = str(b["notes"] or "").strip()[:2000]
        if "manual" in b:
            m = str(b["manual"] or "").strip()[:600]
            if m and not re.fullmatch(r"https?://[^\s\"'<>\\`]+", m):
                raise Trouble("The manual has to be an address that starts with https://, or empty.")
            t["manual"] = m
        if "warranty" in b:
            if b["warranty"] and labels.date(b["warranty"]) is None:
                raise Trouble("BUCS can't read this date.")
            t["warranty"] = labels.date(b["warranty"]).isoformat() if b["warranty"] else ""
            t.pop("warned", None)
        self.all[t["id"]] = t
        a = self.power and self.power.things.get(t["id"])
        if a:
            a.update(name=t["name"], load=t["load"])
        r = drv_ir.book().remotes.get(t.get("remote") or "")
        if r and (r["name"], r["load"]) != (t["name"], t["load"]):
            r.update(name=t["name"], load=t["load"])
            drv_ir.book().save()
        self.save()
        return t

    def remove(self, tid: str) -> dict:
        t = self.get(tid)
        self.all.pop(tid)
        if t.get("remote"):
            drv_ir.book().drop(t["remote"])
        if self.power:
            self.power.leave(tid)
        self.news = [n for n in self.news if n.get("id") != tid]
        self.save()
        return t

    def log(self, t: dict, what: str) -> None:
        t["log"] = [{"t": round(self.now()), "what": _text(what, 120)}, *t.get("log", [])][:LOG]

    # ── chores ──
    def job(self, tid: str, what: str, every=0, last="", nxt="", jid: str = "") -> dict:
        t = self.get(tid)
        what = _text(what, 60)
        if not what:
            raise Trouble("Say what has to be done, for example Clean the filter.")
        try:
            every = max(0, min(3650, int(every or 0)))
        except (TypeError, ValueError):
            raise Trouble("Every how many days? That is not a number.") from None
        if last and (labels.date(last) is None or labels.date(last) > self.today()) or nxt and labels.date(nxt) is None:
            raise Trouble("BUCS can't use this date.")
        j = next((x for x in t["jobs"] if x["id"] == jid), None)
        if j is None:
            if len(t["jobs"]) >= JOBS:
                raise Trouble(f"One thing has room for {JOBS} chores.")
            j = {"id": "j" + secrets.token_hex(3)}
            t["jobs"].append(j)
        j.update(what=what, every=every, last=labels.date(last).isoformat() if last else j.get("last") or "", next=labels.date(nxt).isoformat() if nxt else "")
        j.pop("told", None)
        self.save()
        return j

    def done(self, tid: str, jid: str, by: str = "") -> dict:
        """It was done today. The same press twice counts once."""
        t = self.get(tid)
        j = next((x for x in t["jobs"] if x["id"] == jid), None)
        if j is None:
            raise Trouble("That chore is not there any more.")
        d = self.today().isoformat()
        if j.get("last") != d or j.get("next"):
            j.update(last=d, next="")
            j.pop("told", None)
            self.log(t, j["what"] + (f" ({by})" if by else ""))
            self.save()
        return j

    def drop_job(self, tid: str, jid: str) -> None:
        t = self.get(tid)
        t["jobs"] = [j for j in t["jobs"] if j["id"] != jid]
        self.save()

    def waiting(self) -> list[dict]:
        """What is due, the longest first."""
        d, out = self.today(), []
        for t in self.all.values():
            for j in t["jobs"]:
                x = labels.due(j, d)
                if x["state"] in ("late", "due"):
                    out.append({"id": t["id"], "job": j["id"], "name": t["name"], "what": j["what"], "says": x["says"], "days": x["days"] if x["days"] is not None else 0})
        return sorted(out, key=lambda x: x["days"])

    # ── meters ──
    def meter(self, tid: str, kind: str, unit: str = "", price=None) -> dict:
        t = self.get(tid)
        if kind not in UNITS:
            raise Trouble("Choose electricity, water, gas or something else.")
        m = t.setdefault("meter", {"readings": []})
        m.update(kind=kind, unit=_text(unit, 8) or UNITS[kind], price=powersense._num(price) if price not in (None, "") else None)
        self.save()
        return m

    @staticmethod
    def rates(m: dict) -> list[float]:
        """Used per day between two readings, newest last. A new meter starts a new row."""
        r = m["readings"]
        return [(b["v"] - a["v"]) / ((b["t"] - a["t"]) / 86400) for a, b in zip(r, r[1:]) if not b.get("new") and b["t"] - a["t"] > 3600]

    def doubt(self, m: dict, v: float, t: float) -> str | None:
        """Why this reading looks wrong, in words, or None. A meter never runs backwards, and nobody uses ten times as much overnight."""
        if not m["readings"]:
            return None
        last = m["readings"][-1]
        if v < last["v"]:
            return f"The last reading was {last['v']:g}. A meter never runs backwards. Was the meter replaced, or is there a wrong digit?"
        past = self.rates(m)[-12:]
        if not past:
            return None
        usual, days = statistics.median(past), max((t - last["t"]) / 86400, 1.0)
        want = max(usual * days, 0.02 * days)
        if v - last["v"] > 6 * want + 1:
            return f"That would be {(v - last['v']):g} {m['unit']} since {labels.said_date(dt.date.fromtimestamp(last['t']))}; about {want:.3g} would be usual. Is every digit right?"
        return None

    def reading(self, tid: str, value, yes: bool = False, by: str = "typed") -> dict:
        t = self.get(tid)
        m = t.get("meter")
        if not m:
            raise Trouble("This thing has no meter.")
        s = str(value if value is not None else "").replace(" ", "").replace(",", ".") if str(value).count(",") <= 1 else ""
        if not re.fullmatch(r"\d{1,9}(?:\.\d{1,3})?", s):
            raise Trouble("Type the number as it stands on the meter, for example 4512.3")
        v, now = float(s), self.now()
        rows = m["readings"]
        if rows and now - rows[-1]["t"] < 600 and (len(rows) < 2 or rows[-1].get("new") or v >= rows[-2]["v"]):      # typed again at once: a correction, so the wrong one doesn't count
            rows = rows[:-1]                                                    # below the one before it, it is no correction but the first of a new meter: then the last of the old one stays
        big = plain_number(str(value))
        why = f"BUCS reads this comma as a decimal point: {v:g} {m['unit']}. If you mean {big} {m['unit']}, type it without the comma." if "," in str(value) and "," not in big else self.doubt({**m, "readings": rows}, v, now)
        if why and not yes:
            return {"ok": False, "ask": True, "why": why, "value": v}
        back = bool(rows) and v < rows[-1]["v"]
        r = {"t": round(now), "v": v, "by": "photo" if by == "photo" else "typed", **({"new": True} if back else {})}
        m["readings"] = [*rows, r][-READINGS:]
        self.save()
        return {"ok": True, "value": v, "meter": self.meter_public(m)}

    def undo(self, tid: str) -> None:
        m = self.get(tid).get("meter")
        if m and m["readings"]:
            m["readings"].pop()
            self.save()

    def meter_public(self, m: dict) -> dict:
        r, past = m["readings"], self.rates(m)
        out = {"kind": m["kind"], "unit": m["unit"], "price": m.get("price"), "readings": r[-24:], "count": len(r), "per_day": None, "month": None, "usual": None}
        if past:
            out["per_day"] = round(past[-1], 3)
            out["usual"] = round(statistics.median(past[-12:]), 3)
            out["month"] = round(past[-1] * 30.4, 1)         # an estimate, and the page calls it one
            price = m.get("price") or (self.power.price if m["kind"] == "electricity" and self.power else None)      # "One kWh costs" under POWER is the same price
            if price:
                out["cost"] = round(past[-1] * 30.4 * price, 2)
        return out

    def guesses(self, m: dict, lines: list[tuple[str, float]]) -> list[dict]:
        """Numbers read from a photo → what the reading could be, the likeliest first. A person confirms it in any case."""
        last = m["readings"][-1]["v"] if m["readings"] else None
        out: dict[float, dict] = {}
        for text, sure in lines:
            for raw in re.findall(r"\d(?:[ ]?\d)*(?:[.,]\d{1,3})?", text):
                s = raw.replace(" ", "").replace(",", ".")
                if not 3 <= len(s.replace(".", "")) <= 9:
                    continue
                v = float(s)
                n = sure + (0.4 if last is None else 0.6 if v >= last and not self.doubt(m, v, self.now()) else -0.5)
                if last is not None and len(str(int(v))) == len(str(int(last))):
                    n += 0.2
                if v not in out or out[v]["n"] < n:
                    out[v] = {"value": v, "sure": round(sure, 2), "n": round(n, 3), "fits": last is None or not self.doubt(m, v, self.now())}
        return sorted(out.values(), key=lambda x: -x["n"])[:4]

    # ── news ──
    async def say(self, tid: str, name: str, kind: str, text: str) -> None:
        self.news = [{"id": tid, "t": round(self.now()), "kind": kind, "text": text[:260]}, *self.news][:NEWS]
        self.save()
        hub = self.state.get("hub")
        if hub:
            await hub.broadcast({"type": "things", "news": True})      # guests get this line too, so it says only "look"
        tts = self.state.get("tts")
        if self.tell["voice"] and tts is not None and getattr(tts, "enabled", False):
            with contextlib.suppress(Exception), rights.reading(rights.OWN):
                await tts.say(text[:200])
        if self.tell["alerts"] and self.state.get("links") is not None:
            with contextlib.suppress(Exception):
                import links
                await links.alert(self.state, "BUCS · " + name, text)

    async def remind(self) -> int:
        """Once for each date, and never at night."""
        if not 8 <= time.localtime(self.now()).tm_hour < 21:
            return 0
        d, n = self.today(), 0
        for t in list(self.all.values()):
            for j in t["jobs"]:
                x = labels.due(j, d)
                mark = x["next"] or "never"
                if x["state"] in ("late", "due") and x["next"] and j.get("told") != mark:
                    j["told"], n = mark, n + 1
                    await self.say(t["id"], t["name"], "chore", f"{t['name']}: {j['what'][:1].lower() + j['what'][1:]} is {x['says']}.")
            w = labels.warranty(t, d)
            if w and 0 <= w["days"] <= 30 and t.get("warned") != w["until"]:
                t["warned"], n = w["until"], n + 1
                await self.say(t["id"], t["name"], "warranty", f"The warranty of {t['name']} ends on {labels.said_date(labels.date(w['until']))}.")
        if n:
            self.save()
        return n

    # ── everything for the page ──
    def public(self, t: dict, full: bool) -> dict:
        """Not full: a device that may only see and ask, or an observer. No notes, no readings with their times, nothing about power."""
        c = labels.card(t, self.today(), full)
        r = drv_ir.book().remotes.get(t.get("remote") or "")
        nxt = min((j for j in c["jobs"] if j["days"] is not None), key=lambda j: j["days"], default=None)
        out = {**c, "rule": devicesafe.LOADS[t["load"]][1], "next": nxt and {k: nxt[k] for k in ("id", "what", "says", "state")}, "remote": t.get("remote") if r else None,
               "meter": self.meter_public(t["meter"] if full else {**t["meter"], "readings": [], "price": None}) if t.get("meter") else None, "ideas": [{"what": w, "every": n} for w, n in IDEAS.get(t["load"], []) if all(j["what"] != w for j in t["jobs"])]}
        out["power"] = self.power.public(t["id"], history=True) if full and self.power else None
        out["watched"] = bool(self.power and t["id"] in self.power.things)
        return out

    def snapshot(self, full: bool) -> dict:
        ts = [self.public(t, full) for t in sorted(self.all.values(), key=lambda x: (x.get("place") or "\uffff", x["name"].lower()))]
        p = self.power                                       # what was sent to the air conditioner, and when, says who is at home: only for full
        live = [t["power"]["w"] for t in ts if t.get("power") and t["power"]["w"] is not None]
        kwh = [t["power"]["today"] for t in ts if t.get("power") and t["power"]["today"] is not None]
        return {"things": ts, "due": self.waiting(), "loads": {k: {"name": v[0], "rule": v[1]} for k, v in devicesafe.LOADS.items() if k}, "tell": self.tell, "full": full, "news": self.news if full else [],
                "remotes": [drv_ir.public(r) if full else {**drv_ir.public(r), "ac": None} for r in drv_ir.book().remotes.values()], "watts": round(sum(live), 1) if live else None, "plugs": len(p.things) if p and full else None,
                "today": round(sum(kwh), 2) if kwh else None, "price": p.price if p and full else None, "money": p.unit if p and full else "", "at": round(self.now()),
                "running": [t["id"] for t in ts if t.get("power") and t["power"]["phase"] == "run"]}


_things: Things | None = None


def get(state: dict | None = None) -> Things:
    global _things
    if _things is None:
        _things = Things(state)
        _things.power = powersense.Sense(_things.state)

        async def told(a, e):
            await _things.say(a["id"], a["name"], e["kind"], e["text"])
        _things.power.told = told
    if state is not None:
        _things.state = _things.power.state = state
    return _things


# ═══ sentences ═══   only a sentence that is about one of the owner's own things as a whole; everything else goes on to the agents
SMALL = {"the", "my", "a", "an", "our", "your", "of", "to", "in", "on", "it", "is", "please"}
STEM = {"cleaned": "clean", "cleaning": "clean", "changed": "change", "replaced": "change", "replace": "change", "serviced": "service", "checked": "check", "wiped": "wipe", "descaled": "descale", "tested": "test", "filters": "filter", "washed": "wash",
        "watered": "water", "emptied": "empty", "refilled": "refill", "filled": "fill", "oiled": "oil", "swapped": "change", "blades": "blade"}


def _words(s: str) -> list[str]:
    return [STEM.get(w, w) for w in re.findall(r"[a-z0-9]+", str(s or "").lower().replace("'s", "")) if w not in SMALL]


def named(said: str, rows: list[dict]) -> dict | None:
    """The one thing these words name. Two that fit are none."""
    w = _words(said)
    if not w:
        return None
    same = [t for t in rows if _words(t["name"]) == w or _words(f"{t.get('place', '')} {t['name']}") == w]
    if len(same) == 1:
        return same[0]
    part = [t for t in rows if set(w) <= set(_words(f"{t.get('place', '')} {t['name']}"))]
    return part[0] if len(part) == 1 and not same else None


def _elsewhere(said: str) -> bool:
    """These words also fit a connected device or something in Home Assistant: then this is not the only one that can be meant."""
    import devices
    import homelink
    w = set(_words(said))
    names = [f"{d['name']} {d.get('load') or ''} {(devices.ADAPTERS.get(d['kind']) or {}).get('label', '')}" for d in list(devices._devices.values()) if d["kind"] not in ("irbox", "pc", "homeassistant")]
    h = homelink.first()
    names += [h.name(e) for e in list(h.states) if e.startswith(("climate.", "media_player.", "fan.", "light.", "switch.", "cover."))] if h else []
    return any(w <= set(_words(n)) for n in names)


def _remote(said: str, rows: list[dict]) -> dict | None:
    """The thing with a remote that these words name. A short word like "the TV" only when nothing else at home answers to it."""
    t = named(said, rows)
    return t if t and (_words(said) in (_words(t["name"]), _words(f"{t.get('place', '')} {t['name']}")) or not _elsewhere(said)) else None


def _chore(said: str, rows: list[dict]) -> tuple[dict, dict] | None:
    """"clean the AC filter" → the thing and its chore. Every word must belong to one of the two, and at least one to the chore."""
    w = set(_words(said))
    hits = [(t, j) for t in rows for j in t.get("jobs", []) if w and w <= set(_words(j["what"]) + _words(t["name"]) + _words(t.get("place", ""))) and w & set(_words(j["what"]))]
    if len(hits) > 1:
        whole = [h for h in hits if set(_words(h[1]["what"])) <= w]
        hits = whole if len(whole) == 1 else [h for h in hits if set(_words(h[0]["name"])) & w]
    return hits[0] if len(hits) == 1 else None


_FIN = re.compile(r"^(?:is|has) (?:the |my )?(?P<t>.+?) (?:finished|done|ready|stopped|still running|still on|running|on)(?: yet| now| already| still)?$", re.I)
_LEFT = re.compile(r"^(?:how (?:long|much longer) (?:does|will|is) (?:the |my )?(?P<t>.+?) (?:still )?(?:take|need|run|last|going to take)|when (?:will|is) (?:the |my )?(?P<t2>.+?) (?:be )?(?:finished|done|ready))$", re.I)
_USE = re.compile(r"^how much (?:power|electricity|energy) (?:does|did|is|has) (?:the |my )?(?P<t>.+?) (?:use|using|used|need|draw|drawing|consume)(?: (?:today|now|right now|so far|at the moment))?$", re.I)
_LAST = re.compile(r"^when (?:did (?:i|we) last|was the last time (?:i|we)) (?P<c>.+)$", re.I)
_DUE = re.compile(r"^(?:what(?:'s| is)|which (?:chores|jobs|things) are|is anything) due (?:at home|around the (?:house|home)|for my things|in the house)(?: today| now| this week)?$|^which (?:chores|things at home) are due$", re.I)
_DID = re.compile(r"^(?:i|we)(?:'ve| have)?(?: just)? (?P<c>(?:cleaned|changed|replaced|serviced|checked|wiped|descaled|tested|washed|watered|emptied|refilled|filled|oiled|swapped)\b.+?)(?: today| now| just now)?$", re.I)
_READ = re.compile(r"^(?:the |my )?(?P<t>.+?)(?: reading)? (?:is at|reads|shows|says|is) (?P<v>[1-9]\d{0,2}(?:,\d{2,3})*,\d{3}(?:\.\d{1,3})?|\d[\d ]{0,9}(?:[.,]\d{1,3})?)$", re.I)
_WAR = re.compile(r"^(?:when does (?:the )?warranty (?:of|for|on) (?:the |my )?(?P<t>.+?) (?:end|expire|run out)|is (?:the |my )?(?P<t2>.+?) still under warranty)$", re.I)
_AC = re.compile(r"^set (?:the |my )?(?P<t>.+?) (?:to|at) (?P<v>\d{2})(?: ?(?:degrees?|°|° ?c|degrees celsius))?$", re.I)
_SW = re.compile(r"^(?:(?:turn|switch) (?P<a>on|off) (?:the |my )?(?P<t>.+)|(?:turn|switch) (?:the |my )?(?P<t2>.+) (?P<a2>on|off))$", re.I)
_KEY = re.compile(r"^(?:press )?(?P<b>[a-z0-9 ]{2,24}?) (?:on|of|for) (?:the |my )?(?P<t>.+)$", re.I)


def plain_number(v: str) -> str:
    """4,512 and 1,23,456.7 as they are said and written in English: the comma only groups. 4512,345 and 0,345 have a decimal comma."""
    v = v.replace(" ", "")
    return v.replace(",", "") if re.fullmatch(r"[1-9]\d{0,2}(?:,\d{2,3})*,\d{3}(?:\.\d+)?", v) else v


def understand(text: str, th: Things) -> dict | None:
    """What this sentence wants from one of the things, without doing anything. None: it is not about them."""
    s = re.sub(r"^(?:(?:hey |ok )?(?:jarvis|bucs)[, ]+|please |can you |could you )+", "", re.sub(r"\s+", " ", (text or "").replace("\u2019", "'")).strip(" .!?"), flags=re.I)
    rows = list(th.all.values())
    if not rows or len(s) > 160:
        return None
    if _DUE.match(s):
        return {"do": "due"}
    for kind, rx in (("run", _FIN), ("run", _LEFT), ("use", _USE), ("warranty", _WAR)):
        m = rx.match(s)
        if m:
            g = m.groupdict()
            t = named(g.get("t") or g.get("t2") or "", rows)
            if t and (kind == "warranty" or th.power and t["id"] in th.power.things):
                return {"do": kind, "id": t["id"], "left": rx is _LEFT}
            if t and not _elsewhere(g.get("t") or g.get("t2") or ""):       # it stands in the list, so nobody else can answer either
                return {"do": "noplug", "id": t["id"]}
    m = _LAST.match(s)
    if m:
        c = _chore(m["c"], rows)
        return {"do": "last", "id": c[0]["id"], "job": c[1]["id"]} if c else None
    m = _DID.match(s)
    if m:
        c = _chore(m["c"], rows)
        return {"do": "done", "id": c[0]["id"], "job": c[1]["id"]} if c else None
    m = _READ.match(s)
    if m:
        t = named(m["t"], [t for t in rows if t.get("meter")])
        return {"do": "reading", "id": t["id"], "value": plain_number(m["v"])} if t else None
    book, remotes = drv_ir.book(), [t for t in rows if t.get("remote")]
    of = lambda t: book.remotes.get(t["remote"])      # noqa: E731
    m = _AC.match(s)
    if m:
        t = _remote(m["t"], remotes)
        return {"do": "press", "id": t["id"], "key": "temp", "value": int(m["v"])} if t and of(t) and of(t).get("ac") and ircodes.COOLEST <= int(m["v"]) <= ircodes.WARMEST else None
    m = _SW.match(s)
    if m:
        t, a = _remote(m["t"] or m["t2"], remotes), (m["a"] or m["a2"]).lower()
        r = of(t) if t else None
        if not r:
            return None
        if r.get("ac"):
            return {"do": "press", "id": t["id"], "key": a, "value": None}
        b = next((b for b in r["buttons"] if b["label"] == a.upper()), None) or next((b for b in r["buttons"] if b["label"] == "POWER"), None)
        return {"do": "press", "id": t["id"], "key": b["id"], "value": None, "toggle": b["label"] == "POWER"} if b else {"do": "nokey", "id": t["id"], "want": a}
    m = _KEY.match(s)
    if m:
        t = _remote(m["t"], remotes)
        b = next((b for b in (of(t) or {"buttons": []})["buttons"] if b["label"].lower() == m["b"].lower().strip()), None) if t else None
        return {"do": "press", "id": t["id"], "key": b["id"], "value": None} if b else None
    return None


async def answer(q: dict, th: Things, yes: bool = False) -> str:
    """Does what understand() found and says it."""
    t = th.all.get(q.get("id") or "") or {}
    if q["do"] == "due":
        w = th.waiting()
        return "Nothing is due at home." if not w else f"{plain.many(len(w), 'chore')} due: " + "; ".join(f"{x['name']}, {x['what'][:1].lower() + x['what'][1:]}, {x['says']}" for x in w[:4]) + "."
    if q["do"] in ("run", "use"):
        p = th.power.public(t["id"])
        if p["w"] is None:
            return f"{t['name']}: {p['says']}"
        if q["do"] == "use":
            return f"{t['name']} draws {p['w']:g} watts now" + (f" and has used {p['today']:g} kilowatt-hours {'today' if p['whole_day'] else 'today while BUCS looked'}{'' if p['counted'] else ', an estimate'}." if p["today"] is not None else ".")
        more = f" About {powersense.span(p['left'])} left, an estimate from its last runs." if p.get("left") else ""
        return f"{t['name']}: {p['says']}{more}"
    if q["do"] == "warranty":
        w = labels.warranty(t, th.today())
        return f"The warranty of {t['name']} {'runs ' if w['says'].startswith('until') else ''}{w['says']}." if w else f"No warranty date is noted for {t['name']}."
    if q["do"] in ("last", "done"):
        j = next(x for x in t["jobs"] if x["id"] == q["job"])
        if q["do"] == "done":
            j = th.done(t["id"], j["id"])
            x = labels.due(j, th.today())
            return f"Noted: {t['name']}, {j['what'][:1].lower() + j['what'][1:]}, done today." + (f" It is {x['says']} again." if x["days"] else "")
        return f"{t['name']}, {j['what'][:1].lower() + j['what'][1:]}: " + (f"last done {labels.ago(labels.date(j['last']), th.today())}." if j.get("last") else "nobody has noted that it was done.")
    if q["do"] == "reading":
        r = th.reading(t["id"], q["value"], yes)
        return r["why"] + " If it is right, type it in EVERYDAY THINGS." if r.get("ask") else f"Noted: {t['name']} at {r['value']:g} {t['meter']['unit']}."
    if q["do"] == "noplug":
        return f"{t['name']}: BUCS has no plug that measures it. Choose one in EVERYDAY THINGS, then it can tell."
    if q["do"] == "nokey":
        return f"The remote of {t['name']} has no button for that yet. Teach it one in EVERYDAY THINGS."
    r = await press(t, q["key"], q.get("value"), yes)
    if r.get("ask"):
        return f"I ask first, because {r['why']}. Press it in EVERYDAY THINGS."
    return (r.get("say") or "Sent.") if r.get("ok") else r.get("error") or "It did not work."


async def intent(ctx: dict, text: str, low: str = "") -> dict | None:
    """For intents.py. Reading a sentence changes nothing; what acts happens in "do" or "run"."""
    th = get()
    q = understand(text, th)
    if q is None:
        return None
    ui = [{"type": "dash-cmd", "target": "things"}]
    if q["do"] in ("press", "done", "reading", "run", "use") and not rights.own(ctx):      # as the routes: only what is due and noted is for everybody
        return rights.refused(ctx, "That is for the commander, at this PC or on a phone with FULL CONTROL.")
    if q["do"] in ("press", "done", "reading"):
        act = {"name": {"press": "things.press", "done": "things.done", "reading": "things.reading"}[q["do"]], "target": th.all[q["id"]]["name"]}

        async def run(_p=None):
            try:
                return await answer(q, th)
            except Trouble as e:
                act["ok"] = False
                return str(e)
        return {"say": None, "agent": "stark", "slow": True, "run": run, "ui": ui, "action": act, "intent": "things", "private": rights.OWN if q["do"] == "reading" else ""}
    power = q["do"] in ("run", "use")
    return {"say": await answer(q, th), "agent": "stark", "ui": ui, "action": {"name": "things.power" if power else "things.ask"}, "intent": "things", "private": rights.OWN if power else ""}


# ═══ pressing ═══
async def press(t: dict, key: str, value=None, yes: bool = False) -> dict:
    """One button of the remote of this thing, by the same way as every other device (devices.press), with its own question."""
    import devices
    r = drv_ir.book().remotes.get(t.get("remote") or "")
    d = devices._devices.get(r["box"]) if r else None
    if d is None:
        return {"ok": False, "error": "Its infrared box is not under DEVICES any more. Add it again and teach the remote."}
    if key not in [c["key"].partition(".")[2] for c in drv_ir.buttons_of(r)]:
        return {"ok": False, "error": f"BUCS does not press that on {devicesafe.LOADS[r['load']][0]}."}
    why = next((c.get("ask") for c in drv_ir.buttons_of(r) if c["key"] == f"{r['id']}.{key}"), None)
    if why and not yes:
        return {"ok": False, "ask": True, "why": why, "what": f"send {key if r.get('ac') else next(b['label'] for b in r['buttons'] if b['id'] == key)} to {t['name']}"}
    return await devdrive.order(d, f"{r['id']}.{key}", value)


async def switch_off(t: dict, sense: powersense.Sense, yes: bool = False) -> dict:
    """The plug of a thing goes off. Off is allowed for everything but gas and medical devices; what should not lose its power asks first."""
    import devices
    a = sense.things.get(t["id"])
    d = devices._devices.get(a["dev"]) if a else None
    if d is None or d["kind"] not in ("shelly", "tasmota") or not str(a["ch"]).isdigit():
        return {"ok": False, "error": "BUCS can't switch this plug from here."}
    me = {**d, "load": t["load"], "name": t["name"]}
    no = devicesafe.blocked(me, "off")
    if no:
        return {"ok": False, "error": no}
    why = devicesafe.asks(me, "off")
    if why and not yes:
        return {"ok": False, "ask": True, "why": why, "what": f"switch off {t['name']}"}
    try:
        r = await devices.control(d, "off", {"channel": int(a["ch"])})
    except Exception as e:      # noqa: BLE001
        return {"ok": False, "error": devdrive.plain(e, t["name"])}
    if not r.get("ok"):
        return {"ok": False, "error": r.get("error") or "The plug did not do it."}
    await asyncio.sleep(1.0)
    await sense.tick(force=True)
    v = sense.live.get(t["id"]) or {}
    off = v.get("on") is False or v.get("w") is not None and v["w"] < 1
    return {"ok": True, "say": f"{t['name']} is off." if off else f"The order was sent, but the plug still reports {v['w']:g} W. Have a look." if v.get("w") is not None else "The order was sent. The plug gives no reading, so have a look."}


_PRIVATE = re.compile(r"\b(?:safe|locker|vault|strong ?box|cash|jewel\w*|guns?|pistol|rifle|weapons?|cpap|bipap|insulin|inhaler|nebuli[sz]er|oxygen|pacemaker|pills?|medicines?|medication|medical|glucose|blood|hearing aids?|dialysis|wheelchair)\b", re.I)


def unasked(t: dict, q: str) -> bool:
    """A medical thing or a safe that this question does not name."""
    if t["load"] != "medical" and not _PRIVATE.search(t["name"]):
        return False
    w, said, low = set(_words(t["name"])), set(_words(q)), q.lower()
    key = {x.lower().rstrip("s") for x in _PRIVATE.findall(t["name"])} - {"safe"}      # "is my CPAP due" names the CPAP machine
    if key & {x.rstrip("s") for x in re.findall(r"\w+", low)}:
        return False
    if "safe" in w:                                                                    # "is it safe to run the dishwasher" names no safe
        return not re.search(r"\b(?:my|our) safe\b", low)
    return not (w and w <= said or t["load"] == "medical" and "medical" in said)


def summary(th: Things, full: bool = True, q: str | None = None) -> dict:
    """For the agents (dashboard_context): what is there, what is due and what runs. No history of when somebody was at home. q: the question a model gets this for;
    a medical thing or a safe is in it only when the question names it. None: a page shows it."""
    s = th.snapshot(full)
    hide = {t["id"]: t["name"] for t in s["things"] if q is not None and unasked(t, q)}
    if hide:
        s = {**s, "things": [t for t in s["things"] if t["id"] not in hide], "due": [x for x in s["due"] if x["id"] not in hide], "remotes": [r for r in s["remotes"] if r["name"] not in hide.values()]}
    return {**({"note": "Medical things and safes are left out here. They are told only when the question names them."} if hide else {}), "things": [{"name": t["name"], "is": t["what"], **({"place": t["place"]} if t["place"] else {}), **({"next_chore": f"{t['next']['what']}, {t['next']['says']}"} if t["next"] else {}),
                        **({"power_now_w": t["power"]["w"], "says": t["power"]["says"]} if t.get("power") else {}), **({"warranty": t["warranty"]["says"]} if t["warranty"] else {})} for t in s["things"][:40]],
            "due": [f"{x['name']}: {x['what']}, {x['says']}" for x in s["due"][:12]], "remotes": [r["name"] for r in s["remotes"]], "meters": [t["name"] for t in s["things"] if t["meter"]]}


# ═══ the routes ═══
def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]
    th = get(st)
    sense = th.power
    st["things"] = th
    cache: dict = {"t": 0.0, "links": []}

    def may(request: Request) -> bool:
        return bool((ctx.get("hands") or ctx["host_only"])(request) and ctx["commander"]())

    def no() -> JSONResponse:
        return JSONResponse({"ok": False, "error": "This needs the commander at this PC, or a phone with FULL CONTROL."}, status_code=403)

    async def body(request: Request) -> dict:
        try:
            b = await request.json()
            return b if isinstance(b, dict) else {}
        except ValueError:
            return {}

    async def where(force: bool = False) -> tuple[str, str]:
        """The address for labels. Asking Tailscale takes a moment, so the answer is kept for a minute."""
        if force or time.time() - cache["t"] > 60:
            cache["t"] = time.time()
            try:
                if ctx.get("links"):
                    cache["links"] = await ctx["links"]()
                else:
                    import mobile
                    cache["links"] = (await mobile.links())["links"]
            except Exception:      # noqa: BLE001 - then there is no address now
                cache["links"] = []
        return labels.base(cache["links"])

    async def changed() -> None:
        if st.get("hub"):
            await st["hub"].broadcast({"type": "things"})

    async def do(request: Request, fn, what: str = "", *, free: bool = False):
        """Every order: the right first, then the work, faults in words, one line in the audit, and the open pages look again."""
        if not (ctx["commander"]() if free else may(request)):
            return no()
        try:
            out = fn(await body(request))
            out = await out if asyncio.iscoroutine(out) else out
        except (Trouble, ValueError) as e:
            return JSONResponse({"ok": False, "error": str(e) if isinstance(e, Trouble) or type(e) is ValueError else "BUCS could not make sense of that."}, status_code=400)
        except (KeyError, TypeError, AttributeError):
            return JSONResponse({"ok": False, "error": "BUCS could not make sense of that."}, status_code=400)
        except Exception as e:      # noqa: BLE001 - a box may answer anything
            return JSONResponse({"ok": False, "error": devdrive.plain(e, "The box")}, status_code=502)
        out = out if isinstance(out, dict) else {}
        if what and not out.get("ask"):
            await ctx["audit"](what, _text(out.pop("audit", ""), 160))
        if not out.get("ask"):
            await changed()
        return {"ok": True, **out}

    def boxes() -> list[dict]:
        import devices
        out = []
        for d in devices._devices.values():
            if d["kind"] == "irbox":
                s = devices._status.get(d["id"]) or {}
                out.append({"id": d["id"], "name": d["name"], "online": s.get("online"), "detail": s.get("detail") or "not checked yet", "way": (s.get("state") or {}).get("way"), "learn": (s.get("state") or {}).get("learn"),
                            "listening": d["id"] in drv_ir._learning, "families": [[f"tas:{v}", v.replace("_", " ").title()] for v in (drv_ir._boxes.get(drv_ir._place(d)) or {}).get("vendors", [])]})
        return out

    def the_box(did: str) -> dict:
        import devices
        d = devices._devices.get(str(did))
        if d is None or d["kind"] != "irbox":
            raise Trouble("Choose an infrared box first. A new one is added at this PC, under REMOTES.")
        return d

    # ── reading ──
    @r.get("/api/things")
    async def all_things(request: Request):
        full = may(request)
        return {"ok": True, **th.snapshot(full), "boxes": boxes() if full else [], "tables": [[k, v["name"]] for k, v in ircodes.BRANDS.items()], "families": [[k, v[0], v[1]] for k, v in ircodes.FAMILIES.items()],
                "learn_ac": ircodes.LEARN_AC, "host": ctx["host_only"](request)}

    @r.get("/api/things/plugs")
    async def plugs(request: Request):
        if not may(request):
            return no()
        return {"ok": True, "plugs": await powersense.sources(sense.read)}

    @r.get("/api/things/labels")
    async def all_labels(request: Request):
        if not may(request):
            return no()
        at, note = await where()
        out = await asyncio.to_thread(lambda: [labels.label(t, at) for t in list(th.all.values())])
        return {"ok": True, "labels": out, "note": note, "address": bool(at), "secure": at.startswith("https")}

    @r.get("/label")
    def label_page():
        import pagefiles
        return HTMLResponse(pagefiles.page("label.html"), headers={"Cache-Control": "no-cache", "Referrer-Policy": "no-referrer"})

    def by_code(code: str) -> dict | None:
        c = labels.clean_code(code)
        return next((t for t in th.all.values() if c and secrets.compare_digest(t["label"], c)), None)

    @r.get("/api/things/label/{code}")
    async def label_card(code: str, request: Request):
        """What a scan shows. Reading it changes nothing, here or anywhere."""
        t = by_code(code)
        if t is None:
            return JSONResponse({"ok": False, "error": "This label belongs to nothing here any more. Its thing was removed, or it got a new label."}, status_code=404)
        full = may(request)
        c = labels.card(t, th.today(), full)
        rm = drv_ir.book().remotes.get(t.get("remote") or "")
        keys = [{"key": x["key"].partition(".")[2], "label": x["label"]} for x in drv_ir.buttons_of(rm, False) if x["type"] == "button"][:12] if rm and full and not c["safe"] else []
        return {"ok": True, "card": {**c, "keys": keys, "power": (sense.public(t["id"]) or {}).get("says") if full else None, "unit": (t.get("meter") or {}).get("unit")}, "may": bool(ctx["commander"]()), "full": full, "code": labels.spoken(t["label"])}

    @r.post("/api/things/label/{code}/done")
    async def label_done(code: str, request: Request):
        """{"job"}: a person pressed DONE on the card. A note, not an order to anything."""
        def go(b):
            t = by_code(code)
            if t is None:
                raise Trouble("This label belongs to nothing here any more.")
            j = th.done(t["id"], str(b.get("job")), "by its label")
            return {"card": labels.card(t, th.today(), may(request)), "audit": f"{t['name']}: {j['what']}"}
        return await do(request, go, "things.done", free=True)

    @r.get("/api/things/{tid}/label")
    async def one_label(tid: str, request: Request):
        if not may(request):
            return no()
        if tid not in th.all:
            return JSONResponse({"ok": False, "error": "That thing is not in the list any more."}, status_code=404)
        at, note = await where()
        return {"ok": True, "label": await asyncio.to_thread(labels.label, th.all[tid], at), "note": note, "secure": at.startswith("https")}

    # ── remotes ── (before /{tid}, so that "ir" is never read as a thing)
    @r.post("/api/things/ir/find")
    async def ir_find(request: Request):
        if not (ctx["host_only"](request) and ctx["commander"]()):
            return no()
        import os
        if os.environ.get("BUCS_NO_SCAN"):
            return {"ok": True, "found": [], "note": "Looking around is switched off here."}
        import devices
        known = {d.get("host") for d in devices._devices.values() if d["kind"] == "irbox"}
        try:
            found = await drv_ir.around()
        except OSError:
            found = []
        return {"ok": True, "found": [{**f, "added": f["host"] in known} for f in found], "note": "" if found else "No Broadlink box answered. Tasmota, ESPHome and Home Assistant are added by their address."}

    @r.post("/api/things/ir/remote")
    async def ir_add(request: Request):
        """{"box", "name" or "thing", "load", "maker"?, "table"?, "family"?}: a remote control for a thing, which is made if it is new."""
        def go(b):
            d = the_box(b.get("box"))
            t = th.all.get(str(b.get("thing") or "")) or next((x for x in th.all.values() if x["name"].lower() == _text(b.get("name"), 40).lower()), None)
            if t and t.get("remote") in drv_ir.book().remotes:
                raise Trouble("This thing has a remote already.")
            name, load = (t["name"], t["load"]) if t else (_text(b.get("name"), 40), str(b.get("load") or ""))
            fam = str(b.get("family") or "")
            if fam and fam not in ircodes.FAMILIES and not re.fullmatch(r"tas:[A-Z0-9_]{2,40}", fam):
                raise Trouble(ircodes.LEARN_AC)
            rm = drv_ir.book().add(d["id"], name, load, str(b.get("maker") or ""), str(b.get("table") or ""), fam)
            if t is None:
                try:
                    t = th.put({"name": name, "load": load, "place": b.get("place", "")})
                except Trouble:
                    drv_ir.book().drop(rm["id"])
                    raise
            t["remote"] = rm["id"]
            th.save()
            return {"id": t["id"], "remote": drv_ir.public(rm), "audit": f"a remote for {name}"}
        return await do(request, go, "things.remote")

    @r.post("/api/things/ir/learn")
    async def ir_learn(request: Request):
        """{"remote", "label", "off"?} waits for one press of the old remote, up to 25 seconds. Without "remote", with "box": only looks which air conditioner it is."""
        async def go(b):
            rm = drv_ir.book().get(b["remote"]) if b.get("remote") else None
            d = the_box(rm["box"] if rm else b.get("box"))
            label = _text(b.get("label"), 24).upper()
            if rm and not label:
                raise Trouble("Give the button a name first, for example POWER.")
            if rm and devicesafe.LOADS[rm["load"]][1] == "off" and not b.get("off"):
                raise Trouble(f"For {devicesafe.LOADS[rm['load']][0]} BUCS learns only a button that switches off and nothing else.")
            got = await drv_ir.learn(d, devdrive.NET, name=rm["name"] if rm else "", label=label, ready=changed)
            if rm:
                btn = drv_ir.book().button(rm, label, got["code"], bool(b.get("off")))
                return {"button": {"id": btn["id"], "label": btn["label"], "what": ircodes.words(btn["code"])}, "family": got.get("family"), "family_name": drv_ir.family_name(got["family"]) if got.get("family") else "", "sure": got.get("sure", True),
                        "remote": drv_ir.public(rm), "audit": f"{rm['name']}: {label}"}
            return {"family": got.get("family"), "family_name": drv_ir.family_name(got["family"]) if got.get("family") else "", "note": "" if got.get("family") else ircodes.LEARN_AC}
        return await do(request, go, "things.learn")

    @r.post("/api/things/ir/stop")
    async def ir_stop(request: Request):
        return await do(request, lambda b: {"stopped": drv_ir.stop_learning()})

    @r.post("/api/things/ir/paste")
    async def ir_paste(request: Request):
        def go(b):
            rm = drv_ir.book().get(b.get("remote"))
            if devicesafe.LOADS[rm["load"]][1] == "off" and not b.get("off"):
                raise Trouble(f"For {devicesafe.LOADS[rm['load']][0]} BUCS takes only a button that switches off and nothing else.")
            btn = drv_ir.book().button(rm, b.get("label"), ircodes.pasted(b.get("text")), bool(b.get("off")))
            return {"remote": drv_ir.public(rm), "audit": f"{rm['name']}: {btn['label']} pasted"}
        return await do(request, go, "things.learn")

    @r.post("/api/things/ir/take")
    async def ir_take(request: Request):
        """The buttons that an ESPHome box has in its own file."""
        async def go(b):
            rm = drv_ir.book().get(b.get("remote"))
            bx = await drv_ir.box(the_box(rm["box"]), devdrive.NET)
            if bx["way"] != "esphome":
                raise Trouble("Only an ESPHome box brings its own buttons.")
            if devicesafe.LOADS[rm["load"]][1] == "off":
                raise Trouble("BUCS can't tell which of these buttons only switch off, so it takes none of them for this thing.")
            for x in bx["presses"]:
                drv_ir.book().button(rm, x["name"], {"press": x["path"]})
            return {"remote": drv_ir.public(rm), "audit": f"{rm['name']}: {plain.many(len(bx['presses']), 'button')} from the box"}
        return await do(request, go, "things.learn")

    @r.post("/api/things/ir/button")
    async def ir_button(request: Request):
        """{"remote", "button", "remove": true}"""
        def go(b):
            drv_ir.book().drop(str(b.get("remote")), str(b.get("button") or "-"))
            return {"audit": "a button was removed"}
        return await do(request, go, "things.remote")

    @r.post("/api/things/ir/family")
    async def ir_family(request: Request):
        """{"remote", "family"}: the air conditioner speaks this language ("" = none of them, its buttons are learned)."""
        def go(b):
            rm, fam = drv_ir.book().get(b.get("remote")), str(b.get("family") or "")
            if rm["load"] != "ac":
                raise Trouble("Whole states are only for air conditioners.")
            if fam and fam not in ircodes.FAMILIES and not re.fullmatch(r"tas:[A-Z0-9_]{2,40}", fam):
                raise Trouble(ircodes.LEARN_AC)
            if fam:
                rm["ac"] = {"family": fam, "state": ircodes.state(on=False), "sent": 0.0}
            else:
                rm.pop("ac", None)
            drv_ir.book().save()
            return {"remote": drv_ir.public(rm), "audit": f"{rm['name']}: {drv_ir.family_name(fam) if fam else 'learned buttons'}"}
        return await do(request, go, "things.remote")

    @r.post("/api/things/ir/try")
    async def ir_try(request: Request):
        """{"box", "family"}: sends Cool, 24 °C once, so that the owner hears whether the air conditioner beeps."""
        async def go(b):
            fam = str(b.get("family") or "")
            if fam not in ircodes.FAMILIES and not re.fullmatch(r"tas:[A-Z0-9_]{2,40}", fam):
                raise Trouble(ircodes.LEARN_AC)
            await drv_ir.send(the_box(b.get("box")), drv_ir.ac_code(fam, ircodes.state()), devdrive.NET)
            return {"say": f"Sent Cool, 24 °C the way {drv_ir.family_name(fam)} remotes do. Did it beep?", "audit": f"tried {fam}"}
        return await do(request, go, "things.press")

    # ── settings of the whole section ──
    @r.post("/api/things/tell")
    async def tell(request: Request):
        def go(b):
            for k in th.tell:
                if k in b:
                    th.tell[k] = b[k] is True
            th.save()
            return {"tell": th.tell, "audit": ", ".join(f"{k} {'on' if v else 'off'}" for k, v in th.tell.items())}
        return await do(request, go, "things.tell")

    @r.post("/api/things/price")
    async def price(request: Request):
        def go(b):
            p = powersense._num(b.get("price")) if b.get("price") not in (None, "") else None
            if p is not None and not 0 < p < 10000 or p is None and b.get("price") not in (None, ""):
                raise Trouble("Type the price of one kilowatt-hour, for example 8.5")
            sense.price, sense.unit = p, _text(b.get("unit"), 6)
            sense.save()
            return {}
        return await do(request, go)

    @r.post("/api/things/forget")
    async def forget(request: Request):
        """Everything the plugs said, at once. The things themselves stay."""
        def go(b):
            n = sense.forget()
            th.news = [x for x in th.news if x["kind"] in ("chore", "warranty")]
            th.save()
            return {"forgot": n, "audit": "all power readings"}
        return await do(request, go, "things.forget")

    @r.post("/api/things/news/clear")
    async def clear(request: Request):
        def go(b):
            th.news = []
            th.save()
            return {}
        return await do(request, go)

    # ── one thing ──
    @r.post("/api/things")
    async def add(request: Request):
        def go(b):
            t = th.put(b)
            try:
                for i in b.get("jobs") or []:
                    th.job(t["id"], i.get("what"), i.get("every"), i.get("last") or "")
                if b.get("meter"):
                    th.meter(t["id"], str(b["meter"]), str(b.get("unit") or ""))
            except Exception:
                th.remove(t["id"])                                     # refused as a whole, so that nothing half stays
                raise
            return {"id": t["id"], "audit": t["name"]}
        return await do(request, go, "things.add")

    @r.post("/api/things/{tid}")
    async def edit(tid: str, request: Request):
        return await do(request, lambda b: {"id": th.put(b, tid)["id"], "audit": th.all[tid]["name"]}, "things.edit")

    @r.post("/api/things/{tid}/remove")
    async def remove(tid: str, request: Request):
        return await do(request, lambda b: {"audit": th.remove(tid)["name"]}, "things.remove")

    @r.post("/api/things/{tid}/newlabel")
    async def newlabel(tid: str, request: Request):
        """The old sticker opens nothing any more."""
        def go(b):
            t = th.get(tid)
            t["label"] = labels.new_code({x["label"] for x in th.all.values()})
            th.save()
            return {"audit": t["name"]}
        return await do(request, go, "things.newlabel")

    @r.post("/api/things/{tid}/job")
    async def job(tid: str, request: Request):
        return await do(request, lambda b: {"job": th.job(tid, b.get("what"), b.get("every"), str(b.get("last") or ""), str(b.get("next") or ""), str(b.get("id") or ""))["id"], "audit": th.all[tid]["name"]}, "things.job")

    @r.post("/api/things/{tid}/job/{jid}/{act}")
    async def job_act(tid: str, jid: str, act: str, request: Request):
        def go(b):
            if act == "done":
                j = th.done(tid, jid)
                return {"says": labels.due(j, th.today())["says"], "audit": f"{th.all[tid]['name']}: {j['what']}"}
            if act != "remove":
                raise Trouble("BUCS does not know that.")
            th.drop_job(tid, jid)
            return {"audit": f"{th.all[tid]['name']}: a chore was removed"}
        return await do(request, go, "things.job")

    @r.post("/api/things/{tid}/meter")
    async def meter(tid: str, request: Request):
        def go(b):
            if b.get("remove"):
                th.get(tid).pop("meter", None)
                th.save()
                return {"audit": f"{th.all[tid]['name']}: its meter and all readings were removed"}
            th.meter(tid, str(b.get("kind") or ""), str(b.get("unit") or ""), b.get("price"))
            return {"audit": th.all[tid]["name"]}
        return await do(request, go, "things.meter")

    @r.post("/api/things/{tid}/reading")
    async def reading(tid: str, request: Request):
        return await do(request, lambda b: th.reading(tid, b.get("value"), b.get("yes") is True, str(b.get("by") or "")), "things.reading")

    @r.post("/api/things/{tid}/undo")
    async def undo(tid: str, request: Request):
        return await do(request, lambda b: th.undo(tid) or {"audit": f"{th.get(tid)['name']}: the last reading was taken back"}, "things.reading")

    @r.post("/api/things/{tid}/photo")
    async def photo(tid: str, request: Request):
        """A photo of the meter as the body. It is read on this PC, never stored and never sent on; the owner confirms the number."""
        if not may(request):
            return no()
        t = th.all.get(tid)
        if not t or not t.get("meter"):
            return JSONResponse({"ok": False, "error": "This thing has no meter."}, status_code=404)
        data = bytearray()
        async for part in request.stream():
            data += part
            if len(data) > MAX_PHOTO:
                return JSONResponse({"ok": False, "error": "That picture is larger than 12 MB."}, status_code=413)
        try:
            lines = await read_photo(st, bytes(data))
        except Trouble as e:
            return JSONResponse({"ok": False, "error": str(e), "typed": True}, status_code=409)
        g = th.guesses(t["meter"], lines)
        return {"ok": True, "guesses": g, "note": "Compare it with the meter before you keep it." if g else "BUCS found no number it can trust in this picture. Type it from the photo. For dials with a needle that is always the way."}

    @r.post("/api/things/{tid}/plug")
    async def plug(tid: str, request: Request):
        """{"dev", "ch", "kind"?, "limit"?} or {"remove": true}"""
        async def go(b):
            t = th.get(tid)
            if b.get("remove"):
                sense.leave(tid)
                return {"audit": f"{t['name']}: not watched any more"}
            import devices
            d = devices._devices.get(str(b.get("dev")))
            if d is None or d["kind"] not in ("shelly", "tasmota", "homeassistant"):
                raise Trouble("Choose a plug that measures power.")
            sense.watch(tid, t["name"], t["load"], d["id"], str(b.get("ch")), str(b.get("kind") or ""), powersense._num(b.get("limit")))
            await sense.tick()
            return {"audit": f"{t['name']}: watched by its plug"}
        return await do(request, go, "things.plug")

    @r.post("/api/things/{tid}/record")
    async def record(tid: str, request: Request):
        """{} starts recording one run, {"done": true} says that it has finished."""
        def go(b):
            if tid not in sense.things:
                raise Trouble("Choose its plug first.")
            sense.done(tid) if b.get("done") else sense.record(tid)
            return {}
        return await do(request, go)

    @r.post("/api/things/{tid}/off")
    async def off(tid: str, request: Request):
        async def go(b):
            res = await switch_off(th.get(tid), sense, b.get("yes") is True)
            if res["ok"] or not res.get("ask"):
                res["audit"] = f"{th.all[tid]['name']}: plug off, {'done' if res['ok'] else 'failed'}"
            return res
        return await do(request, go, "things.off")

    @r.post("/api/things/{tid}/press")
    async def press_route(tid: str, request: Request):
        """{"key", "value"?, "yes"?}: one button of its remote."""
        async def go(b):
            v = b.get("value")
            res = await press(th.get(tid), str(b.get("key") or "")[:24], v if isinstance(v, (int, float, str, bool)) else None, b.get("yes") is True)
            if not res.get("ask"):
                res["audit"] = f"{th.all[tid]['name']}: {str(b.get('key'))[:24]} → {'sent' if res.get('ok') else 'failed'}"
            rm = drv_ir.book().remotes.get(th.all[tid].get("remote") or "")
            return {**res, "remote": drv_ir.public(rm) if rm else None}
        return await do(request, go, "things.press")

    return r


async def read_photo(state: dict, data: bytes) -> list[tuple[str, float]]:
    """Text in a picture, by BUCS's own eyes on this PC. → [(text, how sure)]"""
    e = state.get("eyes")
    if e is None:
        raise Trouble("Reading a photo needs BUCS's eyes. Type the number instead.")
    import eyes
    try:
        reader = await e.reader(accurate=True)
        pages, _ = await asyncio.to_thread(eyes.open_document, data, 1)
        async with e._lock:
            lines = await asyncio.to_thread(reader.read, pages[0])
    except eyes.Missing:
        raise Trouble("Reading a photo needs the add-on “Read text” (HOMOSAPIEN × SUPER INTELLIGENCE, SEE). Type the number from the photo instead.") from None
    except Exception:      # noqa: BLE001 - not a picture, or one the engine can't open
        raise Trouble("BUCS can't open this picture. Type the number instead.") from None
    return [(ln.text, float(ln.score)) for ln in lines]


async def start(ctx) -> None:
    th = get(ctx["state"])
    power = asyncio.create_task(th.power.loop())
    try:
        while True:
            await asyncio.sleep(60)
            with contextlib.suppress(Exception):
                await th.remind()
    finally:
        power.cancel()
        with contextlib.suppress(OSError):
            th.power.save()
