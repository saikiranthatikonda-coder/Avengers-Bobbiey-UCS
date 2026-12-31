"""HOME LINK · your home, live (v10). Home Assistant over its own WebSocket, so a switch pressed on the wall shows in BUCS at once.

devices.py already keeps the Home Assistant address and token (DEVICES > ADD > Home Assistant) and can send single commands.
This module holds one open connection per home: every state as it changes, rooms and names, and plain sentences that need no
AI and no internet: "turn off the kitchen lights", "dim the lamp to 30 percent", "is the back door locked?".

* What happened is what Home Assistant reports back, not what was asked for: BUCS waits for the new state before it says so.
* Unlocking, opening doors, garages and valves, sirens, scripts and automations ask the operator first, every time.
* What the name says is a heater, an iron or a cooker goes OFF only; gas and medical devices are only read (devicesafe.py has the words).
* "Everything off" means lights, fans and media players. It never means a freezer behind a smart plug.
"""

from __future__ import annotations

import asyncio
import json
import re
import ssl
import time
from collections import deque
from urllib.parse import urlsplit

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import devices

SENSORS = ("sensor", "binary_sensor", "weather")
KEEP = ("friendly_name", "device_class", "unit_of_measurement", "brightness", "current_temperature", "temperature", "percentage",
        "volume_level", "media_title", "current_position", "hvac_action", "humidity")
GROUP = ("light", "fan", "media_player")                    # what "everything" may mean
KINDS = {"light": "light", "lights": "light", "lamps": "light", "fans": "fan", "switches": "switch", "plugs": "switch", "blinds": "cover", "curtains": "cover",
         "shutters": "cover", "covers": "cover", "locks": "lock", "doors": "lock", "speakers": "media_player", "tvs": "media_player"}
MANY = re.compile(r"\b(?:light|lamp|led|bulb|spot|blind|curtain|shutter|shade|fan|speaker|door|window|lock|switche|plug|socket|radiator|sprinkler)s$", re.I)
AFTER = {"turn_on": "on", "turn_off": "off", "lock": "locked", "unlock": "unlocked", "open_cover": "open", "close_cover": "closed", "open_valve": "open", "close_valve": "closed",
         "media_play": "playing", "media_pause": "paused"}
ON = {"on", "open", "unlocked", "playing", "heat", "cool", "heat_cool", "auto", "fan_only", "dry", "cleaning", "opening"}


def words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9\u0c00-\u0c7f]+", (s or "").lower().replace("'s", "")) if w not in ("the", "a", "an", "my", "please", "our", "of")]


def risky(entity_id: str, service: str, attrs: dict | None = None) -> str | None:
    """Why the operator is asked first, or None."""
    import devicesafe
    d = entity_id.split(".")[0]
    if service == "unlock" or d == "lock" and service == "toggle":
        return "it unlocks something"
    if d in ("cover", "valve") and service in ("open_cover", "open_valve", "toggle"):
        k = (attrs or {}).get("device_class")
        return None if d == "cover" and k in ("blind", "curtain", "shade", "shutter", "awning", "window") else "it opens something"
    if d == "siren" and service != "turn_off":
        return "it sounds a siren"
    if d in ("script", "automation"):
        return "it can do many things at once"
    k = _behind(entity_id, attrs)
    if k and (d == "scene" or k == "geyser" and service != "turn_off"):
        return f"it may switch {devicesafe.LOADS[k][0]}" if d == "scene" else devicesafe.WHY_ASK[k]
    return None


def _behind(entity_id: str, attrs: dict | None = None) -> str:
    """What the name in Home Assistant says is behind a switch: "iron", "heater", "gas" … or "". A lamp, a television, a door and a blind are what they are: an "Iron gate" is no iron."""
    import devicesafe
    if entity_id.split(".")[0] in ("light", "media_player", "cover", "lock", "vacuum"):
        return ""
    return devicesafe.load_by_name(str((attrs or {}).get("friendly_name") or "")) or devicesafe.load_by_name(entity_id.partition(".")[2])


