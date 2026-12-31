"""DASHBOARD HANDS (v10.4) · every section can be worked by voice and by the agents: its buttons, fields, lists and switches, by their names.

    "go to the model library and press speed test"      "in the threat analytics section choose 2 h"
    "type tokyo in the search box of the global map"    "network section: latency test"

BUCS asks the open dashboard which controls a section has right now (static/dashhands.js), picks the one that is meant, lets the page press it and
says what the page reports back. Nothing is guessed: with two equally good names it asks which one, with none it says what is there.

Rules: one page does it, also when several are open (`claim`). A control that deletes, sends, pays or restarts needs a yes (AUTOPILOT may give it
beforehand). Approvals and AUTOPILOT itself are the operator's own click and are never pressed from here."""

from __future__ import annotations

import asyncio
import re
import sys
import time
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import rights

WAIT_S, CLAIM_S = 7.0, 2.5
VERBS = ("press", "type", "choose", "on", "off", "list", "find", "open", "enter")
WEIGHTY = re.compile(r"\b(?:delete|remove|erase|clear|reset|wipe|send|pay|buy|purchase|publish|post|ship|deploy|install|uninstall|restart|reboot|shut ?down|log ?out|sign ?out|"
                     r"disconnect|revoke|unlink|call|dial|emergency|transfer|rotate|forget|unlock|disarm|print)\b", re.I)
MONEY = re.compile(r"\b(?:pay|buy|purchase|transfer|call|dial|emergency)\b", re.I)
_SEC = r"(?: section| panel| page| card| tab)"
_GO = re.compile(r"^(?:please )?(?:(?:go to|open|show(?: me)?|take me to|bring up|pull up|jump to|scroll to|in|on|at|inside|under|from|within) )?(?:the |my )?")
_CUT = re.compile(r"(?:,? and then|,? and|,? then|:|,)\s+")
_AT = re.compile(r" (?:in|on|of|at|inside|under|from|within|using) (?:the |my )?")
_PRESS = re.compile(r"^(?:press|click|tap|hit|push|run|start|launch|trigger|activate|use|do|open|select|pick)(?: on)?(?: the)? (?P<x>.+?)(?: button| link| tab| chip| option)?$")
_TYPE = re.compile(r"^(?:type|write|enter|put|fill in|key in) (?P<t>.+?)(?: (?:in|into|as|for) (?:the |its )?(?P<x>[^,]+?)(?: field| box| bar| input)?)?$")
_SEARCH = re.compile(r"^(?:search(?: for)?|look for|look up|find|filter(?: for| by)?|ask(?: it)?(?: about)?) (?P<t>.+)$")
_CHOOSE = re.compile(r"^(?:choose|set|change|switch|put|select|pick) (?:the )?(?:(?P<x>.+?) to )?(?P<t>[^,]+?)$")
_FLIP = re.compile(r"^(?:turn|switch) (?P<a>on|off) (?:the )?(?P<x>.+)$|^(?:turn|switch) (?:the )?(?P<y>.+?) (?P<b>on|off)$|^(?P<c>enable|disable) (?:the )?(?P<z>.+)$")
_DO = r"(?:press|click|tap|hit|push|run|start|launch|type|write|enter|choose|select|pick|set|switch|turn|search|filter|enable|disable)"
_HERE = re.compile(rf"^(?:please )?(?:in|on|at|inside|under|from|within) (?:the |my )?(?P<sec>.+?) (?={_DO}\b)")
_THEN = re.compile(rf",? and then |,? then |, (?:and )?| and (?={_DO} )")
# what decides about rights, keys and money stays at the PC: an order from another device never reaches these sections, not even to look which buttons they have
PC_ONLY = {"mobile", "together", "decisions", "enterprise", "licence", "fleet", "connections", "phone", "brain", "evolution", "selfheal", "screens", "smartgear"}
FAR = re.compile(r"pass ?word|\bkeys?\b|token|permission|\bpair|\bupdate|shut ?down|auto ?pilot|full control|\ballow\b|approve|\bcode\b", re.I)
AT_PC = "That is done at the PC itself: it is about keys, rights or money."
PLACES_TOO = {"india", "telangana", "globalmap", "news", "weather", "phone", "threats", "system", "agenda"}      # their names are everyday words: a sentence about them is a question unless a control is meant


