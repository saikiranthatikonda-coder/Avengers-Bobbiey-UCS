"""MISSION SWARM · one goal, the whole team, one cited answer (v9.13).

You give BUCS a goal ("plan my afternoon", "am I exposed to anything right now?", "what should I
know before tomorrow's trip?"). JARVIS:

1. PLANS: picks the specialists the goal needs (fixed keyword rules, shown in the plan) and
   gives each one a slice of the question;
2. GATHERS: every agent pulls the LIVE facts of its own domain through BUCS's API (agenda,
   headlines, threats, vitals, the 24-hour horizon, devices and fleet); each fact gets a
   source id [S1], [S2]…;
3. RUNS IN PARALLEL: each agent answers its slice from its facts only (the roster shows them
   working);
4. SYNTHESISES: VISION merges the answers into one recommendation that cites the facts it uses.

Progress is streamed live over the hub ({"type": "swarm"}), so the dashboard draws the run as
it happens. With no AI connected, the agents return their gathered facts unchanged and the
result says so: nothing is made up. Commander only, one run at a time, last 6 runs kept in
memory."""

import rights
import asyncio
import re
import time
import uuid

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

MAX_RUNS = 6
AGENT_TIMEOUT = 75.0
SYNTH_TIMEOUT = 90.0

SPECIALISTS = {
    "captain": {"label": "CAPTAIN", "domain": "your agenda and schedule", "words": r"plan|schedule|day|today|tomorrow|meeting|calendar|agenda|time|afternoon|morning|evening|week|trip|travel"},
    "thor":    {"label": "THOR", "domain": "weather, air and daylight for the next 24 hours", "words": r"weather|rain|outside|outdoor|walk|run|commute|travel|trip|plan|day|today|tomorrow|air|heat|umbrella"},
    "widow":   {"label": "BLACK WIDOW", "domain": "world and local headlines", "words": r"news|world|happening|market|brief|know|update|intel|research|situation"},
    "doom":    {"label": "DOOM", "domain": "security threats and exposure", "words": r"secur|threat|risk|exposed|attack|hack|safe|breach|vulnerab|incident|situation"},
    "hawkeye": {"label": "HAWKEYE", "domain": "this PC's vitals and health", "words": r"pc|computer|system|slow|performance|cpu|memory|disk|health|network|internet"},
    "hulk":    {"label": "HULK", "domain": "AI models and computing power", "words": r"model|ai\b|compute|power|gpu|ram|heavy|benchmark|brain"},
    "bob":     {"label": "BOB", "domain": "what waits for your decision", "words": r"decid|decision|approv|waiting|priorit|team|status|important|need"},
    "jarvis":  {"label": "JARVIS", "domain": "you: your place, your work and what BUCS remembers", "words": r"\bme\b|\bmy (?:work|project|focus|habit)|remember|where am i"},
    "vision":  {"label": "VISION", "domain": "patterns across everything", "words": r"pattern|summar|overview|big picture|insight|everything"},
    "stark":   {"label": "STARK", "domain": "devices, fleet computers and automation", "words": r"device|home|light|fleet|node|camera|automat|machine|hardware"},
}
SHORT = {"captain": "AGENDA", "thor": "WEATHER", "widow": "HEADLINES", "doom": "SECURITY", "hawkeye": "VITALS", "stark": "DEVICES", "hulk": "AI POWER", "bob": "DECISIONS", "jarvis": "PLANS", "vision": "MERGES"}
DEFAULT_TEAM = ("captain", "thor", "widow", "doom")


def plan(goal: str, chosen=()) -> list[dict]:
    g = goal.lower()
    named = [k for k in SPECIALISTS if k in set(chosen)]
    picked = named or [k for k, s in SPECIALISTS.items() if re.search(s["words"], g)]
    why = {k: "chosen by you" if named else "matches your words" for k in picked}
    for k in DEFAULT_TEAM:
        if named or len(picked) >= 3:
            break
        if k not in picked:
            picked.append(k)
            why[k] = "standing member of every sweep"
    picked = picked if named else picked[:6]
    return [{"agent": k, "label": SPECIALISTS[k]["label"], "domain": SPECIALISTS[k]["domain"], "why": why[k],
             "task": f"From {SPECIALISTS[k]['domain']}: what matters for \"{goal}\"?"} for k in picked]


