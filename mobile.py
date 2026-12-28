"""MOBILE COMMAND (v10.3): BUCS on the phone, as an app from the phone's own browser. No app store, no BUCS server in between.

GET  /m, /sw.js               the app and its offline shell (the shell holds no data)
GET  /api/mobile              who is asking and what this phone may do; on the PC also the addresses, the QR code and the phones
POST /api/mobile/ask, claim   a signed-in phone asks to be remembered; the same four digits show on both screens
POST /api/mobile/decide, forget   the answer, given at this PC only

What a phone may do:
  · signed in with the access password: see every section, ask every agent, stop everything (as any remote browser since v4)
  · remembered:                        the same for 90 days without the password
  · FULL CONTROL:                      also give orders to this computer and answer approvals. Only when the operator chose it at the
    PC, for this one phone, and only over an encrypted (https) connection: main._hands. Settings, passwords, keys and the
    computer's screen stay with the PC.
A phone never changes who may come in, and BUCS never opens the network by itself: the operator runs the command shown.
"""
from __future__ import annotations

import asyncio
import json
import secrets
import time

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

import devices_link
import nethttp
import pagefiles
import qr

ASK_SEC, KEEP_SEC = 300, 90 * 86400
SERVE = f"tailscale serve --bg {devices_link.PORT}"


class Ask(BaseModel):
    name: str = "phone"


class Claim(BaseModel):
    id: str
    key: str


class Decide(BaseModel):
    id: str
    allow: str = "no"                    # no | view | control


class Forget(BaseModel):
    id: str

APP = "https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/releases/bucs-android.apk"      # v10.5: the native Android app (android/), signed by the owner


def served(out: str) -> bool:
    """`tailscale serve status --json`: is this port offered over https inside the operator's own tailnet?"""
    try:
        d = json.loads(out)
    except ValueError:
        return False
    for site in (d.get("Web") or {}).values():
        for h in (site.get("Handlers") or {}).values():
            if str(h.get("Proxy", "")).rstrip("/").endswith(f":{devices_link.PORT}"):
                return True
    return False


async def links() -> dict:
    """The addresses a phone can really use now, the best one first."""
    out, tail = [], {"installed": bool(devices_link.find_bin("tailscale")), "running": False, "served": False}
    if tail["installed"]:
        b = devices_link.find_bin("tailscale")
        t = devices_link.parse_tailscale(await devices_link._run(b, "status", "--json", timeout=6))
        tail["running"] = bool(t.get("ok") and t.get("state") == "Running")
        if tail["running"] and t.get("dns"):
            tail["served"] = served(await devices_link._run(b, "serve", "status", "--json", timeout=6))
            if tail["served"]:
                out.append({"kind": "tailscale", "url": f"https://{t['dns']}/m", "secure": True})
    if devices_link.BIND not in ("127.0.0.1", "localhost", "::1"):
        d = await asyncio.to_thread(devices_link._lan_sync)
        out += [{"kind": "wifi", "url": f"http://{i['ip']}:{devices_link.PORT}/m", "secure": False}
                for i in d["interfaces"] if not i["ip"].startswith("100.")][:2]
    return {"links": out, "tailscale": tail, "serve": SERVE}


