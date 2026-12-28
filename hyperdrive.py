"""HYPERDRIVE · talk, and your computer does it, fast (v9.14).

A speed layer over COMPUTER USE, inspired by the open-source voice/screen agents of late 2026
(OpenAI's Skydive and the MIT-licensed Freefall): you speak or type, the agent acts.

Two paths:
1. INSTANT: commands that need no screen understanding ("scroll down 5", "new tab", "press
   ctrl+shift+t", "open notepad", "go to github.com", "search for qwen 4", "type hello then press
   enter") are parsed by fixed rules and run directly, with no model call. Every command is timed
   and the time is shown.
2. AGENT: anything else becomes a COMPUTER USE task with a speed tier:
   PRECISE (the normal engine), FAST and FASTEST (smaller frames, shorter settle time, and the
   model is told to batch the next sure steps into one reply).

Safety is the COMPUTER USE gate, unchanged, on every instant action too:
* REFUSE (typing secrets, blocked hotkeys) is never run.
* sends / posts / submits get a COUNTDOWN (default 4 s) with CANCEL; nothing runs if you cancel.
* every other sensitive category (payments, deletes, installs, system tools, credentials) is not
  run instantly at all: HYPERDRIVE tells you to run it as a supervised COMPUTER USE task.
* v10.2: what Enter, Space or Delete does depends on where the cursor is at that moment, so that is asked right before the key (core.at_cursor):
  the plan can't know it, least of all after "switch to …". A chain waits or stops there; a key ordered alone acts on the window you look at.
* commander + host machine only; STOP always works; every run is audited.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
import uuid
from urllib.parse import quote_plus

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import computeruse_core as core
import programs
import win_actions

TIERS = {
    "precise": {"label": "PRECISE", "settle": 0.7, "long_edge": 1280, "batch": 1,
                "note": ""},
    "fast": {"label": "FAST", "settle": 0.4, "long_edge": 1024, "batch": 3,
             "note": "HYPERDRIVE FAST: when you are sure of the next 2-3 steps, return them together in one reply."},
    "fastest": {"label": "FASTEST", "settle": 0.25, "long_edge": 900, "batch": 5,
                "note": "HYPERDRIVE FASTEST: return up to 5 actions per reply whenever the next steps are certain; "
                        "keep verifying with a fresh screenshot after anything that changes the page layout."},
}
COUNTDOWN_S = 4.0
WAITS = {"send", "unsure"}                              # what a key may do after the countdown; everything else a key can set off needs a YES
MAX_CHAIN = 8
SITES = {"youtube": "youtube.com", "gmail": "mail.google.com", "github": "github.com", "google": "google.com",
         "maps": "maps.google.com", "calendar": "calendar.google.com", "drive": "drive.google.com",
         "chatgpt": "chatgpt.com", "claude": "claude.ai", "hugging face": "huggingface.co", "x": "x.com",
         "twitter": "x.com", "linkedin": "linkedin.com", "reddit": "reddit.com", "wikipedia": "wikipedia.org",
         "whatsapp": "web.whatsapp.com", "netflix": "netflix.com", "spotify": "open.spotify.com"}
SHORTCUTS = {
    "new tab": ["ctrl", "t"], "close tab": ["ctrl", "w"], "reopen tab": ["ctrl", "shift", "t"],
    "reopen closed tab": ["ctrl", "shift", "t"], "next tab": ["ctrl", "tab"], "previous tab": ["ctrl", "shift", "tab"],
    "new window": ["ctrl", "n"], "refresh": ["f5"], "reload": ["f5"], "go back": ["alt", "left"], "back": ["alt", "left"],
    "go forward": ["alt", "right"], "forward": ["alt", "right"], "copy": ["ctrl", "c"], "paste": ["ctrl", "v"],
    "cut": ["ctrl", "x"], "undo": ["ctrl", "z"], "redo": ["ctrl", "y"], "select all": ["ctrl", "a"],
    "save": ["ctrl", "s"], "find": ["ctrl", "f"], "zoom in": ["ctrl", "+"], "zoom out": ["ctrl", "-"],
    "reset zoom": ["ctrl", "0"], "switch window": ["alt", "tab"], "switch app": ["alt", "tab"],
    "show desktop": ["win", "d"], "minimize": ["win", "down"], "maximize": ["win", "up"],
    "snap left": ["win", "left"], "snap right": ["win", "right"], "full screen": ["f11"], "fullscreen": ["f11"],
    "address bar": ["ctrl", "l"], "mute": ["volumemute"], "unmute": ["volumemute"], "volume up": ["volumeup"],
    "volume down": ["volumedown"], "play": ["playpause"], "pause": ["playpause"], "play pause": ["playpause"],
    "escape": ["esc"], "enter": ["enter"], "screenshot": ["win", "shift", "s"], "task view": ["win", "tab"],
    "emoji": ["win", "."], "clipboard history": ["win", "v"], "file explorer": ["win", "e"], "settings": ["win", "i"],
    "top of page": ["ctrl", "home"], "bottom of page": ["ctrl", "end"], "page down": ["pagedown"], "page up": ["pageup"],
}
_SPLIT = re.compile(r"\s*(?:,\s*then\s+|\s+and\s+then\s+|\s+then\s+|;\s*|\s*→\s*)", re.I)
_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def _n(s: str | None, default: int) -> int:
    if not s:
        return default
    s = s.strip().lower()
    return int(s) if s.isdigit() else _NUM.get(s, default)


def _url(target: str) -> str | None:
    t = target.strip().strip(".").lower()
    if t in SITES:
        return "https://" + SITES[t]
    if re.match(r"^(https?://)?[\w-]+(\.[\w-]+)+(/\S*)?$", t):
        return t if t.startswith("http") else "https://" + t
    return None


_GENRE = (r"poem|haiku|song|rap|story|joke|letter|e-?mail|mail|message|note|text|reply|response|answer|list|report|summary|paragraph|sentence|essay|"
          r"article|post|tweet|caption|description|bio|blurb|speech|script|outline|intro|introduction|invitation|review|plan|agenda|function|program|"
          r"code|comment|formula|headline|title|line|verse|bullet|point|idea|question|word")
_COMPOSE = re.compile(rf"^(?:me\s+|us\s+)?(?:a|an|the|some|my|our|this|another|one|two|three|four|five|\d+)\s+(?:[\w'-]+\s+){{0,3}}?(?:{_GENRE})s?\b"
                      r"|^(?:about|something|back)\b|\bsummar|\b(?:reply|answer)\s+to\b", re.I)
_INTO = re.compile(r"\b(?:in|into|on|to)\s+(?:the\s+|my\s+)?[\w '-]{0,40}?(?:box|field|bar|input)$", re.I)


def composes(cmd: str) -> bool:
    """"write a poem about rain" asks for a text to be written; "type hello" (or anything in quotation marks) is the text itself."""
    verb, _, body = cmd.strip().partition(" ")
    if body.lower().startswith("text ") and verb.lower() == "enter":
        body = body[5:]
    if not body or body[0] in "\"'“”‘’":
        return False
    return bool(_COMPOSE.search(body)) or (verb.lower() == "write" and re.match(r"to\s+(?!do\b|be\b)\w", body, re.I) is not None)


def parse_one(cmd: str) -> dict | None:
    """One instant command → an action dict in the COMPUTER USE schema, or None (needs the agent)."""
    c = re.sub(r"\s+", " ", cmd).strip().rstrip(".!")
    c = re.sub(r"^(?:please |hey bucs,? |bucs,? |hyperdrive,? )+", "", c, flags=re.I)
    low = c.lower()
    if not low:
        return None
    m = re.match(r"^scroll (up|down|left|right)(?: by)?(?: (\d+|\w+))?(?: times| notches| clicks)?$", low)
    if m:
        return {"type": "scroll", "direction": m.group(1), "amount": max(1, min(30, _n(m.group(2), 5)))}
    if low in SHORTCUTS:
        return {"type": "key", "keys": list(SHORTCUTS[low])}
    m = re.match(r"^(?:press|hit|hotkey|shortcut) (.+?)(?: (\d+|\w+) times)?$", low)
    if m:
        keys = [k.strip() for k in re.split(r"\s*\+\s*|\s+plus\s+|-(?=\w)", m.group(1)) if k.strip()]
        keys = [core.KEY_ALIASES.get(k, k) for k in keys]
        for k in keys:
            if not (k in core.NAMED_KEYS or (len(k) == 1 and k.isprintable())):
                return None
        if frozenset(keys) in core.BLOCKED_COMBOS:
            return {"type": "blocked", "why": f"{'+'.join(keys)} is a protected system shortcut"}
        return {"type": "key", "keys": keys, "repeat": max(1, min(20, _n(m.group(2), 1)))}
    m = re.match(r"^(?:type|write|enter text) [\"“']?(.+?)[\"”']?$", c, re.I)
    if m and low.startswith(("type ", "write ", "enter text ")):
        text = m.group(1)
        if len(text) > core.MAX_TYPE or composes(c) or _INTO.search(c):
            return None                                  # to be written, or meant for one certain field
        return {"type": "type", "text": text}
    m = re.match(r"^(?:search(?: the web| google)?(?: for)?|google|look up) (.+)$", low)
    if m:
        q = m.group(1).strip()
        mm = re.match(r"^(.+?) on (youtube|github|wikipedia|hugging face|reddit|maps)$", q)
        if mm:
            q, where = mm.group(1), mm.group(2)
            base = {"youtube": "https://www.youtube.com/results?search_query=", "github": "https://github.com/search?q=",
                    "wikipedia": "https://en.wikipedia.org/w/index.php?search=", "hugging face": "https://huggingface.co/search/full-text?q=",
                    "reddit": "https://www.reddit.com/search/?q=", "maps": "https://www.google.com/maps/search/"}[where]
            return {"type": "open_url", "url": base + quote_plus(q)}
        return {"type": "open_url", "url": "https://www.google.com/search?q=" + quote_plus(q)}
    m = re.match(r"^(go to|open|visit|navigate to|launch|start|run) (.+)$", low)
    if m:
        target = m.group(2).strip()
        items = programs.CURRENT.items if programs.CURRENT and m.group(1) in ("open", "launch", "start", "run") else []
        what = re.sub(r"^(?:the|my) | (?:app|application|program)$", "", target)
        u = _url(re.sub(r"^(?:the|my) (?=.+ (?:website|site|page)$)| (?:website|site|page)$", "", target))
        if u and not programs.first(items, what, low):                # v10.2: an installed Spotify comes before its website, as for spoken commands
            return {"type": "open_url", "url": u}
        hits = programs.find(items, what, exact=True)
        if len(hits) == 1 and core.APP_NAME.fullmatch(hits[0]["name"]):
            return {"type": "open_app", "app": hits[0]["name"]}
        if re.match(r"^[\w .+-]{2,40}$", target) and len(target.split()) <= 4:
            return {"type": "open_app", "app": target}
        return None
    go = programs.switching(low)                         # v10.2: "switch to Word then type …"; an unknown name ("change to dark mode") is the agent's
    if go and (go[0] in win_actions.APPS or programs.CURRENT and programs.find(programs.CURRENT.items, go[0], exact=True)) and core.APP_NAME.fullmatch(go[0]):
        return {"type": "switch_app", "app": go[0]}
    m = re.match(r"^(?:wait|pause for|sleep)(?: for)? (\d+(?:\.\d+)?|\w+) ?(?:s|sec|secs|seconds?)?$", low)
    if m:
        v = m.group(1)
        sec = float(v) if re.match(r"^\d", v) else float(_NUM.get(v, 0))
        if 0 < sec <= 10:
            return {"type": "wait", "seconds": sec}
    return None


def parse(text: str) -> list[dict] | None:
    """A chain ("open notepad then type hi then press enter") → actions, or None if any part needs the agent."""
    parts = [p for p in _SPLIT.split(text.strip()) if p.strip()]
    if not parts or len(parts) > MAX_CHAIN:
        return None
    out = []
    for p in parts:
        a = parse_one(p)
        if a is None:
            return None
        out.append(a)
    return out


def validate(actions: list[dict]) -> list[dict]:
    """Run every parsed action through the COMPUTER USE schema (frame size irrelevant: no pointer)."""
    res = []
    for a in actions:
        if a["type"] == "blocked":
            raise core.ActionError(a["why"])
        res.append(core.validate_action(dict(a), 1280, 720))
    return res


def gate(actions: list[dict]) -> tuple[str, list[dict]]:
    """→ ("run" | "countdown" | "agent" | "refuse", per-action verdicts)."""
    verdicts, worst = [], "run"
    for a in actions:
        g = core.check_action(a, reasoning="")
        v = {"action": core.describe(a), "verdict": g.verdict, "category": g.category, "reason": g.reason}
        verdicts.append(v)
        if g.verdict == core.REFUSE:
            return "refuse", verdicts
        if g.verdict == core.APPROVE:
            worst = "countdown" if g.category == "send" and worst != "agent" else "agent"
    if worst == "run" and any(a["type"] == "type" for a in actions) and any(
            a["type"] == "key" and a["keys"] == ["enter"] for a in actions):
        worst = "countdown"                    # typing then ENTER submits something: give a beat to cancel
    return worst, verdicts


class Hyperdrive:
    def __init__(self, ctx) -> None:
        self.ctx = ctx
        self.st = ctx["state"]
        self.tier = "fast"
        self.runs: list[dict] = []
        self.pending: dict | None = None
        self.busy = False
        self.halt = asyncio.Event()            # STOP, for a chain that is running and for hands in the middle of a text
        self.inp = None
        self.executor = None                   # test seam: async (action) -> (ok, text)
        self.place: dict | None = None         # where the step under way lands, as the gate has judged it
        self.stats = {"instant": 0, "agent": 0, "actions": 0, "ms_total": 0.0, "cancelled": 0, "refused": 0}

    def engine(self):
        return self.st.get("computeruse")

    def _ends(self) -> None:
        """A run handed to the agent gets the agent's real end, step count and time."""
        eng = self.engine()
        ended = {x["id"]: x for x in (eng.history if eng else [])}
        for r in self.runs:
            x = ended.get(r.get("task_id")) if r["status"] == "agent running" else None
            if x:
                r.update(status=x["status"], ms=round((x["ended"] - x["started"]) * 1000), note=x["summary"] or x["error"], direct=x.get("direct"))

    def snapshot(self) -> dict:
        self._ends()
        n = self.stats["actions"]
        return {"ok": True, "tier": self.tier, "tiers": {k: {"label": v["label"], "settle": v["settle"],
                "long_edge": v["long_edge"], "batch": v["batch"]} for k, v in TIERS.items()},
                "busy": self.busy, "pending": self._pend_pub(), "runs": self.runs[:12],
                "stats": {**self.stats, "avg_ms": round(self.stats["ms_total"] / n, 1) if n else None},
                "engine": (self.engine().status() if self.engine() else "unavailable"),
                "countdown_s": COUNTDOWN_S, "shortcuts": sorted(SHORTCUTS), "sites": sorted(SITES)}

    def _pend_pub(self):
        p = self.pending
        if not p:
            return None
        return {"id": p["id"], "text": p["text"], "actions": p["descs"], "reason": p["reason"],
                "deadline": p["deadline"], "left": max(0.0, round(p["deadline"] - time.time(), 1))}

    async def _emit(self, **kw) -> None:
        hub = self.st.get("hub")
        if hub:
            try:
                await hub.broadcast({"type": "hyperdrive", **kw})
            except Exception:
                pass

    async def _audit(self, what: str, detail: str) -> None:
        try:
            r = self.ctx["audit"](what, detail[:300])
            if asyncio.iscoroutine(r):
                await r
        except Exception:
            pass

    async def _exec(self, a: dict) -> tuple[bool, str]:
        if self.executor is not None:
            return await self.executor(a)
        t = a["type"]
        if t == "wait":
            try:
                await asyncio.wait_for(self.halt.wait(), a["seconds"])
            except asyncio.TimeoutError:
                return True, "OK"
            raise core.Halted()
        if t == "open_url":
            import browser
            r = await asyncio.to_thread(browser.open_url, a["url"], False, False, 6)
            return bool(r.get("opened")), "opened" if r.get("opened") else r.get("error", "failed")
        if t in ("open_app", "switch_app"):
            import computeruse as cu
            ok, txt, _ = await asyncio.to_thread(cu._switch_app if t == "switch_app" else cu._open_app, a["app"])
            if not ok and t == "switch_app" and txt.startswith("no window"):
                ok, txt, _ = await asyncio.to_thread(cu._open_app, a["app"])                   # not open yet
            if ok and os.name != "nt":
                await asyncio.sleep(1.2)       # let the window take focus before typing into it; on Windows it is in front by now
            return ok, txt or "opened"
        import computeruse_screen as scr
        if self.inp is None:
            self.inp = await asyncio.to_thread(scr.Input)
        import computeruse as cu
        import sidekick
        why = sidekick.blocks(self.st, a, [self.inp.cursor()] if a["type"] == "scroll" else [])
        if why:
            return False, why
        ok, txt, _ = await asyncio.to_thread(cu._drive, self.inp, a, None, scr.Place(self.place, self.halt.is_set))
        return ok, txt

    async def go(self, text: str, tier: str | None = None) -> dict:
        text = re.sub(r"\s+", " ", text or "").strip()
        if not text or len(text) > 600:
            return {"ok": False, "error": "say or type what to do (up to 600 characters)"}
        if tier in TIERS:
            self.tier = tier
        eng = self.engine()
        if eng and eng.status() in core.ACTIVE:
            return {"ok": False, "error": "a COMPUTER USE task is running: stop it or wait for it"}
        if self.busy or self.pending:
            return {"ok": False, "error": "HYPERDRIVE is already doing something: cancel it first"}
        parsed = parse(text)
        if parsed is not None:
            try:
                actions = validate(parsed)
            except core.ActionError as e:
                self.stats["refused"] += 1
                return self._fail(text, "refused", [], str(e))
            verdict, gates = gate(actions)
            descs = [core.describe(a) for a in actions]
            if verdict == "refuse":
                self.stats["refused"] += 1
                why = next((g["reason"] for g in gates if g["verdict"] == core.REFUSE), "refused by the safety gate")
                await self._audit("hyperdrive.refused", f"{text[:120]} · {why}")
                return self._fail(text, "refused", descs, why)
            if verdict in ("agent", "countdown") and self._free([g for g in gates if g["verdict"] == core.APPROVE], text):
                verdict = "run"                                        # AUTOPILOT: neither a countdown nor a supervised task
            if verdict == "agent":
                why = next((g["reason"] for g in gates if g["verdict"] == core.APPROVE), "sensitive")
                return self._fail(text, "needs supervision", descs,
                                 f"Not run instantly: {why}. Run it as a COMPUTER USE task so you approve the step.")
            if verdict == "countdown":
                return await self._hold(text, actions, descs, next((g["reason"] for g in gates if g["verdict"] == core.APPROVE), "") or "this sends or submits something")
            return await self._run_instant(text, actions, descs)
        return await self._agent(text)

    def _free(self, gates: list, text: str) -> bool:
        """AUTOPILOT (autopilot.py): may all of these approvals be left out?"""
        import autopilot
        return autopilot.on(self.st) and all(autopilot.skips(self.st, g["category"], g["reason"], "hyperdrive") for g in gates or [{"category": "send", "reason": text}])

    async def _hold(self, text, actions, descs, why, steps=None, at=None, front=None) -> dict:
        """What sends or submits waits COUNTDOWN_S with CANCEL. `steps` = what the chain has done already, `at` and `front` = the place it goes on."""
        pid = uuid.uuid4().hex[:8]
        self.pending = {"id": pid, "text": text, "actions": actions, "descs": descs, "reason": why, "steps": steps or [], "at": at, "front": front,
                        "deadline": time.time() + COUNTDOWN_S}
        await self._emit(phase="countdown", pending=self._pend_pub())
        asyncio.get_running_loop().create_task(self._countdown(pid))
        return {"ok": True, "mode": "countdown", "pending": self._pend_pub()}

    async def _risk(self, a: dict):
        """v10.2: what this key or text does where the cursor is at this moment. The words of a chain can't tell, least of all after "switch to …"."""
        eng, self.place = self.engine(), None
        if not core.asks_cursor(a) or not hasattr(eng, "_cursor") or (self.executor is not None and eng.cursor_fn is None):
            return None
        self.place = await eng._cursor(a)
        return core.at_cursor(a, self.place) if self.place else None

    def _may(self, allowed: str):
        import autopilot
        return lambda r: r.category == allowed or r.verdict == core.APPROVE and autopilot.skips(self.st, r.category, r.reason, "hyperdrive", r.system)

    async def _parts(self, a: dict, allowed: str) -> tuple[bool, str]:
        """One step. A key that is pressed several times is judged again each time: the second Enter meets another button."""
        async def where(part):
            self.place = await self.engine()._cursor(part)
            return self.place
        ok, txt, *_ = await core.by_strokes(a, where, self._exec, self._may(allowed), self.place) if self.place else await self._exec(a)
        return ok, txt

    def stop(self) -> bool:
        """STOP: what waits is cancelled; a chain that is running ends where it is, a text in the middle of a word (v10.2.1). True: there was something."""
        waiting = bool(self.pending) and self.decide(self.pending["id"], now=False).get("ok", False)
        if self.busy:
            self.halt.set()
        return waiting or self.busy

    async def _or_stop(self, work):
        """This step, or STOP, whichever comes first. A thread cannot be cut off: its hands ask for STOP before every press, and what it opens stays open."""
        job, stop = asyncio.ensure_future(work), asyncio.ensure_future(self.halt.wait())
        try:
            await asyncio.wait({job, stop}, return_when=asyncio.FIRST_COMPLETED)
            if not job.done():
                await asyncio.wait({job}, timeout=0.3)         # how many letters were written?
            if not job.done():
                raise core.Halted()
            return job.result()
        finally:
            stop.cancel()
            job.cancel()

    async def _countdown(self, pid: str) -> None:
        while self.pending and self.pending["id"] == pid and time.time() < self.pending["deadline"]:
            await asyncio.sleep(0.1)
        p = self.pending
        if p and p["id"] == pid:
            self.pending = None
            if p["at"] and not await self.engine()._back(p["actions"][0], None, p["at"], p["front"]):          # NOW was clicked in the dashboard: back to the window it is meant for
                self._log(p["text"], "failed", p["descs"], "the window changed during the countdown, so nothing was sent", steps=p["steps"])
                await self._emit(phase="done", run=self.runs[0])
                return
            await self._run_instant(p["text"], p["actions"], p["descs"], after_countdown=True, steps=p["steps"])

    def decide(self, pid: str, now: bool) -> dict:
        p = self.pending
        if not p or p["id"] != pid:
            return {"ok": False, "error": "nothing is waiting"}
        if now:
            p["deadline"] = time.time()
            return {"ok": True, "decision": "now"}
        self.pending = None
        self.stats["cancelled"] += 1
        self._log(p["text"], "cancelled", p["descs"], "you cancelled it during the countdown", steps=p["steps"])
        asyncio.get_running_loop().create_task(self._emit(phase="cancelled"))
        return {"ok": True, "decision": "cancelled"}

    async def _run_instant(self, text, actions, descs, after_countdown=False, steps=None) -> dict:
        self.busy = True
        self.halt.clear()
        await self._audit("hyperdrive.instant", text[:200])
        t0 = time.perf_counter()
        steps, ok_all, held, status = list(steps or []), True, "", ""
        alone = len(actions) == 1 and not after_countdown      # "press enter": the person sees the window and names the key
        try:
            await self._emit(phase="working", text=text, actions=descs)
            for i, (a, d) in enumerate(zip(actions, descs)):
                risk, free = await self._or_stop(self._risk(a)), False
                if risk and risk.verdict == core.APPROVE and not risk.system:
                    import autopilot
                    free = autopilot.skips(self.st, risk.category, risk.reason, "hyperdrive")
                    if free:
                        await self._audit("hyperdrive.autopilot", f"{d} · {risk.reason}")
                may, risk = risk, None if free else risk
                writes = a["type"] == "type"                   # a text that would press something is in the wrong place: that is no question of waiting
                waits = bool(risk) and risk.category in WAITS and not writes
                if waits and not (alone or after_countdown):
                    return await self._hold(text, actions[i:], descs[i:], risk.reason, steps, self.place, await self.engine()._here())
                asks = core.from_system(self.place)            # a permission is given by a person, never by a key of BUCS
                if risk and not waits and not (alone and risk.category == "system" and not writes and not asks):
                    never, ok_all = risk.verdict == core.REFUSE, False
                    held = f"Not run instantly: {risk.reason}. " + ("" if never else "Answer it yourself first." if asks and steps else "Click into a text field first." if writes and not asks else "Press it yourself if that is what you want." if steps
                                                                    else "Run it as a COMPUTER USE task so you approve the step.")
                    status = "refused" if never else "held" if steps else "needs supervision"          # the last one starts the whole order again as a task that asks (talk.py)
                    await self._audit("hyperdrive.held", f"{text[:120]} · {risk.reason}")
                    steps.append({"action": d, "ok": False, "ms": 0, "result": held.strip()})
                    break
                s0 = time.perf_counter()
                try:
                    ok, txt = await self._or_stop(self._parts(a, may.category if may else ""))
                except core.Halted as h:
                    n = len(a.get("text") or "")
                    ok, txt = False, f"stopped by you{f' after {h.done} of {n} letters' if n else ''}"
                except Exception as e:
                    ok, txt = False, f"{type(e).__name__}: {e}"[:160]
                ms = round((time.perf_counter() - s0) * 1000, 1)
                steps.append({"action": d, "ok": ok, "ms": ms, "result": str(txt)[:160]})
                self.stats["actions"] += 1
                self.stats["ms_total"] += ms
                await self._emit(phase="step", action=d, ok=ok, ms=ms)
                if not ok or self.halt.is_set():
                    ok_all = ok and i == len(actions) - 1      # STOP came when everything was done: then it is done
                    break
        except core.Halted:
            ok_all = False
        except asyncio.CancelledError:                         # the order itself was cancelled ("stop", said while it runs)
            self.halt.set()
            asyncio.get_running_loop().create_task(self._emit(phase="done", run=self._stopped(text, descs, steps, t0)))
            raise
        finally:
            self.busy = False
        if self.halt.is_set() and not ok_all:
            run = self._stopped(text, descs, steps, t0)
            await self._audit("hyperdrive.stopped", text[:200])
            await self._emit(phase="done", run=run)
            return {"ok": False, "mode": "instant", "run": run, "error": run["note"], "status": "stopped"}
        total = round((time.perf_counter() - t0) * 1000, 1)
        self.stats["refused" if held else "instant"] += 1
        run = self._log(text, "done" if ok_all else "refused" if status == "refused" else "needs supervision" if held else "failed", descs, held.strip(), steps=steps, ms=total, mode="instant")
        await self._emit(phase="done", run=run)
        why = {"error": held.strip(), "status": status} if held else {} if ok_all else {"error": f"{steps[-1]['action']}: {steps[-1]['result']}", "status": "failed"}
        return {"ok": ok_all, "mode": "instant", "run": run, **why}

    def _stopped(self, text, descs, steps, t0) -> dict:
        self.stats["cancelled"] += 1
        done = sum(1 for s in steps if s["ok"])
        return self._log(text, "stopped", descs, f"You stopped it: {done} of {max(len(descs), len(steps))} steps were done.", steps=steps, ms=round((time.perf_counter() - t0) * 1000, 1))

    async def _agent(self, text: str) -> dict:
        eng = self.engine()
        if eng is None:
            return self._fail(text, "unavailable", [], "COMPUTER USE is not loaded on this install", mode="agent")
        tier = TIERS[self.tier]
        r = await eng.submit_task(text, source="hyperdrive", settle=tier["settle"], long_edge=tier["long_edge"])     # for this task only
        if not r.get("ok"):
            return self._fail(text, "refused", [], r.get("error", "COMPUTER USE refused"), mode="agent")
        if tier["note"] and eng.task is not None:
            eng.task["notes"].append(tier["note"])
        self.stats["agent"] += 1
        run = self._log(text, "agent running", [], f"{tier['label']} · {r.get('adapter', '')}", mode="agent",
                        task_id=r.get("task_id"))
        await self._emit(phase="agent", run=run)
        return {"ok": True, "mode": "agent", "run": run, "task_id": r.get("task_id")}

    def _log(self, text, status, descs, note, steps=None, ms=None, mode="instant", task_id=None) -> dict:
        run = {"id": uuid.uuid4().hex[:8], "ts": time.time(), "text": text, "status": status, "actions": descs,
               "note": note, "steps": steps or [], "ms": ms, "mode": mode, "tier": self.tier, "task_id": task_id}
        self.runs.insert(0, run)
        del self.runs[30:]
        return run

    def _fail(self, text, status, descs, note, mode="instant") -> dict:
        return {"ok": False, "error": note, "status": status, "run": self._log(text, status, descs, note, mode=mode)}


