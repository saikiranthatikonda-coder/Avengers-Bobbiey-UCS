"""DAY FILM (v11.1) · your day, your last seven days or your year with BUCS as a film of 30 to 45 seconds, made on this PC from what BUCS has already written down.

This file writes the script: which scenes, how long, which numbers. static/dayfilm.js draws and plays it. Nothing new is recorded, nothing is asked of the internet.

  AUDIT TRAIL     (audit.py)          the orders BUCS understood by itself, missions, finished computer tasks, approvals you gave, questions sent to an agent by name
  THE ENGINE      (realtime.py)       today only: your questions to the agents since BUCS started, at most the last 40 commands
  TIME MACHINE    (timemachine.py)    alerts and signals from the world, and in which hours BUCS was running. It keeps seven days, so the year has none of them
  LOCAL CALENDAR  (corestore.py)      entries made in BUCS that have begun. An account's calendar is left out: BUCS holds its past only for an hour
  PRODUCTIVITY    (productivity.py)   today only: focus time and tasks ticked off
  TRACK RECORD    (trackrecord.py)    how many predictions you made, never which
  WEATHER         (weather.py)        today only: the last answer BUCS already has. It never asks for a new one

Rules
  · A number is the count of the records named under it. A number that is 0 or unknown has no scene; a source that is silent is named, never read as "nothing".
  · Under MIN records of yours there is no film, and it says so.
  · The film carries no words of yours (orders, titles, names, places) until SHOW WORDS is on. That switch is never kept: every look starts without words.
  · What is marked private (rights.py) is left out in both cases, and it is not counted either. PERSONAL NORMAL, health readings and MY RHYTHM are never opened.
  · Only the commander at this PC, or on a phone with FULL CONTROL, gets the film.
  · The same records give the same film: the seed is the date.

  GET /api/dayfilm?range=today|yesterday|week|year&words=0|1
"""

from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timedelta

from fastapi import APIRouter
from fastapi.responses import JSONResponse

import plain
import rights

RANGES = {"today": "today", "yesterday": "yesterday", "week": "the last seven days", "year": "this year"}
MIN = 5                                                                              # records of yours a film needs
SHORT, LONG = 30.0, 45.0
WEIGHT = {"mission": 5, "task": 4, "alert": 3, "approval": 2, "meeting": 2, "ask": 1, "order": 1}
NAME = {"mission": "mission", "task": "computer task", "alert": "alert", "approval": "approval", "meeting": "meeting", "ask": "question", "order": "order"}
YOURS = ("order", "ask", "mission", "task", "approval")                              # what you did yourself: "busiest" and "quietest" count these
ALERTS = {"security", "zone", "camera", "tactical"}                                  # channels of the Time Machine that are about you …
WORLD = {"hazard": "HAZARDS", "outage": "INTERNET OUTAGES", "osint": "OSINT", "incident": "INCIDENTS", "movement": "MOVEMENT"}      # … and about the world
_ORDER = re.compile(r"^(?:voice|text|ui|clap): (.*) → (?:ok|failed)$", re.S)         # realtime.Engine._fast writes it so. "agent:" is BUCS's own work
_OWN_ACTION = re.compile(r"^action\.(?:normal|find|tripwire|health|record|premortem|rhythm|rival)", re.I)      # a second lock: the audit trail already writes (private) there
NOBODY = "DAY FILM shows the operator's own day. Only the commander at this PC, or on a phone with FULL CONTROL, can see it."


# ═══ the window ═══════════════════════════════════════════════════════════════
def _day(ts: float) -> datetime:
    return datetime.fromtimestamp(ts).replace(hour=0, minute=0, second=0, microsecond=0)


def window(key: str, now: float) -> tuple[datetime, datetime]:
    """First midnight and last midnight of what the film is about, in the time of this PC."""
    d = _day(now)
    if key == "yesterday":
        return d - timedelta(days=1), d
    if key == "week":
        return d - timedelta(days=6), d + timedelta(days=1)
    if key == "year":
        return d.replace(month=1, day=1), d + timedelta(days=1)
    return d, d + timedelta(days=1)


