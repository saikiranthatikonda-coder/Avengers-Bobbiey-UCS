"""Licensing — one paid plan, pay-to-use, collected over UPI with zero fees.

* OWNER mode (BUCS_OWNER=1 in .env — the Commander's own machine): everything
  unlocked, and the dashboard can ISSUE licence keys.
* CUSTOMER installs are locked until a licence key is activated. The customer
  pays over UPI (website QR), emails the UTR + their install ID, and the owner
  issues a key from the dashboard.

Keys are Ed25519-signed by the owner's private key (license_signing.key —
gitignored, never leaves the owner's machine). Every install verifies them
offline against PUBLIC_KEY below: no licence server, no fees, no network.
A key carries the plan, an expiry, and optionally the install ID it is bound to.

Key format:  BUCS-<base64url(json payload)>.<base64url(signature)>
"""

import base64
import hashlib
import json
import math
import os
import platform
import re
import secrets
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from billing import EDITION_RANK, ENTITLEMENTS

HERE = Path(__file__).parent
FILE = HERE / "license.json"
SIGNING_KEY = HERE / "license_signing.key"
ISSUED = HERE / "licences_issued.json"
KEPT = HERE / ".update" / "install.json"          # the install ID as last shown, for a start at which the system's number can't be read
# The owner's verification key. Changing it invalidates every key ever issued.
PUBLIC_KEY = "dOo9mgbEs8Eof37z6VDZMVbPpiGMMfwS78Iz8ooP9K0"
PREFIX = "BUCS-"


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _short(raw: str) -> str:
    h = hashlib.sha256(raw.encode()).hexdigest()[:10].upper()
    return f"{h[:5]}-{h[5:]}"


