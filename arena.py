"""MODEL ARENA · the same prompt to every model you have, side by side (v9.14).

New models land every week. Instead of trusting a leaderboard, test them on YOUR questions:
one prompt goes to every connected model at the same moment (Claude through your login, the
local Ollama model, and every provider added in the LLM switch). Each answer is shown with its
measured time to answer and length. You vote for the best one; the tally builds your own
scoreboard (.update/arena.json, private).

Nothing is scored automatically and nothing is estimated: the time is measured on this PC and
the winner is whoever you pick. Commander + host machine only (cloud models cost money)."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

ROOT = Path(__file__).parent
FILE = ROOT / ".update" / "arena.json"
TIMEOUT = 90.0
MAX_CONTENDERS = 6
SYSTEM = "Answer the user's prompt as well as you can. Be concise and specific. Plain text."


class Arena:
    def __init__(self, st, path: Path = FILE) -> None:
        self.st = st
        self.path = path
        self.board = self._load()
        self.rounds: list[dict] = []
        self.busy = False
        self.callers = None                     # test seam: {id: async (prompt) -> str}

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
            atomic_write_text(self.path, json.dumps(self.board, indent=1))
        except Exception:
            pass

    def contenders(self) -> list[dict]:
        if self.callers is not None:
            return [{"id": k, "name": k, "tier": "test", "available": True} for k in self.callers]
        out = []
        brain, reg = self.st.get("brain"), self.st.get("providers")
        out.append({"id": "claude", "name": "Claude (your Claude login)", "tier": "cloud",
                    "available": getattr(brain, "mode", "") == "llm" and not getattr(brain, "cloud_locked", False)})
        loc = self.st.get("local_llm") or getattr(brain, "local_llm", None)
        out.append({"id": "ollama", "name": f"Ollama · {getattr(loc, 'model', '') or 'no model'}", "tier": "local",
                    "available": bool(loc and getattr(loc, "available", False) and getattr(loc, "model", ""))})
        if reg is not None:
            for p in reg.list():
                if p.get("builtin") or p.get("locked"):
                    continue
                out.append({"id": p["id"], "name": f"{p['name']} · {p.get('model', '')}", "tier": p.get("tier", ""), "available": True})
        return out

    async def _ask(self, cid: str, prompt: str) -> str | None:
        if self.callers is not None:
            return await self.callers[cid](prompt)
        brain, reg = self.st.get("brain"), self.st.get("providers")
        if cid == "claude":
            r = await brain._llm_call(prompt, SYSTEM, TIMEOUT)
            return None if not r or r.startswith("[brain") else r
        if cid == "ollama":
            loc = self.st.get("local_llm") or getattr(brain, "local_llm", None)
            return await loc.chat(prompt + " /no_think", system=SYSTEM, timeout=TIMEOUT, max_tokens=700)
        cl = reg.client(cid) if reg is not None else None
        return await cl.chat(prompt, system=SYSTEM, timeout=TIMEOUT, max_tokens=700) if cl else None

    async def run(self, prompt: str, ids: list[str] | None = None) -> dict:
        prompt = (prompt or "").strip()
        if not 3 <= len(prompt) <= 2000:
            return {"ok": False, "error": "write a prompt (3 to 2000 characters)"}
        if self.busy:
            return {"ok": False, "error": "a round is already running"}
        avail = [c for c in self.contenders() if c["available"]]
        if ids:
            avail = [c for c in avail if c["id"] in ids]
        avail = avail[:MAX_CONTENDERS]
        if len(avail) < 1:
            return {"ok": False, "error": "no model is connected: add one in the LLM switch or start Ollama"}
        self.busy = True
        rnd = {"id": uuid.uuid4().hex[:8], "prompt": prompt, "ts": time.time(), "answers": [], "winner": None}
        hub = self.st.get("hub")

        async def one(c):
            t0 = time.perf_counter()
            try:
                txt = await asyncio.wait_for(self._ask(c["id"], prompt), TIMEOUT + 5)
                err = None if txt else "no answer"
            except Exception as e:
                txt, err = None, f"{type(e).__name__}"
            ms = round((time.perf_counter() - t0) * 1000)
            a = {"id": c["id"], "name": c["name"], "tier": c["tier"], "text": (txt or "")[:4000], "error": err, "ms": ms,
                 "chars": len(txt or ""), "words": len((txt or "").split())}
            rnd["answers"].append(a)
            if hub:
                try:
                    await hub.broadcast({"type": "arena", "round": rnd["id"], "answer": a})
                except Exception:
                    pass
            return a
        try:
            await asyncio.gather(*(one(c) for c in avail))
        finally:
            self.busy = False
        rnd["answers"].sort(key=lambda a: (a["error"] is not None, a["ms"]))
        ok = [a for a in rnd["answers"] if not a["error"]]
        rnd["fastest"] = ok[0]["id"] if ok else None
        for a in rnd["answers"]:
            b = self.board.setdefault(a["id"], {"name": a["name"], "rounds": 0, "wins": 0, "ms_total": 0, "answered": 0})
            b["name"] = a["name"]
            b["rounds"] += 1
            if not a["error"]:
                b["answered"] += 1
                b["ms_total"] += a["ms"]
        self._save()
        self.rounds.insert(0, rnd)
        del self.rounds[10:]
        return {"ok": True, "round": rnd}

    def vote(self, rid: str, cid: str) -> dict:
        rnd = next((r for r in self.rounds if r["id"] == rid), None)
        if not rnd or not any(a["id"] == cid and not a["error"] for a in rnd["answers"]):
            return {"ok": False, "error": "unknown round or answer"}
        if rnd["winner"]:
            self.board.get(rnd["winner"], {}).update(wins=max(0, self.board.get(rnd["winner"], {}).get("wins", 1) - 1))
        rnd["winner"] = cid
        self.board.setdefault(cid, {"name": cid, "rounds": 0, "wins": 0, "ms_total": 0, "answered": 0})["wins"] += 1
        self._save()
        return {"ok": True, "winner": cid, "board": self.scoreboard()}

    def scoreboard(self) -> list[dict]:
        rows = []
        for cid, b in self.board.items():
            rows.append({"id": cid, "name": b.get("name", cid), "rounds": b.get("rounds", 0), "wins": b.get("wins", 0),
                         "win_rate": round(100 * b.get("wins", 0) / b["rounds"]) if b.get("rounds") else None,
                         "avg_ms": round(b["ms_total"] / b["answered"]) if b.get("answered") else None,
                         "answered": b.get("answered", 0)})
        return sorted(rows, key=lambda r: (-(r["wins"]), r["avg_ms"] or 1e12))

    def snapshot(self) -> dict:
        return {"ok": True, "busy": self.busy, "contenders": self.contenders(), "rounds": self.rounds[:5],
                "board": self.scoreboard()}


def get(st) -> Arena:
    a = st.get("arena")
    if a is None:
        a = st["arena"] = Arena(st)
    return a


class RunReq(BaseModel):
    prompt: str
    ids: list[str] | None = None


class VoteReq(BaseModel):
    round: str
    id: str


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def guard(request: Request):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "the arena runs from the host machine"}, status_code=403)
        return None

    @r.get("/api/arena")
    async def arena_state(request: Request):
        d = get(ctx["state"]).snapshot()
        if not ctx["commander"]():
            d = {**d, "rounds": []}               # your prompts stay yours
        return d

    @r.post("/api/arena/run")
    async def arena_run(req: RunReq, request: Request):
        g = guard(request)
        if g:
            return g
        try:
            a = ctx["audit"]("arena.run", req.prompt[:120])
            if asyncio.iscoroutine(a):
                await a
        except Exception:
            pass
        return await get(ctx["state"]).run(req.prompt, req.ids)

    @r.post("/api/arena/vote")
    async def arena_vote(req: VoteReq, request: Request):
        g = guard(request)
        return g or get(ctx["state"]).vote(req.round, req.id)

    return r
