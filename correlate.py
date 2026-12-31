"""CORRELATION ENGINE (v9.3) — joins signals from separate panels into one incident with its evidence.

A single feed shows a quake; another shows an internet outage; a third a news surge. Together they
can mean "a cable was cut" or "a disaster is knocking a country offline". Every 2 minutes the engine
applies explicit, explainable rules to the live engines and opens / updates / closes INCIDENTS:

  cable-risk        M6+ quake or severe disaster within 250 km of a submarine cable route (LOW)
                    (+ an internet outage reported in the same country → MEDIUM)
  disaster-outage   a severe physical event and an internet outage in the same country (LOW; country
                    matching alone can't prove a link — MEDIUM only when the event is CRITICAL)
  developing-crisis a country with conflict / protest headlines AND (an outage OR a severe hazard)
  military-emergency a military aircraft squawking an emergency near a severe event or a hot country
  major-event       a severe physical event while the disaster news topic is surging (≥ ×1.3)

Each incident lists the evidence items (source, time, link) that triggered it, a confidence
(LOW / MEDIUM / HIGH, by how many independent sources agree) and stays open while its evidence is
live; it closes when the evidence disappears. Nothing is inferred beyond the rule that fired —
the incident text says exactly what was observed, never a conclusion the data can't support.

  GET /api/incidents    open + recently closed incidents
"""

from __future__ import annotations

import asyncio
import hashlib
import time

from fastapi import APIRouter

import disaster
import osint as osint_mod
import plain

EVERY = 120
CLOSED_KEEP = 24 * 3600
SEV_NAME = ["INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"]


def _ev(it: dict) -> dict:
    return {"source": it.get("source"), "title": it.get("title"), "time": it.get("time"), "link": it.get("link"),
            "severity": it.get("sev_label") or SEV_NAME[min(4, it.get("severity") or 0)]}


def _id(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:12]


def _severe(it: dict) -> bool:
    if it.get("category") != "physical" or it.get("lat") is None:
        return False
    return (it.get("mag") or 0) >= 6 if it.get("type") == "earthquake" else (it.get("severity") or 0) >= 3


