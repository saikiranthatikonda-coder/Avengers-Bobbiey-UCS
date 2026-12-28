"""WATCHTOWER (v10.4) · keeps an eye on anything and tells you when it changes, 24/7, also with the browser closed.

  page      the words of a web page changed, or some words appeared or went away
  number    a figure on a page (a price, a score) went above or below your limit
  site      a site or a server of yours stopped answering, or its certificate is about to run out
  release   a new release of a GitHub repository
  feed      something new in a feed, a YouTube channel, a podcast
  topic     something new about a topic (scout.py)
  pc        CPU, memory, disk or battery of this PC passed a limit

The first look only learns how things are; you hear about what changes after it. A site counts as down after two failed looks in a row, so one lost
packet wakes nobody. News go to the page, to your voice if you want it, and to the connections with ALERTS on (links.py)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from atomicio import atomic_write_text

STORE = Path(__file__).resolve().parent / ".update" / "watch.json"
KINDS = {"page": 30, "number": 30, "site": 5, "release": 60, "feed": 30, "topic": 720, "pc": 1}      # minutes between two looks
MOST, LOG, CERT_DAYS = 60, 80, 14
PC = {"cpu": "CPU", "memory": "Memory", "disk": "Disk", "battery": "Battery"}


def visible(htm: str) -> str:
    """The words of a page, without scripts, styles and the clock-like bits that change on every visit."""
    import html
    s = re.sub(r"(?is)<(script|style|noscript|svg|template|head)\b.*?</\1>", " ", htm)
    s = re.sub(r"(?s)<!--.*?-->", " ", s)
    s = html.unescape(re.sub(r"(?s)<[^>]+>", "\n", s))
    lines = [re.sub(r"\s+", " ", x).strip() for x in s.splitlines()]
    return "\n".join(x for x in lines if x and not re.fullmatch(r"[\d:.,/\-\s]*(?:am|pm|ago|seconds?|minutes?|hours?|views?)?", x, re.I) or re.search(r"[$€£₹]\s?\d|\d\s?[$€£₹%]", x))


def number_near(text: str, near: str) -> float | None:
    """The first figure in or after the words `near` (without words: the first amount of money, then any figure)."""
    fig = r"(-?\d{1,3}(?:[ ,.]\d{3})+(?:[.,]\d{1,2})?|-?\d+(?:[.,]\d+)?)"
    if near:
        i = text.lower().find(near.lower())
        if i < 0:
            return None
        m = re.search(fig, text[i + len(near):i + len(near) + 200])
    else:
        m = re.search(r"(?:[$€£₹]|Rs\.?|INR|USD|EUR)\s*" + fig, text) or re.search(fig + r"\s*(?:[$€£₹]|INR|USD|EUR)", text) or re.search(fig, text)
    return to_number(m[1]) if m else None


def to_number(s: str) -> float:
    s = s.replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif re.search(r"[.,]\d{3}(?:[.,]\d{3})*$", s) and not re.match(r"^-?0[.,]", s):
        s = re.sub(r"[.,]", "", s)
    else:
        s = s.replace(",", ".")
    return float(s)


def told(old: str, new: str) -> str:
    """What is new on the page, in its own words."""
    a, b = set(old.splitlines()), [x for x in new.splitlines()]
    plus = [x for x in b if x not in a and len(x) > 3]
    minus = [x for x in old.splitlines() if x not in set(b) and len(x) > 3]
    if plus:
        return "new: " + " · ".join(x[:110] for x in plus[:3])
    return "gone: " + " · ".join(x[:110] for x in minus[:3]) if minus else "changed"


class Tower:
    def __init__(self, state: dict, store: Path = STORE, fetch=None, now=time.time, public_only: bool = False) -> None:
        self.state, self.store, self._fetch, self.now = state, Path(store), fetch, now
        d = {}
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        d = d if isinstance(d, dict) else {}
        self.watches: list[dict] = [w for w in d.get("watches") or [] if isinstance(w, dict) and w.get("kind") in KINDS]
        self.log: list[dict] = (d.get("log") or [])[:LOG]
        self.busy: set[str] = set()

    def _save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({"watches": self.watches, "log": self.log[:LOG]}, ensure_ascii=False))

    # ── the list ──
    def add(self, kind: str, target: str, name: str = "", words: str = "", op: str = "", limit: float | None = None, every: int = 0, voice: bool = False, alerts: bool = True, by: str = "") -> dict:
        target = re.sub(r"\s+", " ", target or "").strip()[:400]
        if kind not in KINDS:
            return {"ok": False, "error": "choose what to watch"}
        if len(self.watches) >= MOST:
            return {"ok": False, "error": f"{MOST} watches are the limit"}
        if kind in ("page", "number", "site", "feed"):
            if kind == "feed":
                from links import Bad, feed_of
                try:
                    target = feed_of({"url": target})
                except Bad as e:
                    return {"ok": False, "error": str(e)}
            else:
                target = target if "://" in target else "https://" + target
                u = urlparse(target)
                if u.scheme not in ("http", "https") or not u.hostname or u.username or not re.search(r"\.|localhost", u.hostname):
                    return {"ok": False, "error": "give an address like example.com"}
            if by == "agent":
                import connectors
                if not connectors.safe_https(target):
                    return {"ok": False, "error": "agents may only watch public addresses"}
        elif kind == "release":
            m = re.search(r"(?:github\.com/)?([\w.-]+/[\w.-]+)", target)
            if not m:
                return {"ok": False, "error": "name the repository as owner/name"}
            target = m[1].removesuffix(".git")
        elif kind == "pc":
            target = {"ram": "memory", "mem": "memory", "processor": "cpu", "drive": "disk"}.get(target.lower(), target.lower())
            if target not in PC:
                return {"ok": False, "error": "CPU, memory, disk or battery"}
        elif len(target) < 2:
            return {"ok": False, "error": "name a topic"}
        if kind in ("number", "pc"):
            if limit is None:
                return {"ok": False, "error": "give the limit"}
            op = op if op in ("above", "below") else ("below" if kind == "number" or target == "battery" else "above")
        same = next((w for w in self.watches if (w["kind"], w["target"].lower(), w.get("words", ""), w.get("limit")) == (kind, target.lower(), words, limit)), None)
        if same:
            return {"ok": True, "id": same["id"], "already": True, "watch": self._row(same)}
        w = {"id": secrets.token_hex(4), "kind": kind, "target": target, "name": (name or self._name(kind, target, words, op, limit))[:90], "words": words[:120], "op": op, "limit": limit,
             "every": max(1, min(int(every or KINDS[kind]), 10080)), "voice": bool(voice), "alerts": bool(alerts), "on": True, "made": self.now(), "last": None, "error": "", "hits": 0, "mem": None, "now": ""}
        self.watches.append(w)
        self._save()
        return {"ok": True, "id": w["id"], "watch": self._row(w)}

    @staticmethod
    def _name(kind, target, words, op, limit) -> str:
        host = (urlparse(target).hostname or target).removeprefix("www.")
        n = f"{limit:g}" if isinstance(limit, (int, float)) else ""
        return {"page": f"{host}: “{words}”" if words else f"Changes on {host}", "number": f"{words or 'Figure'} on {host} {op} {n}", "site": f"{host} is up", "release": f"Releases of {target}", "feed": f"New in {host}",
                "topic": f"News about {target}", "pc": f"{PC.get(target, target)} {op} {n}%"}[kind]

    def _row(self, w: dict) -> dict:
        return {k: v for k, v in w.items() if k != "mem"} | {"next": (w["last"] or 0) + w["every"] * 60 if w["on"] and w["last"] else None, "busy": w["id"] in self.busy}

    def public(self) -> dict:
        return {"ok": True, "watches": [self._row(w) for w in self.watches], "log": self.log[:30], "kinds": KINDS, "bad": sum(1 for w in self.watches if w.get("down"))}

    def find(self, wid: str) -> dict | None:
        return next((w for w in self.watches if w["id"] == wid), None)

    def named(self, said: str) -> dict | None:
        s = re.sub(r"^(?:the|my) ", "", said.lower().strip())
        hit = [w for w in self.watches if s and (s in w["name"].lower() or s in w["target"].lower())]
        return hit[0] if len(hit) == 1 else None

    # ── looking ──
    async def _get(self, url: str) -> tuple[int, str]:
        if self._fetch is not None:
            return await self._fetch(url)
        import httpx
        async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=8), follow_redirects=True, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"}) as c:
            async with c.stream("GET", url) as r:
                body, enc = b"", r.encoding or "utf-8"
                async for part in r.aiter_bytes():
                    body += part
                    if len(body) > 3_000_000:
                        break
                return r.status_code, body.decode(enc, "replace")

    async def look(self, w: dict) -> list[dict]:
        """One look at one watch. → what is new, as [{text, url}]"""
        k, mem = w["kind"], w.get("mem")
        if k == "pc":
            import sidekick
            v = sidekick.numbers(self.state).get({"memory": "mem", "battery": "bat"}.get(w["target"], w["target"]))
            if v is None:
                raise RuntimeError("no reading of this PC yet")
            w["now"] = f"{v:g}%"
            over = v > w["limit"] if w["op"] == "above" else v < w["limit"]
            n = (mem or 0) + 1 if over else 0
            w["mem"] = n
            return [{"text": f"{PC[w['target']]} is at {v:g}%", "url": ""}] if n == 3 else []                    # three looks in a row, told once
        if k == "site":
            t0 = time.perf_counter()
            try:
                code, _ = await self._get(w["target"])
                why = "" if code < 500 else f"it answers with error {code}"
            except Exception:
                why = "it does not answer"
            ms, was, fails = round((time.perf_counter() - t0) * 1000), bool(w.get("down")), 0 if not why else int(mem or 0) + 1
            w["mem"], w["now"] = fails, why or f"up · {ms} ms"
            out = []
            if fails >= 2 and not was:
                w["down"] = True
                out.append({"text": f"is down: {why}", "url": w["target"]})
            elif not why and was:
                w["down"] = False
                out.append({"text": "is back", "url": w["target"]})
            if not why and w["target"].startswith("https") and self._fetch is None and self.now() - (w.get("cert_at") or 0) > 43200:
                w["cert_at"], left = self.now(), await asyncio.to_thread(cert_days, urlparse(w["target"]).hostname, urlparse(w["target"]).port or 443)
                w["cert"] = left
                if left is not None and left <= CERT_DAYS:
                    out.append({"text": f"its certificate runs out in {left} days", "url": w["target"]})
            return out
        if k in ("page", "number"):
            code, body = await self._get(w["target"])
            if code >= 400:
                raise RuntimeError(f"the page answers with error {code}")
            txt = visible(body)
            if len(txt) < 20:
                raise RuntimeError("the page shows no words without a browser")
            if k == "number":
                v = number_near(txt, w["words"])
                if v is None:
                    raise RuntimeError(f"no figure {'near “' + w['words'] + '”' if w['words'] else 'on the page'}")
                w["now"], hit = f"{v:,.2f}".rstrip("0").rstrip("."), v > w["limit"] if w["op"] == "above" else v < w["limit"]
                w["mem"] = hit
                return [{"text": f"{w['words'] or 'the figure'} is now {w['now']} ({w['op']} {w['limit']:g})", "url": w["target"]}] if hit and not mem else []
            if w["words"]:
                there = w["words"].lower() in txt.lower()
                w["mem"], w["now"] = there, "there" if there else "not there"
                return [{"text": f"“{w['words']}” {'is there now' if there else 'is gone'}", "url": w["target"]}] if mem is not None and there != mem else []
            txt = txt[:60000]
            w["mem"], w["now"] = txt, "same as last time"
            if mem is not None and mem != txt:
                w["now"] = "changed"
                return [{"text": told(mem, txt), "url": w["target"]}]
            return []
        if k == "topic":
            import scout
            r = await scout.get(self.state).run(w["target"], 7, True)
            if not r["ok"]:
                raise RuntimeError(r["error"])
            rows = [{"id": x["url"] or x["title"], "title": f"{x['title']} ({x['source']})", "url": x["url"]} for x in r["items"][:20]]
        else:
            from links import parse_feed
            code, body = await self._get(f"https://github.com/{w['target']}/releases.atom" if k == "release" else w["target"])
            if code >= 400:
                raise RuntimeError("there is no such repository" if k == "release" and code == 404 else f"it answers with error {code}")
            rows = parse_feed(body)[1][:30]
        ids = [hashlib.sha1(str(x["id"] or x["title"]).encode()).hexdigest()[:12] for x in rows]
        w["now"] = rows[0]["title"][:90] if rows else "nothing yet"
        w["mem"] = list(dict.fromkeys(ids + (mem or [])))[:300]
        return [{"text": x["title"], "url": x["url"]} for x, i in zip(rows, ids) if i not in mem][:5] if mem is not None else []

    async def check(self, w: dict) -> dict:
        if w["id"] in self.busy:
            return {"ok": True, "busy": True}
        self.busy.add(w["id"])
        try:
            news = await asyncio.wait_for(self.look(w), 40)
            w["error"] = ""
        except asyncio.TimeoutError:
            news, w["error"] = [], "it did not answer in time"
        except Exception as e:
            news, w["error"] = [], str(e)[:160] if type(e) is RuntimeError or type(e).__name__ == "Bad" else "it did not answer"
        finally:
            self.busy.discard(w["id"])
        w["last"] = self.now()
        if self.find(w["id"]) is not w:                             # taken away meanwhile
            return {"ok": True}
        for n in news:
            w["hits"] += 1
            self.log.insert(0, {"ts": self.now(), "watch": w["name"], "id": w["id"], "text": n["text"][:260], "url": n["url"]})
        self.log = self.log[:LOG]
        self._save()
        if news:
            await self.tell(w, news)
        elif self.state.get("hub"):
            await self.state["hub"].broadcast({"type": "watch", "id": w["id"]})
        return {"ok": not w["error"], "news": news, "now": w["now"], **({"error": w["error"]} if w["error"] else {})}

    async def tell(self, w: dict, news: list[dict]) -> None:
        text = news[0]["text"] + (f" (and {len(news) - 1} more)" if len(news) > 1 else "")
        if self.state.get("hub"):
            await self.state["hub"].broadcast({"type": "watch", "id": w["id"], "news": True, "name": w["name"], "text": text[:260], "url": news[0]["url"]})
            await self.state["hub"].broadcast({"type": "log", "level": "warn" if w.get("down") else "info", "msg": f"[watchtower] {w['name']}: {text[:200]}"})
        tts = self.state.get("tts")
        if w.get("voice") and tts is not None and getattr(tts, "enabled", False):
            try:
                await tts.say(f"Watchtower. {w['name']}: {text[:160]}.")
            except Exception:
                pass
        if w.get("alerts") and self.state.get("links") is not None:
            import links
            await links.alert(self.state, "BUCS · " + w["name"], text, news[0]["url"])

    async def loop(self) -> None:
        await asyncio.sleep(20)
        gate = asyncio.Semaphore(4)

        async def one(w):
            async with gate:
                await self.check(w)
        while True:
            due = [w for w in self.watches if w["on"] and self.now() - (w["last"] or 0) >= w["every"] * 60 - 2]
            if due:
                await asyncio.gather(*(one(w) for w in due), return_exceptions=True)
            await asyncio.sleep(15)


def cert_days(host: str, port: int = 443) -> int | None:
    import socket
    import ssl
    try:
        with socket.create_connection((host, port), 8) as s, ssl.create_default_context().wrap_socket(s, server_hostname=host) as t:
            return int((ssl.cert_time_to_seconds(t.getpeercert()["notAfter"]) - time.time()) // 86400)
    except (OSError, ValueError, KeyError):
        return None


def get(state: dict) -> Tower:
    if state.get("watchtower") is None:
        state["watchtower"] = Tower(state)
    return state["watchtower"]


_URL = r"(?:https?://\S+|(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/\S*)?)"
_REPO = r"[\w.-]+/[\w.-]+"
_LIST = re.compile(r"^(?:what are you watching|(?:list|show(?: me)?|read)(?: all)? my watches|what(?:'s| is) on the watchtower)$", re.I)
_STOP = re.compile(r"^(?:stop|quit|end) watching (?P<x>.+)$|^(?:remove|delete) the watch (?:on|for) (?P<y>.+)$", re.I)
_ALERT = r"(?:tell|alert|notify|warn|inform|ping) me (?:when|if|once|as soon as|every time) "
_RULES = [
    ("release", re.compile(rf"^(?:{_ALERT}(?:there(?:'s| is) )?(?:a )?(?:new release|new version|release) (?:of|for|from|on) (?P<t>{_REPO})|watch (?:the )?releases (?:of|from) (?P<t2>{_REPO})|{_ALERT}(?P<t3>{_REPO}) (?:has|gets|ships|releases) .*(?:release|version).*)$", re.I)),
    ("pc", re.compile(rf"^{_ALERT}(?:the |my )?(?P<t>cpu|processor|memory|ram|disk|battery)(?: usage| level)? (?:is |goes |gets |rises |drops |falls )?(?P<op>above|over|below|under|more than|less than) (?P<n>\d{{1,3}}) ?(?:%|percent)?$", re.I)),
    ("site", re.compile(rf"^(?:{_ALERT}(?:the (?:site|website) )?(?P<t>{_URL})(?: site)? (?:is |goes |gets )(?:down|offline|not reachable|unreachable)|(?:monitor|watch) (?:if|whether|that) (?P<t2>{_URL}) (?:is|stays) (?:up|online|down))$", re.I)),
    ("number", re.compile(rf"^{_ALERT}(?:the )?(?P<w>[\w ]{{2,40}}?) (?:on|at) (?P<t>{_URL}) (?:is |goes |gets |drops |falls |rises )?(?P<op>above|over|below|under) (?:[$€£₹]|rs\.? ?)?(?P<n>\d[\d,.]*)$", re.I)),
    ("page", re.compile(rf"^(?:{_ALERT}(?:the (?:page|site|website) )?(?P<t>{_URL}) (?:changes|is updated|updates)|watch (?:the (?:page|site|website) )?(?P<t2>{_URL})(?: for (?:changes|the words? )?(?P<w>.+)?)?)$", re.I)),
    ("topic", re.compile(rf"^(?:{_ALERT}(?:there(?:'s| is) )?(?:something new|(?:any )?news|anything new) (?:about|on) (?P<t>[^/]+)|keep an eye on (?:the )?(?:news|topic) (?:about|of|on) (?P<t2>[^/]+))$", re.I)),
]


async def intent(ctx: dict, text: str, low: str) -> dict | None:
    s = re.sub(r"^(?:(?:hey |ok )?jarvis[, ]+|please |can you |could you )+", "", re.sub(r"\s+", " ", text).strip(" .!?"), flags=re.I)
    ui = [{"type": "dash-cmd", "target": "watch"}]
    if _LIST.match(s):
        w = get(ctx).watches
        return {"say": ("I'm watching " + "; ".join(x["name"] for x in w[:6]) + (f" and {len(w) - 6} more" if len(w) > 6 else "") + ".") if w else "I'm watching nothing yet. Say: tell me when example.com changes.", "agent": None, "ui": ui, "intent": "watch"}
    m = _STOP.match(s)
    if m:
        w = get(ctx).named(m["x"] or m["y"])
        if w is None:
            return None

        def halt(w=w):
            w["on"] = False
            get(ctx)._save()
            return {"ok": True, "say": f"I stopped watching: {w['name']}. It stays on the list, switched off."}
        return {"say": None, "do": halt, "agent": None, "ui": ui, "action": {"name": "watch.stop", "target": w["name"]}, "intent": "watch"}
    for kind, rx in _RULES:
        m = rx.match(s)
        if not m:
            continue
        g = m.groupdict()
        t = next((g[k] for k in ("t", "t2", "t3") if g.get(k)), "")
        op = "above" if (g.get("op") or "").lower() in ("above", "over", "more than") else "below" if g.get("op") else ""
        act = {"name": "watch.add", "target": t[:80]}

        async def run(_p=None, kind=kind, t=t, op=op, words=(g.get("w") or "").strip(), limit=to_number(g["n"]) if g.get("n") else None):
            r = get(ctx).add(kind, t, words=words, op=op, limit=limit, voice=True)
            if not r["ok"]:
                act["ok"] = False
                return f"I can't watch that: {r['error']}."
            w = get(ctx).find(r["id"])
            c = await get(ctx).check(w)
            return f"I'm watching: {w['name']}." + (f" Right now: {w['now']}." if c["ok"] and w["now"] and w["kind"] not in ("page",) else f" The first look failed, {w['error']}; I keep trying." if w["error"] else " I'll tell you when something changes.")
        return {"say": None, "agent": None, "slow": True, "run": run, "ui": ui, "action": act, "intent": "watch"}
    return None


class New(BaseModel):
    kind: str
    target: str = ""
    name: str = ""
    words: str = ""
    op: str = ""
    limit: float | None = None
    every: int = 0
    voice: bool = False
    alerts: bool = True


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]
    no = lambda: None if ctx["commander"]() else JSONResponse({"ok": False, "error": "commander only"}, status_code=403)

    @r.get("/api/watch")
    async def pub():
        return get(st).public()

    @r.post("/api/watch")
    async def add(n: New):
        g = no()
        if g:
            return g
        t = get(st)
        res = t.add(**(n.model_dump() if hasattr(n, "model_dump") else n.dict()))
        if res["ok"] and not res.get("already"):
            res["first"] = await t.check(t.find(res["id"]))
            res["watch"] = t._row(t.find(res["id"]))
            await ctx["audit"]("watch.add", res["watch"]["name"])
        return res

    @r.post("/api/watch/{wid}/{do}")
    async def act(wid: str, do: str):
        g = no()
        if g:
            return g
        t = get(st)
        if wid == "all" and do == "check":
            await asyncio.gather(*(t.check(w) for w in t.watches if w["on"]))
            return {"ok": True, "looked": sum(1 for w in t.watches if w["on"])}
        w = t.find(wid)
        if w is None:
            return JSONResponse({"ok": False, "error": "no such watch"}, status_code=404)
        if do == "check":
            return await t.check(w)
        if do in ("on", "voice", "alerts"):
            w[do] = not w.get(do)
        elif do == "remove":
            t.watches.remove(w)
        else:
            return JSONResponse({"ok": False, "error": "unknown order"}, status_code=404)
        t._save()
        await ctx["audit"]("watch." + do, w["name"])
        return {"ok": True, **({do: w[do]} if do != "remove" else {})}

    return r


async def start(ctx) -> None:
    from agentos_tools import Tool
    st = ctx["state"]
    task = asyncio.create_task(get(st).loop())
    try:
        for _ in range(120):
            reg = getattr(st.get("agentos"), "tools", None)
            if reg is not None:
                async def add(a, t):
                    w = get(st).add(a["kind"], a["target"], words=str(a.get("words") or ""), op=str(a.get("op") or ""), limit=a.get("limit"), by="agent")
                    if not w["ok"]:
                        return {"error": w["error"]}
                    c = await get(st).check(get(st).find(w["id"]))
                    return {"watching": w["watch"]["name"], "now": c.get("now"), "first_look": c.get("error") or "worked"}
                reg.register(Tool("watch_add", "Watch something for the operator and tell them when it changes: a web page, a figure on a page, whether a site is up, GitHub releases, a feed, a topic, or this PC.",
                                  {"type": "object", "properties": {"kind": {"type": "string", "enum": list(KINDS)}, "target": {"type": "string", "maxLength": 400, "description": "address, owner/repository, topic, or cpu/memory/disk/battery"},
                                                                    "words": {"type": "string", "maxLength": 120}, "op": {"type": "string", "enum": ["above", "below"]}, "limit": {"type": "number"}}, "required": ["kind", "target"]}, "action", add))
                break
            await asyncio.sleep(1)
        await task
    finally:
        task.cancel()
