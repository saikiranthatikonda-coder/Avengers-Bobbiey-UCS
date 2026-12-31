"""ONE SCAN (v10.7): a phone joins this PC with one code and one press. No address and no password to type.

POST /api/mobile/pair       at this PC, commander: a new code for five minutes, with the right the operator chose before it appeared
POST /api/mobile/pair/end   the code is over now
GET  /pair                  the page the phone's camera opens. The secret stands behind the # of the address: a browser never sends that part
POST /api/pair              the phone hands in the secret and gets its own pass (mobile.py: the cookie bucs_phone)
POST /api/mobile/pair/number   at this PC, commander: the same live code as eight digits, for a phone that can't scan (v11)

BUCS on the Home Screen of an iPhone (v11). Such an icon has a storage of its own. iOS 17.2 and newer copy the cookies into it once, when the icon is made
(webkit.org/blog/14787); older ones don't, and an icon can lose its pass later. So there are three ways in, and all of them end in POST /api/pair:
  · the icon's own start address carries a one-time secret behind its # (hand(), given out by GET /pair?manifest=1 to a phone that is in already)
  · Safari on the same phone shows eight digits (hand(number=True)), typed in the icon
  · the PC shows eight digits below its picture (number())
The first two give no new right: they are one more pass for the same phone, and only that same device may use them. Removing the phone ends all of its passes.

What protects the way in:
  · one live code at a time, only as a hash and only in memory; the first phone takes it, a second one is refused
  · https only, over the operator's own tailnet, and only from a device of the same Tailscale user. Never with Funnel (open to the internet) on
  · five wrong tries close this door for that address for five minutes; the password's door is counted apart. Ten wrong numbers, from wherever, end every number
  · no code while COMPUTER USE is at work, and a starting task ends the live one: an agent can't let anybody in
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import os
import re
import secrets
import subprocess
import time

import devices_link

LIVE_SEC, AGAIN_SEC, HAND_SEC, MISSES = 300, 60, 600, 10
NUMBER = re.compile(r"\d{8}")
PHONE_OS = ("android", "ios", "ipados")


def sha(s: str) -> str:
    return hashlib.sha256((s or "").encode("utf-8", "replace")).hexdigest()


def label(s: str) -> str:
    """The name a phone gives itself: one line, without control signs, turned letters and half letters. One of those would break every answer that names it."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ud800-\udfff]", " ", s or "").split())[:32] or "phone"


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


