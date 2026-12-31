"""SIDEKICK · the pop-up that leaves the dashboard (v9.19).

A small always-on-top window (sidekick_app.py, plain Tk, its own process) that stays over every
app: it shows what BUCS hears, says and does, and carries STOP, YES / NO and LIVE CONTROL. While it
is open with LIVE CONTROL on, a spoken request may drive the mouse and keyboard straight away;
closing it (or losing contact for 4 s) turns that off again.

The window is invisible to BUCS's own screenshots (WDA_EXCLUDEFROMCAPTURE) and never takes the
keyboard focus, and the agent's pointer is refused inside it: the AI cannot press its own YES.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import autopilot
import rights
import talk

ROOT = Path(__file__).parent


def get(state) -> dict:
    return state.setdefault("sidekick", {"live": False, "beat": 0.0, "rect": None, "focused": False, "proc": None, "close": False, "dodge": 0,
                                         "voice": "idle", "heard": "", "reply": "", "agent": "", "agent_ts": 0.0, "level": 0, "doing": ""})


def is_open(state) -> bool:
    return time.time() - get(state)["beat"] < 4


def blocks(state, action: dict, points: list[tuple[int, int]]) -> str | None:
    """Why this agent action must not run now (it would land on SIDEKICK), else None."""
    s = state.get("sidekick")
    if not s or time.time() - s["beat"] > 4:
        return None
    if action["type"] in ("type", "key", "hold_key") and s["focused"]:
        return "the operator is typing in the SIDEKICK window; wait a moment and try again"
    r = s["rect"]
    if r and any(r[0] - 4 <= x <= r[0] + r[2] + 4 and r[1] - 4 <= y <= r[1] + r[3] + 4 for x, y in points):
        s["dodge"] += 1                                  # the window moves to another corner
        return "BUCS's own SIDEKICK window covers that point; it is moving away now, so try the same action again"
    return None


def on_event(s: dict, m: dict) -> None:
    """Fold hub messages into the few lines the window shows."""
    t = m.get("type")
    if t == "mic":
        s["level"] = min(100, round(float(m.get("rms", 0)) / max(1.0, float(m.get("trigger", 120))) * 50))
    elif t == "voice":
        ev = m.get("event")
        if ev in ("listening", "processing", "idle", "waiting"):
            s["voice"] = ev
        elif ev == "speak":
            s["voice"] = "speaking"
        elif ev in ("heard", "merged"):
            s["heard"] = str(m.get("text", ""))[:300]
        elif ev == "unclear":
            s["heard"] = "(I didn't catch that)"
    elif t == "sweep":
        s.update(agent="vision", agent_ts=time.time(), doing="reading every section" if m.get("stage") == "start" else "")
    elif t == "cmd":
        st = m.get("stage")
        if st == "received" and m.get("text"):
            s.update(heard=str(m["text"])[:300], reply="", doing="thinking", agent="")
        elif st == "delta":
            s["reply"] = (s["reply"] + str(m.get("text", "")))[-700:]
        elif st in ("done", "failed", "cancelled"):
            s["doing"] = ""
            if m.get("reply"):
                s["reply"] = str(m["reply"])[:700]
        if m.get("agent"):                               # who answers: the orb takes this agent's colour
            s.update(agent=str(m["agent"]).lower(), agent_ts=time.time())
    elif t == "talk":
        if m.get("event") == "tool":
            s["doing"] = str(m.get("tool", "")).replace("_", " ")
        elif m.get("event") == "update":
            s["reply"] = str(m.get("text", ""))[:700]


def core_waiting(state, age: float) -> dict | None:
    """The oldest AI CORE approval (a tool or a workflow step) that is still open."""
    tools = getattr(state.get("agentos"), "tools", None)
    ap = next((a for a in reversed(tools.pending()) if time.time() - a["created"] < age), None) if tools is not None else None
    if ap is None:
        return None
    if not rights.hears(state, ap.get("private")):
        return {"id": "core:" + ap["id"], "kind": "approval", "text": rights.VEILED}
    if ap["kind"] != "tool":
        return {"id": "core:" + ap["id"], "kind": "approval", "text": (ap.get("message") or f"continue the workflow {(ap.get('args') or {}).get('workflow', '')}")[:400]}
    args = ", ".join(f"{k}: {v}" for k, v in list((ap.get("args") or {}).items())[:4])
    return {"id": "core:" + ap["id"], "kind": "approval", "text": f"{ap['tool'].replace('_', ' ')}{' · ' + args if args else ''} · asked by {ap.get('requester') or 'an agent'}"[:400]}


def pending(state, age: float = 900) -> dict | None:
    e = talk.cu(state)
    if talk.cu_active(state) and getattr(e, "ctl", None) and e.ctl.pending:
        p = e.ctl.pending
        if p.get("kind") == "question":
            return {"id": f"cu:{int(p.get('since', 0) * 1000)}", "kind": "question", "text": str(p.get("question", ""))[:400]}
        return {"id": f"cu:{int(p.get('since', 0) * 1000)}", "kind": "approval", "text": f"{p.get('action')} · {p.get('reason')}"[:400]}
    p = state.get("talk_pending")
    if p and time.time() - p["ts"] < talk.PENDING_S:
        return {"id": p["id"], "kind": "approval", "text": p["desc"][:400] if rights.hears(state, p.get("private")) else rights.VEILED}
    hd = state.get("hyperdrive")
    if hd is not None and getattr(hd, "pending", None):
        q = hd._pend_pub()
        return {"id": q["id"], "kind": "countdown", "text": " → ".join(q["actions"])[:400], "left": q["left"]}
    return core_waiting(state, age)


def view(state) -> dict:
    s = get(state)
    v = state.get("voice")
    if s["agent"] and s["voice"] == "idle" and not s["doing"] and time.time() - s["agent_ts"] > 12:
        s["agent"] = ""                                  # nobody is live any more: back to JARVIS
    return {**{k: s[k] for k in ("voice", "heard", "reply", "agent", "level", "doing", "live", "dodge", "close")},
            "pending": pending(state), "computer": talk.cu_status(state), "asleep": bool(getattr(v, "hf_asleep", False)),
            "mic": str(getattr(v, "status", "off")), "muted": bool(getattr(state.get("tts"), "muted", False)), "now": numbers(state),
            "auto": autopilot.public(state), "getting": getting(state)}


def getting(state) -> str:
    """While the microphone is being set up: what is happening, for the card. "" = nothing."""
    p, v = state.get("voicepower"), state.get("voice")
    if p is None or not (p.job is not None and not p.job.done() or str(getattr(v, "status", "")).startswith("loading")):
        return ""
    return p.view()["line"]


def numbers(state) -> dict:
    """What the page NOW shows: measured by BUCS a moment ago, or missing. Never a guess."""
    m = getattr(state.get("sysmon"), "latest", None) or {}
    out = {k: m[k] for k in ("cpu", "mem", "disk", "net_down", "net_up") if isinstance(m.get(k), (int, float))}
    try:
        import alwayson
        b = alwayson.battery() if out else None
        if b and isinstance(b.get("percent"), (int, float)):
            out["bat"] = b["percent"]
    except Exception:
        pass
    return out


class Beat(BaseModel):
    rect: list[int] | None = None
    focused: bool = False


class Say(BaseModel):
    text: str
    look: bool = False                                   # bring the dashboard in front of the other windows: the answer is there


class Auto(BaseModel):
    mode: str = "off"
    pay: bool | None = None


class Decide(BaseModel):
    id: str
    yes: bool
    text: str = ""


class Flag(BaseModel):
    on: bool
    fetch: bool = False                                  # the microphone key, pressed a second time: yes, download what is missing


def launch(state, port: str) -> dict:
    s = get(state)
    if is_open(state) or (s["proc"] is not None and s["proc"].poll() is None):
        return {"ok": True, "already": True}
    try:
        import tkinter  # noqa: F401
    except ImportError:
        return {"ok": False, "error": ("this installed copy is older than SIDEKICK: download the latest BUCS installer once and run it (your data stays)"
                                       if os.name == "nt" or sys.platform == "darwin" else "install the window toolkit first: sudo apt install python3-tk")}
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    s.update(live=True, close=False)
    s["proc"] = subprocess.Popen([str(pyw if os.name == "nt" and pyw.exists() else exe), str(ROOT / "sidekick_app.py"), str(int(port))],
                                 cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return {"ok": True}


def close(state) -> None:
    get(state).update(live=False, close=True)
    autopilot.off(state)


def show_dashboard(port: str) -> bool | str:
    """The dashboard's own window to the front; opened in the browser when there is none ("new")."""
    import frontwin
    w = next((x for x in frontwin.windows() if frontwin.OURS.match(x["title"]) and "SIDEKICK" not in x["title"]), None)
    if w:
        return frontwin.bring(w["hwnd"])
    import webbrowser
    return "new" if webbrowser.open(f"http://127.0.0.1:{int(port)}/") else False