def moon(d: datetime) -> dict:
    """How much of the moon was lit at noon of that day, computed from the date alone (mean synodic month, good to about half a day)."""
    import math
    age = ((d + timedelta(hours=12)) - datetime(2000, 1, 6, 18, 14)).total_seconds() / 86400 % 29.530588853
    return {"age": round(age, 2), "lit": round((1 - math.cos(2 * math.pi * age / 29.530588853)) / 2, 3)}


# ═══ reading ══════════════════════════════════════════════════════════════════
def _secret(text: str, state: dict) -> bool:
    return "(private)" in text or rights.VEILED in text or rights.words(text, state)


def _show(text: str) -> str:
    from dashboard_context import scrub_text
    return re.sub(r"\s+", " ", scrub_text(text)).strip()[:80]


def _audited(rows: list[dict], state: dict) -> list[tuple]:
    """The audit trail → [(when, kind, words)]. Only what the commander did; private lines are gone here already."""
    out, known = [], {}                                                               # the same order is said many times a year: its words are judged once
    for r in rows:
        a, d = str(r.get("action") or ""), str(r.get("detail") or "")
        if a == "system.start" or r.get("role") != "commander" or _OWN_ACTION.match(a):
            continue
        kinds, words = [], d
        if a.startswith("action."):
            m = _ORDER.match(d)
            if not m:
                continue
            kinds, words = ["order"], m[1]
            if a == "action.swarm.run" and d.endswith("ok"):
                kinds.append("mission")
        elif a == "swarm.run":
            kinds = ["mission"]
        elif a == "computeruse.task.done":
            kinds, words = ["task"], d.split(" · ", 2)[-1]
        elif a in ("computeruse.approval.approve", "talk.approved"):
            kinds = ["approval"]
            words = d.split(" ", 1)[-1] if a.startswith("computeruse") else d
        elif a == "agent.ask":
            kinds, words = ["ask"], d.split(": ", 1)[-1]
        if not kinds or "(private)" in d or rights.VEILED in d:
            continue
        if words not in known:
            known[words] = _secret(words, state)
        if known[words]:
            continue
        out += [(float(r["ts"]), k, words) for k in kinds]
    return out


def gather(state: dict, key: str, now: float) -> dict:
    """Everything the film may use, read once. {rows, world, awake, numbers, left, …}; blocking, so it runs in a thread."""
    d0, d1 = window(key, now)
    t0, t1 = d0.timestamp(), min(d1.timestamp(), now)
    rows, left, src = [], [], []
    a = state.get("audit")
    first = None
    if a is None:
        left.append({"what": "Orders, missions, tasks and approvals", "why": "the audit trail does not answer"})
    else:
        try:
            log = a.between(t0, t1)
            first = min((float(r["ts"]) for r in log), default=None)
            rows += _audited(log, state)
            src.append("audit")
        except OSError:
            left.append({"what": "Orders, missions, tasks and approvals", "why": "the audit trail could not be read"})
    if key == "year" and first:                                                       # as far as the records really go back
        d0 = max(d0, _day(first))
    since, eng = None, state.get("engine")
    if key == "today" and eng is not None:
        kept = list(eng.recent)
        since = min((c.wall for c in kept), default=None)
        if kept and len(kept) == eng.recent.maxlen and since > t0:
            left.append({"what": "Questions to the agents", "why": f"BUCS remembers only the last {eng.recent.maxlen} commands, and today had more"})
        else:
            rows += [(c.wall, "ask", c.text) for c in kept if t0 <= c.wall < t1 and c.source in ("voice", "text", "ui") and c.text and c.stage == "done" and c.path not in ("fast", "control", "")
                     and not c.private and not _secret(c.text, state)]
            src.append("engine")
    elif key != "today":
        left.append({"what": "Questions to the agents without a name", "why": "BUCS does not keep them after a restart"})
    tm, world, awake = state.get("timemachine"), [], None
    if key == "year":
        left.append({"what": "Alerts and signals from the world", "why": f"the Time Machine keeps {_keep()} days, too few for a year"})
    else:
        try:
            seen, awake = tm.kept(t0, t1), tm.awake(t0, t1)
        except Exception:                                                             # noqa: BLE001 · not there, locked or damaged: a silent source
            left.append({"what": "Alerts and signals from the world", "why": "the Time Machine does not answer"})
        else:
            for e in seen:
                if _secret(e["title"], state):
                    continue
                if e["channel"] in ALERTS:
                    rows.append((e["ts"], "alert", e["title"]))
                elif e["channel"] in WORLD:
                    world.append(e)
            src.append("timemachine")
    cs, agenda = state.get("corestore"), state.get("agenda")
    if key == "year":
        left.append({"what": "Meetings", "why": "BUCS drops them a week after they ended"})
    elif cs is not None:
        rows += [(float(e["start_ts"]), "meeting", e["title"]) for e in cs.events() if t0 <= float(e.get("start_ts") or 0) < t1 and not _secret(str(e.get("title") or ""), state)]
        src.append("corestore")
        if any(getattr(e, "origin", "local") != "local" for e in getattr(agenda, "events", None) or []):
            left.append({"what": "Meetings of your connected calendar", "why": "BUCS holds them only until an hour after they begin"})
    extra = {}
    if key == "today":
        p = getattr(state.get("productivity"), "state", None) or {}
        if p.get("day") == d0.date().isoformat():
            extra["focus"], extra["ticked"] = int(p.get("focus_seconds_today") or 0) // 60, int(p.get("tasks_done_today") or 0)
        extra["weather"] = _weather(state, d0)
        if extra["weather"] is None:
            left.append({"what": "The weather", "why": "BUCS has no reading of today at hand, and the film never asks for one"})
    else:
        left.append({"what": "Focus time and the weather", "why": "BUCS keeps them only for the day itself"})
    try:
        import trackrecord
        extra["predicted"] = sum(1 for r in trackrecord.get(state).rows if r["who"] == "you" and not r.get("back") and t0 <= float(r.get("made") or 0) < t1)
    except Exception:                                                                 # noqa: BLE001 · a damaged store is a silent source, the film goes on
        left.append({"what": "Predictions", "why": "the track record does not answer"})
    left.append({"what": "Processor and memory peaks", "why": "their history stands only in PERSONAL NORMAL, which is private and stays closed here"})
    rows.sort(key=lambda r: (r[0], -WEIGHT[r[1]], r[2]))
    return {"key": key, "d0": d0, "d1": d1, "to": t1, "rows": rows, "world": world, "awake": awake, "since": since, "left": left, "src": src, **extra}


