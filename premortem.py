"""DAY PREMORTEM (v11) · assume the day has failed: which single point broke most of it?

The day is a list of appointments and of what each one leans on: the connection, this laptop, the way there, the weather, a flight, the appointment before it, and
whatever you add yourself ("the slides", "the car"). Every one of these is taken away once, and code counts what falls. The point that takes most with it comes
first, with one thing to do about it.

What it can't do: say how likely a failure is, or how long a way takes. A way between two places counts only with the minutes you enter; without them it is listed as
unknown. It sees what stands in the calendars BUCS knows, nothing else."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import plain
from atomicio import atomic_write_text

STORE = Path(__file__).resolve().parent / ".update" / "premortem.json"
DELAYS = (10, 15, 30, 60)
LIMIT = "It counts what depends on what. It does not know how likely a failure is, and it never guesses how long a way takes."


def hm(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


def short(place: str) -> str:
    """The name of a place without the rest of its address. A house or room number alone names none: "12, MG Road", "Room 4, Baner Hub"."""
    p = [x.strip() for x in (place or "").split(",") if x.strip()]
    alone = p and (not re.search(r"[^\W\d_]{3}", p[0]) or re.match(r"(?:room|floor|suite|flat|block|hall|level|unit|apartment|apt|office|shop|plot|house|no|gate)\b\W*\w{0,4}$", p[0], re.I))
    return ", ".join(p[:2 if alone else 1])


def spot(place: str) -> str:
    """The same place written twice is one place."""
    return re.sub(r"[^\w]+", " ", short(place).lower()).strip()


def pair(a: str, b: str) -> str:
    return "|".join(sorted((spot(a), spot(b))))


def _named(rows: list[dict], most: int = 3) -> str:
    n = [f"“{r['title'][:40]}”" for r in rows]
    return " and ".join([", ".join(n[:-1]), n[-1]] if 1 < len(n) <= most else [n[0]] if len(n) == 1 else [", ".join(n[:most]), f"{len(n) - most} more"]) if n else ""


def late(evs: list[dict], i: int, delay: int, travel: dict) -> list[dict]:
    """Which later appointments begin late when number i runs `delay` minutes over. Free time in between absorbs it."""
    out, end, prev = [], evs[i]["end"] + delay * 60, evs[i]
    for e in evs[i + 1:]:
        if e["start"] < evs[i]["end"] - 60 and e["end"] <= evs[i]["end"]:
            continue                                                      # lies inside it already: that is a clash, not a delay
        way = travel.get(pair(prev["place"], e["place"]), 0) * 60 if prev["place"] and e["place"] and not e["online"] and spot(prev["place"]) != spot(e["place"]) else 0
        by = end + way - e["start"]
        if by < 60:
            break
        out.append({"id": e["id"], "how": f"starts {round(by / 60)} min late", "min": round(by / 60)})
        end, prev = e["end"] + by, e
    return out


def build(events: list[dict], travel: dict | None = None, needs: list[dict] | None = None, delay: int = 15, battery: dict | None = None, weather: dict | None = None) -> dict:
    """Pure: the day's appointments [{id, title, start, end, place, online, flight}] → every single point with what falls, the worst first.
    travel: {pair(a, b): minutes}, given by the operator. weather: {event id: [flag texts]}. battery: {"percent", "plugged"} of a laptop, or None."""
    travel, needs, weather = travel or {}, needs or [], weather or {}
    evs = sorted((dict(e) for e in events), key=lambda e: (e["start"], e["end"]))
    n, nodes = len(evs), []
    falls = lambda es, how="falls": [{"id": e["id"], "how": how} for e in es]                      # noqa: E731
    online, there = [e for e in evs if e["online"]], [e for e in evs if e["place"] and not e["online"]]
    first = lambda es: hm(min(e["start"] for e in es))                                               # noqa: E731
    if online:
        nodes.append({"key": "net", "name": "The internet connection", "falls": falls(online), "why": f"{plain.many(len(online), 'appointment')} online", "weak": "",
                      "do": f"Before {first(online)}, switch on your phone's hotspot once and join from the phone as a test."})
        if battery and isinstance(battery.get("percent"), (int, float)):
            pct, plug = round(battery["percent"]), bool(battery.get("plugged"))
            nodes.append({"key": "pc", "name": "This laptop", "falls": falls(online), "why": f"{plain.many(len(online), 'appointment')} run on it", "weak": f"battery at {pct}% and not charging" if not plug and pct < 50 else "",
                          "do": f"Plug it in before {first(online)}, and have the meeting link on your phone too."})
    moving, prev = [], ""
    for e in there:
        if spot(e["place"]) != prev:
            moving.append(e)
        prev = spot(e["place"])
    if moving:
        nodes.append({"key": "way", "name": "The way there", "falls": falls(there), "why": f"{plain.many(len(there), 'appointment')} at {plain.many(len({spot(e['place']) for e in there}), 'place')}", "weak": "",
                      "do": f"Decide now on a second way to {short(there[0]['place'])[:50]}, and write the host's number down in case you are late."})
    wet = [e for e in there if weather.get(e["id"])]
    if wet:
        nodes.append({"key": "weather", "name": "The weather", "falls": falls(wet, "is hit"), "why": f"{plain.many(len(wet), 'appointment')} on the way or outside, by the forecast for the place your dashboard shows", "weak": weather[wet[0]["id"]][0], "do": f"Leave earlier for {_named(wet[:1])}, and ask whether it can be done by phone."})
    for p in {spot(e["place"]): e["place"] for e in there}.items():
        same = [e for e in there if spot(e["place"]) == p[0]]
        if len(same) > 1:
            nodes.append({"key": "at:" + p[0], "name": f"Getting into {short(p[1])[:50]}", "falls": falls(same), "why": f"{plain.many(len(same), 'appointment')} there", "weak": "", "do": "Check that you are expected: name at the desk, badge, room booked."})
    for i, e in enumerate(evs):
        if e.get("flight"):
            after = [x for x in evs[i + 1:] if x["place"] and not x["online"]]
            nodes.append({"key": "fl:" + e["id"], "name": f"Flight {e['flight']}", "falls": falls([e] + after), "why": "everything with a place after it needs you to have landed", "weak": "", "do": "Look up the next flight on the same route now, and tell the first host when you land."})
        rows = late(evs, i, delay, travel)
        if rows:
            nodes.append({"key": "end:" + e["id"], "name": f"“{e['title'][:44]}” ends {delay} min late", "falls": rows, "why": "the next ones follow without enough free time", "weak": "",
                          "do": f"Say at the start that you have to leave at {hm(e['end'])}, and set an alarm for {hm(e['end'] - 300)}."})
    ids = {e["id"] for e in evs}
    for x in needs:
        hit = [e for e in evs if e["id"] in x.get("events", [])]
        if hit:
            nodes.append({"key": "own:" + x["id"], "name": x["name"], "falls": falls(hit), "why": "you said so", "weak": "", "own": x["id"], "do": f"Have a second one ready before {first(hit)}."})
    length = {e["id"]: (e["end"] - e["start"]) / 60 for e in evs}
    for x in nodes:
        x["falls"] = [f for f in x["falls"] if f["id"] in ids]
        x["n"], x["min"] = len(x["falls"]), round(sum(length[f["id"]] for f in x["falls"]))
    nodes.sort(key=lambda x: (-x["n"], not x["weak"], -x["min"]))
    clash, ask, blank = [], [], [e for e in evs if not e["place"] and not e["online"]]
    for a, b in ((a, b) for i, a in enumerate(evs) for b in evs[i + 1:]):                          # a long one can cover several
        if b["start"] < a["end"] - 60:
            clash.append(f"“{a['title'][:40]}” and “{b['title'][:40]}” overlap by {plain.many(round((min(a['end'], b['end']) - b['start']) / 60), 'minute')}")
    for a, b in zip(there, there[1:]):
        if spot(a["place"]) == spot(b["place"]) or b["start"] < a["end"] - 60:
            continue
        way, gap = travel.get(pair(a["place"], b["place"])), round((b["start"] - a["end"]) / 60)
        if way is None:
            if pair(a["place"], b["place"]) not in [x["pair"] for x in ask]:
                ask.append({"pair": pair(a["place"], b["place"]), "from": a["place"][:60], "to": b["place"][:60], "gap": gap})
        elif way > gap:
            clash.append(f"The way to “{b['title'][:40]}” takes {way} min by your figure, and there {'is' if gap == 1 else 'are'} only {plain.many(gap, 'minute')}")
    top = nodes[0] if nodes and nodes[0]["n"] else None
    equal = [x for x in nodes if top and x["n"] == top["n"]]
    if not n:
        say = "Nothing stands in the calendar, so nothing can break."
    elif not top:
        say = f"No single point takes any of the {plain.many(n, 'appointment')} with it, as far as the calendar shows."
    else:
        by = {e["id"]: e for e in evs}
        k = top["n"]
        say = f"{top['name']} is the single point that breaks most: {k} of {n}, {_named([by[f['id']] for f in top['falls']])}." if k > 1 else f"{'Only one appointment' if n == 1 else f'No single point breaks more than one of {n} appointments'}. The first to look at: {top['name']}."
        if top["weak"]:
            say += f" And it is weak now: {top['weak']}."
    return {"events": evs, "n": n, "points": nodes[:14], "top": top, "tie": [x["name"] for x in equal[1:4]], "clash": clash, "ask": ask, "blank": [e["title"][:60] for e in blank], "say": say, "do": top["do"] if top else "", "delay": delay, "limit": LIMIT}


class Premortem:
    def __init__(self, state: dict | None = None, store: Path = STORE, now=time.time, battery=None, forecast=None) -> None:
        self.state, self.store, self.now, self._battery, self._forecast = state if state is not None else {}, Path(store), now, battery, forecast
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        self.last: dict | None = None
        self.of = ""
        self.travel = {k: int(v) for k, v in (d.get("travel") or {}).items() if isinstance(v, (int, float))}
        self.needs = [x for x in d.get("needs") or [] if isinstance(x, dict) and x.get("id") and x.get("until", 0) > self.now() - 86400]

    def _save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({"travel": self.travel, "needs": self.needs}, ensure_ascii=False))

    def events(self, day: str) -> list[dict]:
        ag = self.state.get("agenda")
        if ag is None:
            return []
        d = (datetime.fromtimestamp(self.now()) + timedelta(days=1 if day == "tomorrow" else 0)).date()
        try:
            from trips import find_flights
        except Exception:
            find_flights = lambda t: []                                                            # noqa: E731
        out = []
        for e in list(getattr(ag, "events", None) or []):
            start = e.start.timestamp()
            end = start + 60 * max(1, e.duration_min or 30)
            if e.start.date() != d or end <= self.now() or (e.duration_min or 0) >= 1200 or e.response == "declined":
                continue
            fl = find_flights(f"{e.title} {e.location}")
            link = bool(e.meet_link) or bool(re.search(r"https?://|\b(?:zoom|google meet|teams|online|video call)\b", e.location or "", re.I))
            out.append({"id": hashlib.sha1(f"{e.title}|{start}".encode()).hexdigest()[:10], "title": e.title or "Appointment", "start": start, "end": end, "place": "" if link else (e.location or "").strip()[:120], "online": link,
                        "flight": f"{fl[0][0]} {fl[0][1]}" if fl else "", "source": e.calendar or "calendar"})
        return out[:40]

    async def look(self, day: str = "today", delay: int = 15) -> dict:
        day, delay = "tomorrow" if day == "tomorrow" else "today", delay if delay in DELAYS else 15
        evs, bat, wx, silent = self.events(day), None, {}, []
        if day == "today" and evs:
            try:
                if self._battery is None:
                    import alwayson
                    self._battery = alwayson.battery
                bat = await asyncio.to_thread(self._battery)
                bat = {"percent": bat.get("percent"), "plugged": bat.get("plugged", bat.get("power_plugged"))} if bat else None
            except Exception:
                bat = None
        if any(e["place"] for e in evs):
            try:
                wx = await asyncio.wait_for((self._forecast or self._weather)(evs), 8)
            except Exception:
                silent.append("the forecast is silent, so the weather is left out")
        ag = self.state.get("agenda")
        linked = getattr(ag, "source", "disconnected") != "disconnected" or bool(getattr(ag, "events", None))
        self.last = {"ok": True, "day": day, "at": self.now(), "linked": linked, "silent": silent, "needs": self.needs, "delays": DELAYS, "sources": sorted({e["source"] for e in evs}) + (["Open-Meteo forecast"] if any(e["place"] for e in evs) and not silent else []) + (["this PC's battery"] if bat else []),
                **build(evs, self.travel, self.needs, delay, bat, wx)}
        self.of = self._of(day, evs)
        return self.last

    def _of(self, day: str, evs: list[dict]) -> str:
        return repr((day, time.strftime("%x", time.localtime(self.now())), sorted((e["id"], e["end"], e["place"], e["online"]) for e in evs), self.travel, self.needs))

    def fresh(self, day: str) -> dict | None:
        """The last full look, while the day it was made of is still the same."""
        return self.last if self.last and 0 <= self.now() - self.last["at"] < 1800 and self.of == self._of(day, self.events(day)) else None

    async def _weather(self, evs: list[dict]) -> dict:
        """What the hourly forecast says about each appointment with a place. For the place the dashboard is set to: BUCS does not look the addresses up."""
        import horizon
        import travel
        loc = travel.dashboard_location(self.state)
        if not loc:
            return {}
        fc, aq, _, err = await horizon.get(self.state).hourly(float(loc["lat"]), float(loc["lon"]))
        if fc is None:
            raise RuntimeError(err or "no forecast")
        hours = horizon.build_hours(fc, aq, self.now(), 48)
        return {e["id"]: [f["text"] for f in horizon.flags_for([h for h in hours if h["t"] + 3600 > e["start"] - 1800 and h["t"] < e["end"] + 1800]) if f["level"] == "high" or not f["text"].startswith("Some rain")] for e in evs if e["place"]}

    def way(self, key: str, minutes) -> dict:
        if not re.fullmatch(r"[^|]{1,100}\|[^|]{1,100}", key or ""):
            return {"ok": False, "error": "name two places"}
        if minutes in (None, ""):
            self.travel.pop(key, None)
        else:
            try:
                m = int(float(minutes))
            except (TypeError, ValueError):
                return {"ok": False, "error": "give the minutes as a number"}
            if not 0 <= m <= 1440:
                return {"ok": False, "error": "between 0 and 1440 minutes"}
            self.travel[key] = m
            while len(self.travel) > 300:
                self.travel.pop(next(iter(self.travel)))
        self._save()
        return {"ok": True}

    def need(self, name: str, events: list, day: str = "today") -> dict:
        name = re.sub(r"\s+", " ", str(name or "")).strip()[:60]
        evs = {e["id"]: e for e in self.events(day)}
        hit = [i for i in dict.fromkeys(str(x) for x in events or []) if i in evs]
        if len(name) < 2:
            return {"ok": False, "error": "name what they need"}
        if not hit:
            return {"ok": False, "error": "choose the appointments that need it"}
        if len(self.needs) >= 40:
            return {"ok": False, "error": "40 are the limit"}
        x = {"id": hashlib.sha1(f"{name}{hit}{self.now()}".encode()).hexdigest()[:8], "name": name[0].upper() + name[1:], "events": hit, "until": max(evs[i]["end"] for i in hit)}
        self.needs.append(x)
        self._save()
        return {"ok": True, "id": x["id"]}

    def drop(self, nid: str) -> dict:
        n = len(self.needs)
        self.needs = [x for x in self.needs if x["id"] != nid]
        self._save()
        return {"ok": len(self.needs) < n, **({} if len(self.needs) < n else {"error": "it is not there any more"})}


def get(state: dict) -> Premortem:
    if state.get("premortem") is None:
        state["premortem"] = Premortem(state)
    return state["premortem"]