def node(t: dict, ip: str) -> str:
    """Which device of the tailnet this address belongs to (each has an IPv4 and an IPv6 one), as a hash; "" when Tailscale does not know it."""
    return next((sha("node:" + str(p["id"]))[:16] for p in t.get("peers") or [] if same(ip, p["ips"])), "")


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
        self.hands: list[dict] = []                                 # second ways in for phones that are here already
        self.missed = 0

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

    def _digits(self) -> str:
        """Eight digits that nothing live uses."""
        while True:
            n = f"{secrets.randbelow(10 ** 8):08d}"
            if sha(n) not in {h["sha"] for h in self.hands} | {(self.live or {}).get("num")}:
                return n

    def number(self) -> str:
        """The live code of the PC as a number to type. Asked again, it is a new one. "" when no code is live."""
        if not self.left():
            return ""
        n = self._digits()
        self.live["num"], self.missed = sha(n), 0
        return n

    def hand(self, pid: str, ip: str, number: bool = False) -> str:
        """A second way in for the phone that asks, for its icon on the Home Screen: a secret for the icon's address, or eight digits."""
        now = self.now()
        self.hands = [h for h in self.hands if now <= h["until"]]
        mine = [h for h in self.hands if h["pid"] == pid and h["number"] == number]
        for h in mine[:None if number else -3]:                     # one number at a time; the address may be read more than once before the icon is made
            self.hands.remove(h)
        s = self._digits() if number else "h" + secrets.token_urlsafe(16)
        self.hands.append({"sha": sha(s), "pid": pid, "ip": ip, "until": now + HAND_SEC, "key": "", "number": number, "done": False})
        if number and not self.left():                             # while the PC shows a number, only the PC starts the count again
            self.missed = 0
        return s

    def end(self) -> None:
        self.live = None

    def forget(self, pid: str) -> None:
        """This phone was removed: its code and the line "connected" go, too."""
        self.hands = [h for h in self.hands if h["pid"] != pid]
        if self.live and self.live["id"] == pid:
            self.live = None
        if self.joined and self.joined["id"] == pid:
            self.joined = None

    def _more(self, pid: str, control=None) -> str:
        """One more pass for the same phone. Its other passes stay."""
        if hasattr(self.auth, "also_phone"):
            return self.auth.also_phone(pid, control)
        p = next((p for p in self.auth.data.get("phones", []) if p["id"] == pid), None)
        return self.auth.renew_phone(pid, p["name"], p["control"] if control is None else control) if p else ""

    def _miss(self) -> None:
        self.missed += 1
        if self.missed >= MISSES:
            self.hands = [h for h in self.hands if not h["number"]]
            if self.live:
                self.live["num"] = ""

    async def _take(self, h: dict, key: str, ip: str, session: str) -> dict:
        """The icon of a phone that is here already. The same device only: neither its address nor its number is of use to another one."""
        k, door = sha(key), "pair:" + ip
        if h["key"] and h["key"] != k:
            return {"ok": False, "error": "This was used already. Ask for a new number."}
        h["key"], ok = k, False
        try:
            t = await self.seek()
            ok = bool(t.get("ok")) and same(ip, t["ips"]) and (ip == h["ip"] or node(t, ip) and node(t, ip) == node(t, h["ip"]))
        finally:
            if not ok and not h["done"]:
                h["key"] = ""
        if not ok:
            self.auth.record_failure(door)
            return {"ok": False, "error": "This works only on the phone that it was made for, with Tailscale on."}
        raw = self._more(h["pid"]) if h in self.hands else ""       # removed at the PC in the meantime
        if not raw:
            self.hands = [x for x in self.hands if x is not h]
            return {"ok": False, "error": "This phone was removed at the PC. Press CONNECT A PHONE there."}
        if not h["done"]:
            h.update(done=True, until=self.now() + AGAIN_SEC)
            self.hands = [x for x in self.hands if x is h or x["pid"] != h["pid"]]
        self.auth.join(session, h["pid"])
        self.auth.clear_failures(door)
        p = self.auth.phone(raw)
        return {"ok": True, "raw": raw, "control": bool(p and p["control"]), "name": p["name"] if p else "phone", "same": True}

    async def claim(self, token: str, key: str, name: str, ip: str, old: str = "", session: str = "") -> dict:
        """{"ok", "raw", "control"} or {"ok": False, "error"}. The first key takes the code; the same key may ask again when an answer was lost."""
        door = "pair:" + ip
        if self.auth.is_locked(door):
            return {"ok": False, "error": "Too many wrong codes. Wait five minutes, then press CONNECT A PHONE on your PC again."}
        self.left()
        token = re.sub(r"[\s-]", "", token) if re.fullmatch(r"[\d\s-]{8,12}", token) else token
        typed, want = bool(NUMBER.fullmatch(token)), sha(token)
        if len(key) >= 16 and (h := next((h for h in self.hands if secrets.compare_digest(want, h["sha"]) and self.now() <= h["until"]), None)):
            return await self._take(h, key, ip, session)
        p, k = self.live, sha(key)
        if p is None or len(key) < 16 or not secrets.compare_digest(want, p.get("num") or "" if typed else p["sha"]):
            self.auth.record_failure(door)
            if typed:
                self._miss()
                return {"ok": False, "error": "This number is not right, or it is over. On your PC press CONNECT A PHONE and type the new one."}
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
        control, name = p["right"] == "control", label(name)
        was, dev = self.auth.phone(old), node(t, ip)
        pid = p["id"] or (was["id"] if was else "")
        if not pid and dev:                                         # Safari and the icon of one iPhone: one phone in the list, two passes
            pid = next((x["id"] for x in self.auth.data.get("phones", []) if x.get("node") == dev and x["name"] == name), "")
            p["more"] = bool(pid)
        if not pid:
            raw = ""
        elif p.get("more"):
            raw = self._more(pid, control)
        elif hasattr(self.auth, "also_phone"):                      # only the pass of this browser is replaced; the icon on the Home Screen keeps its own
            raw = self.auth.renew_phone(pid, name, control, p.get("gave") or sha(old))
        else:
            raw = self.auth.renew_phone(pid, name, control)
        if not raw and p["id"]:                                     # it joined with this code and was removed at the PC since then
            self.live = None
            return {"ok": False, "error": "This code is over. Press CONNECT A PHONE on your PC and scan the new one."}
        if not raw:
            raw = self.auth.add_phone(name, control)
            pid = self.auth.data["phones"][-1]["id"]
        if dev and (x := next((x for x in self.auth.data["phones"] if x["id"] == pid), None)) and x.get("node") != dev:
            x["node"] = dev                                          # which device, as a hash
            self.auth._save()
        p["gave"] = sha(raw)
        self.auth.join(session, pid)                                # an earlier sign-in with the password ends together with the phone
        if not p["id"]:
            p.update(id=pid, until=self.now() + AGAIN_SEC)
            self.joined = {"id": pid, "name": name, "control": control}
        self.auth.clear_failures(door)
        return {"ok": True, "raw": raw, "control": control, "name": name}


def head() -> dict:
    return {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; manifest-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}
