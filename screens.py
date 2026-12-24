"""SCREEN LINK (v9.8) — show the dashboard's live content on digital screens.

Four ways to reach a screen, all controlled from the dashboard:
  1. another monitor on this PC   the browser opens a display window on the chosen screen
                                  (Window Management API) — loopback, so it is trusted
  2. cast to a TV / Chromecast    the browser's own cast dialog (Presentation API); Chrome
                                  renders the display page locally and streams it
  3. wireless display (Miracast)  opens the Windows Cast panel (Win+K) and switches the
                                  Windows project mode (duplicate / extend / second screen only)
  4. any smart-TV browser         the TV opens http://<this PC>:<port>/display, shows a 6-letter
                                  code, and you approve the code here. The TV then gets a
                                  DISPLAY-ONLY pass: it can read the curated display feed below
                                  and nothing else (no commands, no settings, no other API).

Every display polls GET /api/screens/display/feed (every 3 s) and shows the view you choose for
it (command centre, radar, alerts, vitals, agents, news), plus messages you push.

  GET    /display                          the display page (static/display.html)
  POST   /api/screens/display/hello        a display page says hello (local → registered;
                                           remote → gets a pairing code)
  GET    /api/screens/display/poll         remote display waits for approval (sets its pass)
  GET    /api/screens/display/feed         the content for one display
  GET    /api/screens                      displays + how a TV can connect (host)
  POST   /api/screens/approve              {"code", "name"} approve a TV's code (commander, host)
  POST   /api/screens/{id}                 {"view"?, "name"?, "message"?, "identify"?}
  DELETE /api/screens/{id}                 disconnect / revoke a display
  POST   /api/screens/project              {"mode": "clone"|"extend"|"external"|"internal"}
  POST   /api/screens/wireless             open the Windows Cast panel (Win+K)
Paired TVs are kept in .update/screens.json (private): only a SHA-256 of each pass is stored.
"""
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

import pagefiles

ROOT = Path(__file__).resolve().parent
STORE = ROOT / ".update" / "screens.json"
COOKIE = "bucs_display"
VIEWS = {
    "dashboard": "Live dashboard · the full BUCS dashboard, usable on that screen (screens of this PC)",
    "command": "Command centre · clock, weather, vitals, alerts, agents, headlines",
    "radar": "Surroundings radar · live aircraft around this location",
    "alerts": "Alerts board · risk level and open incidents",
    "vitals": "System vitals · CPU, memory, disk, network",
    "agents": "Agent status wall",
    "news": "Headlines wall",
}
LOCAL_ONLY_VIEWS = {"dashboard"}
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"        # no 0/O, 1/I
CODE_TTL = 600
MAX_PENDING = 6
STALE_S = 20                                               # no poll for 20 s → shown as offline
PROJECT_MODES = {"clone": "/clone", "extend": "/extend", "external": "/external", "internal": "/internal"}


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


