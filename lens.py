"""AI LENS · one click explains any section of the dashboard (v9.16).

Every section frame gets a ✦ LENS button. Pressing it sends the text that section is showing
RIGHT NOW (what you can already see, nothing hidden) to the brain you have selected, which
answers in plain words: what the panel says, what stands out, and the next step if the panel
suggests one.

Rules:
- The model is told to use only the panel's text, so it can't add numbers that aren't there.
- With no AI connected, LENS still works: it pulls out the panel's readings (lines with
  numbers) and its warnings (lines that say error, warning, offline…) word for word, and says
  that no AI was used. Nothing is invented.
- Commander only. Identical panel text within 90 s reuses the last answer (no repeat cost)."""

from __future__ import annotations

import asyncio
import hashlib
import re
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

MAX_TEXT = 6000
CACHE_S = 90
AI_TIMEOUT = 60.0

ALERT = re.compile(r"\b(error|errors|fail(ed|ing|ure)?|warn(ing)?|critical|alert|offline|down|denied|expired|blocked|"
                   r"high risk|severe|breach|unreachable|refused|stale|overdue|missing)\b", re.I)
NO_ALERT = re.compile(r"\bno (server )?(errors?|alerts?|warnings?|threats?|failures?)\b|all passing|\b0 (open )?"
                      r"(errors?|alerts?|warnings?|stale|down|fail\w*|offline|blocked|expired|missing|denied|critical|overdue)\b", re.I)
NUMBER = re.compile(r"\d")
LOADING = re.compile(r"\b(loading|connecting|fetching)\b", re.I)
SYSTEM = ("You are VISION, the explainer of the BUCS command dashboard. You are shown the exact text one dashboard "
          "panel is displaying. Explain it to its owner in plain words. Use ONLY that text: never add numbers, names "
          "or facts that are not in it. If the panel is empty or still loading, say so. Plain text, no markdown headings.")


def _lines(text: str) -> list[str]:
    seen, out = set(), []
    for raw in (text or "").splitlines():
        ln = re.sub(r"\s+", " ", raw).strip(" ·|•-–—\t")
        if len(ln) < 3 or ln.lower() in seen:
            continue
        if len(ln) <= 14 and ln.isupper() and not NUMBER.search(ln):   # button and header labels
            continue
        seen.add(ln.lower())
        out.append(ln[:200])
    return out


def extract(text: str) -> dict:
    """Word-for-word readings and warnings from a panel. Deterministic; no AI."""
    lines = _lines(text)
    alerts = [ln for ln in lines if ALERT.search(ln) and not NO_ALERT.search(ln)
              and len(ln) <= 140 and len(ln.split()) <= 20][:4]       # long explanatory sentences aren't alerts
    readings = [ln for ln in lines if NUMBER.search(ln) and ln not in alerts and len(ln) <= 160][:6]
    return {"lines": len(lines), "readings": readings, "alerts": alerts}


class Lens:
    def __init__(self, st) -> None:
        self.st = st
        self.cache: dict[str, tuple[float, dict]] = {}
        self.inflight: dict[str, asyncio.Future] = {}
        self.count = 0

    def _ai(self) -> bool:
        brain = self.st.get("brain")
        return bool(brain) and (getattr(brain, "mode", "offline") in ("llm", "local-llm") or getattr(brain, "provider", None) is not None)

    async def explain(self, sid: str, title: str, text: str) -> dict:
        title = re.sub(r"\s+", " ", title or "").strip()[:120] or "this section"
        text = (text or "").strip()[:MAX_TEXT]
        if len(text) < 8:
            return {"ok": False, "error": "this section has nothing on screen to explain yet"}
        key = hashlib.sha1(f"{title}\n{text}".encode("utf-8", "ignore")).hexdigest()
        hit = self.cache.get(key)
        if hit and time.time() - hit[0] < CACHE_S:
            return {**hit[1], "cached": True}
        if key in self.inflight:
            return await asyncio.shield(self.inflight[key])
        fut = asyncio.get_running_loop().create_future()
        self.inflight[key] = fut
        try:
            res = await self._explain(sid, title, text)
            self.cache[key] = (time.time(), res)
            if len(self.cache) > 64:
                for k in sorted(self.cache, key=lambda k: self.cache[k][0])[:16]:
                    self.cache.pop(k, None)
            fut.set_result(res)
            return res
        except Exception as e:
            res = {"ok": False, "error": f"{type(e).__name__}"}
            fut.set_result(res)
            return res
        finally:
            self.inflight.pop(key, None)

    async def _explain(self, sid: str, title: str, text: str) -> dict:
        t0 = time.perf_counter()
        ex = extract(text)
        self.count += 1
        base = {"ok": True, "id": sid, "title": title, "readings": ex["readings"], "alerts": ex["alerts"], "ts": time.time()}
        if self._ai():
            brain = self.st.get("brain")
            txt = await brain.think(
                f"Panel: {title}\nExactly what it shows right now:\n\"\"\"\n{text}\n\"\"\"\n\n"
                "Reply in this shape:\nIn short: <one sentence>\n- <what stands out, up to 3 bullets>\n"
                "Next step: <one action, only if the panel itself suggests one; otherwise leave this line out>",
                system=SYSTEM, agent="vision", timeout=AI_TIMEOUT)
            txt = (txt or "").strip()
            if txt and not txt.startswith("[brain"):
                return {**base, "mode": "ai", "engine": getattr(brain, "mode", "ai"), "answer": txt[:1500],
                        "ms": round((time.perf_counter() - t0) * 1000)}
        if not ex["readings"] and not ex["alerts"] and LOADING.search(text):
            ans = "This section is still loading its live data. Press ↻ in a few seconds."
        elif ex["readings"] or ex["alerts"]:
            ans = "No AI is connected, so here is what this panel shows, word for word."
        else:
            ans = "No AI is connected, and this panel shows no readings or warnings to pull out."
        return {**base, "mode": "facts", "engine": "no AI (text extraction)", "answer": ans,
                "ms": round((time.perf_counter() - t0) * 1000)}


def get(st) -> Lens:
    l = st.get("lens")
    if l is None:
        l = st["lens"] = Lens(st)
    return l


class LensReq(BaseModel):
    id: str = ""
    title: str = ""
    text: str


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/lens")
    async def lens_state():
        l = get(ctx["state"])
        return {"ok": True, "ai": l._ai(), "explained": l.count}

    @r.post("/api/lens")
    async def lens_explain(req: LensReq, request: Request):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        try:
            a = ctx["audit"]("lens.explain", (req.id or req.title)[:80])
            if asyncio.iscoroutine(a):
                await a
        except Exception:
            pass
        return await get(ctx["state"]).explain(req.id[:60], req.title, req.text)

    return r