def refused(entity_id: str, service: str, attrs: dict | None = None, data: dict | None = None) -> str | None:
    """Why BUCS does not do this at all, or None: the rule of devicesafe.LOADS for what comes through Home Assistant."""
    import devicesafe
    d, name, k = entity_id.split(".")[0], str((attrs or {}).get("friendly_name") or entity_id), _behind(entity_id, attrs)
    if d in ("scene", "script", "automation"):                # they can do many things, "off" too: risky() asks
        return None
    what, rule = devicesafe.LOADS[k]
    if rule == "read":
        return f"By its name, {name} is {what}. BUCS only shows it and never switches it. If it is something else, change its name and its entity ID in Home Assistant."
    off = service == "turn_off" or service == "set_hvac_mode" and (data or {}).get("hvac_mode") == "off"
    if rule == "off" and not off and not (d == "button" and re.search(r"\b(?:off|stop)\b", re.sub(r"[_.]", " ", f"{name} {entity_id}"), re.I)):
        return f"By its name, {name} is {what}. It can be switched off from here, but on only by hand, with somebody beside it. If it is something else, change its name and its entity ID in Home Assistant."
    return None


def attrs_of(dev: dict, entity_id: str) -> dict:
    """What Home Assistant told about this thing, when the open connection has it."""
    h = (HOMES.get(str(dev.get("id"))) or (None,))[0]
    return ((h.states.get(entity_id) if h else None) or {}).get("a") or {}


