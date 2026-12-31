"""ROUTINE FORGE · AI briefings and missions on a schedule, written in plain English (v9.16).

Type what you want and when, the way you'd say it:

    every weekday at 8am brief me
    every day at 7:30 pm ask captain what's left on my plate tomorrow
    every 2 hours ask doom if anything new threatens me
    on mondays at 9 plan my week

BUCS shows how it understood the sentence (schedule + job) before you save it. When a routine is
due, the job runs on its own and its result lands in the ROUTINE INBOX (and is pushed live to
the dashboard).

Three job kinds:
- brief   live digest from BUCS's own feeds (agenda, 24-hour horizon, threats, Truth score, new
          AI releases), every line with its source; merged by the AI when one is connected.
- ask     a question to one agent (@jarvis by default).
- mission a full Mission Swarm run.

Safety: a routine never drives the mouse or keyboard. Sentences that ask for device actions
("open…", "click…", "send…", "buy…") are refused: unattended PC control is HYPERDRIVE's job,
live, with its countdown and STOP. Missed runs while BUCS was off are not replayed in a burst.
Commander only. Definitions and the last results live in .update/forge.json (private,
gitignored)."""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from brain import OWN_WORK

ROOT = Path(__file__).parent
FILE = ROOT / ".update" / "forge.json"
MAX_ROUTINES = 12
MAX_RESULTS = 25
MIN_EVERY_MIN = 15
TICK_S = 20

AGENTS = {"jarvis": "JARVIS", "captain": "CAPTAIN", "stark": "STARK", "widow": "BLACK WIDOW", "hawkeye": "HAWKEYE",
          "hulk": "HULK", "thor": "THOR", "vision": "VISION", "doom": "DOOM", "bob": "BOB"}
