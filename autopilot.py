"""AUTOPILOT (v10.4) · the operator says once "don't ask me", and SIDEKICK carries a task through without stopping for approvals.

  off    BUCS asks before every step that sends, deletes, installs, changes settings or can't be undone (as before)
  task   the next task runs without questions; when it has ended, BUCS asks again
  time   the same for 30 minutes

What it skips: the approvals of COMPUTER USE and the own browser, HYPERDRIVE's countdown, "LIVE CONTROL is off", the question after a page or a mail
was read, tools that need a yes, "shall I close it?".
What still asks unless the operator also switches on PAY & UNLOCK: payments, and unlocking or opening something at home.
What no switch can skip, because it is not an approval: passwords, card numbers and one-time codes are never typed by BUCS; the system's own
permission windows are answered by a person; STOP always works. Every step that was not asked about is in the audit log and in the event stream.

Only the operator's own click switches it on: at this PC, in the SIDEKICK window, or on the dashboard while no task runs (an AI that has the mouse must
never be able to give itself this). STOP, closing SIDEKICK, or the end of the time switches it off. It is never remembered over a restart.
Tasks that AI CORE's own agents and schedules start are not covered: nobody watches them.
"""

from __future__ import annotations

import asyncio
import re
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

TIME_S, WAIT_S, LONGEST_S, REST_S = 1800, 900, 3600, 6
OWN = {"payment", "home"}                                        # only with PAY & UNLOCK
MINE = {"", "dashboard", "talk", "voice", "chat", "hyperdrive", "browser", "sidekick"}      # where an order of the operator comes from
WORDS = re.compile(r"\bauto ?pilot\b|\b(?:skip|without|no more|stop asking (?:me )?for|don'?t ask (?:me )?for)\s+(?:all\s+|any\s+|the\s+|your\s+)*(?:approvals?|permissions?|confirmations?|questions)\b|"
                   r"\b(?:don'?t|do not|stop) (?:ask(?:ing)? me (?:again|every time|anything|each time)|asking)\b", re.I)
PAYS = re.compile(r"\b(?:pay(?:s|ing|ment|ments)?|buy(?:s|ing)?|purchas\w*|check ?out|transfer\w*|donat\w*|subscri\w*|place (?:the |an |my )?order|bank|unlock\w*|emergency)\b", re.I)
_OFF = re.compile(r"\b(?:off|stop|end|disable|cancel|deactivate|again)\b", re.I)


def get(state: dict) -> dict:
    return state.setdefault("autopilot", {"mode": "off", "pay": False, "since": 0.0, "until": 0.0, "task": None, "used": 0.0, "count": 0, "last": ""})


def on(state: dict) -> bool:
    a = state.get("autopilot")
    return bool(a and a["mode"] != "off" and time.time() < a["until"])


def public(state: dict) -> dict:
    a = get(state)
    live = on(state)
    return {"mode": a["mode"] if live else "off", "pay": bool(live and a["pay"]), "left": max(0, round(a["until"] - time.time())) if live else 0,
            "skipped": a["count"], "last": a["last"]}


def switch(state: dict, mode: str, pay: bool | None = None) -> dict:
    a, now = get(state), time.time()
    if mode not in ("off", "task", "time"):
        return {"ok": False, "error": "mode must be off, task or time"}
    fresh = mode != "off" and not on(state)
    a.update(mode=mode, since=now, until=now + (TIME_S if mode == "time" else WAIT_S) if mode != "off" else 0.0, task=None, used=0.0)
    a["pay"] = False if mode == "off" else bool(a["pay"] if pay is None and not fresh else pay)
    if fresh:
        a["count"], a["last"] = 0, ""
    return {"ok": True, **public(state)}


def off(state: dict) -> bool:
    was = on(state)
    if state.get("autopilot"):
        switch(state, "off")
    if was:
        try:
            asyncio.get_running_loop().create_task(tell(state, says(state)))
        except RuntimeError:
            pass
    return was


def skips(state: dict, category: str = "", what: str = "", source: str = "", system: bool = False) -> bool:
    """May this approval be left out? Asking counts as using: with "one task" this begins the task."""
    if system or not on(state) or source not in MINE:
        return False
    import rights
    import sys
    if rights.device()[0]:
        return False                                             # started from another device, also from a phone with FULL CONTROL: it asks there
    cmd = getattr(sys.modules.get("realtime"), "CURRENT_CMD", None)
    cmd = cmd.get(None) if cmd is not None else None
    if cmd is not None and not getattr(cmd, "host", False):
        return False                                             # said from another device
    a = get(state)
    if not a["pay"] and (category in OWN or PAYS.search(str(what))):          # also when the model or a tool only says so in words
        return False
    a["used"], a["count"] = time.time(), a["count"] + 1
    a["last"] = str(what)[:160] or category
    return True