def get(ctx) -> Hyperdrive:
    h = ctx["state"].get("hyperdrive")
    if h is None:
        h = ctx["state"]["hyperdrive"] = Hyperdrive(ctx)
    return h


class GoReq(BaseModel):
    text: str
    tier: str | None = None


class DecideReq(BaseModel):
    id: str
    decision: str


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def guard(request: Request):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "HYPERDRIVE can only be driven from the host machine"}, status_code=403)
        return None

    @r.get("/api/hyperdrive")
    async def hd_state():
        return get(ctx).snapshot()

    @r.post("/api/hyperdrive/go")
    async def hd_go(req: GoReq, request: Request):
        g = guard(request)
        return g or await get(ctx).go(req.text, req.tier)

    @r.post("/api/hyperdrive/decide")
    async def hd_decide(req: DecideReq, request: Request):
        if req.decision == "cancel":                 # cancelling is never dangerous
            return get(ctx).decide(req.id, now=False)
        g = guard(request)
        return g or get(ctx).decide(req.id, now=req.decision == "now")

    @r.post("/api/hyperdrive/tier")
    async def hd_tier(body: dict, request: Request):
        g = guard(request)
        if g:
            return g
        t = str((body or {}).get("tier", ""))
        if t not in TIERS:
            return {"ok": False, "error": "tier must be precise, fast or fastest"}
        get(ctx).tier = t
        return {"ok": True, "tier": t}

    @r.post("/api/hyperdrive/stop")
    async def hd_stop():
        h = get(ctx)                                  # STOP is always allowed
        hit, eng = h.stop(), h.engine()
        res = eng.control("stop", "HYPERDRIVE stop") if eng else {"ok": False}
        return {"ok": True, "engine": res.get("ok", False), "stopped": hit or res.get("ok", False)}

    return r
