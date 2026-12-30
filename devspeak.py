"""ORDERS TO A NAMED DEVICE (v10.9): "mute the living room TV", "volume of the bedroom TV to 30", "brightness 40", "print a test page".
A sentence counts only when it names a device that is connected (or the only one of its kind) and something that this device offers now. Otherwise it stays a question for the agents.
Nothing is done here while a sentence is read: understand() says what is meant, act() does it, by the same way as the button on the page."""

from __future__ import annotations

import re
import secrets
import time

SCREENS = {"dlna", "cast", "samsungmdc", "samsungtv", "webostv", "bravia", "androidtv"}
TVS = {"samsungtv", "webostv", "bravia", "androidtv"}
SIGNS, SPEAKERS = {"samsungmdc"}, {"cast", "dlna"}
TYPES = [(re.compile(r"^(?:tvs?|televisions?|telly|smart tv|big screen)$"), TVS), (re.compile(r"^speakers?$"), SPEAKERS), (re.compile(r"^(?:printer|copier)$"), {"printer"}),
         (re.compile(r"^(?:signage|display|big display|office screen)$"), SIGNS), (re.compile(r"^(?:chromecast|cast)$"), {"cast"}),
         (re.compile(r"^(?:screen|monitor|laptop screen|computer screen)$"), {"pc"})]
SMALL = {"the", "my", "a", "our", "your", "this", "please", "on", "of", "in"}


