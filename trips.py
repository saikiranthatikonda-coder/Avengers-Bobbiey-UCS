"""MY TRIPS (v9.3) — flights found in your own calendar and mail, tracked live.

Flight numbers are read from the agenda BUCS already syncs (event titles / locations and mail subjects
/ snippets from every connected account). To avoid false matches ("AI 2025 summit"), a flight
number is only accepted for a known airline AND when the same text has a travel word (flight,
boarding, PNR, itinerary, e-ticket, departure, check-in …).

Live position: adsb.lol /v2/callsign/<ICAO callsign> (airline ICAO code + flight number, e.g. 6E 2134
→ IGO2134), for flights in the next 36 hours: every 15 minutes from an hour before departure until 14 hours
after it, every 30 minutes in the hours before, every 3 hours earlier. All lookups go through the one daily
allowance for adsb.lol (adsbgate.py); with a key they come more often. Many airlines use their flight
number as the radio callsign; some don't — the card says "not visible on ADS-B" rather than guess.
Nothing leaves this machine except the callsign lookup itself.

  GET /api/trips
"""

from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime

from fastapi import APIRouter

import adsbgate
import plain

AIRLINES = {  # IATA → (ICAO, name)
    "6E": ("IGO", "IndiGo"), "AI": ("AIC", "Air India"), "IX": ("AXB", "Air India Express"), "SG": ("SEJ", "SpiceJet"),
    "QP": ("AKJ", "Akasa Air"), "UK": ("VTI", "Vistara"), "I5": ("IAD", "AIX Connect"), "9I": ("LLR", "Alliance Air"),
    "EK": ("UAE", "Emirates"), "QR": ("QTR", "Qatar Airways"), "EY": ("ETD", "Etihad"), "FZ": ("FDB", "flydubai"),
    "G9": ("ABY", "Air Arabia"), "WY": ("OMA", "Oman Air"), "GF": ("GFA", "Gulf Air"), "SV": ("SVA", "Saudia"),
    "SQ": ("SIA", "Singapore Airlines"), "TR": ("TGW", "Scoot"), "MH": ("MAS", "Malaysia Airlines"), "AK": ("AXM", "AirAsia"),
    "TG": ("THA", "Thai Airways"), "CX": ("CPA", "Cathay Pacific"), "NH": ("ANA", "ANA"), "JL": ("JAL", "Japan Airlines"),
    "KE": ("KAL", "Korean Air"), "OZ": ("AAR", "Asiana"), "CA": ("CCA", "Air China"), "MU": ("CES", "China Eastern"),
    "CZ": ("CSN", "China Southern"), "QF": ("QFA", "Qantas"), "NZ": ("ANZ", "Air New Zealand"), "UL": ("ALK", "SriLankan"),
    "BA": ("BAW", "British Airways"), "VS": ("VIR", "Virgin Atlantic"), "LH": ("DLH", "Lufthansa"), "LX": ("SWR", "SWISS"),
    "OS": ("AUA", "Austrian"), "AF": ("AFR", "Air France"), "KL": ("KLM", "KLM"), "IB": ("IBE", "Iberia"), "AY": ("FIN", "Finnair"),
    "SK": ("SAS", "SAS"), "TK": ("THY", "Turkish Airlines"), "ET": ("ETH", "Ethiopian"), "MS": ("MSR", "EgyptAir"),
    "UA": ("UAL", "United"), "AA": ("AAL", "American"), "DL": ("DAL", "Delta"), "AC": ("ACA", "Air Canada"),
    "B6": ("JBU", "JetBlue"), "WN": ("SWA", "Southwest"), "AS": ("ASA", "Alaska"), "FR": ("RYR", "Ryanair"),
    "U2": ("EZY", "easyJet"), "W6": ("WZZ", "Wizz Air"), "LO": ("LOT", "LOT"), "EI": ("EIN", "Aer Lingus"),
}
_FLT = re.compile(r"\b(" + "|".join(sorted(map(re.escape, AIRLINES), key=len, reverse=True)) + r")[\s-]?(\d{1,4})\b")
_TRAVEL = re.compile(r"\b(flight|flights|boarding|pnr|itinerary|e-?ticket|departure|departs|depart|check-?in|booking confirm\w*|"
                     r"trip|travel|airport|terminal|gate|arrival|arrives|web check)\b", re.I)
POLL_EVERY = 120                      # s · how often the list is gone through; `every` says how often one flight is looked up
WINDOW_H = 36


def find_flights(text: str) -> list[tuple[str, str]]:
    """[(IATA, number)] in a text that also talks about travel; [] otherwise."""
    if not text or not _TRAVEL.search(text):
        return []
    out = []
    for code, num in _FLT.findall(text):
        if (code, num.lstrip("0") or "0") not in out:
            out.append((code, num.lstrip("0") or "0"))
    return out[:3]


def callsign(code: str, num: str) -> str:
    return AIRLINES[code][0] + num


def every(when: float | None, now: float, part: float = 1.0) -> float:
    """Seconds between two lookups of a flight that leaves at `when`. part: 500 ÷ today's allowance, smaller with a key."""
    to = None if when is None else when - now
    s = 10800 if to is None or to > 6 * 3600 or to < -14 * 3600 else 1800 if to > 3600 else 900
    return max(120.0, s * part)


