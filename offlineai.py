"""OFFLINE AI (v9.6) — free local models that work with no internet and no account.

BUCS talks to Ollama (https://ollama.com, MIT licence) on 127.0.0.1:11434. This module makes it
hassle-free:
  * finds the Ollama install (PATH, the default Windows/macOS/Linux locations);
  * STARTS the Ollama server when it is installed but not running (found 2026-12-02 on the
    owner's PC: Ollama + llama3.2:3b installed, server down, so every request went to the cloud);
  * recommends a free model that fits this PC's memory and DOWNLOADS it on request (progress is
    broadcast live);
  * switches the brain to offline in one call (the same switch as the LLM SWITCH modal).
At BUCS start it brings Ollama up automatically when the offline brain is selected.

  GET  /api/offline-ai              status · installed models · recommendation
  POST /api/offline-ai/start        start the local Ollama server (host only)
  POST /api/offline-ai/pull         {"model": "<catalog name>"} download a model (host only)
  POST /api/offline-ai/use          make the offline model the active brain (host only)
"""
import asyncio
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from fastapi import APIRouter, Request

# Free, openly licensed models that run on a normal PC. RAM is total system memory.
CATALOG = [
    {"name": "llama3.2:1b", "size_gb": 1.3, "min_ram_gb": 4, "good_for": "fast replies on small PCs"},
    {"name": "qwen2.5:1.5b", "size_gb": 1.0, "min_ram_gb": 4, "good_for": "fast, multilingual"},
    {"name": "llama3.2:3b", "size_gb": 2.0, "min_ram_gb": 8, "good_for": "best balance for voice commands"},
    {"name": "qwen2.5:3b", "size_gb": 1.9, "min_ram_gb": 8, "good_for": "strong reasoning for its size"},
    {"name": "qwen2.5:7b", "size_gb": 4.7, "min_ram_gb": 16, "good_for": "smartest that stays quick on 16 GB+"},
    {"name": "llama3.1:8b", "size_gb": 4.9, "min_ram_gb": 16, "good_for": "general knowledge"},
]
CATALOG_NAMES = {m["name"] for m in CATALOG}
DOWNLOAD_PAGE = "https://ollama.com/download"
BASE = "http://127.0.0.1:11434"


def ram_gb() -> float:
    try:
        import psutil
        return round(psutil.virtual_memory().total / 1e9, 1)
    except Exception:
        return 8.0


def recommend(ram: float) -> dict:
    """Largest 'balanced' pick that fits: voice needs quick first words more than size."""
    if ram >= 15:
        return next(m for m in CATALOG if m["name"] == "llama3.2:3b") | {"why": f"{ram:.0f} GB RAM: quick enough for real-time voice; "
                                                                           "qwen2.5:7b is an option for harder questions"}
    if ram >= 7.5:
        return next(m for m in CATALOG if m["name"] == "llama3.2:3b") | {"why": f"{ram:.0f} GB RAM"}
    return next(m for m in CATALOG if m["name"] == "llama3.2:1b") | {"why": f"{ram:.0f} GB RAM: the small model keeps the PC responsive"}