class Hands:
    def __init__(self, state: dict) -> None:
        self.state, self.jobs = state, {}
        self.origins: dict[str, tuple] = {}                       # job of another device → (rights.ORIGIN, when)

    def whose(self, jid: str) -> tuple | None:
        """What a page at the PC sends while it presses for a phone (header X-BUCS-For) is the phone's order, not the PC's: SHARED TASKS names it, AUTOPILOT does not cover it."""
        o = self.origins.get(jid) if jid else None
        return o[0] if o and time.time() - o[1] < 60 else None

    async def ask(self, do: str, target: str = "", name: str = "", text: str = "", sure: bool = False, wait: float = WAIT_S) -> dict:
        """One job for one open page. → its answer, or {"ok": False, "gone": True} when no dashboard is open."""
        far = rights.device()[0]                                  # which device asks (rights.ORIGIN)
        if far and (target in PC_ONLY or do != "type" and FAR.search(f"{name} {text if do == 'choose' else ''}")):
            return {"ok": False, "error": AT_PC}
        hub = self.state.get("hub")
        if hub is None or not getattr(hub, "subscribers", None):
            return {"ok": False, "gone": True, "error": "The dashboard isn't open in a browser."}
        jid, loop = uuid.uuid4().hex[:12], asyncio.get_running_loop()
        job = self.jobs[jid] = {"taken": loop.create_future(), "done": loop.create_future(), "t": time.time(), "far": bool(far)}
        if far:
            self.origins = {k: v for k, v in self.origins.items() if time.time() - v[1] < 60}
            self.origins[jid] = (rights.ORIGIN.get(), time.time())
        try:
            await hub.broadcast({"type": "dash-do", **({"far": True, "shut": sorted(PC_ONLY)} if far else {}), "id": jid, "do": do, "target": target, "name": name[:120], "text": text[:2000], "sure": bool(sure)})
            try:
                await asyncio.wait_for(asyncio.shield(job["taken"]), CLAIM_S)
            except asyncio.TimeoutError:
                return {"ok": False, "gone": True, "error": "The dashboard isn't open in a browser."}
            try:
                return await asyncio.wait_for(asyncio.shield(job["done"]), wait)
            except asyncio.TimeoutError:
                return {"ok": False, "error": "The page took the order and did not report back."}
        finally:
            self.jobs.pop(jid, None)

    def claim(self, jid: str, host: bool = True) -> bool:
        j = self.jobs.get(jid)
        if not j or j["taken"].done() or j.get("far") and not host:      # an order from a phone is done by a page at the PC, never by the phone's own
            return False
        j["taken"].set_result(True)
        return True

    def answer(self, jid: str, res: dict) -> bool:
        j = self.jobs.get(jid)
        if not j or not j["taken"].done() or j["done"].done():
            return False
        j["done"].set_result(res)
        return True


def get(state: dict) -> Hands:
    if "dashhands" not in state:
        state["dashhands"] = Hands(state)
    return state["dashhands"]


# ── what a sentence orders ──
def step(s: str) -> dict | None:
    """One order inside a section. `bare`: only its name was said."""
    s = s.strip(" .!?")
    m = _FLIP.match(s)
    if m:
        return {"do": "on" if (m["a"] or m["b"]) == "on" or m["c"] == "enable" else "off", "name": m["x"] or m["y"] or m["z"], "text": ""}
    m = _TYPE.match(s)
    if m:
        return {"do": "type", "name": m["x"] or "", "text": m["t"].strip("\"'")}
    m = _SEARCH.match(s)
    if m:
        return {"do": "type", "name": "search", "text": m["t"].strip("\"'"), "enter": True, "soft": True}
    m = _CHOOSE.match(s)
    if m and (m["x"] or re.match(r"^(?:choose|select|pick|set)\b", s)):
        return {"do": "choose", "name": m["x"] or "", "text": m["t"]}
    m = _PRESS.match(s)
    if m and m["x"] in ("enter", "return", "the enter key", "enter key"):
        return {"do": "enter", "name": "", "text": ""}
    if m:
        return {"do": "press", "name": m["x"], "text": ""}
    if len(s.split()) <= 6 and not re.match(r"^(?:what|who|when|why|how|is|are|do|does|did|can|could|should|which|where|tell|explain|summari[sz]e|read|compare|give|show)\b", s):
        return {"do": "press", "name": s, "text": "", "bare": True}
    return None