class Screens:
    def __init__(self, state: dict | None = None, store: Path | None = None, now=time.time):
        self.state = state if state is not None else {}
        self.store = store or STORE
        self.now = now
        self.displays: dict[str, dict] = {}        # id → display
        self.pending: dict[str, dict] = {}         # code → {id, ip, created, approved, token}
        self._load()

    # ── persistence (paired TVs only; local windows are session-only) ──
    def _load(self) -> None:
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
            for x in d.get("displays", []):
                if x.get("kind") == "remote" and x.get("token_hash"):
                    x["last_seen"] = 0
                    self.displays[x["id"]] = x
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        keep = [{k: v for k, v in x.items() if k not in ("message", "identify_until")}
                for x in self.displays.values() if x.get("kind") == "remote"]
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            from atomicio import atomic_write_text
            atomic_write_text(self.store, json.dumps({"displays": keep}))
        except Exception:
            pass

    def _new(self, kind: str, name: str, ip: str = "") -> dict:
        did = secrets.token_hex(6)
        # v9.12: a monitor, window or cast screen of this PC shows the real dashboard by default;
        # a paired TV (display-only pass) can't, so it starts on the command centre
        view = "command" if kind == "remote" else "dashboard"
        d = {"id": did, "kind": kind, "name": (name or "Screen")[:40], "view": view, "ip": ip,
             "created": self.now(), "last_seen": self.now(), "message": None, "identify_until": 0}
        self.displays[did] = d
        return d

    # ── display side ──
    def hello(self, is_local: bool, ip: str, kind: str = "", name: str = "", screen: str = "") -> dict:
        if is_local:
            k = kind if kind in ("monitor", "cast", "window") else "window"
            label = name or {"monitor": f"Monitor · {screen}" if screen else "Monitor",
                             "cast": "Cast screen", "window": "Display window"}[k]
            d = self._new(k, label)
            return {"ok": True, "id": d["id"], "paired": True}
        self._expire()
        mine = [c for c, p in self.pending.items() if p["ip"] == ip and not p["approved"]]
        if mine:                                               # a reload shows the same code
            return {"ok": True, "paired": False, "code": mine[0], "expires_in": CODE_TTL}
        if len([p for p in self.pending.values() if not p["approved"]]) >= MAX_PENDING:
            return {"ok": False, "error": "too many screens waiting to pair; try again in a few minutes"}
        code = new_code()
        self.pending[code] = {"ip": ip, "created": self.now(), "approved": False, "id": None, "token": None}
        return {"ok": True, "paired": False, "code": code, "expires_in": CODE_TTL}

    def poll(self, code: str, ip: str) -> dict:
        self._expire()
        p = self.pending.get((code or "").upper())
        if not p or p["ip"] != ip:
            return {"ok": False, "error": "code expired: reload this page for a new one"}
        if not p["approved"]:
            return {"ok": True, "paired": False}
        self.pending.pop(code.upper(), None)
        return {"ok": True, "paired": True, "id": p["id"], "token": p["token"]}

    def authorised(self, did: str, is_local: bool, token: str) -> bool:
        d = self.displays.get(did)
        if not d:
            return False
        if is_local:
            return True
        return bool(token) and d.get("kind") == "remote" and secrets.compare_digest(_h(token), d.get("token_hash", ""))

    def touch(self, did: str) -> dict:
        d = self.displays[did]
        d["last_seen"] = self.now()
        msg = d.get("message")
        if msg and self.now() > msg.get("until", 0):
            d["message"] = None
        return d

    # ── owner side ──
    def approve(self, code: str, name: str = "") -> dict:
        self._expire()
        code = (code or "").strip().upper().replace(" ", "")
        p = self.pending.get(code)
        if not p or p["approved"]:
            return {"ok": False, "error": "no screen is showing that code (codes last 10 minutes)"}
        d = self._new("remote", name or "TV", p["ip"])
        token = secrets.token_urlsafe(32)
        d["token_hash"] = _h(token)
        p.update(approved=True, id=d["id"], token=token)
        self._save()
        return {"ok": True, "display": self.public(d)}

    def update(self, did: str, view: str | None = None, name: str | None = None,
               message: str | None = None, seconds: float = 20, identify: bool = False) -> dict:
        d = self.displays.get(did)
        if not d:
            return {"ok": False, "error": "no such screen"}
        if view is not None:
            if view not in VIEWS:
                return {"ok": False, "error": "unknown view"}
            if view in LOCAL_ONLY_VIEWS and d["kind"] == "remote":
                return {"ok": False, "error": "the full dashboard is only shown on screens of this PC"}
            d["view"] = view
        if name:
            d["name"] = str(name)[:40]
        if message is not None:
            text = str(message).strip()[:280]
            d["message"] = {"text": text, "until": self.now() + max(3.0, min(float(seconds or 20), 600.0))} if text else None
        if identify:
            d["identify_until"] = self.now() + 6
        if d["kind"] == "remote":
            self._save()
        return {"ok": True, "display": self.public(d)}

    def set_all(self, view: str) -> int:
        n = 0
        for d in self.displays.values():
            if self.online(d) and self.update(d["id"], view=view).get("ok"):
                n += 1
        return n

    def remove(self, did: str) -> bool:
        d = self.displays.pop(did, None)
        if d and d["kind"] == "remote":
            self._save()
        return d is not None

    def online(self, d: dict) -> bool:
        return self.now() - d.get("last_seen", 0) < STALE_S

    def public(self, d: dict) -> dict:
        return {"id": d["id"], "kind": d["kind"], "name": d["name"], "view": d["view"], "online": self.online(d),
                "last_seen": d.get("last_seen", 0), "ip": d.get("ip") or "", "message": (d.get("message") or {}).get("text")}

    def listing(self) -> list[dict]:
        # local windows that went away are forgotten after 2 minutes; paired TVs stay until removed
        for did, d in list(self.displays.items()):
            if d["kind"] != "remote" and self.now() - d.get("last_seen", 0) > 120:
                self.displays.pop(did, None)
        return sorted((self.public(d) for d in self.displays.values()), key=lambda x: (not x["online"], x["name"]))

    def _expire(self) -> None:
        for c, p in list(self.pending.items()):
            if self.now() - p["created"] > CODE_TTL:
                self.pending.pop(c, None)

    # ── content ──
    async def feed(self, d: dict) -> dict:
        st = self.state
        view = d["view"]
        out = {"ok": True, "id": d["id"], "name": d["name"], "view": view, "views": list(VIEWS),
               "identify": self.now() < d.get("identify_until", 0), "message": (d.get("message") or {}).get("text"),
               "t": self.now()}
        sm = st.get("sysmon")
        out["vitals"] = dict(getattr(sm, "latest", None) or {}) if sm else {}
        w = st.get("weather")
        if w is not None:
            try:
                import travel
                wx = await travel.dashboard_weather(st)          # v10.1: the dashboard's place, not the built-in city
                if isinstance(wx, dict) and not wx.get("error"):
                    out["weather"] = {k: wx.get(k) for k in ("city", "temp_c", "feels_c", "humidity", "wind_kmh",
                                                             "label", "glyph", "fetched_at", "stale") if wx.get(k) is not None}
            except Exception:
                pass
        if view in ("command", "alerts"):
            th = st.get("threats")
            if th is not None:
                try:
                    s = th.snapshot()
                    out["threats"] = {"risk": s.get("risk_score"), "level": s.get("level"),
                                      "events": [{k: e.get(k) for k in ("title", "severity", "stage", "category", "ts")}
                                                 for e in s.get("events", [])[:10]]}
                except Exception:
                    pass
        if view in ("command", "agents"):
            team = st.get("team") or {}
            out["agents"] = [{k: a.snapshot().get(k) for k in ("name", "codename", "role", "status", "last_activity", "color")}
                             for a in list(team.values())[:16]]
        if view in ("command", "news"):
            nw = st.get("news")
            out["news"] = [{"title": (n.get("title") or "")[:160], "source": n.get("source") or n.get("feed") or ""}
                           for n in (getattr(nw, "recent", None) or [])[:14] if isinstance(n, dict)]
        if view == "radar":
            r = st.get("radar")
            if r is None:                                  # the radar panel may not have been opened yet
                try:
                    import radar as radar_mod
                    r = st["radar"] = radar_mod.Radar(st)
                except Exception:
                    r = None
            if r is not None:
                try:
                    snap = await r.snapshot(150)
                    out["radar"] = {"centre": snap.get("centre") or snap.get("center"), "summary": snap.get("summary"),
                                    "aircraft": (snap.get("aircraft") or {}).get("rows", [])[:60],
                                    "status": (snap.get("aircraft") or {}).get("status"),
                                    "range_km": snap.get("range_km", 150)}
                except Exception as e:
                    out["radar"] = {"status": "error", "error": type(e).__name__}
            else:
                out["radar"] = {"status": "off"}
        return out