class Home:
    def __init__(self, dev: dict, hub=None) -> None:
        self.dev, self.hub = dev, hub
        self.states: dict[str, dict] = {}
        self.areas: dict[str, str] = {}
        self.where: dict[str, str] = {}                     # entity -> area id
        self.hidden: set[str] = set()
        self.connected, self.error, self.version = False, "", ""
        self.changes = 0
        self.ms: deque = deque(maxlen=30)
        self._ws = None
        self._id = 0
        self._wait: dict[int, asyncio.Future] = {}
        self._news: dict[str, str] = {}
        self._tick = asyncio.Event()

    # ── the connection ──
    async def run(self) -> None:
        import websockets
        delay = 2
        while True:
            try:
                base, extra, verify = await devices.target(self.dev)
                u, real = urlsplit(base), urlsplit(self.dev["url"])
                tls = None
                if u.scheme == "https":
                    tls = ssl.create_default_context()
                    if not verify:
                        tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE
                name = f"{'wss' if tls else 'ws'}://{real.netloc}{u.path}/api/websocket"
                # connect to the address devices.py checked, whatever the name says a moment later
                async with websockets.connect(name, host=u.hostname, port=u.port or (443 if tls else 80), ssl=tls, max_size=1 << 25,
                                              open_timeout=10, ping_interval=25) as ws:
                    await self._hello(ws)
                    self._ws, self.connected, self.error, delay = ws, True, "", 2
                    setup = asyncio.create_task(self._setup())
                    try:
                        async for raw in ws:
                            for m in (d if isinstance(d := json.loads(raw), list) else [d]):
                                self._take(m)
                    finally:
                        setup.cancel()
                self.error = "Home Assistant closed the connection"
            except asyncio.CancelledError:
                raise
            except PermissionError as e:
                self.error, delay = str(e), 300                    # a wrong token: retrying fast could lock the account out
            except Exception as e:
                self.error = str(e)[:160] or type(e).__name__
            finally:
                self._ws, was = None, self.connected
                self.connected = False
                for f in self._wait.values():
                    f.cancel()
                self._wait.clear()
                if was and self.hub:
                    await self.hub.broadcast({"type": "home", "id": self.dev["id"], "connected": False})
            await asyncio.sleep(delay)
            delay = min(120, delay * 2)

    async def _hello(self, ws) -> None:
        m = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if m.get("type") == "auth_required":
            await ws.send(json.dumps({"type": "auth", "access_token": self.dev.get("token", "")}))
            m = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if m.get("type") != "auth_ok":
            raise PermissionError("Home Assistant refused the access token; make a new one in its profile page")
        self.version = str(m.get("ha_version", ""))[:20]

    async def ask(self, type_: str, wait: float = 10, **kw):
        if self._ws is None:
            raise ConnectionError("Home Assistant is not connected")
        self._id += 1
        i, f = self._id, asyncio.get_running_loop().create_future()
        self._wait[i] = f
        try:
            await self._ws.send(json.dumps({"id": i, "type": type_, **kw}))
            m = await asyncio.wait_for(f, wait)
        finally:
            self._wait.pop(i, None)
        if not m.get("success", True):
            raise ValueError(str((m.get("error") or {}).get("message") or "refused")[:200])
        return m.get("result")

    async def _setup(self) -> None:
        self.states.clear()
        await self.ask("subscribe_entities")
        areas, devs, ents = await asyncio.gather(self.ask("config/area_registry/list"), self.ask("config/device_registry/list"),
                                                 self.ask("config/entity_registry/list_for_display"), return_exceptions=True)
        if isinstance(areas, list):
            self.areas = {a["area_id"]: a["name"] for a in areas}
        of = {d["id"]: d.get("area_id") for d in devs} if isinstance(devs, list) else {}
        if isinstance(ents, dict):
            rows = ents.get("entities") or []
            self.where = {e["ei"]: a for e in rows if (a := e.get("ai") or of.get(e.get("di")))}
            self.hidden = {e["ei"] for e in rows if e.get("hb") or e.get("ec") is not None}
        if self.hub:
            await self.hub.broadcast({"type": "home", "id": self.dev["id"], "connected": True})
        while True:                                           # what changed, at most five times a second
            await self._tick.wait()
            self._tick.clear()
            news, self._news = self._news, {}
            if news and self.hub:
                await self.hub.broadcast({"type": "home", "id": self.dev["id"], "items": news})
            await asyncio.sleep(0.2)

    def _take(self, m: dict) -> None:
        if m.get("type") in ("result", "pong"):
            f = self._wait.get(m.get("id"))
            if f is not None and not f.done():
                f.set_result(m)
            return
        ev = m.get("event") if m.get("type") == "event" else None
        if not isinstance(ev, dict):
            return
        for eid, s in (ev.get("a") or {}).items():
            self._put(eid, s.get("s"), s.get("a") or {}, False)
        for eid, ch in (ev.get("c") or {}).items():
            plus, minus = ch.get("+") or {}, ch.get("-") or {}
            cur = self.states.get(eid)
            for k in minus.get("a") or ():
                if cur:
                    cur["a"].pop(k, None)
            self._put(eid, plus.get("s"), plus.get("a") or {}, True)
        for eid in ev.get("r") or ():
            self.states.pop(eid, None)

    def _put(self, eid: str, state, attrs: dict, news: bool) -> None:
        d = eid.split(".")[0]
        if d not in devices.HA_DOMAINS and d not in SENSORS:
            return                                            # people, trackers and cameras are not kept
        cur = self.states.setdefault(eid, {"s": "", "a": {}, "t": 0.0})
        cur["a"].update({k: v for k, v in attrs.items() if k in KEEP})
        if state is not None:
            cur["s"], cur["t"] = str(state)[:80], time.time()
        if news:
            self.changes += 1
            if d not in SENSORS:
                self._news[eid] = cur["s"]
                self._tick.set()

    # ── names and rooms ──
    def name(self, eid: str) -> str:
        return str(self.states.get(eid, {}).get("a", {}).get("friendly_name") or eid.split(".")[1].replace("_", " "))[:60]

    def room(self, eid: str) -> str:
        return self.areas.get(self.where.get(eid, ""), "")

    def say(self, eid: str, already: str = "") -> str:
        n = self.name(eid)
        return f"{n} {'are' if MANY.search(n) else 'is'} {already}{self.value(eid)}"

    def value(self, eid: str) -> str:
        s = self.states.get(eid) or {"s": "unknown", "a": {}}
        a, d, v = s["a"], eid.split(".")[0], s["s"].replace("_", " ")
        if d == "light" and s["s"] == "on" and a.get("brightness"):
            v = f"on at {round(a['brightness'] / 2.55)}%"
        elif d == "climate":
            v += f", set to {a['temperature']}°" if a.get("temperature") is not None else ""
            v += f", now {a['current_temperature']}°" if a.get("current_temperature") is not None else ""
        elif d == "binary_sensor":
            on = {"door": "open", "window": "open", "garage_door": "open", "opening": "open", "motion": "detecting motion", "moisture": "wet",
                  "smoke": "detecting smoke", "gas": "detecting gas", "lock": "unlocked", "battery": "low"}.get(a.get("device_class"), "on")
            off = {"open": "closed", "wet": "dry", "unlocked": "locked", "low": "fine"}.get(on, "clear" if "detecting" in on else "off")
            v = on if s["s"] == "on" else off if s["s"] == "off" else v
        elif a.get("unit_of_measurement"):
            v += " " + a["unit_of_measurement"] if a["unit_of_measurement"] not in ("%", "°C", "°F") else a["unit_of_measurement"]
        return v

    def items(self, sensors: bool = False) -> list[str]:
        return [e for e in self.states if e not in self.hidden and (sensors or e.split(".")[0] not in SENSORS)]

    def match(self, what: str, domains: tuple | None = None, sensors: bool = False) -> list[str]:
        """The things a phrase names: one thing, or a group in a room. Empty when it is not clear."""
        w = words(what)
        if not w:
            return []
        pool = [e for e in self.items(sensors) if domains is None or e.split(".")[0] in domains]
        exact = [e for e in pool if words(self.name(e)) == w]
        if exact:
            return exact[:1] if len({e.split(".")[0] for e in exact}) == 1 or domains else exact[:1]
        many = "all" in w or "every" in w or "everything" in w
        rest = [x for x in w if x not in ("all", "every", "everything", "in", "room") or x == "room" and len(w) == 1]
        room = next((aid for aid, n in sorted(self.areas.items(), key=lambda t: -len(t[1])) if (r := [x for x in words(n) if x != "room"]) and all(x in rest for x in r)), None)
        if room:
            left = [x for x in rest if x not in words(self.areas[room])]
            kind = next((KINDS[x] for x in left if x in KINDS), None)
            here = [e for e in pool if self.where.get(e) == room]
            if kind and len(left) == 1 or many and not left:
                return [e for e in here if e.split(".")[0] in ((kind,) if kind else GROUP)]
            if left:                                          # "bedroom lamp": the lamp that is in the bedroom
                hit = [e for e in here if all(x in words(self.name(e)) for x in left)]
                if len(hit) == 1:
                    return hit
        if many:
            kind = next((KINDS[x] for x in rest if x in KINDS), None)
            return [e for e in pool if e.split(".")[0] in ((kind,) if kind else GROUP)] if kind and len(rest) == 1 or not rest else []
        hit = [e for e in pool if all(x in words(self.name(e)) for x in rest)] if rest else []
        return hit if len(hit) == 1 else []

    # ── doing ──
    async def call(self, eid: str, service: str, data: dict | None = None) -> dict:
        """One checked command; waits up to 3 s for Home Assistant to report the new state."""
        if no := refused(eid, service, (self.states.get(eid) or {}).get("a"), data):
            raise ValueError(no)
        _, path, body = devices.ha_service_call(eid, service, data or {})
        domain, body = path.split("/")[3], {k: v for k, v in body.items() if k != "entity_id"}
        before, t0 = self.changes, time.perf_counter()
        def face() -> str:
            return json.dumps([(self.states.get(eid) or {}).get(k) for k in ("s", "a")], sort_keys=True, default=str)
        old = face()
        already = not body and (self.states.get(eid) or {}).get("s") == AFTER.get(service)       # nothing will change: don't wait for it
        await self.ask("call_service", domain=domain, service=service, service_data=body, target={"entity_id": eid})
        seen = False
        while time.perf_counter() - t0 < (0.3 if already else 3) and not seen:
            await asyncio.sleep(0.03)
            seen = self.changes != before and face() != old
        ms = round((time.perf_counter() - t0) * 1000)
        if seen:
            self.ms.append(ms)
        return {"ok": True, "entity_id": eid, "name": self.name(eid), "state": (self.states.get(eid) or {}).get("s"), "confirmed": seen, "already": already and not seen, "ms": ms}


