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
  POST /api/offline-ai/model        {"model", "do": "load|unload|remove|speed"} one installed model (host only)
  GET  /api/offline-ai/engines      other local AI programs that are running (LM Studio, Jan, llama.cpp …)
  POST /api/offline-ai/connect      {"id"} use one of them as BUCS's brain (host only)
  POST /api/offline-ai/use          make the offline model the active brain (host only)
"""
import asyncio
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import openrouter

# Free models that run on a normal PC. RAM is total system memory; sizes and licences were read from Ollama's registry on 2026-12-28.
def _m(name, size_gb, min_ram_gb, kind, maker, licence, good_for) -> dict:
    return {"name": name, "size_gb": size_gb, "min_ram_gb": min_ram_gb, "kind": kind, "maker": maker, "licence": licence, "good_for": good_for}


CATALOG = [
    _m("functiongemma:270m", 0.3, 4, "fast", "Google", "Gemma terms", "tiny, made for calling functions"),
    _m("qwen3:0.6b", 0.5, 4, "fast", "Alibaba", "Apache 2.0", "very quick, many languages"),
    _m("gemma3:1b", 0.8, 4, "fast", "Google", "Gemma terms", "quick everyday answers"),
    _m("lfm3:1.7b", 1.1, 4, "fast", "Liquid AI", "LFM Open", "made for laptops and processors without a graphics card"),
    _m("llama3.2:1b", 1.3, 4, "fast", "Meta", "Llama 3.2", "fast replies on small PCs"),
    _m("qwen3.5:0.8b", 1.3, 6, "fast", "Alibaba", "Apache 2.0", "newest small Qwen"),
    _m("qwen3:1.7b", 1.4, 6, "fast", "Alibaba", "Apache 2.0", "quick, follows instructions well"),
    _m("qwen2.5:1.5b", 1.0, 4, "fast", "Alibaba", "Apache 2.0", "best for loosely spoken orders: 32 of 40 right in 0.7 s"),
    _m("llama3.2:3b", 2.0, 8, "smart", "Meta", "Llama 3.2", "good balance for talking"),
    _m("granite4.2:3b", 2.2, 8, "smart", "IBM", "Apache 2.0", "tools and business texts; 34 of 40 spoken orders right in 1.7 s"),
    _m("qwen2.5:3b", 1.9, 8, "smart", "Alibaba", "Qwen Research", "strong reasoning for its size"),
    _m("phi4-mini:3.8b", 2.5, 8, "smart", "Microsoft", "MIT", "logic and maths"),
    _m("ministral-3:3b", 3.0, 8, "smart", "Mistral", "Apache 2.0", "European languages, also sees pictures"),
    _m("qwen3.5:4b", 3.3, 10, "smart", "Alibaba", "Apache 2.0", "strong all-rounder"),
    _m("gemma3:4b", 3.4, 10, "smart", "Google", "Gemma terms", "writes well, also sees pictures"),
    _m("gemma4:e2b", 4.6, 12, "smart", "Google", "Apache 2.0", "newest Gemma for laptops"),
    _m("qwen2.5:7b", 4.7, 16, "smart", "Alibaba", "Apache 2.0", "reliable with tools on 16 GB and more"),
    _m("llama3.1:8b", 4.9, 16, "smart", "Meta", "Llama 3.1", "general knowledge"),
    _m("qwen3.5:9b", 6.6, 24, "smart", "Alibaba", "Apache 2.0", "the strongest here that fits a home PC"),
    _m("gpt-oss:20b", 13.8, 32, "smart", "OpenAI", "Apache 2.0", "for PCs with 32 GB and more"),
    _m("qwen2.5-coder:1.5b", 1.0, 4, "code", "Alibaba", "Apache 2.0", "small code helper"),
    _m("qwen2.5-coder:7b", 4.7, 16, "code", "Alibaba", "Apache 2.0", "writes and explains code"),
    _m("deepseek-r1:1.5b", 1.1, 6, "reason", "DeepSeek", "MIT", "thinks step by step, small"),
    _m("deepseek-r1:8b", 5.2, 16, "reason", "DeepSeek", "MIT", "thinks step by step"),
    _m("moondream:1.8b", 1.7, 6, "vision", "Moondream", "Apache 2.0", "describes pictures, small"),
    _m("qwen3-vl:2b", 1.9, 8, "vision", "Alibaba", "Apache 2.0", "reads screens and pictures"),
    _m("qwen3-vl:4b", 3.3, 12, "vision", "Alibaba", "Apache 2.0", "reads screens better, for COMPUTER USE"),
    _m("nomic-embed-text", 0.3, 4, "memory", "Nomic", "Apache 2.0", "finds things in BUCS's memory by meaning"),
    _m("embeddinggemma:300m", 0.6, 4, "memory", "Google", "Gemma terms", "the same in 100 languages"),
]
CATALOG_NAMES = {m["name"] for m in CATALOG}
ENGINES = [("lmstudio", "LM Studio", 1234), ("jan", "Jan", 1337), ("llamacpp", "llama.cpp", 8080), ("gpt4all", "GPT4All", 4891), ("koboldcpp", "KoboldCpp", 5001), ("vllm", "vLLM", 8000)]
DOWNLOAD_PAGE = "https://ollama.com/download"
BASE = "http://127.0.0.1:11434"


def ram_gb() -> float:
    try:
        import psutil
        return round(psutil.virtual_memory().total / 1e9, 1)
    except Exception:
        return 8.0


def free_gb() -> float | None:
    try:
        import psutil
        return round(psutil.virtual_memory().available / 1e9, 1)
    except Exception:
        return None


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
        self.speeds: dict = {}                # model -> what the speed test measured on this PC
        self.cloud: dict = {"t": 0.0, "models": [], "error": ""}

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

    async def loaded(self) -> list[str]:
        try:
            return [m.get("name") for m in (await self._api("GET", "/api/ps", timeout=3)).json().get("models") or []]
        except Exception:
            return []

    async def model(self, name: str, do: str) -> dict:
        """One installed model: into memory, out of it, off the disk, or measured."""
        if name not in {m["name"] for m in await self.models()} and f"{name}:latest" not in {m["name"] for m in await self.models()}:
            return {"ok": False, "error": f"{name} is not installed"}
        size = next((m["size_gb"] for m in await self.models() if m["name"] in (name, f"{name}:latest")), 0)
        if do in ("load", "speed") and name not in await self.loaded() and (free_gb() or 99) < size + 0.5:
            return {"ok": False, "error": f"{name} needs {size:.1f} GB and only {free_gb():.1f} GB of memory are free. Close something first."}
        try:
            if do == "unload":
                await self._api("POST", "/api/generate", json={"model": name, "keep_alive": 0}, timeout=20)
            elif do == "load":
                await self._api("POST", "/api/generate", json={"model": name, "keep_alive": "30m"}, timeout=120)
            elif do == "remove":
                r = await self._api("DELETE", "/api/delete", json={"model": name}, timeout=30)
                if r.status_code != 200:
                    return {"ok": False, "error": f"Ollama answered {r.status_code}"}
                llm = self.state.get("local_llm")
                if llm is not None:
                    llm.invalidate_models()
            elif do == "speed":
                self.speeds[name] = await self.speed(name)
                return {"ok": True, **self.speeds[name]}
            else:
                return {"ok": False, "error": "load, unload, remove or speed"}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}
        await self._say(f"offline model {name}: {do}")
        return {"ok": True}

    async def speed(self, name: str) -> dict:
        """A real answer, timed: how long until the first word, and how many pieces of words a second."""
        import httpx
        import json
        t0, first, end = time.perf_counter(), None, {}
        body = {"model": name, "prompt": "In two short sentences: why is the sky blue?", "stream": True, "keep_alive": "10m", "options": {"num_predict": 60, "temperature": 0}}
        async with httpx.AsyncClient(timeout=120, trust_env=False) as c:
            async with c.stream("POST", BASE + "/api/generate", json=body) as r:
                async for line in r.aiter_lines():
                    d = json.loads(line) if line.strip() else {}
                    if first is None and (d.get("response") or d.get("thinking")):
                        first = (time.perf_counter() - t0) * 1000
                    end = d if d.get("done") else end
        load = (end.get("load_duration") or 0) / 1e6
        return {"first_ms": round((first or 0) - load), "load_ms": round(load), "per_s": round((end.get("eval_count") or 0) / max(1e-9, (end.get("eval_duration") or 1) / 1e9), 1), "t": self.now()}

    async def engines(self) -> list[dict]:
        """Other programs on this PC that offer a model the way OpenAI does."""
        import httpx

        import nethttp

        async def one(eid, name, port):
            url = f"http://127.0.0.1:{port}/v1"
            if not await nethttp.listening(url):
                return None
            try:
                async with httpx.AsyncClient(timeout=2.5, trust_env=False) as c:
                    ids = [m.get("id") for m in (await c.get(url + "/models")).json().get("data") or [] if m.get("id")]
            except Exception:
                return None
            return {"id": eid, "name": name, "url": url, "models": ids[:20]} if ids else None
        return [x for x in await asyncio.gather(*(one(*e) for e in ENGINES)) if x]

    async def cloud_free(self) -> dict:
        """The models that cost nothing at OpenRouter today, from its own public list (no key, nothing about you is sent). It changes every few weeks,
        so it is read, never shipped. Using one needs the operator's own key, and then every question goes to that model's provider."""
        c = self.cloud
        if not c.get("models") or self.now() - c["t"] > 6 * 3600:
            try:
                d = list((await openrouter.models()).values())
                if not d:
                    raise ConnectionError
                free = [m for m in d if m["id"].endswith(":free") and not m["id"].startswith("~") and "tools" in (m.get("supported_parameters") or [])]
                free.sort(key=lambda m: -(m.get("created") or 0))
                c.update(t=self.now(), error="", models=[{"id": m["id"], "name": m["id"].split("/")[-1][:-5], "maker": m["id"].split("/")[0], "context": m.get("context_length"),
                                                          "sees": "image" in ((m.get("architecture") or {}).get("input_modalities") or [])} for m in free[:16]])
                c["models"].insert(0, {"id": openrouter.FREE, "name": "any free model", "maker": "OpenRouter picks one that answers", "context": None, "sees": False})
            except Exception as e:
                c.update(error=type(e).__name__)
        prov = self.state.get("providers")
        mine = next((p for p in getattr(prov, "custom", None) or [] if p.get("id") == "openrouter"), None)
        client = prov.client("openrouter") if mine and mine.get("api_key") and hasattr(prov, "client") else None
        left = await client.left() if hasattr(client, "left") else None
        return {"left": left, "note": client.last_error if client is not None and client.rests_until > self.now() else "",
                "models": c.get("models") or [], "as_of": c.get("t"), "error": c.get("error", ""), "key": bool(mine and mine.get("api_key")),
                "using": mine["model"] if mine and getattr(prov, "active", None) == "openrouter" else None, "source": "openrouter.ai"}

    async def connect(self, eid: str, model: str = "") -> dict:
        if eid == "openrouter":
            return await self._connect_free(model)
        prov, e = self.state.get("providers"), next((x for x in await self.engines() if x["id"] == eid), None)
        if e is None or prov is None:
            return {"ok": False, "error": "that program is not running"}
        r = prov.upsert(e["name"], e["url"], model if model in e["models"] else e["models"][0], pid=eid)
        r = prov.set_active(r["id"]) if r.get("ok") else r
        if r.get("ok"):
            await self._say(f"brain switched → {e['name']}")
            if self.state.get("hub") is not None:
                await self.state["hub"].broadcast({"type": "models-updated"})
        return r

    async def _connect_free(self, model: str) -> dict:
        prov, d = self.state.get("providers"), await self.cloud_free()
        if model not in {m["id"] for m in d["models"]}:
            return {"ok": False, "error": "that model is not on today's free list"}
        if not d["key"]:
            return {"ok": False, "error": "add your free OpenRouter key first (openrouter.ai/keys), in LLM PROVIDERS", "need_key": True}
        r = prov.upsert("OpenRouter", "https://openrouter.ai/api/v1", model, pid="openrouter")       # the key stays with its address
        r = prov.set_active("openrouter") if r.get("ok") else r
        if r.get("ok"):
            await self._say(f"brain switched → OpenRouter · {model}")
            if self.state.get("hub") is not None:
                await self.state["hub"].broadcast({"type": "models-updated"})
        return r

    async def keep_ready(self) -> None:
        """v10.3: the local model stays in memory while it is the one that answers, or stands in for a cloud brain that does not."""
        while True:
            llm, brain, prov = self.state.get("local_llm"), self.state.get("brain"), self.state.get("providers")
            stands_in = getattr(brain, "mode", "") != "llm" or bool(getattr(brain, "route_counts", {}).get("local-llm"))
            if llm is not None and (getattr(prov, "active", None) == "ollama" or stands_in):
                try:
                    r = await llm.warm()
                    if not r.get("ok") and r.get("why") != self.state.get("warm_why"):
                        self.state["warm_why"] = r.get("why")
                        await self._say(f"local model not kept ready: {r.get('why')}")
                except Exception:
                    pass
            await asyncio.sleep(600)

    async def status(self) -> dict:
        exe = find_ollama()
        up = await self.running()
        have = await self.models() if up else []
        ram = ram_gb()
        rec = recommend(ram)
        loaded = await self.loaded() if up else []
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
                "offline_active": brain_offline and ready, "ram_gb": ram, "recommended": rec, "catalog": CATALOG, "loaded": loaded, "free_gb": free_gb(), "selected": getattr(self.state.get("local_llm"), "model", None), "speeds": self.speeds,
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
        if model not in CATALOG_NAMES and not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,60}(?:/[a-z0-9][a-z0-9._-]{0,60})?(?::[a-zA-Z0-9][\w.-]{0,40})?", model):
            return {"ok": False, "error": "write the name as on ollama.com, e.g. qwen3:1.7b"}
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
    await _engine(ctx).keep_ready()


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/offline-ai/cloud")
    async def oa_cloud():
        return {"ok": True, **await _engine(ctx).cloud_free()}

    @r.get("/api/offline-ai")
    async def oa_status():
        return await _engine(ctx).status()

    def _gate(request: Request):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "only from this PC"}, status_code=403)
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

    async def _json(request: Request) -> dict:
        try:
            d = await request.json()
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    @r.post("/api/offline-ai/model")
    async def oa_model(request: Request):
        g = _gate(request)
        if g:
            return g
        b = await _json(request)
        await ctx["audit"]("offline_ai.model", f"{str(b.get('do'))[:10]} {str(b.get('model'))[:60]}")
        return await _engine(ctx).model(str(b.get("model") or ""), str(b.get("do") or ""))

    @r.get("/api/offline-ai/engines")
    async def oa_engines():
        return {"ok": True, "engines": await _engine(ctx).engines()}

    @r.post("/api/offline-ai/connect")
    async def oa_connect(request: Request):
        g = _gate(request)
        if g:
            return g
        b = await _json(request)
        await ctx["audit"]("offline_ai.connect", str(b.get("id"))[:30])
        return await _engine(ctx).connect(str(b.get("id") or ""), str(b.get("model") or ""))

    @r.post("/api/offline-ai/use")
    async def oa_use(request: Request):
        g = _gate(request)
        if g:
            return g
        await ctx["audit"]("offline_ai.use", "brain → offline (ollama)")
        return await _engine(ctx).use()

    return r