def says(state: dict) -> str:
    p = public(state)
    if p["mode"] == "off":
        return "Autopilot is off: I ask before anything that sends, deletes, installs or can't be undone."
    rest = "" if p["pay"] else " Payments and unlocking your home still ask."
    return ("Autopilot is on for the next task: I won't stop for approvals." if p["mode"] == "task" else f"Autopilot is on for {max(1, round(p['left'] / 60))} more minutes: I won't stop for approvals.") + rest


def understand(state: dict, text: str) -> dict | None:
    """A sentence about it. Speech can switch it off and ask about it; switching it on takes the operator's own click."""
    low = (text or "").lower().strip()
    if len(low) > 90 or not WORDS.search(low):
        return None
    if re.search(r"\b(?:tesla|car|plane|aircraft|github|flight|boeing|airbus|drive)\b", low):
        return None                                              # another autopilot
    if re.search(r"\bauto ?pilot\b", low) and _OFF.search(low):
        off(state)
        return {"say": "Autopilot is off. I ask again.", "action": {"name": "autopilot.off"}}
    if re.search(r"^(?:is|are|what|how|does|do you|status)\b|\bstatus\b", low):
        return {"say": says(state)}
    if on(state):
        return {"say": says(state)}
    return {"say": "That needs one click from you: open SIDEKICK's menu, page AUTO, and press ONE TASK or 30 MIN. From then on I don't stop for approvals.",
            "ui": [{"type": "dash-cmd", "target": "core"}]}


async def tell(state: dict, text: str) -> None:
    if state.get("hub"):
        await state["hub"].broadcast({"type": "log", "level": "warn", "msg": f"[autopilot] {text}"})
        await state["hub"].broadcast({"type": "autopilot", **public(state), "says": says(state)})


def over(state: dict, now: float | None = None) -> str:
    """Has it ended? "" or the reason."""
    import computeruse_core as core
    import talk
    a, now = get(state), now or time.time()
    if a["mode"] == "off":
        return ""
    if now >= a["until"]:
        return "the time is over" if a["mode"] == "time" or a["used"] else "no task was started"
    if a["mode"] != "task":
        return ""
    e = talk.cu(state)
    t = e.task if e is not None else None
    if t and t["started"] >= a["since"]:
        a["task"] = t["id"]
        if t["status"] not in core.FINAL:
            a["until"] = max(a["until"], min(a["since"] + LONGEST_S, now + 60))
            return ""
        return "the task has ended"
    eng, hd = state.get("engine"), state.get("hyperdrive")
    busy = bool(getattr(eng, "active", None)) or bool(getattr(hd, "busy", False))
    return "the task has ended" if a["used"] and not busy and now - a["used"] > REST_S else ""


class Switch(BaseModel):
    mode: str = "off"
    pay: bool | None = None


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]

    @r.get("/api/autopilot")
    async def ap_get():
        return {"ok": True, **public(st), "says": says(st)}

    @r.post("/api/autopilot")
    async def ap_set(s: Switch, request: Request):
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "AUTOPILOT can be switched only on this PC"}, status_code=403)
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        if s.mode != "off" or s.pay:
            import talk
            hd = st.get("hyperdrive")
            if talk.cu_active(st) or getattr(hd, "busy", False):      # whoever has the mouse now is an AI, perhaps
                return JSONResponse({"ok": False, "error": "a task is running: switch AUTOPILOT on in the SIDEKICK window, which no agent can press"}, status_code=409)
        res = switch(st, s.mode, s.pay)
        if res["ok"]:
            await ctx["audit"]("autopilot." + s.mode, "payments and unlocking too" if res["pay"] else "")
            await tell(st, says(st))
        return {**res, "says": says(st)} if res["ok"] else JSONResponse(res, status_code=400)

    return r


async def start(ctx) -> None:
    st = ctx["state"]
    while True:
        await asyncio.sleep(1)
        try:
            why = over(st)
            if why:
                n = get(st)["count"]
                switch(st, "off")
                await ctx["audit"]("autopilot.ended", f"{why} · {n} approvals skipped")
                await tell(st, f"off, {why}. BUCS asks again.")
        except Exception:
            pass