class Trips:
    def __init__(self, state: dict | None = None, fetch=None, now=time.time):
        self.state = state if state is not None else {}
        self._fetch, self.now = fetch, now
        self.live: dict[str, dict] = {}

    def candidates(self) -> list[dict]:
        ag = self.state.get("agenda")
        if ag is None:
            return []
        found: dict[str, dict] = {}
        now = datetime.now()
        for e in getattr(ag, "events", []) or []:
            hrs = (e.start - now).total_seconds() / 3600
            if hrs < -12 or hrs > 24 * 7:
                continue
            for code, num in find_flights(f"{e.title} {e.location}"):
                k = code + num
                found.setdefault(k, {"flight": f"{code} {num}", "code": code, "num": num, "airline": AIRLINES[code][1], "callsign": callsign(code, num),
                                     "when": e.start.timestamp(), "where": e.location or "", "found_in": f"calendar: {e.title}"[:120], "source": e.calendar or "calendar"})
        for m in getattr(ag, "emails", []) or []:
            age_d = (now - m.received).total_seconds() / 86400
            if age_d > 30:
                continue
            for code, num in find_flights(f"{m.subject} {m.snippet}"):
                k = code + num
                found.setdefault(k, {"flight": f"{code} {num}", "code": code, "num": num, "airline": AIRLINES[code][1], "callsign": callsign(code, num),
                                     "when": None, "where": "", "found_in": f"mail: {m.subject}"[:120], "source": m.source,
                                     "mail_ts": m.received.timestamp()})
        return sorted(found.values(), key=lambda t: (t["when"] is None, t["when"] or 0))[:10]

    @property
    def gate(self) -> adsbgate.AdsbGate:
        return adsbgate.of(self.state, self._fetch is not None, self.now)

    async def _lookup(self, cs: str) -> dict:
        url = f"https://api.adsb.lol/v2/callsign/{cs}"
        try:
            code, d = await self.gate.ask("trips", url, lambda head: self._fetch(url) if self._fetch else adsbgate.fetch(url, head, "BUCS-Trips/1.0 (+local dashboard)", 15.0))
        except adsbgate.Wait:
            raise
        except Exception as e:
            return {"status": "error", "error": plain.why(e), "checked_at": self.now()}
        if code != 200 or not isinstance(d, dict):
            return {"status": "error", "error": f"HTTP {code}", "checked_at": self.now()}
        ac = [a for a in d.get("ac") or [] if a.get("lat") is not None]
        if not ac:
            return {"status": "not visible", "checked_at": self.now()}
        a = ac[0]
        ground = a.get("alt_baro") == "ground"
        return {"status": "on the ground" if ground else "airborne", "lat": a["lat"], "lon": a["lon"],
                "alt_ft": None if ground else a.get("alt_baro"), "gs_kt": a.get("gs"), "track": a.get("track"), "type": a.get("t"),
                "reg": a.get("r"), "squawk": a.get("squawk"), "emergency": a.get("emergency") if a.get("emergency") not in (None, "none") else None,
                "checked_at": self.now()}

    async def poll(self) -> None:
        for t in self.candidates():
            if t["when"] is not None and not (-12 * 3600 < t["when"] - self.now() < WINDOW_H * 3600):
                continue
            if t["when"] is None and self.now() - (t.get("mail_ts") or 0) > 3 * 86400:
                continue                       # undated flights are only checked for mail from the last 3 days
            prev = self.live.get(t["callsign"], {})
            if prev and self.now() - prev["checked_at"] < every(t["when"], self.now(), adsbgate.PLANS["none"] / self.gate.limit):
                continue
            try:
                cur = await self._lookup(t["callsign"])
            except adsbgate.Wait:
                break                          # no request left for flights now: the last answers stay, with their time
            self.live[t["callsign"]] = cur
            if cur.get("emergency") and not prev.get("emergency"):
                hub = self.state.get("hub")
                if hub is not None:
                    try:
                        await hub.broadcast({"type": "alert", "severity": "critical", "title": f"Your flight {t['flight']} is squawking {cur['emergency']}",
                                             "detail": "Reported by its own ADS-B transponder (adsb.lol).", "source": "my trips", "action": "Check with the airline."})
                    except Exception:
                        pass
            if prev.get("status") and prev.get("status") != cur.get("status") and cur.get("status") in ("airborne", "on the ground"):
                tm = self.state.get("timemachine")
                if tm is not None:
                    tm.record("agenda", "flight", f"Flight {t['flight']} is now {cur['status']}", 1, cur.get("lat"), cur.get("lon"), "adsb.lol",
                              f"trip:{t['callsign']}:{cur['status']}:{int(self.now() // 3600)}")
            await asyncio.sleep(1)

    def snapshot(self) -> dict:
        trips = [{**t, "live": self.live.get(t["callsign"])} for t in self.candidates()]
        return {"trips": trips, "source": "flight numbers from your connected calendar and mail · live position from adsb.lol",
                "note": "Matched only for known airlines in travel-related text. Some airlines use a radio callsign different from the flight number."}

    def summary(self) -> str:
        ts = self.snapshot()["trips"]
        if not ts:
            return "No upcoming flights found in your calendar or mail."
        bits = []
        for t in ts[:3]:
            lv = t.get("live") or {}
            when = datetime.fromtimestamp(t["when"]).strftime("%a %H:%M") if t["when"] else "date not in the text"
            bits.append(f"{t['flight']} ({t['airline']}, {when})" + (f": {lv['status']}" + (f" at {lv['alt_ft']} ft" if lv.get("alt_ft") else "") if lv.get("status") else ""))
        return "Flights: " + "; ".join(bits) + "."

    async def loop(self) -> None:
        await asyncio.sleep(40)
        while True:
            try:
                await self.poll()
            except Exception as e:
                print(f"[trips] {type(e).__name__}: {e}")
            await asyncio.sleep(POLL_EVERY)


def _engine(ctx) -> Trips:
    st = ctx["state"]
    if "trips" not in st:
        st["trips"] = Trips(st)
    return st["trips"]


async def start(ctx) -> None:
    await _engine(ctx).loop()


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/trips")
    async def trips_get():
        return _engine(ctx).snapshot()

    return r