def find_ollama() -> str | None:
    p = shutil.which("ollama")
    if p:
        return p
    cands = []
    if sys.platform == "win32":
        la = os.environ.get("LOCALAPPDATA", "")
        cands += [Path(la) / "Programs" / "Ollama" / "ollama.exe", Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Ollama" / "ollama.exe"]
    elif sys.platform == "darwin":
        cands += [Path("/Applications/Ollama.app/Contents/Resources/ollama"), Path("/usr/local/bin/ollama"), Path("/opt/homebrew/bin/ollama")]
    else:
        cands += [Path("/usr/local/bin/ollama"), Path("/usr/bin/ollama")]
    for c in cands:
        if c.is_file():
            return str(c)
    return None


class OfflineAI:
    def __init__(self, state: dict | None = None, now=time.time):
        self.state = state if state is not None else {}
        self.now = now
        self.pull_state: dict = {}            # model -> {"status", "pct", "error", "t"}
        self._start_lock = asyncio.Lock()
        self.last_start: dict = {}

    async def _api(self, method: str, path: str, **kw):
        import httpx
        async with httpx.AsyncClient(timeout=kw.pop("timeout", 4), trust_env=False) as c:
            return await c.request(method, BASE + path, **kw)

    async def running(self) -> bool:
        try:
            import nethttp
            if not await nethttp.listening(BASE):
                return False
            r = await self._api("GET", "/api/version", timeout=2)
            return r.status_code == 200
        except Exception:
            return False

    async def models(self) -> list[dict]:
        try:
            r = await self._api("GET", "/api/tags", timeout=4)
            return [{"name": m.get("name"), "size_gb": round((m.get("size") or 0) / 1e9, 1),
                     "params": (m.get("details") or {}).get("parameter_size")} for m in (r.json().get("models") or [])]
        except Exception:
            return []

    async def status(self) -> dict:
        exe = find_ollama()
        up = await self.running()
        have = await self.models() if up else []
        ram = ram_gb()
        rec = recommend(ram)
        prov = self.state.get("providers")
        active = getattr(prov, "active", None)
        brain_offline = active == "ollama"
        ready = up and bool(have)
        if not exe and not up:
            step = {"do": "install", "say": "Install Ollama (free) from ollama.com, then press START."}
        elif not up:
            step = {"do": "start", "say": "Ollama is installed but not running: press START OFFLINE AI."}
        elif not have:
            step = {"do": "pull", "say": f"Download a model: {rec['name']} ({rec['size_gb']} GB) fits this PC."}
        elif not brain_offline:
            step = {"do": "use", "say": "Ready. Press USE OFFLINE AI to run every agent locally, with no internet."}
        else:
            step = {"do": "none", "say": "Offline AI is active: agents answer on this PC with no internet."}
        return {"installed": bool(exe), "running": up, "models": have, "ready": ready, "active_brain": active,
                "offline_active": brain_offline and ready, "ram_gb": ram, "recommended": rec, "catalog": CATALOG,
                "pulls": self.pull_state, "next_step": step, "download_page": DOWNLOAD_PAGE, "last_start": self.last_start,
                "privacy": "Offline models run entirely on this PC; prompts never leave it."}

    async def start(self, wait_s: float = 20.0) -> dict:
        async with self._start_lock:
            if await self.running():
                return {"ok": True, "already": True}
            exe = find_ollama()
            if not exe:
                return {"ok": False, "error": "Ollama is not installed", "download_page": DOWNLOAD_PAGE}
            kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
            if sys.platform == "win32":
                kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
            else:
                kw["start_new_session"] = True
            try:
                subprocess.Popen([exe, "serve"], **kw)
            except OSError as e:
                self.last_start = {"ok": False, "error": str(e)[:160], "t": self.now()}
                return self.last_start
            t0 = self.now()
            while self.now() - t0 < wait_s:
                await asyncio.sleep(0.5)
                if await self.running():
                    self.last_start = {"ok": True, "took_s": round(self.now() - t0, 1), "t": self.now()}
                    llm = self.state.get("local_llm")
                    if llm is not None:
                        try:
                            llm.invalidate_models()
                            await llm.probe()
                        except Exception:
                            pass
                    await self._say(f"offline AI started ({self.last_start['took_s']} s)")
                    return self.last_start
            self.last_start = {"ok": False, "error": f"Ollama did not answer within {wait_s:.0f} s", "t": self.now()}
            return self.last_start

    async def _say(self, msg: str, level: str = "info") -> None:
        hub = self.state.get("hub")
        if hub is not None:
            try:
                await hub.broadcast({"type": "log", "level": level, "msg": msg})
                await hub.broadcast({"type": "offline-ai", "status": "changed"})
            except Exception:
                pass

    async def pull(self, model: str) -> dict:
        if model not in CATALOG_NAMES:
            return {"ok": False, "error": "choose a model from the catalog"}
        if (self.pull_state.get(model) or {}).get("status") == "downloading":
            return {"ok": True, "already": True}
        if not await self.running():
            st = await self.start()
            if not st.get("ok"):
                return st
        self.pull_state[model] = {"status": "downloading", "pct": 0, "t": self.now()}
        asyncio.ensure_future(self._pull(model))
        return {"ok": True, "started": True}

    async def _pull(self, model: str) -> None:
        import httpx
        import json
        last = 0.0
        try:
            async with httpx.AsyncClient(timeout=None, trust_env=False) as c:
                async with c.stream("POST", BASE + "/api/pull", json={"model": model, "stream": True}) as r:
                    async for line in r.aiter_lines():
                        if not line.strip():
                            continue
                        d = json.loads(line)
                        if d.get("error"):
                            raise RuntimeError(d["error"])
                        if d.get("total"):
                            self.pull_state[model]["pct"] = round(100 * (d.get("completed") or 0) / d["total"], 1)
                        self.pull_state[model]["phase"] = d.get("status")
                        if self.now() - last > 1.0:
                            last = self.now()
                            hub = self.state.get("hub")
                            if hub is not None:
                                await hub.broadcast({"type": "offline-ai", "status": "pull", "model": model, **self.pull_state[model]})
            self.pull_state[model] = {"status": "done", "pct": 100, "t": self.now()}
            llm = self.state.get("local_llm")
            if llm is not None:
                try:
                    llm.invalidate_models()
                except Exception:
                    pass
            await self._say(f"offline model {model} downloaded")
        except Exception as e:
            self.pull_state[model] = {"status": "error", "error": str(e)[:160], "t": self.now()}
            await self._say(f"offline model {model} download failed: {str(e)[:120]}", "warn")

    async def use(self) -> dict:
        if not await self.running():
            st = await self.start()
            if not st.get("ok"):
                return st
        have = await self.models()
        if not have:
            return {"ok": False, "error": "no offline model downloaded yet", "recommended": recommend(ram_gb())}
        llm = self.state.get("local_llm")
        if llm is not None and (not llm.model or llm.model not in {m["name"] for m in have}):
            pref = recommend(ram_gb())["name"]
            llm.model = pref if pref in {m["name"] for m in have} else have[0]["name"]
            try:
                llm.save_pref()
            except Exception:
                pass
        prov = self.state.get("providers")
        if prov is None:
            return {"ok": False, "error": "provider registry not loaded"}
        res = prov.set_active("ollama")
        if res.get("ok"):
            try:
                await llm.probe()
            except Exception:
                pass
            hub = self.state.get("hub")
            if hub is not None:
                await hub.broadcast({"type": "models-updated"})
            await self._say(f"brain switched → offline ({getattr(llm, 'model', '?')})")
        return res

    async def autostart(self) -> None:
        """At BUCS start: bring Ollama up when the offline brain is selected (or when the owner set
        BUCS_OFFLINE_AI_AUTOSTART=1)."""
        await asyncio.sleep(3)
        prov = self.state.get("providers")
        want = getattr(prov, "active", None) == "ollama" or os.getenv("BUCS_OFFLINE_AI_AUTOSTART") == "1"
        if want and find_ollama() and not await self.running():
            await self.start()


def _engine(ctx) -> OfflineAI:
    st = ctx["state"]
    if "offlineai" not in st:
        st["offlineai"] = OfflineAI(st)
    return st["offlineai"]


async def start(ctx) -> None:
    await _engine(ctx).autostart()


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/offline-ai")
    async def oa_status():
        return await _engine(ctx).status()

    def _gate(request: Request):
        if not ctx["commander"]():
            return {"ok": False, "error": "commander only"}
        if not ctx["host_only"](request):
            return {"ok": False, "error": "only from this PC"}
        return None

    @r.post("/api/offline-ai/start")
    async def oa_start(request: Request):
        g = _gate(request)
        if g:
            return g
        await ctx["audit"]("offline_ai.start", "start local Ollama server")
        return await _engine(ctx).start()

    @r.post("/api/offline-ai/pull")
    async def oa_pull(request: Request):
        g = _gate(request)
        if g:
            return g
        try:
            body = await request.json()
        except Exception:
            body = {}
        model = str((body or {}).get("model") or "")
        await ctx["audit"]("offline_ai.pull", model[:40])
        return await _engine(ctx).pull(model)

    @r.post("/api/offline-ai/use")
    async def oa_use(request: Request):
        g = _gate(request)
        if g:
            return g
        await ctx["audit"]("offline_ai.use", "brain → offline (ollama)")
        return await _engine(ctx).use()

    return r