def _keep() -> int:
    import timemachine
    return timemachine.KEEP_DAYS


def _weather(state: dict, d0: datetime) -> dict | None:
    """The last answer for the dashboard's own place, if it is of today. Read from memory only."""
    try:
        import travel
        w, here = state.get("weather"), travel.dashboard_location(state)
        if w is None or not here or here.get("lat") is None:
            return None
        got = (getattr(w, "_stale", {}).get(f"{float(here['lat']):.3f},{float(here['lon']):.3f}") or (None,))[0]
        if not got or got.get("high_c") is None or got.get("low_c") is None or _day(got.get("fetched_at") or 0) != d0:
            return None
        return {"high": round(got["high_c"]), "low": round(got["low_c"])}
    except Exception:                                                                 # noqa: BLE001 · no weather is no reason to have no film
        return None


# ═══ the script ═══════════════════════════════════════════════════════════════
def _many(n: int, one: str) -> str:
    return plain.many(n, one).replace(str(n), f"{n:,}", 1)


def _slots(g: dict) -> dict:
    """The parts of the film's time: hours of a day, days of a week, days, weeks or months of a year."""
    d0, d1 = g["d0"], g["d1"]
    days = max(1, round((d1 - d0).total_seconds() / 86400))
    if g["key"] in ("today", "yesterday"):
        return {"unit": "hour", "n": 24, "of": lambda t: datetime.fromtimestamp(t).hour, "short": [f"{h:02d}" for h in range(24)], "name": lambda i: f"{i:02d}:00 to {(i + 1) % 24:02d}:00", "end": lambda i: (d0 + timedelta(hours=i + 1)).timestamp()}
    nth = lambda t: (_day(t) - d0).days if _day(t) >= d0 else 0                       # noqa: E731
    if days <= 45:
        ds = [d0 + timedelta(days=i) for i in range(days)]
        return {"unit": "day", "n": days, "of": nth, "short": [f"{d:%a}".upper() if days <= 7 else f"{d.day}" for d in ds], "name": lambda i: f"{ds[i]:%A}, {ds[i].day} {ds[i]:%B}", "end": lambda i: (ds[i] + timedelta(days=1)).timestamp()}
    if days <= 210:
        ds = [d0 + timedelta(days=7 * i) for i in range((days - 1) // 7 + 1)]
        return {"unit": "week", "n": len(ds), "of": lambda t: nth(t) // 7, "short": [f"{d.day} {d:%b}".upper() for d in ds], "name": lambda i: f"the week from {ds[i].day} {ds[i]:%B}", "end": lambda i: (ds[i] + timedelta(days=7)).timestamp()}
    last = d1 - timedelta(days=1)
    ms = [datetime(d0.year, m, 1) for m in range(d0.month, last.month + 1)]
    return {"unit": "month", "n": len(ms), "of": lambda t: datetime.fromtimestamp(t).month - d0.month, "short": [f"{m:%b}".upper() for m in ms], "name": lambda i: f"{ms[i]:%B}", "end": lambda i: (ms[i] + timedelta(days=32)).replace(day=1).timestamp()}


def _title(g: dict) -> dict:
    d0, last = g["d0"], g["d1"] - timedelta(days=1)
    if g["key"] in ("today", "yesterday"):
        return {"big": f"{d0:%A}".upper(), "date": f"{d0.day} {d0:%B %Y}".upper(), "say": f"{d0:%A}, {d0.day} {d0:%B %Y}", "file": f"{d0:%Y-%m-%d}"}
    if g["key"] == "week":
        a = f"{d0.day}" + (f" {d0:%B}" if d0.month != last.month else "") + (f" {d0:%Y}" if d0.year != last.year else "")
        return {"big": "SEVEN DAYS", "date": f"{a} TO {last.day} {last:%B %Y}".upper(), "say": f"Seven days, {a} to {last.day} {last:%B %Y}", "file": f"{last:%Y-%m-%d}-seven-days"}
    late = (d0.month, d0.day) != (1, 1)
    return {"big": f"{last:%Y} WITH BUCS", "date": f"SINCE {d0.day} {d0:%B}".upper() if late else f"UP TO {last.day} {last:%B}".upper(), "file": f"{last:%Y-%m-%d}-year",
            "say": f"{last:%Y} with BUCS, " + (f"as far as the records go back: since {d0.day} {d0:%B}" if late else f"up to {last.day} {last:%B}")}


def _marks(g: dict, sl: dict, words: bool) -> list[dict]:
    """The moments the line names: a day has the heaviest record in each of up to six equal parts, longer times the fullest day of each part."""
    rows, d0 = g["rows"], g["d0"].timestamp()
    span = g["d1"].timestamp() - d0
    if sl["unit"] == "hour":
        a, b = rows[0][0], rows[-1][0]
        best: dict[int, tuple] = {}
        for r in rows:
            i = min(5, int((r[0] - a) / max(1, b - a) * 6))
            if i not in best or WEIGHT[r[1]] > WEIGHT[best[i][1]]:
                best[i] = r
        return [{"x": round((r[0] - d0) / span, 4), "at": f"{datetime.fromtimestamp(r[0]):%H:%M}", "label": NAME[r[1]], "kind": r[1], **({"text": _show(r[2])} if words else {})} for _, r in sorted(best.items())]
    per: dict[int, int] = {}
    for r in rows:
        if r[1] in YOURS:
            i = (_day(r[0]) - g["d0"]).days
            per[i] = per.get(i, 0) + 1
    n = max(1, round(span / 86400))
    parts = 7 if n <= 7 else 6
    best2: dict[int, int] = {}
    for i in sorted(per):
        p = i * parts // n
        if p not in best2 or per[i] > per[best2[p]]:
            best2[p] = i
    ds = {i: g["d0"] + timedelta(days=i) for i in best2.values()}
    return [{"x": round((i + .5) / n, 4), "at": f"{ds[i]:%a} {ds[i].day}".upper() if n <= 7 else f"{ds[i].day} {ds[i]:%b}".upper(), "label": _many(per[i], "record"), "kind": "day"} for _, i in sorted(best2.items())]


def _best(counts: dict[int, int], least: bool = False) -> int:
    """The slot with the most (or fewest) records; several equal ones: the earliest."""
    return min(counts, key=lambda i: (counts[i] if least else -counts[i], i))


def script(g: dict, words: bool = False) -> dict:
    """What was read → the film. A pure function: the same records give the same film."""
    rows, sl, title = g["rows"], _slots(g), _title(g)
    mine = [r for r in rows if r[1] in YOURS]
    n = {k: sum(1 for r in rows if r[1] == k) for k in WEIGHT}
    out = {"ok": True, "range": g["key"], "name": RANGES[g["key"]], "title": title, "words": words, "seed": int(re.sub(r"\D", "", title["file"])[:8]) * 10 + list(RANGES).index(g["key"]), "open": g["key"] != "yesterday",
           "records": len(mine), "needs": MIN, "enough": len(mine) >= MIN, "left": g["left"], "scenes": [], "sources": [], "rules": [], "duration": 0}
    if "audit" not in g["src"]:
        return {**out, "enough": False, "say": "The audit trail does not answer, so nobody knows what you did. There is no film without it."}
    if not out["enough"]:
        got = f"Only {_many(len(mine), 'record')} of yours" if mine else "No record of yours"
        return {**out, "say": f"{got} {'in' if g['key'] in ('week', 'year') else 'for'} {RANGES[g['key']]}. A film needs at least {MIN}, and nothing is made up to fill it."}

    own: dict[int, int] = {}
    for r in mine:
        own[sl["of"](r[0])] = own.get(sl["of"](r[0]), 0) + 1
    per = [own.get(i, 0) for i in range(sl["n"])]
    hours: dict[int, int] = {}
    for r in mine:
        h = datetime.fromtimestamp(r[0]).hour
        hours[h] = hours.get(h, 0) + 1
    clock = lambda t: f"{datetime.fromtimestamp(t):%H:%M}"                             # noqa: E731
    one_day = sl["unit"] == "hour"
    source = lambda what, value, where, how, go="": out["sources"].append({"what": what, "value": value, "from": where, "how": how, "go": go})      # noqa: E731
    scenes = out["scenes"]
    add = lambda sid, dur, say, **data: scenes.append({"id": sid, "dur": dur, "say": say, **data})                                                    # noqa: E731

    # 1 · the opening
    first = datetime.fromtimestamp(mine[0][0])
    sky = first.hour + first.minute / 60 if one_day else _best(hours) + .5
    wx = g.get("weather")
    add("open", 4.6, f"{title['say']}." + (f" {wx['low']} to {wx['high']} degrees outside." if wx else ""), sky=round(sky, 2), moon=moon(g["d1"] - timedelta(days=1)), **({"weather": wx} if wx else {}))
    source("The sky of the opening", f"{first:%H:%M}" if one_day else f"{int(sky):02d}:30", "The clock of this PC", ("the time of your first record" if one_day else "the hour with most of your records") + ". The moon is computed from the date. No place is used or shown")
    if wx:
        source("Lowest and highest temperature", f"{wx['low']} to {wx['high']} °C", "Weather", "the last answer of Open-Meteo that BUCS already had", "weather")

    # 2 · the line
    span = g["d1"].timestamp() - g["d0"].timestamp()
    bins = 96 if one_day else 168 if sl["n"] == 7 and g["key"] == "week" else max(1, round(span / 86400))
    line = [0] * bins
    for r in rows:
        line[min(bins - 1, max(0, int((r[0] - g["d0"].timestamp()) / span * bins)))] += 1
    on = None
    if g["awake"] is not None:
        cells = 24 if one_day else 168
        on = [0] * cells
        for h in g["awake"]:
            i = int((h * 900 + 450 - g["d0"].timestamp()) / span * cells)
            if 0 <= i < cells:
                on[i] = 1
        for r in rows:                                                                # a record of BUCS proves that it ran
            if r[1] != "meeting":
                on[min(cells - 1, max(0, int((r[0] - g["d0"].timestamp()) / span * cells)))] = 1
    ticks = [{"x": i / 24, "t": f"{i:02d}"} for i in range(0, 25, 3)] if one_day else [{"x": round(i / sl["n"], 4), "t": sl["short"][i]} for i in range(0, sl["n"], max(1, sl["n"] // 8))]
    say = f"The first at {clock(mine[0][0])}, the last at {clock(mine[-1][0])}." if one_day else f"{_many(len({_day(r[0]) for r in mine}), 'day')} with records of yours."
    add("line", 9.0, say, bins=line, on=on, ticks=ticks, marks=_marks(g, sl, words), to=round(min(1, (g["to"] - g["d0"].timestamp()) / span), 4), unit=sl["unit"])
    source("The glowing line", sum(line), "All records below", ("one bar for each quarter of an hour" if one_day else "one bar for each hour" if bins == 168 else "one bar for each day") + (". Dotted where BUCS was not running, as the samples of the Time Machine show" if on else ""))
    out["rules"].append("The line names the heaviest record in each sixth of the time between the first and the last one. Weights: mission 5, computer task 4, alert 3, approval and meeting 2, order and question 1. Several equal: the earliest." if one_day
                        else "The line names every day that has records of yours." if sl["n"] <= 7 else "The line names the day with most of your records in each sixth of the time.")

    # 3 · the numbers
    AUDIT = "Audit trail"
    nums = [("orders", "ORDERS", n["order"], AUDIT, "orders by voice, text or click that BUCS understood by itself, done or not", "enterprise"),
            ("missions", "MISSIONS", n["mission"], AUDIT, "goals you gave to all ten agents in MISSION SWARM", "swarm"),
            ("tasks", "COMPUTER TASKS", n["task"], AUDIT, "tasks that COMPUTER USE finished", "computeruse"),
            ("asks", "QUESTIONS", n["ask"], AUDIT + (" and the engine" if "engine" in g["src"] else ""), "questions that went to an agent" + (f". Without a name only since {clock(g['since'])}, when BUCS's memory of commands begins" if g["since"] else ""), "roster"),
            ("alerts", "ALERTS", n["alert"], "Time Machine", "alerts of your watch zones, cameras, tripwires and of DOOM Sentinel", "timemachine"),
            ("approvals", "APPROVALS", n["approval"], AUDIT, "steps you said yes to", "decisions"),
            ("meetings", "MEETINGS", n["meeting"], "Agenda", "entries of the calendar inside BUCS that have begun", "agenda"),
            ("focus", "FOCUS MINUTES", g.get("focus") or 0, "Productivity", "finished focus sessions of today", "productivity"),
            ("ticked", "TASKS TICKED OFF", g.get("ticked") or 0, "Productivity", "tasks you marked as done today", "productivity"),
            ("predicted", "PREDICTIONS", g.get("predicted") or 0, "Track record", "predictions you wrote down. Only how many, never which", "intelligence")]
    nums = [x for x in nums if x[2] > 0]
    for x in nums:
        source(x[1].capitalize(), x[2], x[3], x[4], x[5])
    top = nums[:6]
    one = {"orders": "order", "missions": "mission", "tasks": "computer task", "asks": "question", "alerts": "alert", "approvals": "approval", "meetings": "meeting", "focus": "focus minute", "ticked": "task ticked off", "predicted": "prediction"}
    told = [f"{x[2]:,} tasks ticked off" if x[0] == "ticked" and x[2] != 1 else _many(x[2], one[x[0]]) for x in top]
    add("numbers", 4.0 + 1.1 * len(top), (", ".join(told[:-1]) + " and " + told[-1] if len(told) > 1 else told[0]) + ".", items=[{"id": x[0], "label": x[1] if x[2] != 1 else one[x[0]].upper(), "value": x[2]} for x in top])

    # 4 · the busiest part
    if len(own) >= 2 and max(per) >= 2:
        b = _best(own)
        add("busiest", 5.0, f"Busiest: {sl['name'](b)}, with {_many(per[b], 'record')}.", per=per, best=b, unit=sl["unit"], label=sl["name"](b).upper(), short=sl["short"], value=per[b])
        source(f"Busiest {sl['unit']}", f"{sl['name'](b)}: {per[b]}", "Orders, questions, missions, tasks and approvals", "the " + sl["unit"] + " with most of them")
        out["rules"].append(f"Busiest is the {sl['unit']} with most of your own records. Several equal: the earliest.")

    # 5 · the quietest: only where BUCS is known to have been running
    if on and own:
        lo, hi = min(own), max(own)
        run = {i: (on[i] if one_day else sum(on[i * 24:i * 24 + 24])) for i in range(sl["n"])}
        can = {i: per[i] for i in range(lo + 1 if one_day else 0, hi if one_day else sl["n"]) if run[i] >= (1 if one_day else 4) and sl["end"](i) <= g["to"]}
        if len(can) >= 3 and min(can.values()) < max(per):
            q = _best(can, least=True)
            add("quiet", 4.6, f"Quietest: {sl['name'](q)}, with {_many(can[q], 'record') if can[q] else 'no record of yours'}.", label=sl["name"](q).upper(), value=can[q], unit=sl["unit"])
            source(f"Quietest {sl['unit']}", f"{sl['name'](q)}: {can[q]}", "The same records, and the Time Machine", "only finished " + sl["unit"] + "s in which BUCS was running" + (", between your first and your last record" if one_day else ""), "timemachine")
            out["rules"].append(f"Quietest is the {sl['unit']} with fewest of your records while BUCS was running" + (", between the first and the last one" if one_day else "") + ". Several equal: the earliest.")

    # 6 · the world
    if g["world"]:
        by: dict[str, int] = {}
        for e in g["world"]:
            by[e["channel"]] = by.get(e["channel"], 0) + 1
        rings = sorted(by.items(), key=lambda x: (-x[1], WORLD[x[0]]))
        worst = max(g["world"], key=lambda e: (e["severity"], e["ts"], e["title"]))
        add("world", 5.0, f"Around the world BUCS noted {_many(len(g['world']), 'signal')}.", total=len(g["world"]), rings=[{"label": WORLD[c], "value": v} for c, v in rings], **({"text": _show(worst["title"])} if words else {}))
        for c, v in rings:
            source("World: " + WORLD[c].lower().replace("osint", "OSINT"), v, "Time Machine", "first sightings, each counted once", "timemachine")

    # 7 · the highlight, by a rule and not by a feeling
    if g["key"] == "year":
        per_day: dict[int, int] = {}
        for r in mine:
            i = (_day(r[0]) - g["d0"]).days
            per_day[i] = per_day.get(i, 0) + 1
        if len(per_day) >= 2:
            i = _best(per_day)
            d = g["d0"] + timedelta(days=i)
            why = "the day with most records of the year. Several equal: the earliest"
            add("highlight", 5.0, f"Your fullest day: {d.day} {d:%B}, with {_many(per_day[i], 'record')}.", kind="day", head="YOUR FULLEST DAY", when=f"{d.day} {d:%B}".upper(), why=_many(per_day[i], "record"))
            source("Highlight", f"{d.day} {d:%B}: {per_day[i]}", "The same records", why)
            out["rules"].append("The highlight is " + why + ".")
    else:
        top_w = max(WEIGHT[r[1]] for r in rows)
        if top_w >= 2:
            r = [r for r in rows if WEIGHT[r[1]] == top_w][-1]
            t = datetime.fromtimestamp(r[0])
            at = f"{t:%H:%M}" if one_day else f"{t:%A} {t:%H:%M}".upper()
            add("highlight", 5.0, f"The highlight: {'an' if NAME[r[1]][0] in 'aeio' else 'a'} {NAME[r[1]]}, {'' if one_day else f'{t:%A} '}at {t:%H:%M}.", kind=r[1], head=NAME[r[1]].upper(), when=at, why="the heaviest record", **({"text": _show(r[2])} if words else {}))
            source("Highlight", f"{NAME[r[1]]}, {at if one_day else f'{t:%A %H:%M}'}", "The same records", "the heaviest one; several equal: the latest")
            out["rules"].append("The highlight is the heaviest record: mission 5, computer task 4, alert 3, approval and meeting 2. Several equal: the latest. An order alone is no highlight.")

    # 8 · the end: a line that is true for these records
    ends = [f"{_many(len(mine), 'record')}, and every one is real."]
    if n["mission"]:
        ends.append("Ten agents worked. You decided.")
    if n["approval"]:
        ends.append(f"You said yes {'once' if n['approval'] == 1 else 'twice' if n['approval'] == 2 else str(n['approval']) + ' times'}.")
    if g["key"] == "today":
        ends.append("And the day is not over.")
    end = ends[out["seed"] % len(ends)]
    add("end", 4.8, end, text=end, records=len(mine))
    source("The ending line", len(mine), "Your orders, questions, missions, tasks and approvals", "one of the lines that are true for these records, chosen by the date")

    # the scenes share 30 to 45 seconds
    total = sum(s["dur"] for s in scenes)
    goal = round(max(SHORT, min(LONG, total)))
    k = goal / total
    at = 0.0
    for s in scenes:
        s["at"], s["dur"] = round(at, 2), round(s["dur"] * k, 2)
        if s is scenes[-1]:
            s["dur"] = round(goal - s["at"], 2)                                       # rounding does not cost a second
        at = round(at + s["dur"], 2)
    out["duration"] = at
    out["say"] = f"{round(at)} seconds, from {_many(len(rows) + len(g['world']), 'record')}."
    return out


async def film(state: dict, key: str = "today", words: bool = False, now: float | None = None) -> dict:
    g = await asyncio.to_thread(gather, state, key if key in RANGES else "today", now or time.time())
    return await asyncio.to_thread(script, g, words)


# ═══ sentences ════════════════════════════════════════════════════════════════
# "the film of the year" is somebody else's film: only my, this and last name a time of yours
_WHEN = r"(?:(?P<today>(?:my|this) day|today)|(?P<yesterday>yesterday)|(?P<week>(?:my|this|the last|the past|last|past) week|(?:the |my )?(?:last|past) (?:seven|7) days)|(?P<year>(?:my|this) year(?: with (?:bucs|you))?))"
_ASKS = [re.compile(r"^(?:(?:show|play|make|create|render|start|give)(?: me)? )?(?:a |the |my )?(?:short )?(?:film|movie) (?:of|about) " + _WHEN + "$", re.I),
         re.compile(r"^(?:show|play|make|create|render|start|give)(?: me)? (?:(?P<today>today's|my day's)|(?P<yesterday>yesterday's)|(?P<week>this week's|my week's)|(?P<year>this year's|my year's)) (?:film|movie)$", re.I),
         re.compile(r"^play (?:(?P<today>my day)|(?P<week>my week)|(?P<year>my year))(?: with (?:bucs|you))?$", re.I),
         re.compile(r"^(?P<today>(?:show|play|make|create|render|start)(?: me)? (?:a |the |my )?day film)$", re.I)]
_LEAD = re.compile(r"^(?:(?:hey |ok |okay )?(?:jarvis|bucs|sidekick)[, ]+|please |can you |could you |will you )+", re.I)


def understand(text: str) -> str | None:
    """The time a whole sentence asks a film of, or None: "make a film about solar panels" is a question for the agents."""
    s = _LEAD.sub("", re.sub(r"(?<=\S),? please\W*$", "", re.sub(r"\s+", " ", (text or "").replace("’", "'")).strip(), flags=re.I).strip(" .!?"))
    for rx in _ASKS:
        if m := rx.match(s):
            return next(k for k, v in m.groupdict().items() if v)
    return None


async def intent(ctx: dict, text: str, low: str) -> dict | None:
    """"show me the film of my day", "make a film of my week", "play my year". It opens the section and plays; it reads only."""
    key = understand(text)
    if key is None:
        return None
    if not rights.own(ctx):
        return rights.refused(ctx, NOBODY)
    f = await film(ctx, key)
    ui = [{"type": "dash-cmd", "target": "dayfilm"}, {"type": "dayfilm", "range": key, "play": f["enough"], "private": rights.OWN}]
    say = f"Your film of {RANGES[key]} is on: {f['say']}" if f["enough"] else f["say"]
    return {"say": say, "agent": "vision", "ui": ui, "action": {"name": "dayfilm.play", "ok": f["enough"]}, "intent": "dayfilm", "private": rights.OWN}


async def told(state: dict) -> dict:
    """For the agents and the phone: numbers only, never a word of a record."""
    out = {}
    for key in ("today", "yesterday", "week"):
        f = await film(state, key)
        out[RANGES[key]] = f["say"]
        if key == "today" and f["enough"]:
            out |= {x["what"].lower(): x["value"] for x in f["sources"] if isinstance(x["value"], int) and not x["what"].startswith(("The ", "World"))}
    return out


# ═══ routes ═══════════════════════════════════════════════════════════════════
def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]

    @r.get("/api/dayfilm")
    async def dayfilm(range: str = "today", words: int = 0):                          # noqa: A002 · the word in the address
        if not (ctx["commander"]() and rights.own(st)):
            return JSONResponse({"ok": False, "error": NOBODY}, status_code=403)
        return await film(st, range, bool(words))

    return r