def build_router(ctx) -> APIRouter:
    r, st, auth = APIRouter(), ctx["state"], ctx["auth"]
    waiting: dict[str, dict] = {}
    cache = {"ts": 0.0, "d": None}

    def fresh():
        for k in [k for k, w in waiting.items() if time.time() - w["ts"] > ASK_SEC]:
            waiting.pop(k)
        return waiting

    def here(request: Request):
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "phones are managed at the PC"}, status_code=403)
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        return None

    async def changed():
        if st.get("hub"):
            await st["hub"].broadcast({"type": "mobile"})

    @r.get("/m")
    def app_page():
        return HTMLResponse(pagefiles.page("mobile.html"))

    @r.get("/sw.js")
    def worker():
        return FileResponse(pagefiles.STATIC / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @r.get("/api/mobile")
    async def state(request: Request):
        host, p = ctx["host_only"](request), auth.phone(request.cookies.get("bucs_phone", ""))
        out = {"ok": True, "host": host, "commander": ctx["commander"](), "secure": request.url.scheme == "https", "hands": (ctx.get("hands") or ctx["host_only"])(request),
               "phone": {"name": p["name"], "control": p["control"]} if p else None}
        if host:
            if time.time() - cache["ts"] > 20:
                cache.update(ts=time.time(), d=await links())
            d = cache["d"]
            out.update(d, password_set=auth.password_set, port=devices_link.PORT, phones=auth.phone_list(),
                       waiting=[{"id": k, "name": w["name"], "code": w["code"], "secure": w["secure"]} for k, w in fresh().items() if w["allow"] is None],
                       qr=qr.svg(d["links"][0]["url"]) if d["links"] else None, app={"url": APP, "qr": qr.svg(APP)})
        return nethttp.quick_json(out)

    @r.get("/api/mobile/reply/{cid}")
    async def reply(cid: str):
        """The whole answer of an order: the live line carries only its first 600 letters."""
        e = st.get("engine")
        c = next((c for c in [*getattr(e, "active", {}).values(), *getattr(e, "recent", [])] if c.id == cid), None) if e else None
        return {"ok": True, "reply": c.reply, "stage": c.stage} if c else {"ok": False, "error": "that answer is no longer kept"}

    @r.post("/api/mobile/ask")
    async def ask(req: Ask, request: Request):
        if ctx["host_only"](request):
            return {"ok": False, "error": "this is the PC itself; open BUCS on the phone"}
        if len([w for w in fresh().values() if w["allow"] is None]) >= 3:
            return {"ok": False, "error": "three phones already wait for an answer at the PC"}
        i, name = secrets.token_hex(6), " ".join(req.name.split())[:32] or "phone"
        w = waiting[i] = {"ts": time.time(), "name": name, "code": f"{secrets.randbelow(10000):04d}", "key": secrets.token_hex(24), "allow": None, "secure": request.url.scheme == "https"}
        await ctx["audit"]("mobile.ask", f"a phone called '{name}' asks to be remembered")
        await changed()
        return {"ok": True, "id": i, "key": w["key"], "code": w["code"]}

    @r.post("/api/mobile/claim")
    async def claim(req: Claim, request: Request):
        w = fresh().get(req.id)
        if w is None or not secrets.compare_digest(w["key"], req.key):
            return {"ok": False, "error": "that request has ended; ask again"}
        if w["allow"] is None:
            return {"ok": True, "waiting": True}
        waiting.pop(req.id)
        if w["allow"] == "no":
            return {"ok": False, "error": "refused at the PC"}
        raw = auth.add_phone(w["name"], w["allow"] == "control", request.cookies.get("bucs_session", ""))
        resp = JSONResponse({"ok": True, "waiting": False, "control": w["allow"] == "control"})
        resp.set_cookie("bucs_phone", raw, max_age=KEEP_SEC, httponly=True, samesite="lax", secure=request.url.scheme == "https", path="/")
        await changed()
        return resp

    @r.post("/api/mobile/decide")
    async def decide(req: Decide, request: Request):
        if g := here(request):
            return g
        w = fresh().get(req.id)
        if w is None or req.allow not in ("no", "view", "control"):
            return {"ok": False, "error": "that request has ended"}
        w["allow"] = req.allow
        await ctx["audit"]("mobile.decide", f"phone '{w['name']}': {req.allow}")
        await changed()
        return {"ok": True}

    @r.post("/api/mobile/forget")
    async def forget(req: Forget, request: Request):
        if g := here(request):
            return g
        ok = auth.drop_phone(req.id)
        if ok:
            await ctx["audit"]("mobile.forget", "a phone was removed")
            await changed()
        return {"ok": ok} if ok else {"ok": False, "error": "no such phone"}

    return r