_LEAD = r"^(?:(?:hey|ok|okay|please|jarvis|can you|could you|would you|will you)[\s,]+)*"
_SET = re.compile(_LEAD + r"(?:set|dim|brighten|turn (?:up|down)|put|change)\s+(.+?)\s+(?:to|at)\s+(\d{1,3})\s*(%|percent|degrees?|°\s*c?)?\W*$", re.I)
_SW = re.compile(_LEAD + r"(?:turn|switch|put)\s+(on|off)\s+(.+?)\W*$|" + _LEAD + r"(?:turn|switch|put)\s+(.+?)\s+(on|off)\W*$", re.I)
_VERB = re.compile(_LEAD + r"(unlock|lock|open|close|shut|stop|activate|run|start|toggle|pause|play)\s+(.+?)(?:\s+(?:scene|script|automation))?\W*$", re.I)
_IS = re.compile(_LEAD + r"(?:is|are)\s+(.+?)\s+(?:on|off|open|closed|locked|unlocked|running|playing)\W*$", re.I)
_WHAT = re.compile(_LEAD + r"(?:what(?:'s| is)|how (?:warm|cold|hot|humid) is(?: it in)?|tell me)\s+(.+?)\W*$", re.I)
_WHICH = re.compile(_LEAD + r"(?:which|what)\s+(\w+)\s+are\s+(?:still\s+)?(on|off|open|closed|locked|unlocked)\W*$", re.I)


