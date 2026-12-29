"""NATIVE ACTIONS (v10.3) · small spoken orders, carried out at once and without an AI model.

"Close it", "go back", "open it again", "turn the camera off", "refresh the news", "press SCAN in the network section". BUCS remembers what it
opened last, so "it" has a meaning. Only a sentence that is such an order as a whole is taken: "close the deal with Priya" stays a question.

What an order may do:
  * the dashboard's own sections and buttons, in the page (static/agentlink.js), in a few milliseconds;
  * windows of programs: closed the polite way, as with the X in the corner, so a program still asks about unsaved work. A window that BUCS did
    not open itself is closed only after a yes;
  * a button that deletes, sends, pays or resets needs a yes first. A button that gives an approval is never pressed here: that is the operator's.
"""

from __future__ import annotations

import re
import time

import frontwin
import win_actions

KEEP_S, ASK_S = 900, 25                                       # how long "it" is remembered, and how long a yes is waited for
IT = r"(?:it|that|this|that one|this one|the (?:last one|window|app|section|panel|page|thing))"
_TAIL = r"(?:\s+(?:now|please|for me|then|again|(?:on|from|in) (?:the |my )?(?:screen|dashboard|page)))*"
_CLOSE = re.compile(rf"(?:just )?(close|hide|dismiss|shut|exit|quit|collapse|minimi[sz]e|put away|get rid of|take away)(?: down)? (?P<what>.+?){_TAIL}")
_CAM = re.compile(rf"(?:(?:turn|switch) (?P<a>on|off) (?:the |my )?(?:camera|webcam)|(?:turn|switch) (?:the |my )?(?:camera|webcam) (?P<b>on|off)|(?P<c>open|start|show|close|stop|hide) (?:the |my |operator )*(?:camera|webcam)){_TAIL}")
_PRESS = re.compile(rf"(?:press|click|tap|push|hit)(?: on)?(?: the)? (?P<label>.+?)(?: button)?(?: (?:in|on|of) (?:the )?(?P<where>[^,]+?)(?: section| panel)?)?{_TAIL}")
_KEYS = re.compile(r"(?:enter|return|tab|esc(?:ape)?|space(?: ?bar)?|backspace|home|end|up|down|left|right|page (?:up|down)|f\d+|ctrl|control|alt|shift|win(?:dows)?|cmd|command|key)\b.*")
_REFRESH = re.compile(rf"(?:refresh|reload|update) (?P<what>.+?){_TAIL}")
_ONLY_YOU = re.compile(r"\b(?:approve|allow|authori[sz]e|grant|accept|agree|sign)\b")
_WEIGHTY = re.compile(r"\b(?:delete|remove|erase|clear|reset|wipe|send|pay|buy|purchase|publish|post|ship|deploy|install|uninstall|restart|reboot|shut ?down|log ?out|sign ?out|"
                      r"disconnect|revoke|unlink|call|dial|emergency|transfer|rotate)\b")
_MONEY = re.compile(r"\b(?:pay|buy|purchase|transfer|call|dial|emergency)\b")
YES = re.compile(r"(?:yes|yeah|yep|yes please|sure|do it|go ahead|ok(?:ay)?|confirm)(?: (?:close|do) it)?")
NO = re.compile(r"(?:no|nope|don'?t|leave it|no thanks|not now)(?: .{0,20})?")
_THANKS = re.compile(r"(?:thanks|thank you|great|perfect|nice|good job|well done)(?: (?:so much|a lot|very much|jarvis|bucs|sir|for that))*")


def _r(say, **kw) -> dict:
    return {"say": say, "agent": None, **kw}


def _ui(action: str, **kw) -> list[dict]:
    return [{"type": "ui", "action": action, **kw}]


# ── what "it" is ──
def note(ctx: dict, action: dict | None, text: str = "") -> None:
    """Called for every order that was carried out: remember what is open now."""
    a, kind = action or {}, (action or {}).get("name", "")
    if a.get("ok") is False:
        return
    kinds = {"dashboard.open": "section", "dashboard.fullscreen": "section", "win.open_app": "program", "win.switch": "program", "win.open_folder": "program", "browser.open": "site",
             "camera.on": "camera"}
    if kind in kinds and a.get("target") not in (None, "off"):
        name = str(a["target"])
        ctx["last_open"] = {"kind": kinds[kind], "name": name, "mine": kind != "win.switch", "t": time.time()}
        if kinds[kind] == "program" and kind != "win.switch":
            ctx.setdefault("opened", {})[_plain(name)] = time.time()
    elif kind.startswith("native.close"):
        ctx["last_closed"], ctx["last_open"] = ctx.get("last_open") or a.get("was"), None


def _last(ctx: dict, key: str = "last_open") -> dict | None:
    x = ctx.get(key)
    return x if x and time.time() - x["t"] < KEEP_S else None


