"""MOBILE COMMAND (v10.3): BUCS on the phone, as an app from the phone's own browser. No app store, no BUCS server in between.

GET  /m, /sw.js               the app and its offline shell (the shell holds no data)
GET  /api/mobile              who is asking and what this phone may do; on the PC also the addresses, the QR code and the phones
POST /api/mobile/ask, claim   a signed-in phone asks to be remembered; the same four digits show on both screens
POST /api/mobile/decide, forget   the answer, given at this PC only
     /api/mobile/beat, ring, ring/stop, ringing   the phone's battery and network, and RING (phonecard.py)
     /api/mobile/pair, /pair, /api/pair   ONE SCAN (v10.7, pairing.py): the operator makes a code at the PC, the phone scans it and is in
     /api/mobile/pair/number, /pair?manifest=1   the icon on an iPhone's Home Screen gets its own pass (v11, pairing.py)
     /api/mobile/push         notifications (v11, webpush.py)

What a phone may do:
  · signed in with the access password: see every section, ask every agent, stop everything (as any remote browser since v4)
  · remembered:                        the same for 90 days without the password; a phone let in at the PC gets in even when no password is set
  · FULL CONTROL:                      also give orders to this computer and answer approvals. Only when the operator chose it at the
    PC, for this one phone, and only over an encrypted (https) connection: main._hands. Settings, passwords, keys and the
    computer's screen stay with the PC.
A phone never changes who may come in, and BUCS never opens the network by itself: the operator runs the command shown.
"""
from __future__ import annotations

import asyncio
import json
import platform
import secrets
import time

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field

import devices_link
import nethttp
import pagefiles
import pairing
import phonecard
import qr
import rights
import webpush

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


class Right(BaseModel):
    right: str = "view"                  # view | control


class Beat(BaseModel):
    battery: int | None = None
    charging: bool = False
    net: str = ""
    ring: bool = False
    app: str = ""
    storage: int | None = None           # percent used; only when the switch on the phone allows it
    mem: int | None = None


class Rung(BaseModel):
    n: int
    state: str