def machine() -> str:
    """The number the operating system gave this computer when it was set up: it stays through restarts, other networks, new names and updates. "" when it can't be read."""
    try:
        if sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                return str(winreg.QueryValueEx(k, "MachineGuid")[0]).strip().lower()
        if sys.platform == "darwin":
            out = subprocess.run(["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture_output=True, text=True, timeout=8, stdin=subprocess.DEVNULL).stdout
            m = re.search(r'"IOPlatformUUID"\s*=\s*"([0-9A-Fa-f-]{30,40})"', out)
            return m[1].lower() if m else ""
        for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            t = Path(p).read_text(encoding="ascii").strip().lower() if Path(p).exists() else ""
            if re.fullmatch(r"[0-9a-f]{32}", t):
                return t
    except Exception:      # noqa: BLE001 - then the number kept in the file speaks
        pass
    return ""


def install_id(kept: Path = KEPT) -> str:
    """Per-machine ID the customer quotes when paying (binds their key). Until v11.1.0 it was made of the computer's name and network address. Both change (a Mac's name
    with the network, the address with the adapter), and then a paid key looked like somebody else's."""
    try:
        d = json.loads(kept.read_text(encoding="utf-8"))
        last = d["id"] if re.fullmatch(r"[0-9A-F]{5}-[0-9A-F]{5}", str(d["id"])) else ""
    except Exception:      # noqa: BLE001
        d, last = {}, ""
    own = machine()
    if last and (not own or d.get("own") is False):      # not readable this time, or a number of our own from the start: what was shown before stays
        return last
    iid = _short("bucs|" + (own or secrets.token_hex(16)))
    if iid != last:
        try:
            kept.parent.mkdir(parents=True, exist_ok=True)
            tmp = kept.with_suffix(".tmp")
            tmp.write_text(json.dumps({"id": iid, "own": bool(own)}), encoding="utf-8")
            tmp.replace(kept)
        except OSError:
            pass
    return iid


def old_ids() -> set[str]:
    """What v11.1.0 and older may have shown on this computer: every name it goes by, with every network address it has."""
    names = {platform.node(), socket.gethostname()}
    if sys.platform == "darwin":
        for k in ("ComputerName", "LocalHostName", "HostName"):
            try:
                names.add(subprocess.run(["/usr/sbin/scutil", "--get", k], capture_output=True, text=True, timeout=4, stdin=subprocess.DEVNULL).stdout.strip())
            except Exception:      # noqa: BLE001
                pass
    names |= {n.split(".")[0] for n in names}
    names |= {n + e for n in names if n and "." not in n for e in (".local", ".lan", ".home")}
    macs = {uuid.getnode()}
    try:
        import psutil
        for rows in psutil.net_if_addrs().values():
            macs |= {int(re.sub("[^0-9A-Fa-f]", "", a.address), 16) for a in rows if a.family == psutil.AF_LINK and re.fullmatch(r"([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}", a.address or "")}
    except Exception:      # noqa: BLE001
        pass
    return {_short(f"{n}|{m}") for n in names if n for m in macs if m}


def verify_key(key: str, public_key: str = PUBLIC_KEY) -> dict:
    """Returns {"ok": True, "payload": {...}} or {"ok": False, "error": ...}."""
    key = (key or "").strip().replace("\n", "").replace(" ", "")
    if not key.startswith(PREFIX) or "." not in key:
        return {"ok": False, "error": "that isn't a BUCS licence key"}
    body, _, sig = key[len(PREFIX):].partition(".")
    try:
        Ed25519PublicKey.from_public_bytes(_b64d(public_key)).verify(_b64d(sig), body.encode())
        payload = json.loads(_b64d(body))
    except (InvalidSignature, ValueError):
        return {"ok": False, "error": "licence key signature is invalid"}
    return {"ok": True, "payload": payload}


class Licensing:
    def __init__(self, path: Path = FILE, public_key: str = PUBLIC_KEY,
                 signing_key: Path = SIGNING_KEY, issued: Path = ISSUED, kept: Path = KEPT) -> None:
        self.path = Path(path)
        self.public_key = public_key
        self.signing_key = Path(signing_key)
        self.issued_path = Path(issued)
        self.owner = os.getenv("BUCS_OWNER", "0") == "1"
        self.install_id = install_id(kept)
        self.data: dict = {}
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}
        self._carry_over()

    def _carry_over(self) -> None:
        """A key that an older version accepted on this computer stays accepted: it was only ever saved after it had matched the ID of that moment."""
        p = None if self.data.get("machine") else self._payload()
        if p:
            self.data["machine"] = self.install_id
            try:
                self._save()
            except OSError:
                pass                                     # still good for this run

    def _mine(self, p: dict) -> bool:
        return not p.get("iid") or p["iid"] == self.install_id or self.data.get("machine") == self.install_id

    # ── state ─────────────────────────────────────────────────────
    def _payload(self) -> dict | None:
        key = self.data.get("key")
        if not key:
            return None
        v = verify_key(key, self.public_key)
        return v["payload"] if v["ok"] else None

    @property
    def edition(self) -> str:
        if self.owner:
            return "pro"
        p = self._payload()
        if not p or p.get("exp", 0) < time.time():
            return "community"
        if not self._mine(p):
            return "community"
        return p.get("ed", "pro") if p.get("ed") in EDITION_RANK else "pro"

    @property
    def paid(self) -> bool:
        return self.owner or self.edition != "community"

    def allows(self, feature: str) -> bool:
        need = ENTITLEMENTS.get(feature, "pro")
        return EDITION_RANK.get(self.edition, 0) >= EDITION_RANK.get(need, 1)

    def snapshot(self) -> dict:
        p = self._payload() or {}
        key = self.data.get("key", "")
        exp = p.get("exp")
        return {"owner": self.owner, "edition": self.edition, "paid": self.paid,
                "licensed": bool(p) and self.edition != "community",
                "key": (key[:9] + "…" + key[-4:]) if key else "",
                "customer": p.get("to"), "expires_at": exp,
                "days_left": max(0, math.ceil((exp - time.time()) / 86400)) if exp else None,
                "expired": bool(exp and exp < time.time()),
                "elsewhere": bool(p and not self._mine(p)),          # a key is here, but for another computer
                "install_id": self.install_id,
                "can_issue": self.owner and self.signing_key.exists(),
                "entitlements": {f: self.allows(f) for f in ENTITLEMENTS}}

    def _save(self) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    # ── customer: activate / remove ───────────────────────────────
    def activate(self, key: str) -> dict:
        v = verify_key(key, self.public_key)
        if not v["ok"]:
            return v
        p = v["payload"]
        if p.get("exp", 0) < time.time():
            return {"ok": False, "error": "this licence key has expired — renew to get a new one"}
        if p.get("iid") and p["iid"] != self.install_id and p["iid"] not in old_ids():
            return {"ok": False, "error": f"this key was made for the install ID {p['iid']}, and this computer is {self.install_id}. Send us this ID and you get a key for it.", "elsewhere": True}
        self.data = {"key": key.strip().replace("\n", "").replace(" ", ""), "activated_at": time.time(), "machine": self.install_id}
        self._save()
        return {"ok": True, **self.snapshot()}

    def deactivate(self) -> dict:
        self.data = {}
        try:
            self.path.unlink(missing_ok=True)
        except Exception:
            pass
        return {"ok": True, **self.snapshot()}

    # ── owner: issue keys ─────────────────────────────────────────
    def issue(self, customer: str, days: int = 30, iid: str | None = None,
              payment_ref: str | None = None, edition: str = "pro") -> dict:
        if not self.owner:
            return {"ok": False, "error": "only the owner's machine can issue licences"}
        if not self.signing_key.exists():
            return {"ok": False, "error": "license_signing.key is missing on this machine"}
        customer = (customer or "").strip()[:80]
        if not customer:
            return {"ok": False, "error": "customer email or name is required"}
        days = max(1, min(int(days or 30), 3660))
        now = int(time.time())
        payload = {"v": 1, "id": secrets.token_hex(4), "to": customer, "ed": edition,
                   "iat": now, "exp": now + days * 86400}
        iid = (iid or "").strip().upper()
        if iid:
            payload["iid"] = iid
        body = _b64e(json.dumps(payload, separators=(",", ":")).encode())
        sk = serialization.load_pem_private_key(self.signing_key.read_bytes(), password=None)
        assert isinstance(sk, Ed25519PrivateKey)
        key = PREFIX + body + "." + _b64e(sk.sign(body.encode()))
        rec = {**payload, "payment_ref": (payment_ref or "").strip()[:40]}
        log = self.issued()
        log.insert(0, rec)
        tmp = self.issued_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(log[:2000], indent=1), encoding="utf-8")
        tmp.replace(self.issued_path)
        return {"ok": True, "key": key, "record": rec}

    def issued(self) -> list:
        try:
            return json.loads(self.issued_path.read_text(encoding="utf-8"))
        except Exception:
            return []