def _w(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", str(s or "").lower().replace("'s", "")) if w not in SMALL]


def _of_type(word: str, devs: list[dict]) -> list[dict] | None:
    """The devices of the type that a word names ("the tv"). None: it is no word for a type."""
    for p, kinds in TYPES:
        if p.match(word):
            its = [d for d in devs if d["kind"] in kinds]
            got = [d for d in its if d.get("controls")] or its      # one that does not answer now is still the one that is meant: its reason is the answer
            if kinds is SPEAKERS:
                got = [d for d in got if ((d.get("status") or {}).get("state") or {}).get("screen") is not True] or got
            if not got and kinds is SIGNS:
                got = [d for d in devs if d["kind"] == "dlna" and d.get("controls")]
            if not got and kinds is TVS:      # no real television: a player with a picture counts
                got = [d for d in devs if d["kind"] in SCREENS and d.get("controls") and ((d.get("status") or {}).get("state") or {}).get("screen") is not False]
            return got
    return None


def which(said: str, devs: list[dict]) -> tuple[dict | None, list[dict]]:
    """The device a person means: (the one, []) or (None, several to choose from)."""
    q = _w(said)
    if not q:
        return None, []
    full = [d for d in devs if _w(d["name"]) == q or _w(f"{d.get('room', '')} {d['name']}") == q]
    if len(full) == 1:
        return full[0], []
    named = lambda ws: [d for d in devs if set(ws) <= set(_w(d["name"]) + _w(d.get("room")))]      # noqa: E731
    kind = _of_type(" ".join(q), devs)
    part = full or named(q)
    if not full and kind is not None and not (part and all(d["kind"] == "pc" for d in part)):      # "screen" is the built-in one by its name
        part += [d for d in kind if d not in part]
    if not part and kind is None:                                   # what the maker calls it ("the bravia") counts only when the word is no word for a type
        part = len(q) > 1 and _of_type(q[-1], named(q[:-1])) or [d for d in devs if set(q) <= set(_w(d["name"]) + _w(d.get("room")) + _w(d.get("label")))]
    if part and all(d["kind"] == "pc" for d in part):
        part = [d for d in part if any(c["key"] == "brightness" for c in d["controls"])] or part
    return (part[0], []) if len(part) == 1 else (None, part[:4])


def _c(d: dict, *keys, type_: str = "") -> dict | None:
    for k in keys:
        for c in d.get("controls") or []:
            if (c["key"] == k or c["key"].split(":")[0] == k) and (not type_ or c["type"] == type_):
                return c
    return None


def _num(c: dict, n: float, percent: bool) -> float:
    lo, hi = c.get("min", 0), c.get("max", 100)
    return round(lo + (hi - lo) * min(n, 100) / 100) if percent or n > hi else n


def _step(c: dict, up: bool) -> float | None:
    if not isinstance(c.get("value"), (int, float)):
        return None
    lo, hi = c.get("min", 0), c.get("max", 100)
    return max(lo, min(hi, c["value"] + (1 if up else -1) * max(1, round((hi - lo) / 10))))


D = r"(?:the |my |our )?(?P<d>[\w' .-]{1,60}?)"
END = r"(?: please| now)?[ .!]*$"
LEAD = r"^(?:(?:please|jarvis|bucs|sidekick|hey|can you|could you|will you)[ ,]+)*"
RULES = [("power", re.compile(LEAD + rf"(?:turn|switch|power) (?P<v>on|off) {D}{END}")), ("power", re.compile(LEAD + rf"(?:turn|switch|power) {D} (?P<v>on|off){END}")),
         ("mute", re.compile(LEAD + rf"(?P<v>mute|unmute) {D}{END}")),
         ("volume", re.compile(LEAD + rf"(?:set |turn |put )?(?:the )?(?:volume|sound) (?:of|on|for|in) {D} (?:to|at) (?P<n>\d{{1,3}})(?P<p> ?%| percent)?{END}")),
         ("volume", re.compile(LEAD + rf"(?:set |turn |put )?{D}(?:'s)? volume (?:to |at )?(?P<n>\d{{1,3}})(?P<p> ?%| percent)?{END}")),
         ("volume", re.compile(LEAD + rf"(?:set |turn |put )?(?:the |my )?(?:pc |computer |laptop |system )?volume (?:to |at )?(?P<n>\d{{1,3}})(?P<p> ?%| percent)?{END}")),
         ("volstep", re.compile(LEAD + rf"(?:turn )?(?:the )?volume (?P<v>up|down) (?:on|of) {D}{END}")), ("volstep", re.compile(LEAD + rf"turn (?P<v>up|down) {D}{END}")),
         ("volstep", re.compile(LEAD + rf"turn {D} (?P<v>up|down){END}")),
         ("bright", re.compile(LEAD + rf"(?:set |turn |put )?(?:the )?brightness(?: of {D})? (?:to |at )?(?P<n>\d{{1,3}})(?P<p> ?%| percent)?{END}")),
         ("bright", re.compile(LEAD + rf"(?:set |turn )?{D}(?:'s)? brightness (?:to |at )?(?P<n>\d{{1,3}})(?P<p> ?%| percent)?{END}")),
         ("brightstep", re.compile(LEAD + rf"(?:turn )?(?:the )?brightness (?P<v>up|down)(?: (?:on|of) {D})?{END}")),
         ("dim", re.compile(LEAD + rf"(?P<v>dim|brighten) {D}{END}")),
         ("test", re.compile(LEAD + rf"print (?:a |the )?test ?page(?: (?:on|with) {D})?{END}")),
         ("print", re.compile(LEAD + r"print (?:this|the text|the following|out)?:? ?[\"“](?P<t>.{1,2000})[\"”]" + rf"(?: (?:on|with) {D})?{END}", re.S | re.I)),
         ("print", re.compile(LEAD + r"print (?:this|the text|the following|out): ?(?P<t>.{1,2000})$", re.S | re.I)),
         ("show", re.compile(LEAD + rf"(?:show|play|open|put|cast|send) (?P<t>https?://\S{{4,1500}}) (?:on|to) {D}{END}", re.I)),
         ("input", re.compile(LEAD + rf"(?:switch|change|set|put) (?:the )?input (?:of|on) {D} to (?P<t>[\w .+-]{{1,40}}?){END}")),
         ("input", re.compile(LEAD + rf"(?:switch|change|set|put) {D} (?:to|on|input to) (?P<t>[\w .+-]{{1,40}}?){END}")),
         ("app", re.compile(LEAD + rf"(?:open|start|launch|show|play) (?P<t>[\w .+-]{{2,40}}?) on {D}{END}")),
         ("key", re.compile(LEAD + rf"(?:press )?(?P<t>home|back|ok|enter|left|right|up|down|menu) on {D}{END}")),
         ("play", re.compile(LEAD + rf"(?P<v>pause|resume|play|stop) {D}{END}"))]


def understand(text: str, devs: list[dict]) -> dict | None:
    """→ {"d", "key", "value"} | {"say"} | None. `devs` as /api/devices gives them, the ones of this PC included."""
    q = re.sub(r"\s+", " ", (text or "").replace("’", "'")).strip()
    low = q.lower()
    for what, p in RULES:
        m = p.match(q if what in ("print", "show") else low) or (p.match(low) if what == "show" else None)
        if not m:
            continue
        g = m.groupdict()
        if what == "volume" and "d" not in g:                      # "volume 30" is this PC
            d = next((x for x in devs if x["kind"] == "pc" and _c(x, "volume", type_="slider")), None)
            if d is None:
                continue
            return _meant(what, g, d)
        name = g.get("d") or {"bright": "screen", "brightstep": "screen", "test": "printer", "print": "printer"}.get(what, "")
        if what in ("bright", "brightstep", "dim") and _w(name) in ([], ["screen"], ["monitor"], ["display"]):
            name = "screen"
        pool = devs
        if name == "screen" and what in ("bright", "brightstep", "dim"):
            can = [x for x in devs if _c(x, "brightness", type_="slider")]
            pool = [x for x in can if x["kind"] == "pc"] or can or devs
        d, many = which(name, pool)
        if d is None:
            if len(many) > 1 and what not in ("power", "play", "app", "input"):
                same = [x["name"] for x in many]
                names = [f"{x['name']} in {x['room']}" if same.count(x["name"]) > 1 and x.get("room") else x["name"] for x in many]
                return {"say": "Which one: " + ", ".join(names[:-1]) + f" or {names[-1]}?"}
            continue
        r = _meant(what, g, d)
        if r is not None:
            return r
    return None


def _off(d: dict) -> str:
    p = _c(d, "power", type_="toggle")
    return ", because it is off" if p and p.get("value") is False else ""


def _meant(what: str, g: dict, d: dict) -> dict | None:
    out = lambda c, v=None: {"d": d, "key": c["key"], "value": v}      # noqa: E731
    no = lambda t: {"say": f"{d['name']} {t}"}                         # noqa: E731
    if not d.get("controls"):
        s = (d.get("status") or {}).get("detail") or "does not answer now"
        return {"say": f"{d['name']}: {s}."} if d["kind"] in SCREENS | {"printer"} else None
    if what == "power":
        on = g["v"] == "on"
        c = _c(d, "power_on" if on else "power_off", type_="button") or (_c(d, "wake") if on else None)
        if c:
            return out(c)
        c = _c(d, "power", "switch", type_="toggle") or next((c for c in d["controls"] if c.get("group") == "power" and c["type"] == "toggle"), None)
        if c and (c["key"] in ("power", "switch") or sum(x.get("group") == "power" and x["type"] == "toggle" for x in d["controls"]) == 1):
            return out(c, on)
        if _c(d, "power_off" if on else "power_on", type_="button"):      # LG and Sony offer only the other direction
            st = d.get("status") or {}
            return no(f"is already {g['v']}.") if st.get("online") else {"say": f"{d['name']}: {st.get('detail') or 'does not answer now.'}"}
        c = _c(d, g["v"], type_="button") or (None if on else next((c for c in d["controls"] if c["key"].startswith("off:")), None)) or _c(d, "key_power")
        return out(c) if c else no(f"can't be switched {g['v']} from here.") if d["kind"] in SCREENS else None
    if what == "mute":
        c = _c(d, "mute")
        return (out(c, g["v"] == "mute") if c["type"] == "toggle" else out(c)) if c else no("has no mute that BUCS can reach.") if d["kind"] in SCREENS else None
    if what in ("volume", "bright"):
        c = _c(d, "volume" if what == "volume" else "brightness", type_="slider")
        return out(c, _num(c, int(g["n"]), bool(g.get("p")))) if c else no(f"does not offer its {'volume' if what == 'volume' else 'brightness'} now{_off(d)}.")
    if what in ("volstep", "brightstep", "dim"):
        up = g["v"] in ("up", "brighten")
        c = _c(d, "volume" if what == "volstep" else "brightness", type_="slider")
        v = _step(c, up) if c else None
        if v is not None:
            return {**out(c, v), "step": True}
        c = _c(d, "volume_up" if up else "volume_down") if what == "volstep" else None
        return out(c) if c else None if what == "dim" and d["kind"] != "pc" else no(f"does not offer that now{_off(d)}.")
    if what in ("test", "print"):
        c = _c(d, "print_test" if what == "test" else "print_text")
        return (out(c, g["t"].strip()) if what == "print" else out(c)) if c else no("can't print that from here.") if d["kind"] == "printer" else None
    if what == "show":
        c = _c(d, "link", "open_url", "show", "url")
        return out(c, {"url": g["t"]} if c["type"] == "media" else g["t"]) if c else no("can't show an address.")
    if what in ("input", "app"):
        want = [w for w in _w(g["t"]) if w not in ("it", "that", "these", "those", "me", "us", "them", "something", "anything")]
        if not want:
            return None
        for c in d["controls"]:
            if c["type"] == "choice" and c["key"] in ("input", "source", "app", "apps", "launch", "open"):
                hit = [o for o in c.get("options") or [] if _w(o[1]) == want] or [o for o in c.get("options") or [] if set(want) <= set(_w(o[1])) or "".join(want) == "".join(_w(o[1]))]
                if len(hit) == 1:
                    return out(c, hit[0][0])
        return None
    if what == "key":
        k = {"enter": "ok"}.get(g["t"], g["t"])
        c = _c(d, "key_" + k, k) or next((c for c in d["controls"] if c["key"] == "key:" + k), None)
        return out(c) if c else None
    if what == "play":
        c = _c(d, *{"pause": ("pause", "play_pause"), "stop": ("stop",)}.get(g["v"], ("play", "play_pause")))
        return out(c) if c else None
    return None


def sentences(m: dict, devs: list[dict] | None = None) -> list[dict]:
    """The two things one reaches for first, as sentences: so they are on the phone too, also in an app that is already installed. Each one is only offered when it would be understood."""
    d = {"id": m.get("dev"), "name": m["name"], "kind": "pc" if m["kind"] == "screen" else "device", "controls": m.get("controls") or []}
    d = next((x for x in devs or [] if x["id"] == d["id"]), d)
    twin = sum(_w(x["name"]) == _w(d["name"]) for x in devs or []) > 1
    n, p, mute = " ".join((_w(d.get("room")) if twin else []) + _w(m["name"])), _c(d, "power", "switch", type_="toggle"), _c(d, "mute", type_="toggle")
    p = p or next((c for c in d["controls"] if c.get("group") == "power" and c["type"] == "toggle"), None)
    out = []
    if p:
        out.append(("SWITCH IT OFF" if p.get("value") else "SWITCH IT ON", f"turn {'off' if p.get('value') else 'on'} {n}"))
    elif _c(d, "power_off", type_="button"):
        out.append(("SWITCH IT OFF", f"turn off {n}"))
    if mute and d["kind"] != "pc":
        out.append(("SOUND ON" if mute.get("value") else "MUTE IT", f"{'unmute' if mute.get('value') else 'mute'} {n}"))
    if _c(d, "print_test"):
        out.append(("TEST PAGE", f"print a test page on {n}"))
    good = []
    for label, say in out[:2]:
        u = understand(say, devs or [d])
        if u and "key" in u and u["d"]["id"] == d["id"]:
            good.append({"label": label, "say": say})
    return good


def all_devices() -> list[dict]:
    import devices
    return [devices.public(d) for d in list(devices._devices.values())] + devices.pc_public()


async def intent(state: dict, text: str) -> dict | None:
    import devices
    if len(text) > 2200 or not re.search(r"\b(?:turn|switch|power|mute|unmute|volume|sound|brightness|dim|brighten|print|show|play|open|put|cast|send|change|set|start|launch|press|pause|resume|stop|home|back|ok|enter|left|right|up|down|menu)\b", text, re.I):
        return None
    q = re.sub(r"\s+", " ", text.replace("’", "'")).strip()
    if not any(p.match(q) or p.match(q.lower()) for _, p in RULES):                                    # "open notepad" does not wait for the monitors
        return None
    if not devices._pc["items"]:
        await devices.pc()
    look = lambda: understand(text, all_devices())      # noqa: E731
    u = look()
    if u and u.get("step"):                                                                            # louder than now, not than a minute ago
        await (devices.pc(force=True) if u["d"]["kind"] == "pc" else devices.refresh(u["d"]["id"]))
        u = look()
    elif u and "d" in u and u["d"]["kind"] == "pc":
        await devices.pc()
        u = look()
    if u is None:
        return None
    if "say" in u:
        return {"say": u["say"]}
    if (state.get("rbac") or {}).get("role") != "commander":
        return {"say": "Only the commander can control devices."}
    d = devices.get(u["d"]["id"])
    res = await devices.press(d, u["key"], u["value"])
    if res.get("ask"):
        a, p = devices.words_of(u["key"], u["value"])
        import autopilot
        if autopilot.skips(state, "home", res["what"], "voice"):
            res = await devices.press(d, u["key"], u["value"], yes=True)
        else:
            state["talk_pending"] = {"id": secrets.token_hex(4), "name": "device_control", "args": {"device_id": d["id"], "action": a, "params": p}, "desc": res["what"], "why": res["why"],
                                     "ts": time.time(), "agent": "stark", "host": True, "source": "voice", "plain": True}
            if state.get("hub"):
                await state["hub"].broadcast({"type": "talk", "event": "ask", "desc": res["what"], "why": res["why"]})
            return {"say": f"{res['what'][:1].upper()}{res['what'][1:]}? I ask because {res['why']}. Say yes or no."}
    if d["kind"] == "pc":
        await devices.pc(force=True)
    elif d["id"] in devices._devices:
        await devices.refresh(d["id"])
    if state.get("hub"):
        await state["hub"].broadcast({"type": "devices"})
    return {"say": res.get("say") or ("Sent. This device does not confirm it." if res.get("sure") is False else "Done.") if res.get("ok") else res.get("error") or f"{d['name']} did not do it."}