class Scan(BaseModel):
    token: str = Field("", max_length=80)
    key: str = Field("", max_length=80)
    name: str = Field("phone", max_length=80)
    want: str = Field("", max_length=8)      # "" hand in a code · me: does this browser have a pass? · number: eight digits for the icon of this same phone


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
    out, tail = [], {"installed": bool(devices_link.find_bin("tailscale")), "running": False, "served": False, "state": "", "funnel": False, "phones": []}
    if tail["installed"]:
        b = devices_link.find_bin("tailscale")
        raw = await devices_link._run(b, "status", "--json", timeout=6)
        t, own = devices_link.parse_tailscale(raw), pairing.tailnet(raw)
        tail["running"] = bool(t.get("ok") and t.get("state") == "Running")
        tail.update(state=t.get("state", ""), phones=own["phones"])
        if tail["running"] and t.get("dns"):
            offer = await devices_link._run(b, "serve", "status", "--json", timeout=6)
            tail.update(served=served(offer), funnel=pairing.funnel(offer))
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
    codes = st["pairing"] = pairing.Pairing(auth, st, ctx.get("commander") or (lambda: False))

    cards = st["phone_cards"] = phonecard.Cards()
    push = webpush.get(ctx)
    r.include_router(webpush.build_router(ctx))

    async def now_links(age: float) -> dict:
        if cache["d"] is None or time.time() - cache["ts"] > age:
            cache.update(ts=time.time(), d=await links())
        return cache["d"]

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
            left = codes.left()
            d = await now_links(4 if left else 20)                   # while a code is on the screen, the phone's own Tailscale is watched closely
            out.update(d, pair={"left": left, "right": codes.live["right"]} if left else None, joined=codes.joined, password_set=auth.password_set, port=devices_link.PORT, phones=[{**x, **cards.card(x["id"]), "push": push.has(x["id"])} for x in auth.phone_list()],
                       waiting=[{"id": k, "name": w["name"], "code": w["code"], "secure": w["secure"]} for k, w in fresh().items() if w["allow"] is None],
                       qr=qr.svg(d["links"][0]["url"]) if d["links"] else None, app={"url": APP, "qr": qr.svg(APP)})
        elif p:
            push.live(p["id"])                                       # BUCS is open there: the number on its icon starts again
            w = cards.wanted(p["id"])
            out["phone"].update(id=p["id"], ring=w["n"] if w else 0)
            if p["control"] and out["hands"]:                        # a FULL CONTROL phone may ring the others, for example a lost one
                out["phones"] = [{"id": x["id"], "name": x["name"], **cards.card(x["id"]), "push": push.has(x["id"])} for x in auth.phone_list() if x["id"] != p["id"]]
        resp = nethttp.quick_json(out)
        if p and not host and "BUCS Android" not in request.headers.get("user-agent", ""):      # a browser drops a cookie 90 days after it was set, also one that is used every day
            keep(resp, request.cookies["bucs_phone"], request)
        return resp

    def keep(resp, raw: str, request: Request) -> None:
        resp.set_cookie("bucs_phone", raw, max_age=KEEP_SEC, httponly=True, samesite="lax", secure=request.url.scheme == "https", path="/")

    @r.get("/api/mobile/reply/{cid}")
    async def reply(cid: str):
        """The whole answer of an order: the live line carries only its first 600 letters."""
        e = st.get("engine")
        c = next((c for c in [*getattr(e, "active", {}).values(), *getattr(e, "recent", [])] if c.id == cid), None) if e else None
        if c is not None and not rights.hears(st, getattr(c, "private", "")):
            c = None
        return {"ok": True, "reply": c.reply, "stage": c.stage, "agent": getattr(c, "handled_by", None) or getattr(c, "agent", None), "error": getattr(c, "error", None)} if c else {"ok": False, "error": "that answer is no longer kept"}

    @r.post("/api/mobile/ask")
    async def ask(req: Ask, request: Request):
        if ctx["host_only"](request):
            return {"ok": False, "error": "this is the PC itself; open BUCS on the phone"}
        if len([w for w in fresh().values() if w["allow"] is None]) >= 3:
            return {"ok": False, "error": "three phones already wait for an answer at the PC"}
        i, name = secrets.token_hex(6), pairing.label(req.name)
        w = waiting[i] = {"ts": time.time(), "name": name, "code": f"{secrets.randbelow(10000):04d}", "key": secrets.token_hex(24), "allow": None, "secure": request.url.scheme == "https"}
        await ctx["audit"]("mobile.ask", f"a phone called '{name}' asks to be remembered")
        await changed()
        return {"ok": True, "id": i, "key": w["key"], "code": w["code"]}

    @r.post("/api/mobile/claim")
    async def claim(req: Claim, request: Request):
        w = fresh().get(req.id)
        if w is None or not secrets.compare_digest(w["key"].encode(), req.key.encode("utf-8", "replace")):
            return {"ok": False, "error": "that request has ended; ask again"}
        if w["allow"] is None:
            return {"ok": True, "waiting": True}
        waiting.pop(req.id)
        if w["allow"] == "no":
            return {"ok": False, "error": "refused at the PC"}
        me, session = its(request), request.cookies.get("bucs_session", "")
        if me:                                                      # the same phone asked for more: it stays one entry, and its old pass ends
            raw = auth.renew_phone(me["id"], me["name"], w["allow"] == "control", *([pairing.sha(request.cookies.get("bucs_phone", ""))] if hasattr(auth, "also_phone") else []))
            auth.join(session, me["id"])
        else:
            raw = auth.add_phone(w["name"], w["allow"] == "control", session)
        resp = JSONResponse({"ok": True, "waiting": False, "control": w["allow"] == "control"})
        keep(resp, raw, request)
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
            codes.forget(req.id)
            await push.forget(req.id)
            await ctx["audit"]("mobile.forget", "a phone was removed")
            await changed()
        return {"ok": ok} if ok else {"ok": False, "error": "no such phone"}

    # ── the card of a phone, and RING ──
    def its(request: Request):
        return auth.phone(request.cookies.get("bucs_phone", ""))

    @r.post("/api/mobile/beat")
    async def beat(req: Beat, request: Request):
        p = its(request)
        if p is None:
            return JSONResponse({"ok": False, "error": "only a remembered phone"}, status_code=403)
        before = cards.card(p["id"])
        cards.beat(p["id"], req.battery, req.charging, req.net, req.ring, req.app, req.storage, req.mem)
        if "together" in st and request.client:                      # which Tailscale device it is: kept in memory, never shown
            st["together"].where[p["id"]] = request.client.host
        after = cards.card(p["id"])
        if any(before[k] != after[k] for k in ("battery", "charging", "net", "may_ring")):
            await changed()
        return {"ok": True, "id": p["id"]}

    def may_ring(request: Request):
        if not (ctx.get("hands") or ctx["host_only"])(request) or not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "ringing belongs to the PC and to a phone with FULL CONTROL"}, status_code=403)
        return None

    async def ring(pid: str) -> dict:
        if not any(x["id"] == pid for x in auth.phone_list()):
            return {"ok": False, "error": "no such phone"}
        if not cards.live(pid) and push.has(pid):                   # its page is closed, so it can't ring; a notification still comes through
            d = await push.ring(pid)
            await ctx["audit"]("mobile.ring", "a notification to find a phone: " + ("sent" if d["ok"] else "not sent"))
            return {**d, "say": "A notification is on its way. The phone makes its usual sound for it once, unless it is muted."} if d["ok"] else d
        d = cards.start(pid)
        if d["ok"]:
            await ctx["audit"]("mobile.ring", "a phone was asked to ring")
            await st["hub"].broadcast({"type": "ring", "to": pid, "n": d["n"]})
            await changed()
            st["phone_ring_end"] = asyncio.create_task(over(pid, d["n"]))
        return d

    async def over(pid: str, n: int) -> None:
        """Nobody answered: the card says so by itself."""
        await asyncio.sleep(phonecard.WANT_SEC + 1)
        if cards.ring and cards.ring["n"] == n and cards.wanted(pid) is None and cards.ring["state"] == "silent":
            await changed()

    async def hush(pid: str) -> dict:
        ok = cards.stop(pid)
        if ok:
            await st["hub"].broadcast({"type": "ring", "to": pid, "n": 0})
            await changed()
        return {"ok": ok} if ok else {"ok": False, "error": "it does not ring"}
    st["phone_ring"], st["phone_hush"] = ring, hush                   # for the spoken order (intents.i_phone)

    @r.post("/api/mobile/ring")
    async def ring_route(req: Forget, request: Request):
        return may_ring(request) or await ring(req.id)

    @r.post("/api/mobile/ring/stop")
    async def ring_stop(req: Forget, request: Request):
        return may_ring(request) or await hush(req.id)

    @r.post("/api/mobile/ringing")
    async def ringing(req: Rung, request: Request):
        p = its(request)
        ok = p is not None and cards.says(p["id"], req.n, req.state)
        if ok:
            await changed()
        return {"ok": ok} if ok else {"ok": False, "error": "that ring is over"}

    # ── ONE SCAN ──
    @r.post("/api/mobile/pair")
    async def pair(req: Right, request: Request):
        if g := here(request):
            return g
        if req.right not in ("view", "control"):
            return {"ok": False, "error": "choose what this phone may do"}
        if pairing.acting(st):
            return JSONResponse({"ok": False, "error": "COMPUTER USE is working on this PC. Let it finish or stop it, then make the code."}, status_code=409)
        d = await now_links(0)
        best = next((x for x in d["links"] if x["kind"] == "tailscale"), None)
        if d["tailscale"]["funnel"]:
            return {"ok": False, "error": "Tailscale Funnel is on: this PC is open to the whole internet. Switch Funnel off first (tailscale funnel reset)."}
        if best is None:
            return {"ok": False, "error": "This PC is not offered in your Tailscale yet. The steps below show what is missing."}
        token = codes.start(req.right)
        await ctx["audit"]("mobile.pair", f"a code for a new phone, {'FULL CONTROL' if req.right == 'control' else 'SEE AND ASK'}")
        return JSONResponse({"ok": True, "qr": qr.svg(best["url"][:-2] + "/pair#" + token), "left": codes.left(), "right": req.right}, headers={"Cache-Control": "no-store"})

    @r.post("/api/mobile/pair/number")
    async def pair_number(request: Request):
        """The live code as eight digits: for BUCS on an iPhone's Home Screen, which has no camera view of its own."""
        if g := here(request):
            return g
        n = codes.number()
        if not n:
            return {"ok": False, "error": "The code is over. Press CONNECT A PHONE again."}
        return JSONResponse({"ok": True, "number": n, "left": codes.left()}, headers={"Cache-Control": "no-store"})

    @r.post("/api/mobile/pair/end")
    async def pair_end(request: Request):
        if g := here(request):
            return g
        codes.end()
        return {"ok": True}

    @r.get("/pair")
    async def pair_page(request: Request, manifest: str = ""):
        if manifest:                                                # read by Safari when the icon is made; it sends the cookie because the page asks for that (crossorigin="use-credentials")
            d, p = json.loads((pagefiles.STATIC / "bucs.webmanifest").read_text(encoding="utf-8")), its(request)
            if p and request.url.scheme == "https" and not ctx["host_only"](request):
                d["start_url"] = "/m#" + codes.hand(p["id"], request.client.host if request.client else "")
            return Response(json.dumps(d, ensure_ascii=False), media_type="application/manifest+json", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        return HTMLResponse(pagefiles.page("pair.html"), headers=pairing.head())

    @r.post("/api/pair")
    async def pair_claim(req: Scan, request: Request):
        ip = request.client.host if request.client else ""
        if ctx["host_only"](request) or request.url.scheme != "https":
            return JSONResponse({"ok": False, "error": "Scan the code with the phone itself; it works over the encrypted address only."}, status_code=403)
        if req.want:
            p, bare = its(request), {"Cache-Control": "no-store"}
            if req.want == "number" and p:
                return JSONResponse({"ok": True, "number": codes.hand(p["id"], ip, number=True), "left": pairing.HAND_SEC}, headers=bare)
            return JSONResponse({"ok": bool(p), "control": bool(p and p["control"])} if req.want == "me" else {"ok": False, "error": "This browser is not connected with your PC."}, headers=bare)
        d = await codes.claim(req.token, req.key, req.name, ip, request.cookies.get("bucs_phone", ""), request.cookies.get("bucs_session", ""))
        if not d["ok"]:
            await ctx["audit"]("mobile.pair_refused", f"a code from {ip} was not accepted")
            return JSONResponse(d, status_code=403, headers={"Cache-Control": "no-store"})
        resp = JSONResponse({"ok": True, "control": d["control"], "pc": platform.node()[:40]}, headers={"Cache-Control": "no-store"})
        keep(resp, d["raw"], request)
        await ctx["audit"]("mobile.paired", f"the icon of phone '{d['name']}' got its own pass" if d.get("same") else f"phone '{d['name']}' joined with the code: {'FULL CONTROL' if d['control'] else 'SEE AND ASK'}")
        await changed()
        return resp

    return r


async def start(ctx) -> None:
    await webpush.start(ctx)