def parse(low: str, named, guess) -> dict | None:
    """→ {"section", "steps", "sure"}: `sure` = the sentence can mean nothing else, so a control that isn't there is an answer too."""
    low = re.sub(r"\s+", " ", low).strip(" .!?")
    if len(low) > 200:
        return None
    ways = [(_GO.sub("", low[:m.start()]), low[m.end():], True) for m in _CUT.finditer(low)]             # "<section> and <order>", cut at every "and"
    m = _HERE.match(low)
    if m:
        ways.append((m["sec"], low[m.end():], True))                                                             # "in the <section> choose …"
    ways += [(low[m.end():], low[:m.start()], False) for m in reversed(list(_AT.finditer(low)))]              # "<order> in <section>"
    for sec, do, many in sorted(ways, key=lambda w: -len(w[0]) if w[2] else 0):                              # the longest name that is one
        if not do:
            continue
        word = bool(re.search(_SEC + "$", sec))
        key = named(sec) or (guess(re.sub(_SEC + "$", "", sec)) if word else None)
        if not key or key in ("top", "bottom"):
            continue
        parts = _THEN.split(do) if many else [do]
        steps = [step(re.sub(r"^(?:and|then|also) ", "", x)) for x in parts if x.strip()]
        if not steps or any(x is None for x in steps) or len(steps) > 5:
            return None
        if key in PLACES_TOO and not word and any(x["do"] == "type" or x.get("bare") for x in steps):
            return None
        hard = re.match(r"^(?:press|click|tap|hit|push)\b", do)
        return {"section": key, "steps": steps, "sure": bool(word or hard) and not any(x.get("soft") for x in steps)}
    return None


def allowed() -> bool:
    """The page works with the rights of whoever sits at it, so only an order from this PC (or a phone with FULL CONTROL) may use it."""
    cmd = getattr(sys.modules.get("realtime"), "CURRENT_CMD", None)
    cmd = cmd.get(None) if cmd is not None else None
    return cmd is None or bool(getattr(cmd, "host", False))


async def perform(state: dict, section: str, s: dict, sure: bool = False) -> dict:
    h = get(state)
    r = await h.ask(s["do"], section, s.get("name") or "", s.get("text") or "", sure)
    if r.get("ok") and s.get("enter"):
        e = await h.ask("enter", section, r.get("name") or s.get("name") or "", "", sure)
        r = {**r, "say": f"{r.get('say', '')} {e.get('say', '')}".strip()} if e.get("ok") else r
    return r


async def intent(ctx: dict, text: str, low: str) -> dict | None:
    """The fast path (intents.py): an order for a control of a section."""
    import intents
    if ctx.get("hub") is None or (ctx.get("rbac") or {}).get("role", "commander") != "commander" or not allowed():
        return None
    job = parse(intents.normalize(low), intents.section_named, intents.section_guess)
    if job is None:
        return None
    first, h = job["steps"][0], get(ctx)
    look = await h.ask("find", job["section"], first["name"] or ("" if first["do"] == "type" else first["text"]), first["do"], wait=2.5)
    if look.get("gone") and job["sure"]:
        return {"say": look["error"] + " Open it, and I do that there.", "agent": None, "intent": "dashdo", "action": {"name": "dashboard.do", "target": job["section"], "ok": False}}
    if look.get("gone") or (not look.get("ok") and not job["sure"]):
        return None                                               # a question that only sounds like it: the agent takes it
    act = {"name": "dashboard.do", "target": f"{job['section']}: {'; '.join(x['do'] + ' ' + (x['name'] or x['text']) for x in job['steps'])}"[:160]}

    async def run(_progress=None, sure: bool = False):
        said = []
        for i, s in enumerate(job["steps"]):
            r = await perform(ctx, job["section"], s, sure)
            if r.get("needs"):
                import autopilot
                what = r["needs"]
                if autopilot.skips(ctx, "payment" if MONEY.search(what) else "button", f"press {what}", "voice"):
                    r = await perform(ctx, job["section"], s, True)
                else:
                    job["steps"] = job["steps"][i:]
                    ctx["acts_ask"] = {"t": time.time(), "res": {"say": None, "agent": None, "slow": True, "run": lambda p: run(p, True), "action": act}}
                    return " ".join(said + [f"Shall I press {what}?"])
            said.append(r.get("say") or r.get("error") or "")
            if not r.get("ok"):
                act["ok"] = False
                break
        return " ".join(x for x in said if x)
    return {"say": None, "agent": None, "slow": True, "run": run, "action": act, "intent": "dashdo"}