DAY_NAMES = {"monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2, "thursday": 3, "thu": 3,
             "thurs": 3, "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6}
PARTS = {"morning": (8, 0), "afternoon": (14, 0), "evening": (19, 0), "night": (21, 0)}
DEVICE = re.compile(r"(^|\b(and|then|to)\s+)(open|click|type|press|close|launch|start|run|delete|remove|send|email|message|"
                    r"post|buy|order|pay|purchase|install|uninstall|shut ?down|restart|reboot|move|drag|scroll|turn (on|off)|"
                    r"switch (on|off)|lock|unlock|transfer|book)\b", re.I)
BRIEF = re.compile(r"\b(digest|brief(ing)?|sitrep|situation report|status report|morning report|evening report|catch me up|"
                   r"what'?s new|round ?up|recap)\b", re.I)
MISSION = re.compile(r"^(plan|mission|swarm)\b|\bplan my\b|\b(run|start) a mission\b", re.I)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip(" ,.;:-")


def parse(text: str) -> dict:
    """Plain English → {ok, schedule, job, summary} or {ok: False, error}. Pure; no side effects."""
    src = _clean(text)[:300]
    if len(src) < 6:
        return {"ok": False, "error": "say what to do and when, e.g. \"every weekday at 8am brief me\""}
    s = src.lower()
    rest = s
    sched: dict = {}

    m = re.search(r"\bevery\s+(\d{1,3})\s*(m|min|mins|minutes?|h|hr|hrs|hours?)\b", rest)
    if m:
        n = int(m.group(1)) * (60 if m.group(2).startswith("h") else 1)
        if n < MIN_EVERY_MIN:
            return {"ok": False, "error": f"the shortest repeat is every {MIN_EVERY_MIN} minutes"}
        if n > 24 * 60:
            return {"ok": False, "error": "for longer gaps, use a day and a time (e.g. \"on mondays at 9\")"}
        sched = {"kind": "every", "every_min": n}
        rest = rest.replace(m.group(0), " ")
    elif re.search(r"\b(hourly|every hour)\b", rest):
        sched = {"kind": "every", "every_min": 60}
        rest = re.sub(r"\b(hourly|every hour)\b", " ", rest)
    else:
        days = None
        dm = re.search(r"\b(on\s+|every\s+)?(weekdays?|weekends?|work ?days?)\b", rest)
        if dm:
            days = [5, 6] if dm.group(2).startswith("weekend") else [0, 1, 2, 3, 4]
            rest = rest.replace(dm.group(0), " ")
        else:
            found = []
            for mm in re.finditer(r"\b(?:on\s+|every\s+)?(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs(?:day)?)?|"
                                  r"fri(?:day)?|sat(?:urday)?|sun(?:day)?)s?\b", rest):
                found.append(DAY_NAMES[mm.group(1)])
            if found:
                days = sorted(set(found))
                rest = re.sub(r"\b(?:on\s+|every\s+)?(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs(?:day)?)?|"
                              r"fri(?:day)?|sat(?:urday)?|sun(?:day)?)s?\b(\s*(and|,)\s*)?", " ", rest)
        daily = re.search(r"\b(every ?day|daily|each day|every (morning|afternoon|evening|night)|each (morning|evening|night))\b", rest)
        if daily:
            rest = rest.replace(daily.group(0), " ")
            if days is None:
                days = list(range(7))
        hh = mm_ = None
        tm = re.search(r"\b(?:at|@)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?(?![\d:])", rest) or \
            re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)(?![\w])", rest) or \
            re.search(r"\b(\d{1,2}):(\d{2})()\b", rest)
        if tm:
            hh, mm_ = int(tm.group(1)), int(tm.group(2) or 0)
            ap = (tm.group(3) or "").replace(".", "")
            if ap == "pm" and hh < 12:
                hh += 12
            elif ap == "am" and hh == 12:
                hh = 0
            if hh > 23 or mm_ > 59:
                return {"ok": False, "error": "that time doesn't exist; try \"at 8am\" or \"at 19:30\""}
            rest = rest.replace(tm.group(0), " ")
        elif re.search(r"\b(at )?noon\b", rest):
            hh, mm_ = 12, 0
            rest = re.sub(r"\b(at )?noon\b", " ", rest)
        else:
            pm = re.search(r"\b(?:in the |every |each )?(morning|afternoon|evening|night)\b", (daily.group(0) if daily else "") + " " + rest)
            if pm:
                hh, mm_ = PARTS[pm.group(1)]
                rest = re.sub(r"\b(in the |every |each )?(morning|afternoon|evening|night)\b", " ", rest)
        if days is None and hh is None:
            return {"ok": False, "error": "say when: \"every day at 8am\", \"on mondays at 9\" or \"every 2 hours\""}
        if hh is None:
            return {"ok": False, "error": "say what time, e.g. \"at 8am\""}
        sched = {"kind": "days", "days": days if days is not None else list(range(7)), "hh": hh, "mm": mm_}

    rest = _clean(re.sub(r"^\s*(,|and|then|to|please)\s+", " ", re.sub(r"\s+", " ", rest)))
    rest = _clean(re.sub(r"^(and|then|to|please)\s+", "", rest))
    if DEVICE.search(re.sub(r"^(run|start) a mission\b", "mission", rest)):
        return {"ok": False, "error": "routines never drive your mouse or keyboard on their own. Use HYPERDRIVE for that, live, "
                                      "where you can see and stop it. Routines can brief you, ask an agent, or run a mission."}
    low = src.lower()
    orig = lambda t: src[low.find(t):low.find(t) + len(t)] if t and low.find(t) >= 0 else t   # keep the user's casing
    job: dict
    am = re.match(r"^(?:ask|have|tell|get)?\s*@?(jarvis|captain|stark|black widow|widow|hawkeye|hulk|thor|vision|doom|bob)\b[\s,:]*(?:to\s+)?(.*)$", rest)
    if am and (rest.startswith("@") or re.match(r"^(ask|have|tell|get)\b", rest)):
        k = "widow" if "widow" in am.group(1) else am.group(1)
        q = _clean(am.group(2))
        if len(q) < 4:
            return {"ok": False, "error": f"what should {AGENTS[k]} answer?"}
        job = {"kind": "ask", "agent": k, "prompt": orig(q)}
    elif BRIEF.search(rest) or not rest:
        job = {"kind": "brief", "focus": _clean(re.sub(r"\b(me|my|on|about|the|a|an|give|send|up)\b", " ", BRIEF.sub(" ", rest)))[:80]}
    elif MISSION.search(rest):
        goal = _clean(re.sub(r"^(run a mission( to)?|start a mission( to)?|mission( to)?|swarm( to)?)\s*", "", rest))
        if len(goal) < 4:
            return {"ok": False, "error": "what is the mission's goal?"}
        job = {"kind": "mission", "goal": orig(goal)}
    else:
        if len(rest) < 4:
            return {"ok": False, "error": "what should the routine do?"}
        job = {"kind": "ask", "agent": "jarvis", "prompt": orig(rest)}
    return {"ok": True, "schedule": sched, "job": job, "summary": f"{describe_schedule(sched)} → {describe_job(job)}", "text": src}