def _plain(s: str) -> str:
    return re.sub(r"[^\w]+", " ", (s or "").lower()).strip()


# ── windows of programs ──
def window_of(name: str) -> dict | None:
    """The window a person means by this name: the top one that is called so, or whose program is."""
    want = _plain(name)
    if not want:
        return None
    best = None
    for w in frontwin.windows():
        if frontwin.OURS.match(w["title"]):
            continue
        t, app = _plain(w["title"]), _plain(w["app"])
        rank = 3 if want in (t, app) else 2 if t.endswith(" " + want) or t.startswith(want + " ") else 1 if len(want) > 3 and want in app else 0
        if rank and (best is None or rank > best[0]):
            best = (rank, w)
    return best[1] if best else None


def _close_program(name: str, small: bool = False) -> dict:
    if win_actions.IS_MAC:
        return win_actions.quit_program(name, small)
    w = window_of(name)
    if w is None:
        return {"ok": False, "say": f"{name} has no open window."}
    return win_actions.minimise_window(w["hwnd"], name) if small else win_actions.close_window(w["hwnd"], name)


def _program(ctx: dict, name: str, small: bool, mine: bool) -> dict:
    act = {"name": "native.minimise" if small else "native.close_program", "target": name}
    do = lambda: _close_program(name, small)
    if small or mine:
        return _r(None, action=act, do=do)
    if _free(ctx, "irreversible", f"close {name}"):
        return _r(None, action=act, do=do)
    ctx["acts_ask"] = {"t": time.time(), "res": _r(None, action=act, do=do)}
    return _r(f"Shall I close {name}?")


def _free(ctx: dict, category: str, what: str) -> bool:
    import autopilot                                          # the operator has said beforehand: don't ask me
    return autopilot.skips(ctx, category, what, "voice")


def _section(target: str, name: str) -> dict:
    return _r(f"Closed the {name}.", ui=_ui("close-section", target=target), action={"name": "native.close_section", "target": target, "was": {"kind": "section", "name": target, "mine": True, "t": time.time()}})


def _camera(on: bool) -> dict:
    return _r("Camera on." if on else "Camera off.", ui=_ui("camera", on=on), action={"name": "camera.on" if on else "native.close_camera", "target": "camera"})


def _close_it(ctx: dict, small: bool) -> dict:
    x = _last(ctx)
    if x is None:                                             # nothing BUCS opened: whatever lies on top of the page
        return _r("Closed what was on top.", ui=_ui("close-top"), action={"name": "native.close_top"})
    if x["kind"] == "section":
        return _section(x["name"], x["name"])
    if x["kind"] == "camera":
        return _camera(False)
    if x["kind"] == "site":
        host = re.sub(r"^https?://(?:www\.)?", "", x["name"]).split("/")[0]
        return _r(None, action={"name": "native.close_site", "target": x["name"]}, do=lambda: win_actions.close_tab(host.split(".")[-2] if "." in host else host))
    return _program(ctx, x["name"], small, x["mine"])


def _open_again(ctx: dict) -> dict | None:
    x = _last(ctx, "last_closed") or _last(ctx)
    if x is None:
        return None
    if x["kind"] == "section":
        return _r(f"Here's the {x['name']}.", ui=[{"type": "dash-cmd", "target": x["name"]}], action={"name": "dashboard.open", "target": x["name"]})
    if x["kind"] == "camera":
        return _camera(True)
    if x["kind"] == "site":
        import browser
        return _r(None, action={"name": "browser.open", "target": x["name"]}, do=lambda: {**(o := browser.open_url(x["name"])), "ok": bool(o.get("opened")), "say": "It is open again." if o.get("opened") else "It did not open."})
    return _r(None, action={"name": "win.open_app", "target": x["name"]}, do=lambda: win_actions.open_app(x["name"]))