# ── the agents' tools ──
def tools(state: dict) -> list:
    from agentos_tools import Tool
    import intents
    names = sorted(set(intents.VOICE_SECTIONS.values()) | set(intents.ALONE_SECTIONS.values()) - {"top", "bottom"})
    sec = {"type": "string", "enum": [n for n in names if n not in ("top", "bottom")]}

    async def controls(a, t):
        r = await get(state).ask("list", a["section"])
        return {"section": a["section"], "controls": r.get("items") or []} if r.get("ok") else {"error": r.get("error")}

    async def act(a, t):
        if not allowed():
            return {"error": "only from this computer, or a phone with FULL CONTROL"}
        s = {"do": a["do"], "name": str(a.get("name") or ""), "text": str(a.get("text") or "")}
        r = await perform(state, a["section"], s, sure=bool(getattr(t, "approved", False)))
        if r.get("needs"):
            return {"error": f"“{r['needs']}” changes something for good. Call this again with exactly that name: BUCS then asks the operator."}
        return {"done": r.get("say")} if r.get("ok") else {"error": r.get("error") or r.get("say")}

    return [
        Tool("dashboard_controls", "List the buttons, fields, lists and switches a dashboard section has right now, with their names and states. Call it before dashboard_do when you don't know the exact name.",
             {"type": "object", "properties": {"section": sec}, "required": ["section"]}, "read", controls),
        Tool("dashboard_do", "Go to a dashboard section and do something there: press a button, type into a field (enter = confirm it), choose from a list, switch something on or off. "
             "The operator sees it happen. The answer says what the page really did.",
             {"type": "object", "properties": {"section": sec, "do": {"type": "string", "enum": ["open", "press", "type", "enter", "choose", "on", "off"]},
                                               "name": {"type": "string", "maxLength": 120, "description": "name of the control"}, "text": {"type": "string", "maxLength": 2000, "description": "what to type or choose"}},
              "required": ["section", "do"]}, "action", act, tier_fn=lambda a: "destructive" if a.get("do") in ("press", "choose") and WEIGHTY.search(f"{a.get('name') or ''} {a.get('text') or ''}") else "action")]


class Claim(BaseModel):
    id: str


class Answer(BaseModel):
    id: str
    ok: bool = False
    say: str = ""
    error: str = ""
    name: str = ""
    needs: str = ""
    items: list = []


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]

    @r.post("/api/dash/claim")
    async def claim(c: Claim, request: Request):
        return {"ok": True, "yours": get(st).claim(c.id, ctx["host_only"](request))}

    @r.post("/api/dash/answer")
    async def answer(a: Answer, request: Request):
        d = a.model_dump() if hasattr(a, "model_dump") else a.dict()
        d["items"] = [x for x in d["items"][:90] if isinstance(x, dict)]
        for k in ("say", "error", "name", "needs"):
            d[k] = d[k][:300]
        return {"ok": get(st).answer(d.pop("id"), d)} if a.id else JSONResponse({"ok": False}, status_code=400)

    return r


async def start(ctx) -> None:
    """The tools join AI CORE's registry as soon as it is there."""
    st = ctx["state"]
    for _ in range(120):
        reg = getattr(st.get("agentos"), "tools", None)
        if reg is not None:
            for t in tools(st):
                reg.register(t)
            return
        await asyncio.sleep(1)