def describe_schedule(s: dict) -> str:
    if s.get("kind") == "every":
        n = s["every_min"]
        return f"every {n // 60} h" + (f" {n % 60} min" if n % 60 else "") if n >= 60 else f"every {n} min"
    days = s.get("days") or []
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    d = "every day" if len(days) == 7 else "weekdays" if days == [0, 1, 2, 3, 4] else "weekends" if days == [5, 6] else \
        ", ".join(names[i] for i in days)
    return f"{d} at {s['hh']:02d}:{s['mm']:02d}"


def describe_job(j: dict) -> str:
    if j["kind"] == "ask":
        return f"ask {AGENTS.get(j['agent'], j['agent'])}: \"{j['prompt']}\""
    if j["kind"] == "mission":
        return f"Mission Swarm: \"{j['goal']}\""
    return "live briefing" + (f" (focus: {j['focus']})" if j.get("focus") else "")


def next_run(sched: dict, now: float, last: float | None = None) -> float:
    if sched.get("kind") == "every":
        step = sched["every_min"] * 60
        base = last if last and last + step > now else now
        return base + step
    cur = datetime.fromtimestamp(now)
    for add in range(0, 8):
        d = (cur + timedelta(days=add)).replace(hour=sched["hh"], minute=sched["mm"], second=0, microsecond=0)
        if d.weekday() in sched["days"] and d.timestamp() > now + 1:
            return d.timestamp()
    return now + 86400