def _hm(t) -> str:
    try:
        return time.strftime("%a %H:%M", time.localtime(float(t)))
    except Exception:
        return "?"


async def gather_facts(agent: str, c: httpx.AsyncClient, st) -> list[dict]:
    """Live facts for one agent's domain: [{"text", "source"}]."""
    facts: list[dict] = []
    add = lambda text, source: facts.append({"text": str(text)[:220], "source": source})
    try:
        if agent == "captain":
            a = (await c.get("/api/agenda")).json()
            evs = a.get("events") or []
            if not evs:
                add("No upcoming events in the connected calendars or the local agenda.", "agenda")
            for e in evs[:8]:
                add(f"{_hm(e.get('start_ts'))} · {e.get('title')} ({e.get('duration_min', 30)} min"
                    + (f", {e['location']}" if e.get("location") else "") + (", online" if e.get("meet_link") else "") + ")",
                    e.get("source") or "agenda")
            for t in (a.get("tasks") or [])[:4]:
                add(f"Open task: {t.get('title')}" + (f" (due {t['due']})" if t.get("due") else ""), "tasks")
        elif agent == "thor":
            h = (await c.get("/api/horizon")).json()
            if not h.get("ok"):
                add(f"Forecast unavailable: {h.get('error')}", "Open-Meteo")
            else:
                for line in h.get("summary") or []:
                    add(line, f"Open-Meteo · {h.get('place') or 'your location'}")
                for e in (h.get("events") or [])[:5]:
                    for f in e.get("flags") or []:
                        add(f"{e['title'][:50]} at {_hm(e['start_ts'])}: {f['text']}", "Open-Meteo × agenda")
                for f in (h.get("day_flags") or [])[:4]:
                    add(f["text"], "Open-Meteo")
        elif agent == "widow":
            news = st.get("news")
            items = list(getattr(news, "recent", []) or [])[:8] if news else []
            if not items:
                add("No headlines loaded yet.", "news feeds")
            for n in items:
                add(n.get("title") or "", n.get("source") or (n.get("site") if isinstance(n, dict) else "") or "news feeds")
        elif agent == "doom":
            t = (await c.get("/api/threats")).json()
            add(f"Risk score {t.get('risk_score', '?')} ({t.get('level', '?')}), {len(t.get('events') or [])} open threat events.", "BUCS threat monitor")
            for e in (t.get("events") or [])[:6]:
                add(f"[{(e.get('severity') or '').upper()}] {e.get('title')}", e.get("source") or "threat monitor")
            try:
                s = (await c.get("/api/secagent")).json()
                cnt = s.get("counts") or {}
                if cnt:
                    add("Security scan findings: " + ", ".join(f"{k} {v}" for k, v in cnt.items()), "DOOM security agent")
            except Exception:
                pass
        elif agent == "hawkeye":
            s = (await c.get("/api/status")).json()
            m = s.get("metrics") or {}
            if m:
                add(f"CPU {m.get('cpu')}%, memory {m.get('mem')}%, disk {m.get('disk')}%, network ↓{m.get('net_down')} ↑{m.get('net_up')} KB/s", "this PC (psutil)")
            h = (await c.get("/api/health")).json()
            bad = [f"{k}: {v.get('detail')}" for k, v in (h.get("checks") or {}).items() if v.get("status") in ("fail", "warn")]
            add("Health checks: " + ("; ".join(bad) if bad else "all passing"), "self-healing watchdog")
            n = (await c.get("/api/network")).json()
            if n.get("latency_ms") is not None:
                add(f"Internet latency {n['latency_ms']} ms, loss {n.get('loss_pct', 0)}%", "network probe")
        elif agent == "hulk":
            o = (await c.get("/api/offline-ai")).json()
            add(f"{len(o.get('models') or [])} free AI models are installed on this PC" + (f", ready in memory: {', '.join(o['loaded'])}" if o.get("loaded") else ", none is loaded") + ".", "Ollama")
            add(f"Memory: {o.get('free_gb')} of {o.get('ram_gb')} GB free.", "this PC (psutil)")
            for k, v in list((o.get("speeds") or {}).items())[:3]:
                add(f"{k}: first word after {v['first_ms']} ms, {v['per_s']} pieces of words a second", "speed test on this PC")
            b = getattr(st.get("brain"), "route_ms", {}) or {}
            for k, v in list(b.items())[:3]:
                add(f"Last answer by {k}: {v / 1000:.1f} s", "AI brain router")
        elif agent == "bob":
            t = [k for k, a in (st.get("team") or {}).items() if getattr(a, "status", "idle") not in ("idle", "standby")]
            add(f"{len(st.get('team') or {})} agents stand by, {len(t)} at work.", "Agent Army")
            evo = getattr(getattr(st.get("evolution"), "backlog", None), "items", {}) or {}
            wait = [i for i in evo.values() if i.get("stage") == "awaiting_approval"]
            add(f"{len(wait)} improvement{'' if len(wait) == 1 else 's'} of BUCS itself wait for your approval." if wait else "No improvement of BUCS itself waits for your approval.", "Evolution")
            d = (await c.get("/api/decisions")).json()
            for x in (d.get("proposals") or d.get("pending") or [])[:4]:
                add(f"Waits for you: {x.get('title') or x.get('action') or x.get('summary') or 'a proposal'}", "decisions")
        elif agent == "jarvis":
            m = st.get("memory")
            say = m.summary_text() if hasattr(m, "summary_text") else ""
            add(say or "Nothing is remembered about you yet.", "operator memory")
            add(f"It is {time.strftime('%A, %d %B, %H:%M')}.", "this PC's clock")
        elif agent == "vision":
            i = (await c.get("/api/insights")).json()
            for x in (i.get("insights") or i.get("items") or [])[:5]:
                add(x.get("text") or x.get("title") or x.get("msg") or "", x.get("source") or "insights")
            if not any(f["text"].strip() for f in facts):
                add("No pattern stands out in the last insights.", "insights")
        elif agent == "stark":
            f = (await c.get("/api/fleet")).json()
            nodes = f.get("nodes") or []
            add(f"{sum(1 for n in nodes if n.get('status') == 'online')} of {len(nodes)} fleet computers online.", "fleet reports")
            for n in nodes[:4]:
                add(f"{n.get('name')}: {n.get('status')}, last report {n.get('last_seen_sec')} s ago", "fleet reports")
            try:
                d = (await c.get("/api/devices")).json()
                devs = d.get("devices") or []
                if devs:
                    add(f"{len(devs)} smart devices connected", "smart home")
            except Exception:
                pass
    except Exception as e:
        add(f"Could not read this domain right now ({type(e).__name__}).", "BUCS API")
    return [f for f in facts if f["text"].strip()]