# ── one sentence ──
def understand(ctx: dict, low: str) -> dict | None:
    import intents
    s = intents.normalize(low).strip(" .!?,")
    ask = ctx.get("acts_ask")
    if ask:
        fresh = time.time() - ask["t"] < ASK_S
        if not fresh or YES.fullmatch(s) or NO.fullmatch(s):
            ctx["acts_ask"] = None
        if fresh and YES.fullmatch(s):
            return ask["res"]
        if fresh and NO.fullmatch(s):
            return _r("Okay, I leave it.")
    if not s or len(s) > 90:
        return None
    if _THANKS.fullmatch(s):
        return _r("Anytime.")
    if re.fullmatch(rf"(?:go |take me )?back{_TAIL}|go to the (?:previous|last) (?:view|place|one){_TAIL}", s):
        return _r("Going back.", ui=_ui("back"), action={"name": "native.back"})
    if re.fullmatch(rf"(?:open|show|bring)(?: up)? {IT}(?: (?:back|again|up))*{_TAIL}|re-?open {IT}{_TAIL}|bring {IT} back{_TAIL}", s):
        return _open_again(ctx)
    m = _CAM.fullmatch(s)
    if m:
        return _camera((m["a"] or m["b"] or m["c"]) in ("on", "open", "start", "show"))
    if re.fullmatch(rf"(?:make {IT} |show {IT} |put {IT} )(?:in |on |to )?full ?screen{_TAIL}|full ?screen {IT}{_TAIL}|full ?screen{_TAIL}|maximi[sz]e {IT}{_TAIL}|make {IT} (?:bigger|larger){_TAIL}", s):
        x = _last(ctx)
        if x and x["kind"] in ("section", "camera"):
            return _r("Full screen.", ui=_ui("fullscreen", target=x["name"], on=True), action={"name": "dashboard.fullscreen", "target": x["name"]})
        return None
    m = re.fullmatch(rf"zoom (in|out)(?: (?:the|on the) map| a (?:bit|little)| more)*{_TAIL}", s)
    if m:
        return _r("Zooming.", ui=_ui("map-zoom", dir=1 if m[1] == "in" else -1), action={"name": "native.map_zoom", "target": m[1]})
    if re.fullmatch(rf"(?:close|hide|collapse|clear) (?:everything|all|all of (?:it|them)|all (?:windows|sections|panels)){_TAIL}", s):
        return _r("The view is clear.", ui=_ui("close-top", all=True), action={"name": "native.close_top"})
    m = _CLOSE.fullmatch(s)
    if m:
        small, what = m[1].startswith("minimi"), m["what"]
        if re.fullmatch(IT, what):
            return _close_it(ctx, small)
        sec = intents.section_named(what)
        if sec and sec not in ("top", "bottom"):
            return _section(sec, intents._SEC_PRE.sub("", intents._SEC_POST.sub("", what)))
        name = re.sub(r"^(?:the|my) | (?:app|application|program|window)$", "", what)
        mine = _plain(name) in (ctx.get("opened") or {})
        known = mine or _known_program(ctx, name)
        return _program(ctx, known if isinstance(known, str) else name, small, mine) if known else None
    m = _REFRESH.fullmatch(s)
    if m:
        what = m["what"]
        x = _last(ctx)
        sec = intents.section_named(what) or (x["name"] if x and x["kind"] == "section" and re.fullmatch(IT, what) else None)
        if sec or re.fullmatch(rf"{IT}|everything|all(?: sections| of it)?|the dashboard|dashboard", what):
            return _r("Refreshing.", ui=_ui("refresh", target=sec or ""), action={"name": "native.refresh", "target": sec or "all"})
        return None
    m = _PRESS.fullmatch(s)
    plain = re.match(r"(?:press|click|tap|push|hit) (?:on|the)\b", s) or re.search(r" button\b", s) or (m and m["where"] and intents.section_named(m["where"]))
    if m and not _KEYS.fullmatch(m["label"]) and not re.match(r"press (?:release|conference|coverage|kit|freedom|agency)\b", s):
        where = intents.section_named(m["where"]) if m["where"] else None
        label = m["label"] if where or not m["where"] else re.sub(r"^(?:press|click|tap|push|hit)(?: on)?(?: the)? ", "", s)
        if not plain and len(label.split()) > 3:              # "hit songs of the nineties": no button is meant
            return None
        import dashhands
        if not dashhands.allowed():                          # the page would press it with the rights of the person at the PC
            return _r("Buttons of the dashboard can be pressed from its own computer, or from a phone with full control.")
        import rights
        if rights.device()[0]:                               # from a phone a button is pressed only inside a named section, where its limits are checked (dashhands.py)
            return _r("From another device, tell me the section too: “in the network section press scan”.")
        if _ONLY_YOU.search(label):
            return _r("An approval needs your own click, so I don't press that one.")
        res = _r(f"Pressing {label}.", ui=_ui("press", label=label, target=where or ""), action={"name": "native.press", "target": label[:60]})
        if _WEIGHTY.search(label):
            res["ui"][0]["sure"] = True                       # only this path may press such a button, and only after a yes
            if _free(ctx, "payment" if _MONEY.search(label) else "button", f"press {label}"):
                return res
            ctx["acts_ask"] = {"t": time.time(), "res": res}
            return _r(f"Shall I press {label}?")
        return res
    return None


def _known_program(ctx: dict, name: str) -> str | None:
    """Only something that is a program of this computer and has a window: "close the deal" names none."""
    if win_actions.IS_MAC:
        import programs
        hits = programs.find(programs.CURRENT.items, name) if programs.CURRENT else []
        return hits[0]["name"] if len(hits) == 1 else None
    return name if len(name) > 2 and window_of(name) else None


def order(text: str) -> bool:
    """Is this sentence such an order as a whole? (voice.py: with the conversation off, "Jarvis, close it" is heard without a "hey".)"""
    return understand({}, text) is not None
