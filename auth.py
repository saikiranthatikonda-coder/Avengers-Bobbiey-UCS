"""Authenticated Remote Access — Roadmap Phase 4 (enterprise authentication).

The security perimeter that makes JARVIS_HOST=0.0.0.0 safe:

  · loopback (the host machine) is ALWAYS trusted — the operator at the
    console never sees a login
  · remote access is DENIED BY DEFAULT: until a password is set from the
    host, no remote request gets past the gate
  · remote operators log in at /login → HMAC-signed, HttpOnly session
    cookie (12 h, revocable, invalidated on restart)
  · programmatic access via API bearer tokens (stored as SHA-256 hashes,
    shown in full exactly once)
  · per-IP rate limiting: 5 failed logins → 5-minute lockout
  · everything persisted to auth.json (gitignored); passwords hashed with
    PBKDF2-HMAC-SHA256 (200k iterations) — stdlib only, no dependencies
"""

import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path
from atomicio import atomic_write_text

FILE = Path(__file__).parent / "auth.json"

PBKDF2_ITERS = 200_000
SESSION_TTL = 12 * 3600
PHONE_TTL = 90 * 86400
MAX_FAILURES = 5
LOCKOUT_SEC = 300


class AuthManager:
    def __init__(self) -> None:
        self.data = {"password": None, "secret": None, "tokens": [], "phones": []}
        try:
            saved = json.loads(FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                self.data.update(saved)
        except Exception:
            pass
        if not self.data.get("secret"):
            self.data["secret"] = secrets.token_hex(32)
            self._save()
        self.sessions: dict[str, dict] = {}      # sid → {ip, ua, created, exp}
        self._failures: dict[str, list[float]] = {}  # ip → [ts, ...]

    def _save(self) -> None:
        try:
            atomic_write_text(FILE, json.dumps(self.data, indent=1), encoding="utf-8")
        except Exception:
            pass

    # ── password ──────────────────────────────────────────────────
    @property
    def password_set(self) -> bool:
        return bool(self.data.get("password"))

    def set_password(self, password: str) -> bool:
        password = (password or "").strip()
        if len(password) < 8:
            return False
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ITERS).hex()
        self.data["password"] = {"salt": salt, "hash": digest,
                                 "iters": PBKDF2_ITERS, "set_at": time.time()}
        self._save()
        return True

    def verify_password(self, password: str) -> bool:
        rec = self.data.get("password")
        if not rec:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", (password or "").encode(),
            bytes.fromhex(rec["salt"]), rec.get("iters", PBKDF2_ITERS)).hex()
        return hmac.compare_digest(digest, rec["hash"])

    # ── login rate limiting (per IP) ──────────────────────────────
    def is_locked(self, ip: str) -> float:
        """0 if allowed, else seconds remaining in the lockout."""
        now = time.time()
        fails = [t for t in self._failures.get(ip, []) if now - t < LOCKOUT_SEC]
        self._failures[ip] = fails
        if len(fails) >= MAX_FAILURES:
            return round(LOCKOUT_SEC - (now - fails[0]))
        return 0

    def record_failure(self, ip: str) -> int:
        self._failures.setdefault(ip, []).append(time.time())
        return len(self._failures[ip])

    def clear_failures(self, ip: str) -> None:
        self._failures.pop(ip, None)

    # ── sessions (HMAC-signed cookie value) ───────────────────────
    def _sign(self, payload: str) -> str:
        return hmac.new(bytes.fromhex(self.data["secret"]),
                        payload.encode(), hashlib.sha256).hexdigest()[:32]

    def create_session(self, ip: str, ua: str = "") -> str:
        sid = secrets.token_hex(16)
        exp = int(time.time() + SESSION_TTL)
        self.sessions[sid] = {"ip": ip, "ua": ua[:80], "created": time.time(),
                              "exp": exp}
        payload = f"{sid}.{exp}"
        return f"{payload}.{self._sign(payload)}"

    def verify_session(self, cookie: str) -> bool:
        try:
            sid, exp_s, sig = (cookie or "").split(".")
            if not hmac.compare_digest(sig, self._sign(f"{sid}.{exp_s}")):
                return False
            if int(exp_s) < time.time():
                self.sessions.pop(sid, None)
                return False
            return sid in self.sessions
        except Exception:
            return False

    def revoke_session(self, sid_prefix: str) -> bool:
        for sid in list(self.sessions):
            if sid.startswith(sid_prefix):
                del self.sessions[sid]
                return True
        return False

    def session_list(self) -> list[dict]:
        now = time.time()
        for sid in list(self.sessions):
            if self.sessions[sid]["exp"] < now:
                del self.sessions[sid]
        return [{"sid": sid[:8], "ip": s["ip"], "ua": s["ua"],
                 "age_min": round((now - s["created"]) / 60)}
                for sid, s in self.sessions.items()]

    # ── phones (mobile.py): allowed at the PC, one by one; only the hash of a phone's pass is kept ──
    def add_phone(self, name: str, control: bool, session: str = "") -> str:
        raw, now = "phone_" + secrets.token_hex(24), time.time()
        self.data.setdefault("phones", []).append({"id": secrets.token_hex(6), "name": name[:32], "control": bool(control),
                                                   "sha256": hashlib.sha256(raw.encode()).hexdigest(), "created": now, "seen": now})
        for old in self.data["phones"][:-12]:                 # the thirteenth pushes the oldest out: its sign-ins end as well
            self.drop_phone(old["id"])
        self._save()
        self.join(session, self.data["phones"][-1]["id"])
        return raw

    def renew_phone(self, pid: str, name: str, control: bool, old: str = "") -> str:
        """A new pass for a phone that is already here (it scanned a code again): same entry, and its old pass is over. "" when there is no such phone.
        `old` is the hash of the pass to replace: the icon on an iPhone's Home Screen has one of its own (also_phone), and that one stays."""
        p = next((p for p in self.data.get("phones", []) if p["id"] == pid), None)
        if p is None:
            return ""
        raw = "phone_" + secrets.token_hex(24)
        new, also = hashlib.sha256(raw.encode()).hexdigest(), p.get("also", [])
        if old and old in also:
            p["also"] = [new if s == old else s for s in also]
        else:
            p["sha256"] = new
        p.update(name=name[:32], control=bool(control), seen=time.time())
        self._save()
        return raw

    def also_phone(self, pid: str, control: bool | None = None) -> str:
        """One more pass for a phone that is here (v11): BUCS on an iPhone's Home Screen has a storage of its own. Three at most; removing the phone ends them all."""
        p = next((p for p in self.data.get("phones", []) if p["id"] == pid), None)
        if p is None:
            return ""
        raw = "phone_" + secrets.token_hex(24)
        p["also"] = [*p.get("also", []), hashlib.sha256(raw.encode()).hexdigest()][-3:]
        p.update(seen=time.time(), **({} if control is None else {"control": bool(control)}))
        self._save()
        return raw

    def phone(self, raw: str) -> dict | None:
        """The phone this pass belongs to; a pass that was not used for 90 days has ended."""
        if not raw or not raw.startswith("phone_"):
            return None
        digest, now = hashlib.sha256(raw.encode()).hexdigest(), time.time()
        p = next((p for p in self.data.get("phones", []) if any(hmac.compare_digest(digest, s) for s in (p["sha256"], *p.get("also", [])))), None)
        if p is None or now - p["seen"] > PHONE_TTL:
            return None
        if now - p["seen"] > 300:
            p["seen"] = now
            self._save()
        return p

    def drop_phone(self, pid: str) -> bool:
        before = len(self.data.get("phones", []))
        self.data["phones"] = [p for p in self.data.get("phones", []) if p["id"] != pid]
        if len(self.data["phones"]) == before:
            return False
        self._save()
        for sid in [k for k, s in self.sessions.items() if s.get("phone") == pid]:      # removed means out now, not when its sign-in ends in 12 hours
            del self.sessions[sid]
        return True

    def join(self, cookie: str, pid: str) -> None:
        """This sign-in belongs to that phone: they end together."""
        s = self.sessions.get((cookie or "").split(".")[0])
        if s is not None and self.verify_session(cookie):
            s["phone"] = pid

    def phone_list(self) -> list[dict]:
        now = time.time()
        return [{"id": p["id"], "name": p["name"], "control": p["control"], "seen_min": round((now - p["seen"]) / 60)}
                for p in self.data.get("phones", []) if now - p["seen"] <= PHONE_TTL]

    # ── API bearer tokens ─────────────────────────────────────────
    def create_api_token(self, label: str) -> str:
        raw = "bucs_" + secrets.token_hex(20)
        self.data.setdefault("tokens", []).append({
            "label": (label or "token").strip()[:32],
            "sha256": hashlib.sha256(raw.encode()).hexdigest(),
            "prefix": raw[:12],
            "created": time.time(),
        })
        self._save()
        return raw

    def verify_api_token(self, token: str) -> bool:
        if not token:
            return False
        digest = hashlib.sha256(token.encode()).hexdigest()
        return any(hmac.compare_digest(digest, t["sha256"])
                   for t in self.data.get("tokens", []))

    def revoke_api_token(self, prefix: str) -> bool:
        before = len(self.data.get("tokens", []))
        self.data["tokens"] = [t for t in self.data.get("tokens", [])
                               if t.get("prefix") != prefix]
        if len(self.data["tokens"]) != before:
            self._save()
            return True
        return False

    # ── panel snapshot (never exposes secrets) ────────────────────
    def snapshot(self) -> dict:
        return {
            "password_set": self.password_set,
            "sessions": self.session_list(),
            "tokens": [{"label": t["label"], "prefix": t["prefix"],
                        "created": t["created"]}
                       for t in self.data.get("tokens", [])],
        }