def understand(home: Home, text: str) -> dict | None:
    """{"calls": [(entity, service, data)]} or {"answer": …} or None when this is not about the home."""
    t = re.sub(r"\s+", " ", text or "").strip()
    m = _WHICH.match(t)
    if m and KINDS.get(m[1].lower()):
        d, want = KINDS[m[1].lower()], m[2].lower()
        hit = [e for e in home.items() if e.split(".")[0] == d and home.states[e]["s"] == {"open": "open", "closed": "closed"}.get(want, want)]
        return {"answer": f"{len(hit)} of them: " + ", ".join(home.name(e) for e in hit[:8]) + "." if hit else f"None of the {m[1].lower()} are {want}."}
    m = _SET.match(t)
    if m:
        hit, n, unit = home.match(m[1], ("light", "climate", "fan", "media_player", "humidifier")), int(m[2]), (m[3] or "").lower()
        calls = []
        for e in hit:
            d = e.split(".")[0]
            if d == "climate" and not unit.startswith(("%", "p")):
                calls.append((e, "set_temperature", {"temperature": n}))
            elif d == "light":
                calls.append((e, "turn_on", {"brightness_pct": n}) if n else (e, "turn_off", {}))
            elif d == "fan":
                calls.append((e, "set_percentage", {"percentage": n}))
            elif d == "media_player":
                calls.append((e, "volume_set", {"volume_level": n / 100}))
        return {"calls": calls} if calls else None
    m = _SW.match(t)
    if m:
        on, what = (m[1], m[2]) if m[1] else (m[4], m[3])
        hit = home.match(what, tuple(devices.HA_DOMAINS - {"cover", "lock", "button", "scene", "valve"}))
        return {"calls": [(e, "turn_" + on.lower(), {}) for e in hit]} if hit else None
    m = _VERB.match(t)
    if m:
        v, what = m[1].lower(), m[2]
        for doms, sv in {"unlock": [(("lock",), "unlock")], "lock": [(("lock",), "lock")], "toggle": [(("light", "switch", "fan"), "toggle")],
                         "open": [(("cover",), "open_cover"), (("valve",), "open_valve")], "stop": [(("cover",), "stop_cover")],
                         "close": [(("cover",), "close_cover"), (("valve",), "close_valve")], "shut": [(("cover",), "close_cover")],
                         "pause": [(("media_player",), "media_pause")], "play": [(("media_player",), "media_play")],
                         "start": [(("scene", "script"), "turn_on"), (("vacuum",), "start")]}.get(v, [(("scene", "script"), "turn_on"), (("automation",), "trigger")]):
            hit = home.match(re.sub(r"\s+(?:scene|script|automation)$", "", what, flags=re.I), doms)
            if hit:
                return {"calls": [(e, sv, {}) for e in hit]}
        return None
    m = _IS.match(t)
    if m:
        hit = home.match(m[1], sensors=True)
        return {"answer": ". ".join(home.say(e) for e in hit[:4]) + "."} if hit else None
    m = _WHAT.match(t)
    if m:
        what = m[1]
        hit = home.match(what, sensors=True)
        if not hit and re.search(r"\b(temperature|humidity|warm|cold|hot|humid)\b", t, re.I):
            kind = "humidity" if re.search(r"humid", t, re.I) else "temperature"
            where = [x for x in words(re.sub(r"\b(temperature|humidity|in|inside|it)\b", " ", what, flags=re.I)) if x != "room"]
            hit = [e for e in home.items(True) if home.states[e]["a"].get("device_class") == kind and where
                   and all(x in words(home.room(e)) + words(home.name(e)) for x in where)][:2]
        return {"answer": ". ".join(home.say(e) for e in hit[:3]) + "."} if hit else None
    return None


HOMES: dict[str, tuple[Home, asyncio.Task]] = {}


def first() -> Home | None:
    return next((h for h, _ in HOMES.values() if h.connected), None)


