"""WEB PUSH (v11): notifications and the number on the icon, for BUCS on the Home Screen of an iPhone (iOS 16.4+) and in a phone's browser.

GET  /api/mobile/push     for a connected phone: BUCS's public key and what this phone wants to hear
POST /api/mobile/push     {"do": "on", "sub": {...}, "yes", "urgent", "warn", "words"} · {"do": "set", ...} · {"do": "off", "endpoint"} · {"do": "test"}

How it goes: the phone's browser gives BUCS an address at its maker's push service (Apple, Google, Mozilla or Microsoft) and two keys. BUCS encrypts every message for
that phone (RFC 8291), signs that it comes from this BUCS (VAPID, RFC 8292), and hands it to that service. The service sees that something was sent, when, and how long it
is; it can't read it. No account anywhere is needed (developer.apple.com, "Sending web push notifications in web apps and browsers").

Rules: a notification only tells. Nothing is answered or started by it: YES and NO stay in the app, with the rights that this phone has there. Only a phone with FULL
CONTROL hears what waits for a yes. A phone that has BUCS open in front of it gets none. A removed phone gets none any more, and its address is deleted.
The keys and the phones' addresses are in .update/webpush.json, on this PC only, and never in an answer, a log line or a prompt."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from atomicio import atomic_write_text

STORE = Path(__file__).parent / ".update" / "webpush.json"
# the only places a message is ever sent to. A phone names its address itself, so a free choice would let it send BUCS anywhere
SERVICES = [("Apple", re.compile(r"(?:[a-z0-9-]+\.)+push\.apple\.com")), ("Google", re.compile(r"fcm\.googleapis\.com")),
            ("Mozilla", re.compile(r"updates\.push\.services\.mozilla\.com")), ("Microsoft", re.compile(r"(?:[a-z0-9-]+\.)+notify\.windows\.com"))]
CONTACT = "mailto:push@example.com"        # RFC 8292 2.1 "sub": a contact, by its own example. Neutral on purpose: the push service learns no name. A real address may stand here when the owner wants one
JWT_S, RENEW_S = 12 * 3600, 10 * 3600       # RFC 8292: at most 24 hours. Apple: not a new one more often than once an hour
URGENT, WARN = ("critical", "emergency", "high"), ("warning",)
LOOK = {"talk", "computeruse", "hyperdrive", "agentos", "swarm", "mobile"}      # after these something may wait for a yes
WAIT_S, AGAIN_S, SPAN_S, MOST, EACH = 2.5, 600, 600, 8, 3
TRIES, LATER_S = 3, 45                      # a question that did not get out of the PC
KINDS = {"yes": True, "urgent": True, "warn": False}


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(str(s).rstrip("=") + "=" * (-len(str(s).rstrip("=")) % 4))


def service(endpoint: str) -> str:
    """Whose push service this address belongs to, or "" when BUCS must not send there."""
    try:
        u = urlsplit(endpoint)
        host, port = u.hostname or "", u.port
    except ValueError:
        return ""
    if u.scheme != "https" or port not in (None, 443) or u.username or u.password or not u.path.strip("/") or len(endpoint) > 1200 or re.search(r"[\s\\]", endpoint):
        return ""
    return next((n for n, p in SERVICES if p.fullmatch(host)), "")


def encrypt(text: bytes, p256dh: str, auth: str, key=None, salt: bytes | None = None) -> bytes:
    """One aes128gcm record for this phone: RFC 8291 section 3.4 on top of RFC 8188 section 2."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    them, key, salt = unb64(p256dh), key or ec.generate_private_key(ec.SECP256R1()), salt or os.urandom(16)
    me = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), them))

    def derive(secret, n, salted, info):
        return HKDF(algorithm=hashes.SHA256(), length=n, salt=salted, info=info).derive(secret)
    ikm = derive(shared, 32, unb64(auth), b"WebPush: info\0" + them + me)
    cek, nonce = derive(ikm, 16, salt, b"Content-Encoding: aes128gcm\0"), derive(ikm, 12, salt, b"Content-Encoding: nonce\0")
    return salt + (4096).to_bytes(4, "big") + bytes([len(me)]) + me + AESGCM(cek).encrypt(nonce, text + b"\x02", None)