class Routines:
    def __init__(self, st, path: Path = FILE) -> None:
        self.st = st
        self.path = path
        d = self._load()
        self.items: list[dict] = d.get("routines") or []
        self.results: list[dict] = d.get("results") or []
        self.running: set[str] = set()
        self.app = None
        self.clock = time.time                   # test seam
        self.executor = None                     # test seam: async (routine) -> result dict
        now = self.clock()
        for r in self.items:                     # no burst of missed runs after downtime
            r["next_run"] = next_run(r["schedule"], now, r.get("last_run"))

    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _save(self) -> None:
        try:
            from atomicio import atomic_write_text
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.path, json.dumps({"routines": self.items, "results": self.results[:MAX_RESULTS]}, indent=1))
        except Exception:
            pass

    def snapshot(self) -> dict:
        return {"ok": True, "routines": self.items, "results": self.results[:MAX_RESULTS], "running": sorted(self.running),
                "limits": {"max": MAX_ROUTINES, "min_every_min": MIN_EVERY_MIN}}

    def add(self, text: str) -> dict:
        p = parse(text)
        if not p["ok"]:
            return p
        if len(self.items) >= MAX_ROUTINES:
            return {"ok": False, "error": f"up to {MAX_ROUTINES} routines; delete one first"}
        now = self.clock()
        r = {"id": uuid.uuid4().hex[:8], "text": p["text"], "summary": p["summary"], "schedule": p["schedule"], "job": p["job"],
             "enabled": True, "created": now, "last_run": None, "runs": 0, "next_run": next_run(p["schedule"], now)}
        self.items.append(r)
        self._save()
        return {"ok": True, "routine": r}

    def toggle(self, rid: str, on: bool | None = None) -> dict:
        r = next((x for x in self.items if x["id"] == rid), None)
        if not r:
            return {"ok": False, "error": "unknown routine"}
        r["enabled"] = (not r["enabled"]) if on is None else bool(on)
        if r["enabled"]:
            r["next_run"] = next_run(r["schedule"], self.clock(), r.get("last_run"))
        self._save()
        return {"ok": True, "routine": r}

    def delete(self, rid: str) -> dict:
        n = len(self.items)
        self.items = [x for x in self.items if x["id"] != rid]
        if len(self.items) == n:
            return {"ok": False, "error": "unknown routine"}
        self._save()
        return {"ok": True}

    async def _emit(self, **kw) -> None:
        hub = self.st.get("hub")
        if hub:
            try:
                await hub.broadcast({"type": "forge", **kw})
            except Exception:
                pass

    async def run_now(self, rid: str) -> dict:
        r = next((x for x in self.items if x["id"] == rid), None)
        if not r:
            return {"ok": False, "error": "unknown routine"}
        if rid in self.running:
            return {"ok": False, "error": "already running"}
        asyncio.get_running_loop().create_task(self._fire(r, manual=True))
        return {"ok": True, "started": rid}

    async def tick(self) -> int:
        now, fired = self.clock(), 0
        for r in list(self.items):
            if r.get("enabled") and r.get("next_run") and r["next_run"] <= now and r["id"] not in self.running:
                r["next_run"] = next_run(r["schedule"], now, now)
                await self._fire(r)
                fired += 1
        return fired

    async def _fire(self, r: dict, manual: bool = False) -> dict:
        OWN_WORK.set(False)                                    # the operator ordered this question, for this hour
        self.running.add(r["id"])
        t0 = time.perf_counter()
        await self._emit(phase="start", id=r["id"], summary=r["summary"])
        try:
            res = await (self.executor(r) if self.executor else self._execute(r))
        except Exception as e:
            res = {"ok": False, "mode": "error", "text": f"The routine failed: {type(e).__name__}."}
        finally:
            self.running.discard(r["id"])
        out = {"id": uuid.uuid4().hex[:8], "routine": r["id"], "summary": r["summary"], "kind": r["job"]["kind"],
               "ts": self.clock(), "ms": round((time.perf_counter() - t0) * 1000), "manual": manual,
               "ok": bool(res.get("ok", True)), "mode": res.get("mode", ""), "text": str(res.get("text") or "")[:2400],
               "facts": (res.get("facts") or [])[:16]}
        r["last_run"], r["runs"] = out["ts"], r.get("runs", 0) + 1
        self.results.insert(0, out)
        del self.results[MAX_RESULTS:]
        self._save()
        await self._emit(phase="done", result=out)
        return out

    def _ai(self) -> bool:
        brain = self.st.get("brain")
        return bool(brain) and (getattr(brain, "mode", "offline") in ("llm", "local-llm") or getattr(brain, "provider", None) is not None)

    async def _execute(self, r: dict) -> dict:
        job, brain = r["job"], self.st.get("brain")
        if job["kind"] == "ask":
            if not self._ai():
                return {"ok": False, "mode": "no-ai", "text": "No AI is connected, so this question wasn't answered. Connect Claude or start Ollama."}
            k = job["agent"]
            txt = await brain.think(job["prompt"], system=f"You are {AGENTS[k]} of the BUCS team, answering a scheduled question from "
                                                         "the commander. Be concise and specific. Plain text.", agent=k, timeout=90)
            txt = (txt or "").strip()
            if not txt or txt.startswith("[brain"):
                return {"ok": False, "mode": "ai", "text": "The AI didn't answer this time."}
            return {"ok": True, "mode": "ai", "text": txt}
        if self.app is None:
            return {"ok": False, "mode": "error", "text": "BUCS is still starting."}
        if job["kind"] == "mission":
            import swarm
            sw = swarm.get(self.st)
            for _ in range(30):                  # wait up to ~5 min for a running mission to finish
                if not sw.busy:
                    break
                await asyncio.sleep(10)
            res = sw.start(job["goal"], self.app)
            if not res.get("ok"):
                return {"ok": False, "mode": "mission", "text": res.get("error", "mission could not start")}
            run = res["run"]
            for _ in range(80):
                if run.get("status") in ("done", "failed"):
                    break
                await asyncio.sleep(3)
            return {"ok": run.get("status") == "done", "mode": "mission", "text": run.get("answer") or run.get("error") or "mission timed out",
                    "facts": [{"text": f["text"], "source": f["source"]} for f in run.get("facts", [])]}
        return await self._brief(job.get("focus", ""))

    async def _brief(self, focus: str) -> dict:
        import swarm
        facts: list[dict] = []
        transport = httpx.ASGITransport(app=self.app, client=("127.0.0.1", 0))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", timeout=30.0) as c:
            for agent in ("captain", "thor", "doom"):
                facts += (await swarm.gather_facts(agent, c, self.st))[:5]
            try:
                t = (await c.get("/api/truth")).json()
                if t.get("score") is not None:
                    facts.append({"text": f"Truth Engine: {t['score']}% of {t.get('counted', 0)} live feeds are fresh and verified.", "source": "Truth Engine"})
            except Exception:
                pass
            try:
                f = (await c.get("/api/frontier")).json()
                new = [it for k in ("releases", "models", "repos") for it in ((f.get(k) or {}).get("items") or []) if it.get("new")]
                if f.get("ok"):
                    facts.append({"text": f"{f.get('new_count', 0)} new AI releases, models and repos since you last looked.", "source": "AI Frontier (GitHub, Hugging Face)"})
                for it in new[:3]:
                    nm = f"{it['repo']} {it.get('tag', '')}".strip() if it.get("repo") else (it.get("name") or "")
                    facts.append({"text": f"New: {nm}", "source": "AI Frontier"})
            except Exception:
                pass
        facts = [x for x in facts if x.get("text")][:16]
        block = "\n".join(f"[S{i + 1}] {x['text']} ({x['source']})" for i, x in enumerate(facts))
        if self._ai() and facts:
            brain = self.st.get("brain")
            txt = await brain.think(
                f"Scheduled briefing for the commander{(' (focus: ' + focus + ')') if focus else ''}. Live facts:\n{block}\n\n"
                "Write the briefing: first line, the one thing that matters most; then up to 5 short '- ' bullets. Cite facts like [S2]. "
                "Use only these facts.", system="You are JARVIS, delivering a scheduled briefing. Plain text.", agent="jarvis", timeout=90)
            txt = (txt or "").strip()
            if txt and not txt.startswith("[brain"):
                return {"ok": True, "mode": "ai", "text": txt, "facts": facts}
        return {"ok": True, "mode": "facts", "facts": facts,
                "text": ("No AI is connected, so here are the live facts unmerged:\n" if not self._ai() else "The AI didn't answer; here are the live facts:\n")
                + "\n".join(f"- {x['text']} [S{i + 1}]" for i, x in enumerate(facts))}

    async def loop(self) -> None:
        await asyncio.sleep(15)
        while True:
            try:
                await self.tick()
            except Exception:
                pass
            await asyncio.sleep(TICK_S)