async def do(home: Home, calls: list) -> str:
    """Run the calls together and report what Home Assistant says is true now."""
    res = await asyncio.gather(*(home.call(*c) for c in calls), return_exceptions=True)
    good = [r for r in res if isinstance(r, dict)]
    bad = [r for r in res if not isinstance(r, dict)]
    if not good:
        return str(bad[0]) if str(bad[0]).startswith("By its name, ") else f"Home Assistant refused: {bad[0]}."
    sure = [r for r in good if r["confirmed"] or r["already"]]
    out = home.say(good[0]["entity_id"], "already " if good[0]["already"] else "") + "." if len(good) == 1 else f"Done, {len(good)} things."
    if len(sure) < len(good) and calls[0][1] not in ("trigger", "press") and not calls[0][0].startswith(("scene.", "script.")):
        out += " Nothing has changed yet, so it may already have been that way." if not sure else f" {len(good) - len(sure)} did not change."
    return out + (f" {len(bad)} refused." if bad else "")


def describe(home: Home, calls: list) -> str:
    v = calls[0][1].replace("_cover", "").replace("_valve", "").replace("turn_on", "run" if calls[0][0].startswith(("script", "scene")) else "turn on").replace("_", " ")
    return f"{v} " + " and ".join(home.name(c[0]) for c in calls[:4])


async def intent(state: dict, text: str, low: str) -> dict | None:
    """The fast path (intents.py): a sentence about the home, answered without any AI."""
    home = first()
    if home is None:
        return None
    u = understand(home, text)
    if u is None:
        return None
    if "answer" in u:
        return {"say": u["answer"]}
    if (state.get("rbac") or {}).get("role") != "commander":
        return {"say": "Only the commander can control the home."}
    no = {e: r for e, s, x in u["calls"] if (r := refused(e, s, home.states.get(e, {}).get("a"), x))}
    calls = [c for c in u["calls"] if c[0] not in no]
    if not calls:
        return {"say": next(iter(no.values()))}
    left = " " + " ".join(no.values()) if no else ""
    why = next((r for e, s, _ in calls if (r := risky(e, s, home.states.get(e, {}).get("a")))), None)
    if why:
        import autopilot
        import secrets
        d = describe(home, calls)
        if autopilot.skips(state, "home", d, "voice"):       # AUTOPILOT with PAY & UNLOCK
            return {"say": await do(home, calls) + left}
        state["talk_pending"] = {"id": secrets.token_hex(4), "name": "home_control", "args": {"calls": [list(c) for c in calls]}, "desc": d, "why": why,
                                 "ts": time.time(), "agent": "jarvis", "host": True, "source": "voice", "plain": True}
        if state.get("hub"):
            await state["hub"].broadcast({"type": "talk", "event": "ask", "desc": d, "why": why})
        return {"say": f"Shall I {d}? Say yes or no.{left}"}
    return {"say": await do(home, calls) + left}


# ── feature module ───────────────────────────────────────────────────────────
class Do(BaseModel):
    entity_id: str
    service: str
    data: dict = {}
    sure: bool = False
    home: str = ""


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/home")
    async def ho_state():
        out = []
        for h, _ in list(HOMES.values()):
            rooms: dict[str, list] = {}
            for e in h.items():
                s = h.states[e]
                rooms.setdefault(h.room(e) or "Other", []).append({"id": e, "name": h.name(e), "state": s["s"], "on": s["s"] in ON, "kind": e.split(".")[0],
                                                                    "level": round(s["a"]["brightness"] / 2.55) if s["a"].get("brightness") else s["a"].get("percentage"),
                                                                    "ask": bool(risky(e, "toggle", s["a"]))})
            for v in rooms.values():
                v.sort(key=lambda x: (x["kind"], x["name"]))
            out.append({"id": h.dev["id"], "name": h.dev.get("name") or "Home Assistant", "connected": h.connected, "error": h.error, "version": h.version,
                        "things": len(h.items()), "sensors": len(h.items(True)) - len(h.items()), "changes": h.changes,
                        "ms": sorted(h.ms)[len(h.ms) // 2] if h.ms else None, "rooms": [{"name": k, "items": v[:60]} for k, v in sorted(rooms.items(), key=lambda t: (t[0] == "Other", t[0]))]})
        return {"ok": True, "homes": out}

    @r.post("/api/home/control")
    async def ho_do(d: Do):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander role required"}, status_code=403)
        h = HOMES[d.home][0] if d.home in HOMES else first()
        if h is None or not h.connected or d.entity_id not in h.states:
            return JSONResponse({"ok": False, "error": "Home Assistant is not connected, or it does not know that device"}, status_code=409)
        s = h.states[d.entity_id]
        if d.service == "toggle" and s["s"] in ON and _behind(d.entity_id, s["a"]):          # the switch on the page: off is always allowed, and it must never come out as "on"
            d.service = "turn_off"
        if no := refused(d.entity_id, d.service, s["a"], d.data):
            return JSONResponse({"ok": False, "error": no}, status_code=409)
        why = risky(d.entity_id, d.service, s["a"])
        if why and not d.sure:
            return JSONResponse({"ok": False, "ask": True, "error": why, "question": f"Really {describe(h, [(d.entity_id, d.service)])}?"}, status_code=409)
        try:
            out = await h.call(d.entity_id, d.service, d.data)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)[:200] or type(e).__name__}, status_code=422)
        await ctx["audit"]("home.control", f"{d.entity_id} {d.service}")
        return {**out, "say": h.say(d.entity_id)}

    return r