class Swarm:
    def __init__(self, st) -> None:
        self.st = st
        self.runs: list[dict] = []
        self.busy = False
        self.task: asyncio.Task | None = None

    def public(self) -> dict:
        return {"ok": True, "busy": self.busy, "runs": [{k: v for k, v in r.items() if k != "dev"} for r in self.runs[:MAX_RUNS]],      # which phone asked is told only by SHARED TASKS
               
                "specialists": {k: {"label": v["label"], "domain": v["domain"], "short": SHORT[k]} for k, v in SPECIALISTS.items()}}

    async def _emit(self, run: dict, **kw) -> None:
        hub = self.st.get("hub")
        if hub:
            try:
                await hub.broadcast({"type": "swarm", "run": run["id"], **kw})
            except Exception:
                pass

    async def _status(self, agent: str, status: str, note: str = "") -> None:
        a = (self.st.get("team") or {}).get(agent)
        if a is not None:
            try:
                await a.set_status(status, note)
            except Exception:
                pass

    def start(self, goal: str, app, agents=()) -> dict:
        goal = re.sub(r"\s+", " ", goal or "").strip()[:300]
        if len(goal) < 4:
            return {"ok": False, "error": "tell the team what you want, in a few words"}
        if self.busy:
            return {"ok": False, "error": "a mission is already running: wait for it to finish"}
        run = {"id": uuid.uuid4().hex[:10], "goal": goal, "started": time.time(), "status": "planning",
               "plan": plan(goal, agents), "agents": {}, "facts": [], "answer": None, "engine": None, "finished": None, "dev": rights.device()}
        self.runs.insert(0, run)
        del self.runs[MAX_RUNS:]
        self.busy = True
        self.task = asyncio.get_running_loop().create_task(self._run(run, app))
        return {"ok": True, "run": run}                             # the live one: ROUTINE FORGE waits on it (forge.py)

    def stop(self) -> bool:
        """EMERGENCY STOP: end the mission that is running."""
        if not self.busy or self.task is None or self.task.done():
            return False
        self.task.cancel()
        return True

    async def _run(self, run: dict, app) -> None:
        try:
            await self._exec(run, app)
        except Exception as e:
            run["status"], run["error"] = "failed", f"{type(e).__name__}: {e}"[:200]
            await self._emit(run, phase="failed", error=run["error"])
        except asyncio.CancelledError:                        # EMERGENCY STOP, or BUCS is closing
            run["status"], run["error"] = "failed", "stopped by you"
            asyncio.get_running_loop().create_task(self._emit(run, phase="failed", error=run["error"]))
            raise
        finally:
            run["finished"] = time.time()
            self.busy = False
            for p in run["plan"]:
                await self._status(p["agent"], "idle")
            await self._status("vision", "idle")
            await self._status("jarvis", "idle")

    async def _exec(self, run: dict, app) -> None:
        brain = self.st.get("brain")
        mode = getattr(brain, "mode", "offline") if brain else "offline"
        ai = mode in ("llm", "local-llm")
        run["engine"] = mode if ai else "facts only (no AI connected)"
        await self._status("jarvis", "working", "mission swarm: planning")
        await self._emit(run, phase="plan", plan=run["plan"], engine=run["engine"])
        run["status"] = "gathering"
        transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 0))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", timeout=30.0) as c:
            async def one(p):
                k = p["agent"]
                t0 = time.time()
                run["agents"][k] = {"status": "gathering", "facts": [], "answer": None, "ms": None}
                await self._status(k, "working", "mission swarm")
                await self._emit(run, phase="agent", agent=k, status="gathering")
                facts = await gather_facts(k, c, self.st)
                ids = []
                for f in facts:
                    sid = f"S{len(run['facts']) + 1}"
                    run["facts"].append({"id": sid, "agent": k, **f})
                    ids.append(sid)
                a = run["agents"][k]
                a["facts"] = ids
                a["status"] = "thinking"
                await self._emit(run, phase="agent", agent=k, status="thinking", facts=len(ids))
                block = "\n".join(f"[{i}] {run['facts'][int(i[1:]) - 1]['text']} ({run['facts'][int(i[1:]) - 1]['source']})" for i in ids)
                if ai and ids:
                    txt = await brain.think(
                        f"Mission goal: {run['goal']}\nYour slice: {p['task']}\nLive facts from your domain:\n{block}\n\n"
                        "Answer in at most 3 short sentences, using only these facts, and cite them like [S3]. "
                        "If the facts don't bear on the goal, say so in one sentence.",
                        system=f"You are {p['label']}, the {SPECIALISTS[k]['domain']} specialist of the BUCS team. Plain text.",
                        agent=k, timeout=AGENT_TIMEOUT)
                    txt = (txt or "").strip()
                    a["answer"] = txt[:700] if txt and not txt.startswith("[brain") else None
                if not a["answer"]:
                    a["answer"] = " ".join(f"{run['facts'][int(i[1:]) - 1]['text']} [{i}]" for i in ids[:5]) or "Nothing found in this domain."
                    a["ai"] = False
                else:
                    a["ai"] = True
                a["status"], a["ms"] = "done", round((time.time() - t0) * 1000)
                await self._status(k, "idle")
                await self._emit(run, phase="agent", agent=k, status="done", ms=a["ms"], answer=a["answer"], ai=a["ai"])
            await asyncio.gather(*(one(p) for p in run["plan"]))
        run["status"] = "synthesising"
        await self._status("vision", "working", "mission swarm: synthesis")
        await self._emit(run, phase="synth")
        answers = "\n".join(f"{SPECIALISTS[k]['label']}: {a['answer']}" for k, a in run["agents"].items())
        final = None
        if ai:
            txt = await brain.think(
                f"Mission goal: {run['goal']}\nYour team's findings (with fact citations):\n{answers}\n\n"
                "Merge them into ONE recommendation for me: start with the single most important thing to do, then at most "
                "4 short bullet points ('- '). Keep the [S#] citations of the facts you rely on. No facts that are not above.",
                system="You are VISION, the synthesizer of the BUCS team, reporting to the commander. Plain text.",
                agent="vision", timeout=SYNTH_TIMEOUT)
            txt = (txt or "").strip()
            final = txt[:1600] if txt and not txt.startswith("[brain") else None
        if not final:
            final = ("No AI is connected, so here is what the team found, unmerged:\n" if not ai else
                     "The AI didn't answer the synthesis; here is what the team found:\n") + \
                    "\n".join(f"- {SPECIALISTS[k]['label']}: {a['answer']}" for k, a in run["agents"].items())
            run["synth_ai"] = False
        else:
            run["synth_ai"] = True
        run["answer"], run["status"] = final, "done"
        await self._emit(run, phase="done", answer=final, synth_ai=run["synth_ai"], facts=run["facts"])