# ── Windows helpers (host only, never called by tests) ──
def project(mode: str) -> dict:
    flag = PROJECT_MODES.get(mode)
    if not flag:
        return {"ok": False, "error": "unknown mode"}
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows only"}
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "DisplaySwitch.exe"
    if not exe.exists():
        return {"ok": False, "error": "DisplaySwitch.exe not found"}
    try:
        subprocess.Popen([str(exe), flag], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return {"ok": True, "mode": mode}
    except OSError as e:
        return {"ok": False, "error": str(e)[:120]}


def open_cast_panel() -> dict:
    """The Windows 11 Cast panel (Win+K) lists Miracast TVs and wireless displays."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows only"}
    try:
        import ctypes
        k = ctypes.windll.user32.keybd_event
        VK_LWIN, VK_K, UP = 0x5B, 0x4B, 0x0002
        k(VK_LWIN, 0, 0, 0); k(VK_K, 0, 0, 0); k(VK_K, 0, UP, 0); k(VK_LWIN, 0, UP, 0)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}


def network_info() -> dict:
    """Can a TV on the network reach BUCS, and at which address?"""
    bind = os.getenv("JARVIS_HOST", "127.0.0.1")
    port = os.getenv("JARVIS_PORT", "8765")
    try:
        from devices_net import local_ipv4
        ips = local_ipv4()
    except Exception:
        ips = []
    exposed = bind not in ("127.0.0.1", "localhost", "::1")
    return {"reachable": exposed and bool(ips), "bind": bind, "port": port,
            "urls": [f"http://{ip}:{port}/display" for ip in ips] if exposed else [],
            "steps": [] if exposed else [
                "Set JARVIS_HOST=0.0.0.0 in .env and restart BUCS so screens on your network can reach it.",
                "Allow BUCS through Windows Firewall on Private networks when Windows asks."]}


def _engine(ctx) -> Screens:
    st = ctx["state"]
    if "screens" not in st:
        st["screens"] = Screens(st)
    return st["screens"]


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def ip_of(request: Request) -> str:
        return request.client.host if request.client else ""

    def local(request: Request) -> bool:
        return bool(ctx["host_only"](request))

    def _gate(request: Request):
        if not ctx["commander"]():
            return {"ok": False, "error": "commander only"}
        if not local(request):
            return {"ok": False, "error": "only from this PC"}
        return None

    async def body(request: Request) -> dict:
        try:
            b = await request.json()
            return b if isinstance(b, dict) else {}
        except Exception:
            return {}

    @r.get("/display")
    async def display_page():
        return HTMLResponse(pagefiles.page("display.html"), headers={"Cache-Control": "no-cache"})

    @r.post("/api/screens/display/hello")
    async def hello(request: Request):
        b = await body(request)
        res = _engine(ctx).hello(local(request), ip_of(request), str(b.get("kind") or ""),
                                 str(b.get("name") or "")[:40], str(b.get("screen") or "")[:40])
        if res.get("ok") and not res.get("paired"):
            await ctx["audit"]("screens.pair_request", ip_of(request))
        return res

    @r.get("/api/screens/display/poll")
    async def poll(request: Request, code: str = ""):
        res = _engine(ctx).poll(code, ip_of(request))
        if res.get("paired"):
            token = res.pop("token")
            resp = JSONResponse(res)
            resp.set_cookie(COOKIE, f"{res['id']}.{token}", max_age=30 * 86400, httponly=True, samesite="strict")
            return resp
        return res

    @r.get("/api/screens/display/feed")
    async def feed(request: Request, id: str = ""):
        eng = _engine(ctx)
        cookie = request.cookies.get(COOKIE, "")
        cid, _, token = cookie.partition(".")
        did = id or cid
        if not eng.authorised(did, local(request), token if cid == did else ""):
            return JSONResponse({"ok": False, "error": "not paired", "repair": True}, status_code=403)
        return await eng.feed(eng.touch(did))

    @r.get("/api/screens")
    async def listing(request: Request):
        if not local(request):
            return {"ok": False, "error": "only from this PC"}
        eng = _engine(ctx)
        return {"ok": True, "displays": eng.listing(), "views": VIEWS, "local_only": sorted(LOCAL_ONLY_VIEWS),
                "pending": len([p for p in eng.pending.values() if not p["approved"]]),
                "network": network_info(), "platform": sys.platform}

    @r.post("/api/screens/approve")
    async def approve(request: Request):
        g = _gate(request)
        if g:
            return g
        b = await body(request)
        res = _engine(ctx).approve(str(b.get("code") or ""), str(b.get("name") or "")[:40])
        if res.get("ok"):
            await ctx["audit"]("screens.pair", res["display"]["name"])
        return res

    @r.post("/api/screens/project")
    async def proj(request: Request):
        g = _gate(request)
        if g:
            return g
        b = await body(request)
        mode = str(b.get("mode") or "")
        await ctx["audit"]("screens.project", mode[:12])
        return project(mode)

    @r.post("/api/screens/wireless")
    async def wireless(request: Request):
        g = _gate(request)
        if g:
            return g
        await ctx["audit"]("screens.cast_panel", "")
        return open_cast_panel()

    @r.post("/api/screens/{did}")
    async def update(did: str, request: Request):
        g = _gate(request)
        if g:
            return g
        b = await body(request)
        res = _engine(ctx).update(did, view=b.get("view"), name=b.get("name"), message=b.get("message"),
                                  seconds=b.get("seconds") or 20, identify=bool(b.get("identify")))
        if res.get("ok") and b.get("message"):
            await ctx["audit"]("screens.message", res["display"]["name"])
        return res

    @r.delete("/api/screens/{did}")
    async def remove(did: str, request: Request):
        g = _gate(request)
        if g:
            return g
        ok = _engine(ctx).remove(did)
        if ok:
            await ctx["audit"]("screens.remove", did)
        return {"ok": ok}

    return r
