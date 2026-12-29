"""ONE SCAN (v10.7): a phone joins this PC with one code and one press. No address and no password to type.

POST /api/mobile/pair       at this PC, commander: a new code for five minutes, with the right the operator chose before it appeared
POST /api/mobile/pair/end   the code is over now
GET  /pair                  the page the phone's camera opens. The secret stands behind the # of the address: a browser never sends that part
POST /api/pair              the phone hands in the secret and gets its own pass (mobile.py: the cookie bucs_phone)

What protects the way in:
  · one live code at a time, only as a hash and only in memory; the first phone takes it, a second one is refused
  · https only, over the operator's own tailnet, and only from a device of the same Tailscale user. Never with Funnel (open to the internet) on
  · five wrong tries close this door for that address for five minutes; the password's door is counted apart
  · no code while COMPUTER USE is at work, and a starting task ends the live one: an agent can't let anybody in
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import os
import secrets
import subprocess
import time

import devices_link

LIVE_SEC, AGAIN_SEC = 300, 60
PHONE_OS = ("android", "ios", "ipados")


def sha(s: str) -> str:
    return hashlib.sha256((s or "").encode()).hexdigest()


def tailnet(out: str) -> dict:
    """`tailscale status --json`: this PC's user, the devices of the same user, and which of them are phones."""
    try:
        d = json.loads(out)
        me = d.get("Self") or {}
        uid = me.get("UserID")
        mine = [p for p in (d.get("Peer") or {}).values() if uid is not None and p.get("UserID") == uid and not p.get("Tags")]
    except (ValueError, AttributeError, TypeError):
        return {"ok": False, "ips": [], "phones": []}
    phones = [{"name": (p.get("DNSName") or p.get("HostName") or "phone").split(".")[0][:32], "online": bool(p.get("Online")), "expired": bool(p.get("Expired"))}
              for p in mine if str(p.get("OS", "")).lower() in PHONE_OS]
    return {"ok": d.get("BackendState") == "Running", "state": d.get("BackendState", ""), "dns": (me.get("DNSName") or "").rstrip(".").lower(),
            "peers": [{"id": str(p.get("ID") or p.get("PublicKey") or n), "name": (p.get("DNSName") or p.get("HostName") or "device").split(".")[0][:32], "kind": "phone" if str(p.get("OS", "")).lower() in PHONE_OS else "computer",
                       "os": str(p.get("OS") or "")[:20], "online": bool(p.get("Online")), "ips": list(p.get("TailscaleIPs") or [])} for n, p in enumerate(mine) if not p.get("Expired")][:60],
            "ips": [i for p in mine if not p.get("Expired") for i in p.get("TailscaleIPs") or []],
            "phones": sorted(phones, key=lambda p: not p["online"])}


def same(ip: str, ips: list[str]) -> bool:
    try:
        return ipaddress.ip_address(ip) in {ipaddress.ip_address(i) for i in ips}
    except ValueError:
        return False


def funnel(out: str) -> bool:
    """`tailscale serve status --json`: is anything of this PC open to the whole internet?"""
    try:
        return any((json.loads(out).get("AllowFunnel") or {}).values())
    except (ValueError, AttributeError):
        return False


def _ask(b: str) -> str:
    try:
        return subprocess.run([b, "status", "--json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0).stdout.decode("utf-8", "ignore")
    except (OSError, subprocess.SubprocessError):
        return ""


async def look() -> dict:
    """In a thread: asyncio's own start of a program never ends on Windows when it is cancelled in its first moment, and BUCS then could not stop."""
    b = devices_link.find_bin("tailscale")
    return tailnet(await asyncio.to_thread(_ask, b)) if b else {"ok": False, "ips": [], "phones": []}


def acting(st) -> bool:
    e = st.get("computeruse")
    t = getattr(e, "task", None) if e else None
    from computeruse_core import ACTIVE
    return bool(t and t.get("status") in ACTIVE)


class Pairing:
    """The one live code. Everything here is memory: a restart ends it."""

    def __init__(self, auth, st=None, commander=lambda: True, seek=look, now=time.time) -> None:
        self.auth, self.st, self.commander, self.seek, self.now = auth, st if st is not None else {}, commander, seek, now
        self.live: dict | None = None
        self.joined: dict | None = None

    def left(self) -> int:
        p = self.live
        if p and (self.now() > p["until"] or not p["id"] and acting(self.st)):
            self.live = p = None
        return round(p["until"] - self.now()) if p and not p["id"] else 0

    def start(self, right: str) -> str:
        token = secrets.token_urlsafe(16)                          # 22 letters, 128 bits
        self.joined = None
        self.live = {"sha": sha(token), "right": right, "until": self.now() + LIVE_SEC, "key": "", "id": ""}
        return token

    def end(self) -> None:
        self.live = None

    def forget(self, pid: str) -> None:
        """This phone was removed: its code and the line "connected" go, too."""
        if self.live and self.live["id"] == pid:
            self.live = None
        if self.joined and self.joined["id"] == pid:
            self.joined = None

    async def claim(self, token: str, key: str, name: str, ip: str, old: str = "", session: str = "") -> dict:
        """{"ok", "raw", "control"} or {"ok": False, "error"}. The first key takes the code; the same key may ask again when an answer was lost."""
        door = "pair:" + ip
        if self.auth.is_locked(door):
            return {"ok": False, "error": "Too many wrong codes. Wait five minutes, then press CONNECT A PHONE on your PC again."}
        self.left()
        p, k = self.live, sha(key)
        if p is None or len(key) < 16 or not secrets.compare_digest(sha(token), p["sha"]):
            self.auth.record_failure(door)
            return {"ok": False, "error": "This code is over. Press CONNECT A PHONE on your PC and scan the new one."}
        if p["key"] and p["key"] != k:
            return {"ok": False, "error": "Another phone used this code. If that wasn't you, remove it on your PC now, then make a new code."}
        if not self.commander():
            return {"ok": False, "error": "On your PC, the commander role must be on for this."}
        p["key"] = k                                                # taken, before anything is waited for
        ok = False
        try:
            t = await self.seek()
            ok = bool(t.get("ok")) and same(ip, t["ips"])
        finally:
            if not ok and not p["id"]:
                p["key"] = ""                                       # a check that failed must not burn the code for a second try
        if not ok:
            return {"ok": False, "error": "Your PC does not know this phone in its Tailscale. Use the same account on both, then press again."}
        if self.live is not p:
            return {"ok": False, "error": "This code is over. Press CONNECT A PHONE on your PC and scan the new one."}
        control, name = p["right"] == "control", " ".join(name.split())[:32] or "phone"
        was = self.auth.phone(old)
        pid = p["id"] or (was["id"] if was else "")
        raw = self.auth.renew_phone(pid, name, control) if pid else ""
        if not raw and p["id"]:                                     # it joined with this code and was removed at the PC since then
            self.live = None
            return {"ok": False, "error": "This code is over. Press CONNECT A PHONE on your PC and scan the new one."}
        if not raw:
            raw = self.auth.add_phone(name, control)
            pid = self.auth.data["phones"][-1]["id"]
        self.auth.join(session, pid)                                # an earlier sign-in with the password ends together with the phone
        if not p["id"]:
            p.update(id=pid, until=self.now() + AGAIN_SEC)
            self.joined = {"id": pid, "name": name, "control": control}
        self.auth.clear_failures(door)
        return {"ok": True, "raw": raw, "control": control, "name": name}


def head() -> dict:
    return {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}