def get(st) -> Swarm:
    s = st.get("swarm")
    if s is None:
        s = st["swarm"] = Swarm(st)
    return s


class RunReq(BaseModel):
    goal: str
    agents: list[str] = []


class SayReq(BaseModel):
    run: str


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/swarm")
    async def swarm_state():
        d = get(ctx["state"]).public()
        if not ctx["commander"]():          # missions carry agenda titles and security findings
            d = {**d, "runs": [], "locked": True}
        return d

    @r.get("/api/swarm/facts/{agent}")
    async def swarm_facts(agent: str, request: Request):
        """v10.3: what one agent knows right now (its name in MISSION SWARM is a button)."""
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        if agent not in SPECIALISTS:
            return JSONResponse({"ok": False, "error": "no such agent"}, status_code=404)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=request.app, client=("127.0.0.1", 0)), base_url="http://127.0.0.1", timeout=20.0) as c:
            return {"ok": True, "facts": (await gather_facts(agent, c, ctx["state"]))[:8]}

    @r.post("/api/swarm/stop")
    async def swarm_stop():
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        return {"ok": True} if get(ctx["state"]).stop() else {"ok": False, "error": "no mission is running"}

    @r.post("/api/swarm/say")
    async def swarm_say(req: SayReq):
        run, tts = next((x for x in get(ctx["state"]).runs if x["id"] == req.run and x.get("answer")), None), ctx["state"].get("tts")
        if not ctx["commander"]() or run is None:
            return {"ok": False, "error": "there is no answer to read"}
        if tts is None or not tts.enabled or tts.muted:
            return {"ok": False, "error": "speech is off or muted"}
        await tts.say(re.sub(r"\s*\[S\d+\]", "", run["answer"])[:900], channel="conversation")
        return {"ok": True}

    @r.post("/api/swarm/run")
    async def swarm_run(req: RunReq, request: Request):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        res = get(ctx["state"]).start(req.goal, request.app, req.agents)
        if res.get("ok"):
            res = {**res, "run": {k: v for k, v in res["run"].items() if k != "dev"}}
            try:
                a = ctx["audit"]("swarm.run", req.goal[:120])
                if asyncio.iscoroutine(a):
                    await a
            except Exception:
                pass
        return res

    return r
