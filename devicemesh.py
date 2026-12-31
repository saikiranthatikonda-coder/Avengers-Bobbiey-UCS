"""DEVICE MESH (v9.2) — everything BUCS is connected to, grouped by what it DOES, watched live.

One view over every connected thing, organised by function:
  SEE        IP cameras (new: snapshot/MJPEG URL, ONVIF WS-Discovery on the LAN) + this browser's cameras
  SENSE      sensor devices (Home Assistant, ESPHome, MQTT …) + Bluetooth/serial sensors linked in the browser
  CONTROL    actuators (lights, plugs, relays: Hue, Shelly, Tasmota, WLED, HA, webhooks)
  COMPUTE    fleet nodes (every PC/server running the BUCS node agent)
  MOBILE     the phone line (Twilio)
  NETWORK    devices seen on the LAN but not yet added
  THIS PC    power, disks, network adapters, USB/Bluetooth/audio peripherals

A 15-second watch loop diffs the mesh and records a PULSE (device online / offline / new / camera
lost …) that the dashboard and every agent read. Nothing is simulated: a device whose state has not
been measured says "not checked yet".

Cameras: only private-LAN addresses are accepted (the same vetting as devices.py), credentials are
stored in the git-ignored .update/devicemesh.json and never returned; the dashboard sees snapshots
through BUCS (/api/mesh/camera/{id}/snapshot), so camera passwords never reach the browser.

Browser-linked hardware (Bluetooth LE heart-rate / battery, Web Serial, gamepads, local cameras and
microphones) is connected by the browser's own device picker; only a short summary (name + latest
reading) is reported here, kept in memory, never written to disk.

  GET  /api/mesh                         the whole mesh + pulse
  POST /api/mesh/camera                  add an IP camera (commander, host only)
  POST /api/mesh/camera/{id}/remove      remove (commander, host only)
  GET  /api/mesh/camera/{id}/snapshot    latest JPEG via BUCS
  POST /api/mesh/discover                ONVIF WS-Discovery probe on the LAN (commander)
  POST /api/mesh/browser                 browser-linked device summary (from the dashboard)
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import socket
import sys
import time
import uuid
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

import devices
import devices_net
from atomicio import atomic_write_text

STORE = Path(__file__).resolve().parent / ".update" / "devicemesh.json"
MOTION_DIR = Path(__file__).resolve().parent / ".update" / "mesh_motion"
MOTION_EVERY = 5            # seconds between frames of an ARMED camera
MOTION_COOLDOWN = 60        # one motion event per camera per minute
MOTION_KEEP = 40            # saved motion frames per camera
WATCH_EVERY = 15
SNAP_TIMEOUT = 6.0
MAX_CAMERAS = 24
FUNCTIONS = [
    ("see", "SEE", "cameras"), ("sense", "SENSE", "sensors"), ("control", "CONTROL", "lights, plugs, relays"),
    ("compute", "COMPUTE", "fleet nodes"), ("mobile", "MOBILE", "phone line"), ("network", "NETWORK", "found on the LAN"),
    ("thispc", "THIS PC", "hardware & peripherals"),
]
SENSE_KINDS = {"homeassistant", "esphome", "mqtt"}
CONTROL_KINDS = {"hue", "shelly", "tasmota", "wled", "http", "homeassistant", "esphome"}


def _now() -> float:
    return time.time()


# ── ONVIF WS-Discovery (UDP multicast 239.255.255.250:3702) ─────────────────────
PROBE = ('<?xml version="1.0" encoding="UTF-8"?><e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
         'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
         'xmlns:dn="http://www.onvif.org/ver10/network/wsdl"><e:Header><w:MessageID>uuid:{id}</w:MessageID>'
         '<w:To e:mustUnderstand="true">urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>'
         '<w:Action e:mustUnderstand="true">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>'
         '<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>')


def parse_probe_match(xml: str) -> dict | None:
    """XAddrs + scopes (name, hardware) from a WS-Discovery ProbeMatch."""
    addrs = re.search(r"<[\w:]*XAddrs>([^<]+)</[\w:]*XAddrs>", xml)
    if not addrs:
        return None
    urls = [u for u in addrs.group(1).split() if u.startswith("http")]
    scopes = (re.search(r"<[\w:]*Scopes[^>]*>([^<]+)</[\w:]*Scopes>", xml) or [None, ""])[1].split()

    def scope(key):
        for s in scopes:
            m = re.search(rf"onvif://www\.onvif\.org/{key}/(.+)$", s)
            if m:
                return re.sub(r"%20", " ", m.group(1))[:60]
        return None
    host = urlsplit(urls[0]).hostname if urls else None
    return {"host": host, "xaddrs": urls[:3], "name": scope("name"), "hardware": scope("hardware"), "kind": "onvif"}


# ── ONVIF snapshot URI (v9.5): ask the camera for its own JPEG address ────────────────
def wsse_header(user: str, password: str, nonce: bytes | None = None, created: str | None = None) -> str:
    """WS-Security UsernameToken with PasswordDigest = Base64(SHA1(nonce + created + password)):
    the password itself never travels."""
    import base64
    import hashlib
    import os as _os
    from datetime import datetime, timezone
    if not user:
        return ""
    nonce = nonce or _os.urandom(16)
    created = created or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + password.encode()).digest()).decode()
    return ('<s:Header><wsse:Security xmlns:wsse="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd" '
            'xmlns:wsu="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"><wsse:UsernameToken>'
            f'<wsse:Username>{_xml_escape(user)}</wsse:Username>'
            '<wsse:Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">'
            f'{digest}</wsse:Password><wsse:Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">'
            f'{base64.b64encode(nonce).decode()}</wsse:Nonce><wsu:Created>{created}</wsu:Created></wsse:UsernameToken></wsse:Security></s:Header>')


def _xml_escape(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def soap(body: str, user: str = "", password: str = "") -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?><s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
            'xmlns:tds="http://www.onvif.org/ver10/device/wsdl" xmlns:trt="http://www.onvif.org/ver10/media/wsdl" '
            'xmlns:tt="http://www.onvif.org/ver10/schema">' + wsse_header(user, password) + f"<s:Body>{body}</s:Body></s:Envelope>")


def parse_media_xaddr(xml: str) -> str | None:
    m = re.search(r"<[\w:]*Media>\s*<[\w:]*XAddr>([^<]+)</[\w:]*XAddr>", xml)
    return m.group(1).strip() if m else None


def parse_profile_token(xml: str) -> str | None:
    m = re.search(r"<[\w:]*Profiles[^>]*\btoken=\"([^\"]+)\"", xml)
    return m.group(1) if m else None


def parse_snapshot_uri(xml: str) -> str | None:
    m = re.search(r"<[\w:]*MediaUri>.*?<[\w:]*Uri>([^<]+)</[\w:]*Uri>", xml, re.S)
    return m.group(1).strip().replace("&amp;", "&") if m else None


def ws_discover(timeout: float = 3.0) -> list[dict]:
    found: dict[str, dict] = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        s.settimeout(0.5)
        s.sendto(PROBE.format(id=uuid.uuid4()).encode(), ("239.255.255.250", 3702))
        end = time.time() + timeout
        while time.time() < end:
            try:
                data, addr = s.recvfrom(65535)
            except socket.timeout:
                continue
            m = parse_probe_match(data.decode("utf-8", "replace"))
            if m and m["host"] and devices_net.is_lan_ip(addr[0]):
                found[m["host"]] = m
    finally:
        s.close()
    return list(found.values())


def motion_score(prev: bytes, cur: bytes, w: int = 64, h: int = 48, delta: int = 28) -> float | None:
    """Fraction of a downscaled grayscale frame that changed by more than `delta` (0–1).
    Purely local pixel arithmetic: no recognition of people or faces, ever."""
    try:
        from io import BytesIO
        from PIL import Image
        a = Image.open(BytesIO(prev)).convert("L").resize((w, h))
        b = Image.open(BytesIO(cur)).convert("L").resize((w, h))
    except Exception:
        return None
    pa, pb = a.tobytes(), b.tobytes()
    changed = sum(1 for x, y in zip(pa, pb) if abs(x - y) > delta)
    return changed / (w * h)


def motion_threshold(sensitivity: int) -> float:
    """sensitivity 1 (only big movement) … 10 (small movement) → changed-area fraction."""
    s = max(1, min(10, int(sensitivity or 5)))
    return round(0.09 - (s - 1) * 0.0089, 4)


class Mesh:
    def __init__(self, state: dict | None = None, store: Path = STORE, now=_now, transport=None):
        self.state = state if state is not None else {}
        self.store, self.now, self._transport = store, now, transport
        self.cams: dict[str, dict] = {}
        self.cam_status: dict[str, dict] = {}
        self.browser: dict = {"items": [], "at": None}
        self.pulse: deque = deque(maxlen=150)
        self.last: dict[str, str] = {}
        self.onvif: dict = {"items": [], "at": None, "running": False}
        self._frames: dict[str, bytes] = {}
        self._motion_at: dict[str, float] = {}
        self.motion: dict[str, list] = {}
        self.motion_dir = store.parent / "mesh_motion"
        self._load()

    # ── storage ──
    def _load(self) -> None:
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
            self.cams = {c["id"]: c for c in d.get("cameras", []) if isinstance(c, dict) and c.get("id")}
        except (OSError, ValueError):
            self.cams = {}

    def _save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({"cameras": list(self.cams.values())}, indent=1))

    # ── cameras ──
    @staticmethod
    def _cam_public(c: dict, st: dict | None) -> dict:
        u = urlsplit(c["url"])
        return {"id": c["id"], "name": c["name"], "host": u.hostname, "kind": c.get("kind", "snapshot"),
                "has_auth": bool(c.get("user")), "status": st or {"online": None, "detail": "not checked yet"},
                "motion": {"armed": bool(c.get("armed")), "sensitivity": int(c.get("sensitivity") or 5)}}

    async def add_camera(self, name: str, url: str, user: str = "", password: str = "", kind: str = "snapshot") -> dict:
        url = (url or "").strip()
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
            return {"ok": False, "error": "enter the camera's http(s) snapshot or MJPEG URL (credentials go in the fields, not the URL)"}
        try:
            await asyncio.to_thread(devices_net.vet_host, u.hostname)
        except ValueError as e:
            return {"ok": False, "error": f"{e} (cameras must be on your own network)"}
        if len(self.cams) >= MAX_CAMERAS:
            return {"ok": False, "error": f"up to {MAX_CAMERAS} cameras"}
        cid = secrets.token_hex(4)
        cam = {"id": cid, "name": (name or u.hostname)[:40], "url": url, "kind": "mjpeg" if kind == "mjpeg" else "snapshot",
               "user": user[:80], "password": password[:120], "added": self.now()}
        self.cams[cid] = cam
        st = await self._probe_cam(cam)
        if not st.get("online"):
            del self.cams[cid]
            return {"ok": False, "error": f"no image from that URL: {st.get('detail')}"}
        self._save()
        self._event("new", f"Camera “{cam['name']}” connected", "see")
        return {"ok": True, "camera": self._cam_public(cam, st)}

    def remove_camera(self, cid: str) -> dict:
        c = self.cams.pop(cid, None)
        self.cam_status.pop(cid, None)
        self._save()
        if c:
            self._event("removed", f"Camera “{c['name']}” removed", "see")
        return {"ok": bool(c)}

    async def snapshot_bytes(self, cam: dict) -> tuple[bytes | None, str]:
        u = urlsplit(cam["url"])
        try:
            ip = await asyncio.to_thread(devices_net.vet_host, u.hostname)
        except ValueError as e:
            return None, str(e)
        netloc = (f"[{ip}]" if ":" in ip else ip) + (f":{u.port}" if u.port else "")
        pinned = urlunsplit((u.scheme, netloc, u.path or "/", u.query, ""))
        auth = None
        if cam.get("user"):
            auth = httpx.DigestAuth(cam["user"], cam.get("password", "")) if cam.get("digest") else httpx.BasicAuth(cam["user"], cam.get("password", ""))
        try:
            async with httpx.AsyncClient(timeout=SNAP_TIMEOUT, verify=False if u.scheme == "https" else True, transport=self._transport) as c:   # LAN cameras use self-signed certs; address is vetted private-LAN
                if cam.get("kind") == "mjpeg":
                    async with c.stream("GET", pinned, headers={"Host": u.netloc.split("@")[-1]}, auth=auth) as r:
                        if r.status_code == 401 and auth and not cam.get("digest"):
                            cam["digest"] = True
                            return await self.snapshot_bytes(cam)
                        if r.status_code != 200:
                            return None, f"HTTP {r.status_code}"
                        buf = b""
                        async for chunk in r.aiter_bytes():
                            buf += chunk
                            a = buf.find(b"\xff\xd8")
                            b = buf.find(b"\xff\xd9", a + 2) if a >= 0 else -1
                            if a >= 0 and b > a:
                                return buf[a:b + 2], "ok"
                            if len(buf) > 4_000_000:
                                break
                        return None, "no JPEG frame in the stream"
                r = await c.get(pinned, headers={"Host": u.netloc.split("@")[-1]}, auth=auth)
                if r.status_code == 401 and auth and not cam.get("digest"):
                    cam["digest"] = True
                    return await self.snapshot_bytes(cam)
                if r.status_code != 200:
                    return None, f"HTTP {r.status_code}"
                if not r.content.startswith(b"\xff\xd8") and "image" not in r.headers.get("content-type", ""):
                    return None, "the URL did not return an image"
                return r.content[:6_000_000], "ok"
        except httpx.HTTPError as e:
            return None, type(e).__name__

    async def _probe_cam(self, cam: dict) -> dict:
        t0 = self.now()
        img, why = await self.snapshot_bytes(cam)
        st = {"online": img is not None, "detail": f"{len(img) // 1024} KB frame" if img else why,
              "checked_at": self.now(), "latency_ms": round((self.now() - t0) * 1000)}
        self.cam_status[cam["id"]] = st
        return st

    # ── motion watch (armed cameras only) ──
    def set_motion(self, cid: str, armed: bool, sensitivity: int | None = None) -> dict:
        c = self.cams.get(cid)
        if not c:
            return {"ok": False, "error": "unknown camera"}
        c["armed"] = bool(armed)
        if sensitivity is not None:
            c["sensitivity"] = max(1, min(10, int(sensitivity)))
        self._frames.pop(cid, None)
        self._save()
        self._event("armed" if armed else "disarmed", f"Motion watch {'armed' if armed else 'off'} on “{c['name']}”", "see")
        return {"ok": True, "motion": {"armed": c["armed"], "sensitivity": int(c.get("sensitivity") or 5)}}

    def _away(self) -> bool:
        ins = self.state.get("insights")
        try:
            return (ins.presence or {}).get("state") in ("away", "offline")
        except Exception:
            return False

    async def motion_tick(self, cam: dict) -> dict | None:
        img, _why = await self.snapshot_bytes(cam)
        if img is None:
            return None
        prev = self._frames.get(cam["id"])
        self._frames[cam["id"]] = img
        if prev is None:
            return None
        score = await asyncio.to_thread(motion_score, prev, img)
        if score is None or score < motion_threshold(cam.get("sensitivity", 5)):
            return None
        if self.now() - self._motion_at.get(cam["id"], 0) < MOTION_COOLDOWN:
            return None
        self._motion_at[cam["id"]] = self.now()
        ts = self.now()
        d = self.motion_dir / cam["id"]
        d.mkdir(parents=True, exist_ok=True)
        name = f"{int(ts)}.jpg"
        (d / name).write_bytes(img)
        for old in sorted(d.glob("*.jpg"))[:-MOTION_KEEP]:
            old.unlink(missing_ok=True)
        away = self._away()
        ev = {"ts": ts, "camera": cam["name"], "cam": cam["id"], "score": round(score, 3), "file": name, "away": away}
        self.motion.setdefault(cam["id"], []).insert(0, ev)
        self.motion[cam["id"]] = self.motion[cam["id"]][:MOTION_KEEP]
        self._event("motion", f"Motion on “{cam['name']}” ({round(score * 100)}% of the frame changed)" + (" while you are AWAY" if away else ""), "see")
        tm = self.state.get("timemachine")
        if tm is not None:
            tm.record("camera", "motion", f"Motion on {cam['name']}" + (" (operator away)" if away else ""), 3 if away else 1,
                      source="Device Mesh", ref=f"mo:{cam['id']}:{int(ts)}")
        hub = self.state.get("hub")
        if hub is not None and away:
            try:
                asyncio.get_running_loop().create_task(hub.broadcast({"type": "alert", "severity": "critical", "title": f"DOOM: motion on {cam['name']} while you are away",
                                                                      "detail": f"{round(score * 100)}% of the frame changed. The frame is saved in the Device Mesh.",
                                                                      "source": "device mesh · camera motion", "action": "Check the camera wall."}))
            except RuntimeError:
                pass
        return ev

    async def motion_loop(self) -> None:
        while True:
            try:
                for c in [c for c in self.cams.values() if c.get("armed")]:
                    await self.motion_tick(c)
            except Exception as e:
                print(f"[mesh motion] {type(e).__name__}: {e}")
            await asyncio.sleep(MOTION_EVERY)

    async def onvif_snapshot_uri(self, xaddr: str, user: str, password: str) -> tuple[str | None, str]:
        """device service → media service → first profile → snapshot URI. (uri, error)"""
        u = urlsplit(xaddr)
        if u.scheme not in ("http", "https") or not u.hostname:
            return None, "the camera did not report a valid ONVIF address"
        try:
            await asyncio.to_thread(devices_net.vet_host, u.hostname)
        except ValueError as e:
            return None, f"{e} (cameras must be on your own network)"
        H = {"Content-Type": "application/soap+xml; charset=utf-8"}
        try:
            async with httpx.AsyncClient(timeout=SNAP_TIMEOUT, transport=self._transport) as c:
                r = await c.post(xaddr, content=soap('<tds:GetCapabilities><tds:Category>Media</tds:Category></tds:GetCapabilities>', user, password), headers=H)
                if r.status_code in (400, 401) or "NotAuthorized" in r.text:
                    return None, "the camera refused the username or password"
                media = parse_media_xaddr(r.text) or xaddr
                mu = urlsplit(media)
                if mu.hostname != u.hostname:                      # never follow a camera to another host
                    media = urlunsplit((u.scheme, u.netloc, mu.path or "/onvif/media_service", "", ""))
                r = await c.post(media, content=soap("<trt:GetProfiles/>", user, password), headers=H)
                tok = parse_profile_token(r.text)
                if not tok:
                    return None, "the camera listed no media profiles" if r.status_code == 200 else f"GetProfiles HTTP {r.status_code}"
                r = await c.post(media, content=soap(f"<trt:GetSnapshotUri><trt:ProfileToken>{_xml_escape(tok)}</trt:ProfileToken></trt:GetSnapshotUri>",
                                                     user, password), headers=H)
                uri = parse_snapshot_uri(r.text)
                if not uri:
                    return None, "the camera does not offer JPEG snapshots over ONVIF (add its MJPEG/snapshot URL manually)"
                if urlsplit(uri).hostname != u.hostname:
                    return None, "the camera pointed its snapshot to another host: refused"
                return uri, "ok"
        except httpx.HTTPError as e:
            return None, f"ONVIF request failed ({type(e).__name__})"

    async def onvif_add(self, host: str, name: str, user: str, password: str) -> dict:
        found = next((i for i in self.onvif.get("items", []) if i.get("host") == host), None)
        xaddr = (found or {}).get("xaddrs", [None])[0] or f"http://{host}/onvif/device_service"
        uri, why = await self.onvif_snapshot_uri(xaddr, user, password)
        if not uri:
            return {"ok": False, "error": why}
        res = await self.add_camera(name or (found or {}).get("name") or host, uri, user, password, "snapshot")
        if res.get("ok"):
            for i in self.onvif.get("items", []):
                if i.get("host") == host:
                    i["added"] = True
        return res

    async def discover(self) -> dict:
        if self.onvif["running"]:
            return self.onvif
        self.onvif["running"] = True
        try:
            items = await asyncio.to_thread(ws_discover)
            known = {urlsplit(c["url"]).hostname for c in self.cams.values()}
            self.onvif = {"items": [{**i, "added": i["host"] in known} for i in items], "at": self.now(), "running": False}
        except OSError as e:
            self.onvif = {"items": [], "at": self.now(), "running": False, "error": str(e)[:120]}
        return self.onvif

    # ── browser-linked hardware ──
    def set_browser(self, items: list) -> dict:
        clean = []
        for it in (items or [])[:30]:
            if not isinstance(it, dict):
                continue
            clean.append({"name": str(it.get("name") or "device")[:60], "kind": str(it.get("kind") or "")[:20],
                          "function": it.get("function") if it.get("function") in ("see", "sense", "control") else "sense",
                          "reading": str(it.get("reading") or "")[:80], "online": bool(it.get("online", True))})
        self.browser = {"items": clean, "at": self.now()}
        return {"ok": True}

    # ── the mesh ──
    def _items(self) -> list[dict]:
        out = []
        for c in self.cams.values():
            st = self.cam_status.get(c["id"]) or {}
            out.append({"id": "cam:" + c["id"], "function": "see", "name": c["name"], "kind": "IP camera" + (" (MJPEG)" if c.get("kind") == "mjpeg" else ""),
                        "online": st.get("online"), "detail": st.get("detail") or "not checked yet", "cam": c["id"], "at": st.get("checked_at")})
        for d in devices._devices.values():
            p = devices.public(d)
            st = p.get("status") or {}
            fn = "sense" if d["kind"] in SENSE_KINDS and not p.get("control") else "control" if p.get("control") else "sense"
            if d["kind"] in ("cast", "dlna"):
                fn = "control"
            out.append({"id": "dev:" + d["id"], "function": fn, "name": d.get("name") or p.get("label"), "kind": p.get("label"),
                        "online": st.get("online"), "detail": st.get("detail") or "", "at": st.get("at") or st.get("checked_at") or st.get("checked")})
        fl = self.state.get("fleet")
        try:
            nodes = fl.snapshot().get("nodes", []) if fl else []
        except Exception:
            nodes = []
        for n in nodes:
            out.append({"id": "node:" + str(n.get("node_id")), "function": "compute", "name": n.get("name") or n.get("node_id"),
                        "kind": f"fleet node · {n.get('platform') or '?'}", "online": n.get("status") in ("online", "stale"),      # when it reported here, not what its own clock says
                       
                        "detail": f"CPU {round(n.get('cpu') or 0)}% · RAM {round(n.get('mem') or 0)}% · disk {round(n.get('disk') or 0)}%"
                                  + (f" · GPU {round(n['gpu'])}%" if isinstance(n.get("gpu"), (int, float)) else ""),
                        "metrics": {"cpu": n.get("cpu"), "mem": n.get("mem"), "disk": n.get("disk")}, "at": n.get("ts")})
        ph = self.state.get("phone_agent")
        if ph is not None:
            try:
                s = ph.setup()
                out.append({"id": "phone", "function": "mobile", "name": "Phone line", "kind": "Twilio voice", "online": True if s.get("ready") else None,   # not set up ≠ offline
                            "detail": "ready for calls" if s.get("ready") else (s.get("next") or "not set up"), "at": None})
            except Exception:
                pass
        for it in devices._discovery.get("items", [])[:40]:
            known = any(d.get("host") == it.get("host") for d in devices._devices.values())
            if known:
                continue
            out.append({"id": "lan:" + str(it.get("host")), "function": "network", "name": it.get("name") or it.get("host"),
                        "kind": it.get("label") or it.get("kind") or "LAN device", "online": True, "detail": f"{it.get('host')} · not added yet",
                        "at": devices._discovery.get("at")})
        for i in self.onvif.get("items", []):
            if not i.get("added"):
                out.append({"id": "onvif:" + i["host"], "function": "network", "name": i.get("name") or i["host"], "kind": "ONVIF camera (found)",
                            "online": True, "detail": f"{i['host']} · {i.get('hardware') or 'camera'} · add it under SEE", "at": self.onvif.get("at"),
                            "onvif": i})
        m = sys.modules.get("main")
        hw = (getattr(m, "_hw_cache", {}) or {}).get("data") if m else None
        per = (getattr(m, "_periph_cache", {}) or {}).get("data") if m else None
        if isinstance(hw, dict):
            pw = hw.get("power") or {}
            if pw.get("present"):
                out.append({"id": "pc:battery", "function": "thispc", "name": "Battery", "kind": "power", "online": True,
                            "detail": f"{pw.get('percent')}% · {'plugged in' if pw.get('plugged') else 'on battery'}", "at": None})
            for v in (hw.get("volumes") or [])[:6]:
                out.append({"id": "pc:vol:" + str(v.get("mount")), "function": "thispc", "name": f"Disk {v.get('mount')}", "kind": "removable drive" if v.get("removable") else "disk",
                            "online": True, "detail": f"{v.get('used_pct')}% used of {v.get('total_gb')} GB", "at": None})
        for p in (per or [])[:20] if isinstance(per, list) else []:
            out.append({"id": "pc:per:" + str(p.get("name")), "function": "thispc", "name": p.get("name"), "kind": p.get("cls") or "peripheral",
                        "online": p.get("ok"), "detail": "working" if p.get("ok") else "problem reported by the OS", "at": None})
        for b in self.browser.get("items", []):
            out.append({"id": "br:" + b["name"], "function": b["function"], "name": b["name"], "kind": f"browser-linked · {b['kind']}",
                        "online": b["online"], "detail": b["reading"] or "linked in this browser", "at": self.browser.get("at")})
        return out

    def snapshot(self) -> dict:
        items = self._items()
        groups = []
        for key, label, sub in FUNCTIONS:
            g = [i for i in items if i["function"] == key]
            groups.append({"key": key, "label": label, "sub": sub, "items": g, "online": sum(1 for i in g if i["online"]), "total": len(g)})
        return {"generated": self.now(), "groups": groups, "pulse": list(self.pulse)[-40:][::-1],
                "cameras": [self._cam_public(c, self.cam_status.get(c["id"])) for c in self.cams.values()],
                "onvif": self.onvif,
                "motion": sorted((e for v in self.motion.values() for e in v), key=lambda e: -e["ts"])[:20],
                "totals": {"devices": len(items), "online": sum(1 for i in items if i["online"]),
                                               "offline": sum(1 for i in items if i["online"] is False),
                                               "functions": sum(1 for g in groups if g["total"])},
                "browser_note": "Bluetooth, serial, gamepad and local camera/microphone links live in this browser; only their names and latest readings are shared with BUCS, in memory."}

    def summary(self) -> str:
        s = self.snapshot()
        t = s["totals"]
        off = [i["name"] for g in s["groups"] for i in g["items"] if i["online"] is False][:4]
        return (f"Device mesh: {t['devices']} things across {t['functions']} functions, {t['online']} online"
                + (f"; offline: {', '.join(off)}" if off else "") + ".")

    # ── pulse ──
    def _event(self, kind: str, text: str, fn: str) -> None:
        e = {"ts": self.now(), "kind": kind, "text": text[:160], "function": fn}
        self.pulse.append(e)
        hub = self.state.get("hub")
        if hub and kind in ("offline", "online", "new"):
            try:
                asyncio.get_running_loop().create_task(hub.broadcast({"type": "log", "level": "warn" if kind == "offline" else "info", "msg": f"[mesh] {text}"}))
            except RuntimeError:
                pass

    def diff(self) -> None:
        cur = {}
        for i in self._items():
            if i["function"] in ("network", "thispc"):
                continue
            cur[i["id"]] = ("on" if i["online"] else "off" if i["online"] is False else "?", i["name"], i["function"])
        first = not self.last
        for k, (st, name, fn) in cur.items():
            prev = self.last.get(k)
            if first:
                continue
            if prev is None:
                self._event("new", f"{name} joined the mesh", fn)
            elif prev != st and st in ("on", "off") and prev in ("on", "off", "?"):
                if not (prev == "?" and st == "on"):
                    self._event("online" if st == "on" else "offline", f"{name} is {'back online' if st == 'on' else 'OFFLINE'}", fn)
        for k, prev in self.last.items():
            if k not in cur and not first:
                pass
        self.last = {k: v[0] for k, v in cur.items()}

    async def loop(self) -> None:
        await asyncio.sleep(8)
        n = 0
        while True:
            try:
                if n % 4 == 0:                                   # cameras every minute
                    for c in list(self.cams.values()):
                        await self._probe_cam(c)
                self.diff()
            except Exception as e:
                print(f"[mesh] {type(e).__name__}: {e}")
            n += 1
            await asyncio.sleep(WATCH_EVERY)


def _engine(ctx) -> Mesh:
    st = ctx["state"]
    if "mesh" not in st:
        st["mesh"] = Mesh(st)
    return st["mesh"]


async def start(ctx) -> None:
    eng = _engine(ctx)
    asyncio.ensure_future(eng.motion_loop())
    await eng.loop()


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def denied(msg="OBSERVER role: switch to COMMANDER to change connected devices."):
        return JSONResponse({"ok": False, "error": msg}, status_code=403)

    async def body(request: Request) -> dict:
        try:
            b = await request.json()
            return b if isinstance(b, dict) else {}
        except Exception:
            return {}

    @r.get("/api/mesh")
    async def mesh_get():
        return _engine(ctx).snapshot()

    @r.post("/api/mesh/camera")
    async def cam_add(request: Request):
        if not ctx["commander"]():
            return denied()
        if not ctx["host_only"](request):
            return denied("cameras can only be added from the host machine")
        b = await body(request)
        res = await _engine(ctx).add_camera(str(b.get("name") or ""), str(b.get("url") or ""), str(b.get("user") or ""),
                                            str(b.get("password") or ""), str(b.get("kind") or "snapshot"))
        if res.get("ok"):
            try:
                await ctx["audit"]("mesh.camera.add", f"{res['camera']['name']} @ {res['camera']['host']}")
            except Exception:
                pass
        return res

    @r.post("/api/mesh/camera/{cid}/remove")
    async def cam_remove(cid: str, request: Request):
        if not ctx["commander"]():
            return denied()
        if not ctx["host_only"](request):
            return denied("cameras can only be removed from the host machine")
        res = _engine(ctx).remove_camera(cid)
        try:
            await ctx["audit"]("mesh.camera.remove", cid)
        except Exception:
            pass
        return res

    @r.get("/api/mesh/camera/{cid}/snapshot")
    async def cam_snap(cid: str):
        e = _engine(ctx)
        cam = e.cams.get(cid)
        if not cam:
            return JSONResponse({"error": "unknown camera"}, status_code=404)
        img, why = await e.snapshot_bytes(cam)
        e.cam_status[cid] = {"online": img is not None, "detail": f"{len(img) // 1024} KB frame" if img else why, "checked_at": e.now()}
        if img is None:
            return JSONResponse({"error": why}, status_code=502)
        return Response(img, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @r.post("/api/mesh/camera/{cid}/motion")
    async def cam_motion(cid: str, request: Request):
        if not ctx["commander"]():
            return denied()
        b = await body(request)
        res = _engine(ctx).set_motion(cid, bool(b.get("armed")), b.get("sensitivity"))
        try:
            await ctx["audit"]("mesh.camera.motion", f"{cid} armed={bool(b.get('armed'))}")
        except Exception:
            pass
        return res

    @r.get("/api/mesh/motion/{cid}/{name}")
    async def motion_frame(cid: str, name: str):
        e = _engine(ctx)
        if cid not in e.cams or not re.fullmatch(r"\d{9,11}\.jpg", name):
            return JSONResponse({"error": "not found"}, status_code=404)
        f = e.motion_dir / cid / name
        if not f.exists():
            return JSONResponse({"error": "not found"}, status_code=404)
        return Response(f.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})

    @r.post("/api/mesh/onvif/add")
    async def onvif_add(request: Request):
        if not ctx["commander"]():
            return denied()
        if not ctx["host_only"](request):
            return denied("cameras can only be added from the host machine")
        b = await body(request)
        res = await _engine(ctx).onvif_add(str(b.get("host") or ""), str(b.get("name") or ""), str(b.get("user") or ""), str(b.get("password") or ""))
        if res.get("ok"):
            try:
                await ctx["audit"]("mesh.camera.add", f"ONVIF {res['camera']['name']} @ {res['camera']['host']}")
            except Exception:
                pass
        return res

    @r.post("/api/mesh/discover")
    async def mesh_discover():
        if not ctx["commander"]():
            return denied()
        return await _engine(ctx).discover()

    @r.post("/api/mesh/browser")
    async def mesh_browser(request: Request):
        b = await body(request)
        return _engine(ctx).set_browser(b.get("items") or [])

    return r
