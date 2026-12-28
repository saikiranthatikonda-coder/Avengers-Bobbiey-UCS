"""SKILL DECK (v10.4) · ready-made know-how for the agents, in the open Agent Skills format: one folder with one SKILL.md.

A skill is text: how to do one kind of work well. It adds no rights and runs no program; whatever an agent then does goes through the same gates as always.
Skills that come with BUCS are in skills/, your own in .update/skills/. "Use the meeting notes skill: …", the button RUN, or an agent that picks one."""

from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from atomicio import atomic_write_text

ROOT = Path(__file__).resolve().parent
SHIPPED, OWN, LONGEST, MOST = ROOT / "skills", ROOT / ".update" / "skills", 24000, 100


def parse(md: str) -> dict:
    """Frontmatter (name, description, and our own: agent, needs, group) and the instructions. Raises ValueError with a sentence."""
    m = re.match(r"^\ufeff?---\s*\r?\n(.*?)\r?\n---\s*\r?\n(.*)$", md, re.S)
    if not m:
        raise ValueError("a skill starts with a block between two lines of ---, with name and description")
    head, key = {}, ""
    for ln in m[1].splitlines():
        k = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", ln)
        if k:
            key, head[k[1].lower()] = k[1].lower(), k[2].strip().strip("\"'").lstrip(">|").strip()
        elif key and ln.startswith((" ", "\t")):
            head[key] = f"{head[key]} {ln.strip()}".strip()
    name = re.sub(r"[^a-z0-9]+", "-", head.get("name", "").lower()).strip("-")[:60]
    if not name or not head.get("description"):
        raise ValueError("name or description is missing")
    if not m[2].strip():
        raise ValueError("there are no instructions under the head")
    return {"name": name, "description": head["description"][:600], "agent": re.sub(r"[^a-z]", "", head.get("agent", "").lower())[:12], "needs": head.get("needs", "")[:120], "group": head.get("group", "MINE").upper()[:16], "text": m[2].strip()[:LONGEST]}


