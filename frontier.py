"""AI FRONTIER · what changed in AI today, and what it means for your dashboard (v9.14).

AI moves daily. This section watches it from public sources, with no API key:

* RISING REPOS: the most-starred new AI repositories of the last 7 days (GitHub search API).
* RELEASES YOU WATCH: the latest release of the projects BUCS is built around or competes with
  (Ollama, llama.cpp, vLLM, Freefall, Claude Code, Codex by default; your own list, up to 12).
* TRENDING MODELS: Hugging Face's trending models. Models with GGUF files can be pulled into
  your local Ollama in one click (through AI CORE's audited pull).
* NEW SINCE YOUR LAST LOOK: every item seen before is remembered (.update/frontier.json, private),
  so new ones are marked NEW.
* WHY IT MATTERS HERE: fixed keyword rules map each item to the BUCS section it relates to
  (computer use → HYPERDRIVE, agents → MISSION SWARM, MCP → AI CORE plugins, local models →
  LOCAL AI…). An optional AI brief summarises the week from these items only, labelled as AI.

Uncensored / NSFW / cracked-software items are filtered out (BLOCK).
Rate-limit friendly: GitHub search is cached 60 min, releases 3 h, Hugging Face 30 min; a source
that fails keeps its last good list, marked with its age."""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import nethttp

ROOT = Path(__file__).parent
FILE = ROOT / ".update" / "frontier.json"
GH = "https://api.github.com"
HF = "https://huggingface.co/api/models"
UA = {"User-Agent": "BUCS-frontier", "Accept": "application/vnd.github+json"}
TTL = {"repos": 3600, "releases": 3 * 3600, "models": 1800}
DEFAULT_WATCH = ["ollama/ollama", "ggml-org/llama.cpp", "vllm-project/vllm", "walidboulanouar/freefall",
                 "anthropics/claude-code", "openai/codex"]
MAX_WATCH = 12
BLOCK = re.compile(r"uncensored|abliterat|nsfw|porn|hentai|crack(ed)?\b|keygen|free[- ]?premium|account[- ]?gen|cheat", re.I)
TOPIC_QUERIES = ["topic:llm", "topic:ai-agents", "topic:computer-use", "topic:mcp"]

RELEVANCE = [   # (section, why, regex over name+description+topics)
    ("HYPERDRIVE", "computer control / screen agents", r"computer[- ]use|screen agent|desktop agent|browser agent|operator|skydive|gui agent|click"),
    ("MISSION SWARM", "multi-agent orchestration", r"multi[- ]agent|swarm|orchestrat|crew|agentic|agents?\b"),
    ("AI CORE · PLUGINS", "tools and MCP servers", r"\bmcp\b|model context protocol|tool[- ]?use|function call|plugin"),
    ("LOCAL AI", "models you can run on this PC", r"gguf|ollama|llama\.cpp|local|on[- ]device|quantiz|mlx|vllm|inference"),
    ("VOICE", "speech in and out", r"speech|voice|whisper|tts|asr|realtime audio|parakeet"),
    ("VISION AWARENESS", "seeing images and video", r"vision|image|video|multimodal|ocr|vlm"),
    ("DOOM SECURITY", "AI security and safety", r"secur|jailbreak|guardrail|red[- ]team|prompt injection|safety"),
    ("KNOWLEDGE HUB", "memory and retrieval", r"\brag\b|retrieval|memory|vector|embedding|knowledge"),
    ("COMMAND CENTER", "coding agents and dev tools", r"coding agent|code agent|codex|claude code|copilot|ide|terminal"),
]


def relevance(text: str) -> list[dict]:
    t = (text or "").lower()
    out = []
    for sec, why, rx in RELEVANCE:
        if re.search(rx, t):
            out.append({"section": sec, "why": why})
        if len(out) >= 2:
            break
    return out


def _iso(s) -> float | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def shape_repo(it: dict) -> dict:
    txt = " ".join([it.get("full_name") or "", it.get("description") or "", " ".join(it.get("topics") or [])])
    return {"id": "repo:" + (it.get("full_name") or ""), "name": it.get("full_name"), "url": it.get("html_url"),
            "desc": (it.get("description") or "")[:220], "stars": it.get("stargazers_count") or 0,
            "lang": it.get("language") or "", "created": _iso(it.get("created_at")), "license": ((it.get("license") or {}).get("spdx_id") or ""),
            "topics": (it.get("topics") or [])[:6], "relevance": relevance(txt)}


def shape_model(it: dict) -> dict:
    mid = it.get("id") or it.get("modelId") or ""
    tags = it.get("tags") or []
    gguf = "gguf" in tags or "gguf" in mid.lower()
    txt = " ".join([mid, it.get("pipeline_tag") or "", " ".join(tags)])
    return {"id": "model:" + mid, "name": mid, "url": f"https://huggingface.co/{mid}", "task": it.get("pipeline_tag") or "",
            "likes": it.get("likes") or 0, "downloads": it.get("downloads") or 0, "trend": it.get("trendingScore") or 0,
            "created": _iso(it.get("createdAt")), "gguf": gguf, "ollama": f"hf.co/{mid}" if gguf else None,
            "license": next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), ""), "relevance": relevance(txt)}