def new_key() -> str:
    from cryptography.hazmat.primitives.asymmetric import ec
    return b64(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big"))


def load_key(raw: str):
    from cryptography.hazmat.primitives.asymmetric import ec
    return ec.derive_private_key(int.from_bytes(unb64(raw), "big"), ec.SECP256R1())


def public(key) -> str:
    from cryptography.hazmat.primitives import serialization
    return b64(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))


def signed(key, origin: str, now: float) -> str:
    """The Authorization line of RFC 8292: who sends, to which service, until when."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    part = ".".join(b64(json.dumps(x, separators=(",", ":")).encode()) for x in ({"typ": "JWT", "alg": "ES256"}, {"aud": origin, "exp": int(now + JWT_S), "sub": CONTACT}))
    r, s = decode_dss_signature(key.sign(part.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={part}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={public(key)}"


def message(title: str, body: str, url: str, tag: str, badge: int) -> bytes:
    """Declarative Web Push: iOS 18.4 and newer show it without any script (webkit.org/blog/16535). static/sw.js reads the same text on older ones and on Android.
    The number for the icon stands twice: beside "notification" as WebKit's parser reads it today, and inside, as Apple's article shows it."""
    n = str(max(0, badge))
    return json.dumps({"web_push": 8030, "app_badge": n, "notification": {"title": title, "body": body, "navigate": url, "tag": tag, "lang": "en", "dir": "ltr", "silent": False, "app_badge": n}},
                      ensure_ascii=False, separators=(",", ":")).encode()


def short(s, n: int) -> str:
    s = re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff\s]+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


async def _post(url: str, head: dict, body: bytes) -> tuple[int, dict]:
    import httpx
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
        r = await c.post(url, headers=head, content=body)
    try:
        why = str((r.json() or {}).get("reason") or "")
    except (ValueError, AttributeError):
        why = ""
    return r.status_code, {"reason": why, "retry": r.headers.get("retry-after", "")}


def _waiting(st) -> dict | None:
    import sidekick
    return sidekick.pending(st)


class Push:
    def __init__(self, state, auth, store: Path = STORE, post=_post, now=time.time, waiting=_waiting, commander=lambda: True) -> None:
        self.state, self.auth, self.store, self.post, self.now, self.waiting, self.commander = state, auth, Path(store), post, now, waiting, commander
        self.data, self.key, self.jwt, self.lock = None, None, {}, asyncio.Lock()
        self.told: dict[str, str] = {}                              # phone → the question it was told about
        self.unseen: dict[str, int] = {}
        self.titles: dict[tuple, float] = {}
        self.sent: dict[str, list[float]] = {}
        self.hold: dict[str, float] = {}                            # an address that asked for a pause
        self.tries: dict[tuple, int] = {}
        self.timer = self.retry = None
        self.jobs: set = set()

    # ── what is kept ──
    def load(self) -> dict:
        if self.data is None:
            try:
                d = json.loads(self.store.read_text(encoding="utf-8"))
                self.key = load_key(d["key"])
                self.data = {"key": d["key"], "phones": {str(k): v for k, v in d["phones"].items() if isinstance(v, dict) and isinstance(v.get("subs"), list)}}
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                raw = new_key()
                self.key, self.data = load_key(raw), {"key": raw, "phones": {}}
        return self.data

    async def save(self) -> None:
        async with self.lock:
            text = json.dumps(self.data)

            def put():
                self.store.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_text(self.store, text)
            try:
                await asyncio.to_thread(put)
            except OSError:
                pass                                                # it works until the next start

    def has(self, pid: str) -> bool:
        return bool((self.load()["phones"].get(pid) or {}).get("subs"))

    def any(self) -> bool:
        return any(p["subs"] for p in self.load()["phones"].values())

    def view(self, pid: str) -> dict:
        p = self.load()["phones"].get(pid) or {}
        return {"ok": True, "key": public(self.key), "on": bool(p.get("subs")), **{k: bool(p.get(k, v)) for k, v in KINDS.items()}, "words": bool(p.get("words", True)),
                "by": sorted({service(s["endpoint"]) for s in p.get("subs") or []}), "last": p.get("last")}

    async def put(self, pid: str, sub: dict, origin: str, wish: dict) -> str:
        """Keeps where this phone listens. "" or why not."""
        end, keys = str(sub.get("endpoint") or ""), sub.get("keys") or {}
        if not service(end):
            return "This browser uses a push service that BUCS does not know."
        try:
            from cryptography.hazmat.primitives.asymmetric import ec
            pub, sec = unb64(keys["p256dh"]), unb64(keys["auth"])
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub)
            if len(pub) != 65 or len(sec) != 16:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return "The phone sent keys that BUCS can't use. Switch notifications off and on again."
        d = self.load()["phones"]
        for p in d.values():                                        # one address belongs to one phone
            p["subs"] = [s for s in p["subs"] if s["endpoint"] != end]
        p = d.setdefault(pid, {"subs": [], **KINDS, "words": True, "last": None})
        p["subs"] = [*p["subs"], {"endpoint": end, "p256dh": b64(pub), "auth": b64(sec), "origin": origin}][-EACH:]
        self.wish(pid, wish)
        await self.save()
        return ""

    def wish(self, pid: str, wish: dict) -> None:
        p = self.load()["phones"].get(pid)
        if p:
            p.update({k: bool(v) for k, v in wish.items() if k in (*KINDS, "words") and v is not None})

    async def off(self, pid: str, endpoint: str = "") -> None:
        p = self.load()["phones"].get(pid)
        if p:
            p["subs"] = [s for s in p["subs"] if endpoint and s["endpoint"] != endpoint]
            await self.save()

    async def forget(self, pid: str) -> None:
        for d in (self.told, self.unseen, self.sent):
            d.pop(pid, None)
        if self.load()["phones"].pop(pid, None) is not None:
            await self.save()

    async def tidy(self) -> dict[str, dict]:
        """The phones that still belong here. Whoever is gone from the list is gone from this one."""
        here = {p["id"]: p for p in self.auth.phone_list()}
        for pid in [p for p in self.load()["phones"] if p not in here]:
            await self.forget(pid)
        return here

    # ── sending ──
    def live(self, pid: str) -> bool:
        c = self.state.get("phone_cards")
        on = bool(c and c.live(pid))
        if on:
            self.unseen.pop(pid, None)
        return on

    def room(self, pid: str) -> bool:
        now = self.now()
        t = self.sent[pid] = [x for x in self.sent.get(pid, []) if now - x < SPAN_S]
        if len(t) >= MOST:
            return False
        t.append(now)
        return True

    def auth_line(self, endpoint: str) -> str:
        u = urlsplit(endpoint)
        origin, now = f"{u.scheme}://{u.hostname}", self.now()
        t, line = self.jwt.get(origin, (0, ""))
        if not line or not 0 <= now - t < RENEW_S:
            line = signed(self.key, origin, now)
            self.jwt[origin] = (now, line)
        return line

    def mark(self, s: str) -> str:
        """The same thing gets the same mark, and nobody without BUCS's key can tell which thing: the push service reads the Topic line."""
        return b64(hashlib.sha256(f"{self.load()['key']}:{s}".encode("utf-8", "replace")).digest())[:16]

    async def send(self, pid: str, title: str, body: str, tag: str, ttl: int, plain: str = "") -> dict:
        """To every browser of this phone. {"ok": the service took it} says nothing about whether somebody saw it."""
        p = self.load()["phones"].get(pid)
        if not p or not p["subs"]:
            return {"ok": False, "error": "This phone has not switched on notifications."}
        if not p.get("words", True) and plain:                      # the lock screen shows only that there is something
            title, body = "BUCS", plain
        self.unseen[pid] = self.unseen.get(pid, 0) + 1
        ok, why, gone, changed = False, "", [], False
        for s in list(p["subs"]):
            by, now = service(s["endpoint"]), self.now()
            if not by or self.hold.get(s["endpoint"], 0) > now:
                why = why or f"{by or 'The push service'} asked for a pause."
                continue
            data = message(short(title, 80) or "BUCS", short(body, 160), f"{s['origin']}/m#{tag.split('-')[0]}", tag, self.unseen.get(pid, 1))
            head = {"TTL": str(ttl), "Urgency": "high", "Topic": self.mark(tag), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "Authorization": self.auth_line(s["endpoint"])}
            try:
                code, more = await self.post(s["endpoint"], head, encrypt(data, s["p256dh"], s["auth"]))
            except asyncio.CancelledError:
                raise
            except Exception:                                       # no way out of the PC, a time-out, a broken line
                why = f"{by} did not answer. Is this PC online?"
                continue
            if 200 <= code < 300:
                ok = True
            elif code in (404, 410):                                # the phone took its permission back, or the icon was deleted
                gone.append(s["endpoint"])
                why = why or "This phone has switched its notifications off."
            elif code == 429 or code >= 500:
                wait = int(more.get("retry")) if str(more.get("retry")).isdecimal() else 60
                self.hold[s["endpoint"]] = now + min(3600, max(30, wait))
                why = f"{by} asked for a pause."
            else:
                why = f"{by} did not accept it. Switch notifications off and on again on this phone."
        if gone:
            p["subs"], changed = [s for s in p["subs"] if s["endpoint"] not in gone], True
        if not ok and self.unseen.get(pid):
            self.unseen[pid] -= 1
        was = (p.get("last") or {}).get("ok")
        p["last"] = {"ts": round(self.now()), "ok": ok, "why": "" if ok else why}
        if changed or was is not ok:
            await self.save()
        return {"ok": True} if ok else {"ok": False, "error": why}

    async def test(self, pid: str) -> dict:
        return await self.send(pid, "BUCS reaches this phone", "This is how alerts and questions of your PC will look.", "test", 120) if self.room(pid) else {"ok": False, "error": "That was often enough. Try again in some minutes."}

    async def ring(self, pid: str) -> dict:
        if not self.room(pid):
            return {"ok": False, "error": "It was asked often enough. Try again in some minutes."}
        return await self.send(pid, "Your PC is looking for this phone", "Somebody at your PC pressed RING IT.", "ring", 60)

    # ── what is worth telling ──
    async def alert(self, m: dict) -> int:
        sev, title, now, n = str(m.get("severity") or ""), short(m.get("title"), 80), self.now(), 0
        kind = "urgent" if sev in URGENT else "warn" if sev in WARN else ""
        self.titles = {k: t for k, t in self.titles.items() if now - t < AGAIN_S}
        if not kind or not title:
            return 0
        for pid, x in (await self.tidy()).items():
            if m.get("private") and not (x["control"] and self.commander()):      # what is the commander's own goes only to his phones
                continue
            p = self.load()["phones"].get(pid)
            if p and p["subs"] and p.get(kind, KINDS[kind]) and (pid, kind, title) not in self.titles and not self.live(pid) and self.room(pid):
                self.titles[pid, kind, title] = now                 # a warning that turns urgent is told again
                if (await self.send(pid, title, m.get("detail") or "", "alert-" + self.mark(title), 3600, "There is an alert on your PC."))["ok"]:
                    n += 1
                else:                                               # it did not get out: the next time counts as the first
                    self.titles.pop((pid, kind, title), None)
                    if now in self.sent.get(pid, []):
                        self.sent[pid].remove(now)
        return n

    async def look(self) -> int:
        """Something may wait for a yes. Each phone hears of one question once, and only while BUCS is not open on it."""
        w = self.waiting(self.state) if self.commander() else None
        if not w or w.get("kind") not in ("approval", "question"):
            self.told.clear()
            self.tries.clear()
            return 0
        n, again = 0, False
        for pid, x in (await self.tidy()).items():
            p = self.load()["phones"].get(pid)
            if p and p["subs"] and p.get("yes", True) and x["control"] and self.told.get(pid) != w["id"] and not self.live(pid):
                self.told[pid] = w["id"]
                if (await self.send(pid, "BUCS asks you" if w["kind"] == "question" else "BUCS needs your yes", w.get("text") or "", "yes", 900, "Something waits for your answer."))["ok"]:
                    n += 1
                elif self.has(pid):
                    t = self.tries[pid, w["id"]] = self.tries.get((pid, w["id"]), 0) + 1
                    if t < TRIES and self.told.get(pid) == w["id"]:
                        del self.told[pid]
                        again = True
        if again and (self.retry is None or self.retry.done()):
            async def later():
                await asyncio.sleep(LATER_S)
                self.retry = None
                await self.look()
            self.retry = self.job(later())
        return n

    def hear(self, m: dict) -> None:
        t = m.get("type")
        if t not in LOOK and t != "alert" or not self.any():
            return
        if t == "alert":
            self.job(self.alert(m))
        elif self.timer is None or self.timer.done():               # a moment later: most questions are answered at once, where they came up
            async def later():
                await asyncio.sleep(WAIT_S)
                self.timer = None
                await self.look()
            self.timer = self.job(later())

    def job(self, c):
        t = asyncio.create_task(c)
        self.jobs.add(t)

        def over(t):
            self.jobs.discard(t)
            t.cancelled() or t.exception()                          # one that failed must not end the others, nor fill the log
        t.add_done_callback(over)
        return t

    async def run(self, hub) -> None:
        await asyncio.to_thread(self.load)
        q = hub.subscribe()
        try:
            while True:
                self.hear(await q.get())
        finally:
            hub.unsubscribe(q)


