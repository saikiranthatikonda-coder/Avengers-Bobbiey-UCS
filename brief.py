"""SITUATION BRIEF (v9.3) — one spoken, printable briefing that pulls the whole dashboard together.

Generated at the operator's morning and evening times (default 08:00 / 20:00, local) and on demand.
Each section is built from a live engine, says where it came from, and is left out when that
engine has nothing (no invented filler):

  agenda · changes since the last brief · weather · watch zones · incidents · OSINT · DOOM ·
  device mesh · my trips · what happened since the last brief (Time Machine)

Briefs are kept (last 30) in .update/briefs.json; settings in .update/brief.json. The scheduled
brief is spoken when "speak" is on; the dashboard can also read it aloud in the browser or print it.

  GET  /api/brief                 latest + history + settings
  POST /api/brief/now             generate now (commander)
  POST /api/brief/settings        {morning, evening, speak} (commander)
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from atomicio import atomic_write_text

HERE = Path(__file__).resolve().parent
HIST = HERE / ".update" / "briefs.json"
SETTINGS = HERE / ".update" / "brief.json"
DEFAULTS = {"morning": "08:00", "evening": "20:00", "speak": True}


class Brief:
    def __init__(self, state: dict | None = None, hist: Path = HIST, settings: Path = SETTINGS, now=time.time):
        self.state = state if state is not None else {}
        self.hist_path, self.settings_path, self.now = hist, settings, now
        self.history: list[dict] = self._read(hist, [])
        self.settings: dict = {**DEFAULTS, **self._read(settings, {})}
        self._last_slot = None

    @staticmethod
    def _read(p: Path, default):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    def _save(self) -> None:
        self.hist_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.hist_path, json.dumps(self.history[:30], indent=1))
        atomic_write_text(self.settings_path, json.dumps(self.settings, indent=1))

    def set_settings(self, b: dict) -> dict:
        for k in ("morning", "evening"):
            v = str(b.get(k, self.settings[k]) or "")
            if v and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
                return {"ok": False, "error": f"{k} must be HH:MM (24 h) or empty to switch it off"}
            self.settings[k] = v
        if "speak" in b:
            self.settings["speak"] = bool(b["speak"])
        self._save()
        return {"ok": True, "settings": self.settings}

    async def compose(self, kind: str = "on demand") -> dict:
        import dashboard_context as dc
        st = self.state
        now = datetime.fromtimestamp(self.now())
        since = self.history[0]["ts"] if self.history else self.now() - 12 * 3600
        hr = now.hour
        greet = "Good morning" if hr < 12 else "Good afternoon" if hr < 17 else "Good evening"
        sections: list[dict] = []

        def add(key, title, text, source, known=True):
            if text:
                sections.append({"key": key, "title": title, "text": text.strip(), "source": source, **({} if known else {"known": False})})
        import disaster
        dark = st.get("disaster") is not None and not disaster.known(st)       # v10.1: no hazard feed answers: said once, not by every section
        try:
            a = await dc.r_agenda(st, "", True)
            ev = a.get("events") or []
            today = a.get("events_today")
            linked = a.get("connected") or a.get("events_added_in_bucs")
            t = (f"{today} meeting{'s' if today != 1 else ''} still ahead today." if today else "No more meetings today." if linked else "No calendar is connected.") + (
                f" Next: {ev[0]['title']} at {ev[0]['start'][11:16]}." if ev else "")
            if a.get("priority_unread"):
                t += f" {a['priority_unread']} priority email{'s' if a['priority_unread'] != 1 else ''} waiting."
            add("agenda", "AGENDA", t, "connected calendars and mail")
        except Exception:
            pass
        ag = st.get("agenda")
        if ag is not None and hasattr(ag, "recent_changes"):
            ch = ag.recent_changes(since=since, limit=8)
            if ch:
                add("changes", "WHAT CHANGED", " ".join(f"{c['text']} ({c['source']})." for c in ch[-5:]), "agenda change feed")
        try:
            w = await dc.r_weather(st, "", True)
            t = f"{w.get('city') or 'Here'}: {w.get('temp_c')}°C, {str(w.get('label') or '').lower()}"
            if w.get("high_c") is not None:
                t += f", high {w.get('high_c')}°, low {w.get('low_c')}°"
            fc = w.get("forecast_today_first") or []
            if fc and fc[0].get("rain_pct") is not None:
                t += f", {fc[0]['rain_pct']:.0f}% chance of rain"
            if hr >= 17 and len(fc) > 1 and fc[1].get("high_c") is not None:      # in the evening tomorrow matters more
                t += f". Tomorrow {fc[1]['low_c']:.0f} to {fc[1]['high_c']:.0f}°, {str(fc[1].get('label') or '').lower()}, {fc[1].get('rain_pct') or 0:.0f}% chance of rain"
            add("weather", "WEATHER", t + ".", "Open-Meteo")
        except dc.Unavailable as e:                              # v10.1: say what is not known instead of leaving it out
            if st.get("weather") is not None:
                add("weather", "WEATHER", f"Unknown: {e}.", "Open-Meteo", known=False)
        except Exception:
            pass
        if dark:
            add("hazards", "HAZARDS AND INCIDENTS", "Unknown: no hazard feed answers right now.", "USGS · GDACS · NASA EONET · SACHET", known=False)
        elif st.get("disaster") is not None:
            try:
                import facts
                add("hazards", "HAZARDS NEAR YOU", (await facts.hazards(st, near=True))["say"], "USGS · GDACS · NASA EONET · SACHET")
            except Exception:
                pass
        for key, title, obj, src in (("zones", "WATCH ZONES", st.get("zones"), "watch zones"),
                                     ("incidents", "INCIDENTS", st.get("correlate"), "correlation engine"),
                                     ("osint", "WORLD", st.get("osint"), "adsb.lol · GDELT · TeleGeography"),
                                     ("security", "SECURITY", st.get("doomsentinel"), "DOOM Sentinel"),
                                     ("mesh", "DEVICES", st.get("mesh"), "device mesh"),
                                     ("trips", "MY TRIPS", st.get("trips"), "your mail and calendar · adsb.lol")):
            if obj is None or key == "incidents" and dark:
                continue
            try:
                text = obj.summary()
            except Exception:
                continue
            if key == "zones" and text.startswith("No watch zones"):
                continue
            if key == "trips" and text.startswith("No upcoming flights"):
                continue
            add(key, title, text, src)
        tm = st.get("timemachine")
        if tm is not None:
            hours = max(0.5, (self.now() - since) / 3600)
            t = tm.summary(round(hours, 1))
            if not t.startswith("Nothing notable"):
                add("since", "SINCE THE LAST BRIEF", t, "Time Machine")
        spoken = f"{greet}. " + " ".join(f"{s['title'].capitalize()}: {s['text']}" for s in sections)
        b = {"ts": self.now(), "kind": kind, "greeting": greet, "sections": sections, "spoken": spoken[:3000]}
        self.history.insert(0, b)
        self.history = self.history[:30]
        self._save()
        return b

    async def deliver(self, kind: str) -> dict:
        b = await self.compose(kind)
        hub, tts = self.state.get("hub"), self.state.get("tts")
        if hub is not None:
            try:
                await hub.broadcast({"type": "brief", "ts": b["ts"], "kind": kind})
                await hub.broadcast({"type": "log", "level": "info", "msg": f"[brief] {kind} situation brief ready · {len(b['sections'])} sections"})
            except Exception:
                pass
        if self.settings.get("speak") and tts is not None:
            try:
                await tts.say(b["spoken"][:1200])
            except Exception:
                pass
        return b

    def snapshot(self) -> dict:
        return {"latest": self.history[0] if self.history else None, "history": [{"ts": h["ts"], "kind": h["kind"], "n": len(h["sections"])} for h in self.history[:14]],
                "settings": self.settings}

    async def loop(self) -> None:
        await asyncio.sleep(20)
        while True:
            try:
                now = datetime.fromtimestamp(self.now())
                hm = now.strftime("%H:%M")
                for kind in ("morning", "evening"):
                    slot = f"{now.date()}:{kind}"
                    if self.settings.get(kind) == hm and self._last_slot != slot:
                        self._last_slot = slot
                        await self.deliver(kind)
            except Exception as e:
                print(f"[brief] {type(e).__name__}: {e}")
            await asyncio.sleep(30)


def _engine(ctx) -> Brief:
    st = ctx["state"]
    if "brief" not in st:
        st["brief"] = Brief(st)
    return st["brief"]


async def start(ctx) -> None:
    await _engine(ctx).loop()


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def denied():
        return JSONResponse({"ok": False, "error": "OBSERVER role: switch to COMMANDER."}, status_code=403)

    @r.get("/api/brief")
    async def brief_get():
        return _engine(ctx).snapshot()

    @r.post("/api/brief/now")
    async def brief_now():
        if not ctx["commander"]():
            return denied()
        return {"ok": True, "brief": await _engine(ctx).compose("on demand")}

    @r.post("/api/brief/settings")
    async def brief_settings(request: Request):
        if not ctx["commander"]():
            return denied()
        try:
            b = await request.json()
        except Exception:
            b = {}
        return _engine(ctx).set_settings(b if isinstance(b, dict) else {})

    return r