def get(st) -> Routines:
    r = st.get("forge")
    if r is None:
        r = st["forge"] = Routines(st)
    return r


async def start(ctx) -> None:
    rt = get(ctx["state"])
    rt.app = ctx.get("app")
    await rt.loop()


class TextReq(BaseModel):
    text: str


class IdReq(BaseModel):
    id: str
    on: bool | None = None


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def deny():
        return None if ctx["commander"]() else JSONResponse({"ok": False, "error": "commander only"}, status_code=403)

    async def audit(action, detail):
        try:
            a = ctx["audit"](action, detail[:120])
            if asyncio.iscoroutine(a):
                await a
        except Exception:
            pass

    @r.get("/api/forge")
    async def forge_state(request: Request):
        rt = get(ctx["state"])
        rt.app = rt.app or request.app
        if not ctx["commander"]():                # schedules and answers are private
            return {"ok": True, "locked": True, "routines": [], "results": [], "running": []}
        return rt.snapshot()

    @r.post("/api/forge/parse")
    async def forge_parse(req: TextReq):
        return deny() or parse(req.text)

    @r.post("/api/forge")
    async def forge_add(req: TextReq, request: Request):
        d = deny()
        if d:
            return d
        rt = get(ctx["state"])
        rt.app = rt.app or request.app
        res = rt.add(req.text)
        if res.get("ok"):
            await audit("forge.add", res["routine"]["summary"])
        return res

    @r.post("/api/forge/toggle")
    async def forge_toggle(req: IdReq):
        return deny() or get(ctx["state"]).toggle(req.id, req.on)

    @r.post("/api/forge/delete")
    async def forge_delete(req: IdReq):
        d = deny()
        if d:
            return d
        await audit("forge.delete", req.id)
        return get(ctx["state"]).delete(req.id)

    @r.post("/api/forge/run")
    async def forge_run(req: IdReq, request: Request):
        d = deny()
        if d:
            return d
        rt = get(ctx["state"])
        rt.app = rt.app or request.app
        await audit("forge.run", req.id)
        return await rt.run_now(req.id)

    return r