def shape_release(repo: str, it: dict) -> dict:
    body = re.sub(r"\s+", " ", re.sub(r"[#*`>\[\]]", " ", it.get("body") or "")).strip()
    return {"id": f"rel:{repo}:{it.get('tag_name')}", "repo": repo, "tag": it.get("tag_name") or "", "name": (it.get("name") or it.get("tag_name") or "")[:120],
            "url": it.get("html_url"), "published": _iso(it.get("published_at")), "notes": body[:260],
            "prerelease": bool(it.get("prerelease")), "relevance": relevance(repo + " " + body[:600])}


class Frontier:
    def __init__(self, st, path: Path = FILE) -> None:
        self.st = st
        self.path = path
        self.cfg = self._load()
        self.cache: dict[str, dict] = {}
        self.lock = asyncio.Lock()
        self.ai: tuple[str, dict] | None = None
        self.fetch = None                     # test seam: async (url, params) -> json

    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                d.setdefault("watch", list(DEFAULT_WATCH))
                d.setdefault("seen", [])
                return d
        except Exception:
            pass
        return {"watch": list(DEFAULT_WATCH), "seen": []}

    def _save(self) -> None:
        try:
            from atomicio import atomic_write_text
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.path, json.dumps({"watch": self.cfg["watch"], "seen": self.cfg["seen"][-1500:]}, indent=1))
        except Exception:
            pass

    async def _get(self, c, url, params=None):
        if self.fetch is not None:
            return await self.fetch(url, params)
        r = await c.get(url, params=params, headers=UA if "github" in url else {"User-Agent": "BUCS-frontier"})
        if r.status_code == 403 and "rate limit" in r.text.lower():
            raise RuntimeError("GitHub rate limit reached (60 requests/hour without sign-in): showing the last list")
        r.raise_for_status()
        return r.json()

    def _fresh(self, key: str) -> bool:
        e = self.cache.get(key)
        return bool(e and e.get("ok_at") and time.time() - e["ok_at"] < TTL[key])

    async def _source(self, key: str, fn) -> dict:
        if self._fresh(key):
            return self.cache[key]
        prev = self.cache.get(key) or {}
        try:
            items = await fn()
            e = {"items": items, "ok_at": time.time(), "error": None}
        except Exception as ex:
            e = {"items": prev.get("items", []), "ok_at": prev.get("ok_at"), "error": nethttp.why(ex)}
        self.cache[key] = e
        return e

    async def snapshot(self, force: bool = False) -> dict:
        async with self.lock:
            if force:
                for k in list(self.cache):
                    self.cache[k]["ok_at"] = 0 if self.cache[k].get("ok_at") else None
            since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
            async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0)) as c:
                async def repos():
                    seen, out = set(), []
                    for q in TOPIC_QUERIES:
                        d = await self._get(c, GH + "/search/repositories", {"q": f"{q} created:>{since}", "sort": "stars", "order": "desc", "per_page": 12})
                        for it in d.get("items") or []:
                            if BLOCK.search(f"{it.get('full_name')} {it.get('description') or ''}"):
                                continue
                            if it.get("full_name") not in seen:
                                seen.add(it["full_name"])
                                out.append(shape_repo(it))
                    return sorted(out, key=lambda r: -r["stars"])[:20]

                async def releases():
                    out, silent = [], None
                    for repo in self.cfg["watch"][:MAX_WATCH]:
                        try:
                            d = await self._get(c, f"{GH}/repos/{repo}/releases/latest")
                            out.append(shape_release(repo, d))
                        except Exception as ex:
                            none = getattr(getattr(ex, "response", None), "status_code", None) == 404      # GitHub's word for "nothing published"
                            if not none and (silent or "rate limit" in str(ex)):
                                raise                              # two in a row without an answer: the list stays as it was
                            silent = None if none else ex
                            old = None if none else next((r for r in (self.cache.get("releases") or {}).get("items") or [] if r["repo"] == repo), None)
                            out.append(old or {"id": f"rel:{repo}:none", "repo": repo, "tag": "",
                                               "name": "no published release" if none else f"release unknown: {nethttp.why(ex)}",
                                               "url": f"https://github.com/{repo}", "published": None, "notes": "", "relevance": relevance(repo)})
                    return sorted(out, key=lambda r: -(r["published"] or 0))

                async def models():
                    d = await self._get(c, HF, {"sort": "trendingScore", "limit": 20})
                    return [shape_model(it) for it in (d if isinstance(d, list) else [])
                            if not BLOCK.search(f"{it.get('id')} {' '.join(it.get('tags') or [])}")][:15]

                rp, rl, md = await asyncio.gather(self._source("repos", repos), self._source("releases", releases),
                                                  self._source("models", models))
            # a list that is read for the very first time is the starting point: "47 new since your last look" would be about no look at all
            for kind, src in (("repo:", rp), ("rel:", rl), ("model:", md)):
                if src["items"] and not any(s.startswith(kind) for s in self.cfg["seen"]):
                    self.mark_seen([it["id"] for it in src["items"]])
            seen = set(self.cfg["seen"])
            new_ids = []
            for src in (rp, rl, md):
                for it in src["items"]:
                    it["new"] = it["id"] not in seen and not it["id"].endswith(":none")
                    if it["new"]:
                        new_ids.append(it["id"])
            now = time.time()
            sec = {}
            for src in (rp, rl, md):
                for it in src["items"]:
                    for r in it.get("relevance") or []:
                        sec[r["section"]] = sec.get(r["section"], 0) + 1
            return {"ok": True, "generated": now, "since": since, "watch": self.cfg["watch"],
                    "repos": {**rp, "age_s": round(now - rp["ok_at"]) if rp.get("ok_at") else None},
                    "releases": {**rl, "age_s": round(now - rl["ok_at"]) if rl.get("ok_at") else None},
                    "models": {**md, "age_s": round(now - md["ok_at"]) if md.get("ok_at") else None},
                    "new_count": len(new_ids), "by_section": sorted(sec.items(), key=lambda x: -x[1]),
                    "sources": [{"name": "GitHub search API", "url": "https://docs.github.com/rest/search"},
                                {"name": "GitHub releases API", "url": "https://docs.github.com/rest/releases"},
                                {"name": "Hugging Face Hub API", "url": "https://huggingface.co/docs/hub/api"}]}

    def mark_seen(self, ids: list[str]) -> dict:
        s = set(self.cfg["seen"])
        add = [i for i in ids if isinstance(i, str) and i not in s][:500]
        self.cfg["seen"].extend(add)
        self._save()
        return {"ok": True, "marked": len(add)}

    def set_watch(self, repos: list[str]) -> dict:
        clean = []
        for r in repos:
            r = str(r).strip().removeprefix("https://github.com/").strip("/")
            if re.match(r"^[\w.-]{1,39}/[\w.-]{1,100}$", r) and r not in clean:
                clean.append(r)
        if not clean:
            return {"ok": False, "error": "add repositories as owner/name"}
        self.cfg["watch"] = clean[:MAX_WATCH]
        self.cache.pop("releases", None)
        self._save()
        return {"ok": True, "watch": self.cfg["watch"]}

    async def brief(self) -> dict:
        snap = await self.snapshot()
        lines = []
        for r in snap["releases"]["items"][:8]:
            if r.get("published") and time.time() - r["published"] < 14 * 86400:
                lines.append(f"Release {r['repo']} {r['tag']}: {r['notes'][:140]}")
        for r in snap["repos"]["items"][:8]:
            lines.append(f"Rising repo {r['name']} ({r['stars']} stars): {r['desc'][:120]}")
        for m in snap["models"]["items"][:6]:
            lines.append(f"Trending model {m['name']} ({m['task']})")
        facts = "\n".join(lines)
        if not facts:
            return {"ok": False, "error": "no items loaded yet"}
        if self.ai and self.ai[0] == facts:
            return self.ai[1]
        brain = self.st.get("brain")
        mode = getattr(brain, "mode", "offline") if brain else "offline"
        if brain is None or mode not in ("llm", "local-llm"):
            res = {"ok": True, "ai": False, "engine": "no AI connected", "text": "Top items this week:\n" + "\n".join(lines[:6])}
        else:
            txt = await brain.think(
                "From ONLY these items, write 3 short bullets ('- ') on what changed in AI this week that matters to someone "
                "running a personal AI command center on their PC (computer control, agents, local models, voice, security). "
                "Name the items. No facts that are not listed.\n\n" + facts,
                system="You are BLACK WIDOW, the research specialist of BUCS. Plain text.", agent="widow", timeout=60)
            txt = (txt or "").strip()
            res = ({"ok": True, "ai": True, "engine": mode, "text": txt[:1200]} if txt and not txt.startswith("[brain")
                   else {"ok": True, "ai": False, "engine": "AI did not answer", "text": "\n".join(lines[:6])})
        self.ai = (facts, res)
        return res


def get(st) -> Frontier:
    f = st.get("frontier")
    if f is None:
        f = st["frontier"] = Frontier(st)
    return f


class Ids(BaseModel):
    ids: list[str]


class Watch(BaseModel):
    repos: list[str]


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    @r.get("/api/frontier")
    async def frontier(force: bool = False):
        return await get(ctx["state"]).snapshot(force=force)

    @r.get("/api/frontier/brief")
    async def frontier_brief():
        return await get(ctx["state"]).brief()

    @r.post("/api/frontier/seen")
    async def frontier_seen(req: Ids):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        return get(ctx["state"]).mark_seen(req.ids)

    @r.post("/api/frontier/watch")
    async def frontier_watch(req: Watch, request: Request):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        return get(ctx["state"]).set_watch(req.repos)

    return r