def correlate(disasters: list[dict], osint_snap: dict | None, now: float) -> list[dict]:
    """Pure rule set → incidents (dicts). Tested in tests/test_v93.py."""
    osint_snap = osint_snap or {}
    phys = [i for i in disasters if i.get("category") == "physical" and not i.get("muted")]
    severe = [i for i in phys if _severe(i)]
    outages = [i for i in disasters if i.get("type") == "outage" and not i.get("muted")]
    out_c: dict[str, dict] = {}
    for o in outages:
        for c in osint_mod.countries_in(o.get("title", "") + " " + (o.get("detail") or "")):
            out_c.setdefault(c, o)
    sev_c: dict[str, list] = {}
    for s in severe:
        for c in osint_mod.countries_in(f"{s.get('title', '')} {s.get('detail') or ''}"):
            sev_c.setdefault(c, []).append(s)
    pulse = osint_snap.get("pulse") or {}
    head = osint_snap.get("headlines") or []
    hot: dict[str, dict] = {}
    for a in head:
        if a.get("topic") in ("conflict", "protest"):
            for c in a.get("mentions") or []:
                h = hot.setdefault(c, {"n": 0, "arts": []})
                h["n"] += 1
                if len(h["arts"]) < 3:
                    h["arts"].append(a)
    incidents: list[dict] = []

    # cable-risk
    for r in (osint_snap.get("cables") or {}).get("at_risk") or []:
        countries = osint_mod.countries_in(r.get("event") or "")
        outage = next((out_c[c] for c in countries if c in out_c), None)
        ev = [{"source": r.get("source"), "title": r.get("event"), "time": r.get("time"), "severity": r.get("severity")},
              {"source": "TeleGeography", "title": "near: " + ", ".join(f"{c['name']} ({c['km']} km)" for c in r["cables"][:4]), "time": None}]
        if outage:
            ev.append(_ev(outage))
        incidents.append({"id": _id("cable", r.get("event")), "rule": "cable-risk", "lat": r.get("lat"), "lon": r.get("lon"),
                          "title": f"Submarine cables at risk: {plain.many(r['n_cables'], 'cable')} near {r.get('event')}" + (" · an internet outage is also reported in that country" if outage else ""),
                          # proximity is a risk, not confirmed damage; a same-country outage raises it, but only to MEDIUM
                          "severity": 3 if outage else 2, "confidence": "MEDIUM" if outage else "LOW", "countries": sorted(countries), "evidence": ev})
    # disaster-outage
    for c, evs in sev_c.items():
        if c in out_c:
            s = max(evs, key=lambda i: i.get("severity") or 0)
            incidents.append({"id": _id("disout", c), "rule": "disaster-outage", "lat": s.get("lat"), "lon": s.get("lon"),
                              "title": f"{c}: severe {s.get('type')} and an internet outage at the same time (same country; a link is not confirmed)",
                              # matching on country alone is weak (large countries): LOW unless the event itself is critical
                              "severity": 3 if (s.get("severity") or 0) >= 4 else 2, "confidence": "MEDIUM" if (s.get("severity") or 0) >= 4 else "LOW",
                              "countries": [c], "evidence": [_ev(s), _ev(out_c[c])]})
    # developing-crisis
    for c, h in hot.items():
        if h["n"] < 2:
            continue
        sig = []
        if c in out_c:
            sig.append(_ev(out_c[c]))
        if c in sev_c:
            sig.append(_ev(sev_c[c][0]))
        if not sig:
            continue
        ev = [{"source": f"GDELT ({a.get('domain')})", "title": a.get("title"), "time": a.get("ts"), "link": a.get("url")} for a in h["arts"]] + sig
        conf = "HIGH" if len(sig) >= 2 and h["n"] >= 4 else "MEDIUM"
        incidents.append({"id": _id("crisis", c), "rule": "developing-crisis", "lat": (sev_c.get(c) or [{}])[0].get("lat"), "lon": (sev_c.get(c) or [{}])[0].get("lon"),
                          "title": f"{c}: {h['n']} conflict/protest headlines plus " + " and ".join(
                              x for x in ("an internet outage" if c in out_c else "", "a severe hazard" if c in sev_c else "") if x),
                          "severity": 3 if conf == "HIGH" else 2, "confidence": conf, "countries": [c], "evidence": ev})
    # military-emergency near something
    for e in ((osint_snap.get("military") or {}).get("emergencies") or []):
        near = next((s for s in severe if osint_mod._hav(s["lat"], s["lon"], e["lat"], e["lon"]) < 400), None)
        if near:
            incidents.append({"id": _id("milem", e.get("hex"), near.get("id")), "rule": "military-emergency", "lat": e["lat"], "lon": e["lon"],
                              "title": f"Military aircraft {e.get('cs') or e.get('hex')} squawking {e.get('emergency')} near {near.get('title')}",
                              "severity": 3, "confidence": "LOW", "countries": [], "evidence": [
                                  {"source": "adsb.lol", "title": f"{e.get('cs')} {e.get('type')} squawk {e.get('squawk')}", "time": now}, _ev(near)]})
    # major-event (disaster while the disaster news topic surges)
    ratio = ((pulse.get("disaster") or {}).get("surge") or {}).get("ratio")
    if ratio and ratio >= 1.3:
        for s in sorted(severe, key=lambda i: -(i.get("severity") or 0))[:3]:
            incidents.append({"id": _id("major", s.get("id")), "rule": "major-event", "lat": s.get("lat"), "lon": s.get("lon"),
                              "title": f"Developing: {s.get('title')} while disaster news coverage is ×{ratio} its 3-day average",
                              "severity": s.get("severity") or 2, "confidence": "MEDIUM", "countries": sorted(osint_mod.countries_in(s.get("title", ""))),
                              "evidence": [_ev(s), {"source": "GDELT", "title": f"disaster topic surge ×{ratio}", "time": now}]})
    return incidents