def build_router(ctx) -> APIRouter:
    r = APIRouter()
    st = ctx["state"]
    if os.environ.get("BUCS_PROGRAMS") != "off":                # a test server opens no window
        import devices_link
        st["show_dashboard"] = lambda: show_dashboard(devices_link.PORT)

    def guard(request: Request, may="host_only"):
        if not (ctx.get(may) or ctx["host_only"])(request):
            return JSONResponse({"ok": False, "error": "SIDEKICK works only on this PC"}, status_code=403)
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        return None

    @r.get("/api/sidekick")
    async def sk_get():
        return {"ok": True, "open": is_open(st), "live": talk.live(st)}

    @r.post("/api/sidekick/open")
    async def sk_open(request: Request):
        g = guard(request)
        if g:
            return g
        await ctx["audit"]("sidekick.open", "live control on")
        return launch(st, st.get("talk_port") or str(request.url.port or 8765))

    @r.post("/api/sidekick/close")
    async def sk_close(request: Request):
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "SIDEKICK works only on this PC"}, status_code=403)
        close(st)
        return {"ok": True}

    @r.post("/api/sidekick/beat")
    async def sk_beat(b: Beat, request: Request):
        g = guard(request)
        if g:
            return g
        get(st).update(beat=time.time(), rect=b.rect if b.rect and len(b.rect) == 4 else None, focused=b.focused)
        return view(st)

    @r.post("/api/sidekick/live")
    async def sk_live(f: Flag, request: Request):
        g = guard(request)
        if g:
            return g
        get(st)["live"] = f.on
        await ctx["audit"]("sidekick.live", "on" if f.on else "off")
        return {"ok": True, "live": f.on}

    @r.post("/api/sidekick/listen")
    async def sk_listen(f: Flag, request: Request):
        g = guard(request)
        if g:
            return g
        v = st.get("voice")
        if v is not None:
            return await v.set_handsfree(asleep=not f.on)
        p = st.get("voicepower")                         # v11.2: the key also switches a microphone on that was never set up
        return await p.on(f.fetch) if p is not None else {"ok": False, "error": "The microphone cannot be switched on here."}

    @r.post("/api/sidekick/say")
    async def sk_say(s: Say, request: Request):
        g = guard(request)
        if g:
            return g
        text = s.text.strip()[:600]
        if not text:
            return {"ok": False, "error": "empty"}
        if s.look and not talk.cu_active(st):
            hub, before = st["hub"], set(map(id, st["hub"].subscribers))
            try:
                shown = await asyncio.to_thread(show_dashboard, st.get("talk_port") or str(request.url.port or 8765))
            except Exception:
                shown = None                             # the section opens on the page either way
            if shown == "new":                           # v11.2: a page that is still loading would miss the order and stay at the top
                for _ in range(80):
                    if any(id(q) not in before for q in hub.subscribers):
                        await asyncio.sleep(0.6)
                        break
                    await asyncio.sleep(0.1)
        c = await st["engine"].submit(text, source="text", host=True, speak=True)
        return {"ok": True, "id": c.id}

    @r.post("/api/sidekick/auto")
    async def sk_auto(a: Auto, request: Request):
        """AUTOPILOT from the operator's own click in the window. Only while the window is open, which no agent can press."""
        g = guard(request)
        if g:
            return g
        if not is_open(st) and a.mode != "off":
            return JSONResponse({"ok": False, "error": "the SIDEKICK window is not open"}, status_code=409)
        res = autopilot.switch(st, a.mode, a.pay)
        if res["ok"]:
            get(st)["reply"] = autopilot.says(st)
            await ctx["audit"]("autopilot." + a.mode, "payments and unlocking too" if res["pay"] else "")
            await autopilot.tell(st, autopilot.says(st))
        return res

    @r.post("/api/sidekick/pause")
    async def sk_pause(request: Request):
        g = guard(request)
        e = talk.cu(st)
        return g or (e.control("pause", "SIDEKICK") if e else {"ok": False})

    @r.post("/api/sidekick/decide")
    async def sk_decide(d: Decide, request: Request):
        g = guard(request, "hands")                         # here, or on a phone with FULL CONTROL (mobile.py)
        if g:
            return g
        if d.id.startswith("cu"):                           # v10.5: the id names the very question; a late YES must not answer the next one
            w, e = pending(st, 86400), talk.cu(st)
            if not w or w["id"] != d.id:
                return {"ok": False, "error": "it was not waiting any more"}
            return (e.reply(d.text) if d.text else e.decide("approve" if d.yes else "deny")) if e else {"ok": False}
        if d.id.startswith("core:"):                         # v10: an AI CORE approval, answered where you are
            c = st.get("agentos")
            if c is None:
                return {"ok": False, "error": "nothing is waiting"}
            res = await c.decide_approval(d.id[5:], d.yes, True)
            await c.broadcast_change()
            return {k: res[k] for k in ("ok", "error") if k in res}
        hd = st.get("hyperdrive")
        if hd is not None and getattr(hd, "pending", None) and hd.pending["id"] == d.id:
            return hd.decide(d.id, now=d.yes)
        p = st.get("talk_pending")
        if not p or p["id"] != d.id:
            return {"ok": False, "error": "nothing is waiting"}
        # v10.8: exactly this question. The word "yes" sent as a sentence could have answered another one that waits at the same time
        st.pop("talk_pending", None)
        if time.time() - p["ts"] > talk.PENDING_S:                # an old card or notification: that question is over
            return {"ok": False, "error": "it was not waiting any more"}
        c = await st["engine"].submit("yes" if d.yes else "no", source="text", agent=p["agent"], host=True, speak=True, answer=(p, d.yes))
        return {"ok": True, "id": c.id}

    @r.post("/api/sidekick/stop")
    async def sk_stop(request: Request):                     # stopping is always allowed
        hit = autopilot.off(st)
        hit = talk.stop_all(st) or hit
        n = await st["engine"].cancel(reason="SIDEKICK stop") if st.get("engine") else 0
        return {"ok": True, "stopped": bool(hit or n)}

    @r.post("/api/sidekick/resume")
    async def sk_resume(request: Request):
        g = guard(request)
        e = talk.cu(st)
        return g or (e.control("resume", "SIDEKICK") if e else {"ok": False})

    return r


async def start(ctx) -> None:
    st = ctx["state"]
    s = get(st)
    q = st["hub"].subscribe()
    try:
        while True:
            try:
                on_event(s, await q.get())
            except (TypeError, ValueError, KeyError):
                pass
    finally:
        st["hub"].unsubscribe(q)
        if s["proc"] is not None and s["proc"].poll() is None:
            s["proc"].terminate()