def tools() -> list:
    from agentos_tools import Tool
    st = {"type": "string", "maxLength": 200}

    def ok():
        return first() is not None, "Home Assistant is not connected (DEVICES > ADD > Home Assistant)"

    async def look(a, t):
        h = first()
        q = a.get("about") or ""
        hit = h.match(q, sensors=True) if q else []
        want = [e for e in h.items(True) if set(words(q)) & set(words(h.name(e)) + words(h.room(e)))] if q and not hit else hit or h.items(True)
        return {"home": [{"name": h.name(e), "room": h.room(e), "state": h.value(e), "kind": e.split(".")[0]} for e in want[:60]], "shown": min(60, len(want)), "of": len(want)}

    async def act(a, t):
        h = first()
        if h is None:
            return {"error": "Home Assistant is not connected"}
        calls = [tuple(c) for c in a.get("calls") or []]
        if not calls:
            u = understand(h, a.get("sentence") or "")
            if not u or "calls" not in u:
                return {"error": "not clear which device: call home_state for the exact names, then say it as 'turn off <name>' or 'set <name> to 40%'"}
            calls = u["calls"]
        if any(risky(e, s, h.states.get(e, {}).get("a")) for e, s, _ in calls) and not t.approved:
            return {"error": "this needs the operator's yes"}
        return {"result": await do(h, calls)}

    def tier(a):
        h = first()
        calls = a.get("calls") or ((understand(h, a.get("sentence") or "") or {}).get("calls") if h else None) or []
        return "destructive" if not calls or any(risky(c[0], c[1], h.states.get(c[0], {}).get("a") if h else None) for c in calls) else "action"
    return [Tool("home_state", "Rooms and devices of the operator's home with their live state (lights, locks, doors, temperature…).",
                 {"type": "object", "properties": {"about": st}, "required": []}, "read", look, available=ok),
            Tool("home_control", "Control the home with one plain sentence, using a device or room name from home_state: 'turn off the kitchen lights', "
                 "'set the lamp to 40%', 'lock the back door'.", {"type": "object", "properties": {"sentence": st, "calls": {"type": "array"}}, "required": []},
                 "action", act, tier_fn=tier, available=ok)]


async def start(ctx) -> None:
    st = ctx["state"]
    reg = getattr(st.get("agentos"), "tools", None)
    if reg is not None:
        for t in tools():
            reg.register(t)
    try:
        while True:                                           # follow what the owner adds, edits or removes in DEVICES
            want = {i: d for i, d in list(devices._devices.items()) if d["kind"] == "homeassistant" and d.get("enabled", True)}
            for i in [i for i, (h, _) in HOMES.items() if i not in want or (h.dev.get("url"), h.dev.get("token")) != (want[i].get("url"), want[i].get("token"))]:
                HOMES.pop(i)[1].cancel()
            for i, d in want.items():
                if i not in HOMES:
                    h = Home(dict(d), st.get("hub"))
                    HOMES[i] = (h, asyncio.create_task(h.run()))
            await asyncio.sleep(2)
    finally:
        for _, t in HOMES.values():
            t.cancel()
        HOMES.clear()