class Correlator:
    def __init__(self, state: dict | None = None, now=time.time):
        self.state = state if state is not None else {}
        self.now = now
        self.incidents: dict[str, dict] = {}
        self.closed: dict[str, dict] = {}
        self.ran_at = None

    def run(self) -> None:
        dis = self.state.get("disaster")
        try:
            items = dis.items(None) if dis else []
        except Exception:
            items = []
        osi = self.state.get("osint")
        if osi is not None:
            osi.keep()                     # correlation needs the OSINT feeds even when their panel isn't on screen, at the slow rate
        try:
            snap = osi.snapshot() if osi else {}
        except Exception:
            snap = {}
        found = {i["id"]: i for i in correlate(items, snap, self.now())}
        for iid, inc in found.items():
            prev = self.incidents.get(iid) or self.closed.pop(iid, None)
            inc["first_seen"] = (prev or {}).get("first_seen") or self.now()
            inc["updated"] = self.now()
            self.incidents[iid] = inc
            if prev is None:
                self._announce(inc)
        for iid in [k for k in self.incidents if k not in found]:
            inc = self.incidents.pop(iid)
            inc["closed_at"] = self.now()
            self.closed[iid] = inc
        self.closed = {k: v for k, v in self.closed.items() if self.now() - v["closed_at"] < CLOSED_KEEP}
        self.ran_at = self.now()

    def _announce(self, inc: dict) -> None:
        tm = self.state.get("timemachine")
        if tm is not None:
            tm.record("incident", inc["rule"], inc["title"], inc["severity"], inc.get("lat"), inc.get("lon"), "Correlation engine", "inc:" + inc["id"])
        hub = self.state.get("hub")
        if hub is not None and inc["severity"] >= 3:
            try:
                asyncio.get_running_loop().create_task(hub.broadcast({"type": "alert", "severity": "warning", "title": f"Incident: {inc['title']}"[:140],
                                                                      "detail": f"Confidence {inc['confidence']} · {len(inc['evidence'])} pieces of evidence.",
                                                                      "source": "correlation engine", "action": "Open WATCH ZONES & INCIDENTS."}))
            except RuntimeError:
                pass

    def snapshot(self) -> dict:
        open_ = sorted(self.incidents.values(), key=lambda i: (-i["severity"], -i["first_seen"]))
        return {"open": open_, "closed": sorted(self.closed.values(), key=lambda i: -i["closed_at"])[:15], "ran_at": self.ran_at,
                "rules": ["cable-risk", "disaster-outage", "developing-crisis", "military-emergency", "major-event"],
                "known": disaster.known(self.state), "gap": disaster.gap(self.state),
                "note": "Rules join live signals; each incident states only what was observed and lists its evidence."}

    def summary(self) -> str:
        s = self.snapshot()
        o = s["open"]
        if o:
            return (f"{len(o)} open incident{'s' if len(o) > 1 else ''}: " + "; ".join(f"{i['title']} ({i['confidence']})" for i in o[:3]) + ". " + s["gap"]).strip()
        return ("No correlated incidents are open. " + s["gap"]).strip() if s["known"] else "Incidents are unknown: no hazard feed answers right now."

    async def loop(self) -> None:
        await asyncio.sleep(45)
        while True:
            try:
                self.run()
            except Exception as e:
                print(f"[correlate] {type(e).__name__}: {e}")
            await asyncio.sleep(EVERY)


def _engine(ctx) -> Correlator:
    st = ctx["state"]
    if "correlate" not in st:
        st["correlate"] = Correlator(st)
    return st["correlate"]


async def start(ctx) -> None:
    await _engine(ctx).loop()


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/incidents")
    async def incidents():
        e = _engine(ctx)
        o = ctx["state"].get("osint")
        if o is not None:
            o.keep()                                   # the engine needs the OSINT feeds while incidents are watched
        if e.ran_at is None:
            e.run()
        return e.snapshot()

    return r