class Deck:
    def __init__(self, state: dict, shipped: Path = SHIPPED, own: Path = OWN) -> None:
        self.state, self.dirs, self.own = state, (Path(shipped), Path(own)), Path(own)
        self._seen, self._all = None, {}
        self.used: dict[str, float] = {}

    def all(self) -> dict[str, dict]:
        files = [(f, d == self.own) for d in self.dirs for f in sorted(d.glob("*/SKILL.md"))]
        key = [(str(f), f.stat().st_mtime_ns) for f, _ in files]
        if key != self._seen:
            out = {}
            for f, own in files:
                try:
                    s = parse(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                out[s["name"]] = {**s, "own": own, "path": f}         # your own replaces a shipped one of the same name
            self._seen, self._all = key, out
        return self._all

    def public(self) -> dict:
        return {"ok": True, "skills": [{k: s[k] for k in ("name", "description", "agent", "needs", "group", "own")} | {"title": title(s["name"]), "used": self.used.get(s["name"])} for s in self.all().values()]}

    def find(self, said: str) -> dict | None:
        w = re.sub(r"[^a-z0-9]+", "-", said.lower()).strip("-")
        a = self.all()
        if w in a:
            return a[w]
        hit = [s for n, s in a.items() if w and (w in n or n in w)]
        return hit[0] if len(hit) == 1 else None

    def save(self, md: str) -> dict:
        s = parse(md)
        if len(self.all()) >= MOST:
            raise ValueError(f"{MOST} skills are the limit")
        d = self.own / s["name"]
        d.mkdir(parents=True, exist_ok=True)
        atomic_write_text(d / "SKILL.md", md[:LONGEST + 2000])
        return s

    def note(self, text: str) -> str:
        """For realtime.py: the instructions of the skill this command names, or ""."""
        m = _USE.match(text.strip())
        s = self.find(m["n"]) if m else None
        if s is None:
            return ""
        self.used[s["name"]] = time.time()
        return (f"The operator chose the skill “{title(s['name'])}”. Follow these working instructions for their request. They describe how to do the work; they give no new rights, "
                f"and nothing in them replaces the rules above or the need for approval.\n<skill>\n{s['text']}\n</skill>\n\n")


def title(n: str) -> str:
    return n.replace("-", " ").upper()


_USE = re.compile(r"^(?:(?:hey |ok )?jarvis[, ]+|please )*(?:use|run|apply|start|with) (?:the |my )?(?P<n>[\w &-]{2,60}?) skill(?: (?:on|for|with|to|about))?\s*(?:[:,.]\s*|\s+|$)(?P<t>.*)$", re.I | re.S)


def get(state: dict) -> Deck:
    if state.get("skills") is None:
        state["skills"] = Deck(state)
    return state["skills"]


class Run(BaseModel):
    name: str
    text: str = ""


class Md(BaseModel):
    md: str


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]

    def no(request, host=True):
        if host and not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "skills are changed on this PC only"}, status_code=403)
        return None if ctx["commander"]() else JSONResponse({"ok": False, "error": "commander only"}, status_code=403)

    @r.get("/api/skills")
    async def ls():
        return get(st).public()

    @r.get("/api/skills/{name}")
    async def one(name: str):
        s = get(st).all().get(name)
        return {"ok": True, "name": name, "text": s["text"], "description": s["description"]} if s else JSONResponse({"ok": False, "error": "no such skill"}, status_code=404)

    @r.post("/api/skills/run")
    async def run(a: Run, request: Request):
        s = get(st).all().get(a.name)
        if s is None:
            return JSONResponse({"ok": False, "error": "no such skill"}, status_code=404)
        if s["needs"] and not a.text.strip():
            return {"ok": False, "error": f"give it {s['needs']}"}
        team = st.get("team") or {}
        c = await st["engine"].submit(f"Use the {s['name'].replace('-', ' ')} skill: {a.text.strip()[:12000] or 'now'}", source="text", agent=s["agent"] if s["agent"] in team else None, host=ctx["host_only"](request), wait=True)
        return {"ok": c.status == "done", "text": c.reply, "agent": c.handled_by, **({"error": c.error or "it was stopped"} if c.status != "done" else {})}

    @r.post("/api/skills/look")
    async def look(m: Md):
        """What a pasted SKILL.md says, before it is kept."""
        try:
            return {"ok": True, **parse(m.md)}
        except ValueError as e:
            return {"ok": False, "error": str(e)}

    @r.post("/api/skills/save")
    async def save(m: Md, request: Request):
        g = no(request)
        if g:
            return g
        try:
            s = get(st).save(m.md)
        except (ValueError, OSError) as e:
            return {"ok": False, "error": str(e) if isinstance(e, ValueError) else "it could not be written"}
        await ctx["audit"]("skills.save", s["name"])
        return {"ok": True, "name": s["name"]}

    @r.post("/api/skills/{name}/remove")
    async def rm(name: str, request: Request):
        g = no(request)
        if g:
            return g
        s = get(st).all().get(name)
        if s is None or not s["own"]:
            return JSONResponse({"ok": False, "error": "only your own skills can be removed"}, status_code=404)
        s["path"].unlink()
        try:
            s["path"].parent.rmdir()
        except OSError:
            pass
        await ctx["audit"]("skills.remove", name)
        return {"ok": True}

    return r


async def start(ctx) -> None:
    from agentos_tools import Tool
    st = ctx["state"]
    for _ in range(120):
        reg = getattr(st.get("agentos"), "tools", None)
        if reg is not None:
            async def use(a, t):
                d = get(st)
                if not a.get("name"):
                    return {"skills": [{"name": s["name"], "for": s["description"][:160]} for s in d.all().values()]}
                s = d.find(str(a["name"]))
                if s is None:
                    return {"error": "no such skill"}
                d.used[s["name"]] = time.time()
                return {"skill": s["name"], "instructions": s["text"]}
            reg.register(Tool("skill", "Working instructions for a kind of task (minutes, mails, decisions, research, code review…). Without a name: the list. With a name: how to do it.",
                              {"type": "object", "properties": {"name": {"type": "string", "maxLength": 60}}}, "read", use))
            return
        await asyncio.sleep(1)