class Req(BaseModel):
    do: str = Field("set", max_length=8)
    sub: dict | None = None
    endpoint: str = Field("", max_length=1200)
    yes: bool | None = None
    urgent: bool | None = None
    warn: bool | None = None
    words: bool | None = None


def get(ctx) -> Push:
    st = ctx["state"]
    if "webpush" not in st:
        st["webpush"] = Push(st, ctx["auth"], commander=ctx.get("commander") or (lambda: False))
    return st["webpush"]


def build_router(ctx) -> APIRouter:
    r, auth = APIRouter(), ctx["auth"]
    push = get(ctx)

    def its(request: Request):
        return auth.phone(request.cookies.get("bucs_phone", ""))

    def no(why: str, code: int = 403):
        return JSONResponse({"ok": False, "error": why}, status_code=code)

    @r.get("/api/mobile/push")
    async def state(request: Request):
        p = its(request)
        if p is None:
            return no("Notifications are for a connected phone. Connect it with CONNECT A PHONE in MOBILE COMMAND.")
        return JSONResponse(push.view(p["id"]), headers={"Cache-Control": "no-store"})

    @r.post("/api/mobile/push")
    async def change(req: Req, request: Request):
        p = its(request)
        if p is None:
            return no("Notifications are for a connected phone. Connect it with CONNECT A PHONE in MOBILE COMMAND.")
        pid, wish = p["id"], {k: getattr(req, k) for k in (*KINDS, "words")}
        if req.do == "on":
            host = request.headers.get("host", "")
            if request.url.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9.-]+(?::\d{1,5})?", host):
                return no("Notifications work over the encrypted address only (https://….ts.net).")
            if len(json.dumps(req.sub or {})) > 3000 or (why := await push.put(pid, req.sub or {}, f"https://{host}", wish)):
                return no(why if req.sub and len(json.dumps(req.sub)) <= 3000 else "That is not an address for notifications.", 400)
        elif req.do == "set":
            push.wish(pid, wish)
            await push.save()
        elif req.do == "off":
            await push.off(pid, req.endpoint)
        elif req.do == "test":
            d = await push.test(pid)
            return d if d["ok"] else no(d["error"], 200)
        else:
            return no("on, set, off or test", 400)
        return push.view(pid)
    return r


async def start(ctx) -> None:
    hub = ctx["state"].get("hub")
    if hub is not None:
        await get(ctx).run(hub)
