"""DLNA / UPnP MEDIA RENDERER (v11): televisions, signage screens, speakers and receivers that play what somebody sends them over the home network.

What it does: finds the device's own description, reads which orders the device offers, and shows a button only for those: play, pause, stop, next, previous, jump to a place,
play order, volume, mute, picture (brightness, contrast, sharpness, colour) and SHOW: one picture, film or sound, from an http address or from a file of this PC. Files go out through
devdrive.Shelf, to this one device only. After every order the device is asked again, and the answer comes from what it said.

Limits: no power, no input change, no apps (the protocol has none of that). No sign-in exists, so anybody in the same network can do the same. The device fetches the file itself:
it must be able to reach this PC, and it decides which formats it knows. What runs over HDMI or in an app of the television is not visible here.
Proven against an emulator written from the UPnP documents (tests/test_drv_dlna.py), not against a real television.

Sources: UPnP Device Architecture 1.1 https://upnp.org/specs/arch/UPnP-arch-DeviceArchitecture-v1.1.pdf ("UDA"), AVTransport:1 https://upnp.org/specs/av/UPnP-av-AVTransport-v1-Service.pdf ("AVT"),
RenderingControl:1 https://upnp.org/specs/av/UPnP-av-RenderingControl-v1-Service.pdf ("RC")."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import re
import socket
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit
from xml.sax.saxutils import escape

import httpx

import devices_net
from devdrive import Trouble, control, dlna_features

KINDS = {"dlna": {"label": "DLNA / UPnP screen or speaker", "control": True, "icon": "tv", "pair": None,
                  "note": "Televisions, signage screens, speakers and receivers that play from the home network. Nothing to pair. Media sharing (DLNA) must be switched on at the device.",
                  "fields": [{"key": "host", "label": "IP / hostname", "type": "text", "required": True}, {"key": "port", "label": "Port (optional)", "type": "number"},
                             {"key": "location", "label": "Address of its description (optional)", "type": "text"}]}}

SSDP_PORT = 1900           # UDA 1.3.2: a device listens for a unicast M-SEARCH on 1900
SEARCH_S, PROBE_S, FETCH_S, READ_S, SEND_S = 1.2, 1.5, 2.0, 2.5, 15.0      # UDA 1.3.2: wait at least 1 second for a unicast search. An action may take up to 30 s (UDA 3.2.2)
SETTLE_S, READY_S, START_S, POLL_S = 3.0, 5.0, 10.0, 0.25
KEEP_S, MISS_S = 600, 45   # how long a description, and a "nothing here", is believed
# Where some makers keep their description. Only a help for devices that don't answer the search:
#   Samsung 9197 /dmr      https://sites.google.com/view/samsungwirelessaudiomultiroom/interfaces/ports-services
#   Samsung 7676 /smp_N_   https://community.openhab.org/t/samsung-tv-binding-beta/130551 (the number differs by model)
#   Sony 52323 /dmr.xml    https://community.openhab.org/uploads/short-url/jFwxaY5gvEN3yK4zp7uKVhpemNJ.txt
#   Sonos 1400             https://raw.githubusercontent.com/SoCo/SoCo/master/soco/core.py
SMP = tuple(f"/smp_{n}_" for n in range(2, 27))
KNOWN = ((9197, "/dmr"), (52323, "/dmr.xml"), (1400, "/xml/device_description.xml"), *((7676, p) for p in SMP))
PATHS = ("/dmr", "/dmr.xml", "/description.xml", "/rootDesc.xml", "/device.xml", "/DeviceDescription.xml", "/xml/device_description.xml", "/")      # the names above and common ones, tried on the port the owner gave

SERVICE = re.compile(r"urn:schemas-upnp-org:service:(AVTransport|RenderingControl|ConnectionManager):\d+")
AVT, RC, CM = "AVTransport", "RenderingControl", "ConnectionManager"
MUST = {"SetAVTransportURI": ["InstanceID", "CurrentURI", "CurrentURIMetaData"], "GetMediaInfo": ["InstanceID"], "GetTransportInfo": ["InstanceID"], "GetPositionInfo": ["InstanceID"],
        "Stop": ["InstanceID"], "Play": ["InstanceID", "Speed"], "Next": ["InstanceID"], "Previous": ["InstanceID"]}      # AVT 2.4: every AVTransport must have these; used when its list can't be read
MIME = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "bmp": "image/bmp", "webp": "image/webp", "tif": "image/tiff", "tiff": "image/tiff",
        "mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "mkv": "video/x-matroska", "webm": "video/webm", "avi": "video/x-msvideo", "mpg": "video/mpeg", "mpeg": "video/mpeg",
        "ts": "video/mp2t", "m2ts": "video/mp2t", "wmv": "video/x-ms-wmv", "3gp": "video/3gpp",
        "mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac", "flac": "audio/flac", "wav": "audio/wav", "ogg": "audio/ogg", "oga": "audio/ogg", "opus": "audio/ogg", "wma": "audio/x-ms-wma"}
UPNP_CLASS = {"image": "object.item.imageItem", "video": "object.item.videoItem", "audio": "object.item.audioItem"}      # https://raw.githubusercontent.com/StevenLooman/async_upnp_client/development/async_upnp_client/const.py
WORDS = {"image": "pictures", "video": "films", "audio": "sound"}
PICTURE = (("brightness", "Brightness"), ("contrast", "Contrast"), ("sharpness", "Sharpness"), ("color_temperature", "ColorTemperature"))      # RC 2.2, all optional
PLAY_MODES = {"NORMAL": "In order", "SHUFFLE": "Shuffle", "REPEAT_ONE": "Repeat one", "REPEAT_ALL": "Repeat all", "RANDOM": "Random", "DIRECT_1": "One track only", "INTRO": "Only the beginnings"}      # AVT 2.2.7
NOT_HERE = "This device did not say that it can do this, so BUCS does not offer it."
UNSURE = {"ok": True, "sure": False, "say": "Sent. This device does not confirm it."}

NOT_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

_seen: dict[tuple, dict] = {}
_missed: dict[tuple, tuple[float, bool]] = {}


class Fault(Trouble):
    """The device's own no: a UPnPError inside a SOAP fault (UDA 3.2.2)."""

    def __init__(self, code: int, service: str = "") -> None:
        self.code = code
        both = {401: "The device does not know this order.", 402: "The device did not accept this value.", 600: "The device did not accept this value.", 601: "The device did not accept this value.",
                501: "The device could not do this just now. Try again in a moment.", 401001: "The device wants a sign-in for this, which BUCS can't give it.",
                606: "The device wants the owner to allow this first. Look at its screen or its settings."}
        play = {701: "The device can't do this right now. Start something on it first.", 702: "There is nothing on it that can be played.", 703: "The device could not read the file.",
                704: "The device does not know this kind of file. Try a JPEG picture, an MP4 film or an MP3.", 705: "The device is locked. Unlock it by hand first.",
                710: "The device can't jump to a place in this one.", 711: "The device can't jump to that place. Choose another one.", 712: "The device does not know this play order.",
                714: "The device does not know this kind of file. Try a JPEG picture, an MP4 film or an MP3.", 715: "The device is busy with something else. Stop that first.",
                716: "The device could not find the file at this address. Check the address.", 737: "The device could not look up this address. Use one with an IP address.",
                738: "The device could not look up this address. Use one with an IP address.", 739: "The device could not reach the server of this file."}      # AVT 2.4.1.4 to 2.4.14
        super().__init__(both.get(code) or (play.get(code) if service == AVT else None) or f"The device refused this (its code: {code}).")


# ── reading what a device sends ───────────────────────────────────
def _tag(el) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _kid(el, name: str) -> str:
    return next(((k.text or "").strip() for k in el if _tag(k) == name), "")


def _xml(raw: bytes | str):
    """The document, or None. UPnP is UTF-8 without a DOCTYPE; anything with one is not read at all."""
    raw = (raw.encode("utf-8", "replace") if isinstance(raw, str) else raw).strip(b"\0 \r\n\t")
    if not raw or len(raw) > 2_000_000 or b"\0" in raw or b"<!DOCTYPE" in raw[:4000] or b"<!ENTITY" in raw:
        return None
    for text in (raw, re.sub(rb"&(?!#?\w{1,10};)", b"&amp;", raw)):      # some makers write a bare & into a name
        with contextlib.suppress(ET.ParseError, ValueError, LookupError):
            return ET.fromstring(text)
    return None


def _clean(s, n: int = 120) -> str:
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f\ufffe\uffff\ud800-\udfff]", " ", str(s or "")).split())[:n]


def _int(s) -> int | None:
    try:
        return int(float(str(s).strip()))
    except (ValueError, OverflowError):
        return None


def _secs(s) -> int | None:
    """H+:MM:SS[.F] (AVT 2.2.14). NOT_IMPLEMENTED and rubbish are None."""
    m = re.fullmatch(r"\s*\+?(\d{1,4}):(\d{1,2}):(\d{1,2})(?:\.[\d/]*)?\s*", str(s or ""), re.ASCII)
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None


def _clock(n: int) -> str:
    return (f"{n // 3600}:{n // 60 % 60:02d}" if n >= 3600 else str(n // 60)) + f":{n % 60:02d}"


def _yes(s) -> bool | None:
    s = str(s if s is not None else "").strip().lower()
    return True if s in ("1", "true", "yes", "on") else False if s in ("0", "false", "no", "off") else None


def _title(didl: str) -> tuple[str, str]:
    x = _xml(didl) if didl and "<" in didl else None
    if x is None:
        return "", ""
    got = {_tag(e): _clean(e.text) for e in reversed(list(x.iter())) if e.text}
    return got.get("title", ""), got.get("artist") or got.get("creator") or ""


# ── finding the description ───────────────────────────────────────
def _host(ip: str) -> str:
    return f"[{ip}]" if ":" in ip else ip


def _pin(url: str, ip: str) -> str | None:
    """The same address, but at the checked IP. A device that points to another machine is not followed there."""
    try:
        u = urlsplit(url.strip())
        port, name = u.port or 80, u.hostname or ""
    except ValueError:
        return None
    if u.scheme != "http" or not name or len(url) > 1000 or re.search(r"[\x00-\x20\x7f]", url):
        return None
    with contextlib.suppress(ValueError):
        if ipaddress.ip_address(name.split("%")[0]) != ipaddress.ip_address(ip.split("%")[0]):
            return None
    return f"http://{_host(ip)}:{port}{u.path or '/'}" + (f"?{u.query}" if u.query else "")


async def _get(net, url: str, limit: float) -> tuple[bool, bytes]:
    """(did anything answer, the body of a 200)"""
    try:
        r = await asyncio.wait_for(net.http("GET", url, timeout=limit, headers={"Accept-Encoding": "identity", "Connection": "close"}), limit)
    except (OSError, asyncio.TimeoutError, httpx.HTTPError, Trouble) as e:
        return isinstance(e, (httpx.RemoteProtocolError, Trouble)), b""
    return True, r.content if r.status_code == 200 else b""


def _search(ip: str) -> list[str]:
    """Ask this one device where its description is (UDA 1.3.2, unicast M-SEARCH). MX is not in the unicast form, but libupnp drops a search without it:
    https://raw.githubusercontent.com/pupnp/pupnp/branch-1.14.x/upnp/src/ssdp/ssdp_device.c. Blocking, runs in a thread, ends after SEARCH_S."""
    found: dict[str, int] = {}
    with socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_DGRAM) as s:
        def ask() -> None:
            for st in ("urn:schemas-upnp-org:device:MediaRenderer:1", "upnp:rootdevice"):
                with contextlib.suppress(OSError):
                    s.sendto(f'M-SEARCH * HTTP/1.1\r\nHOST: {_host(ip)}:{SSDP_PORT}\r\nMAN: "ssdp:discover"\r\nMX: 1\r\nST: {st}\r\n\r\n'.encode(), (ip, SSDP_PORT))
        ask()
        t0, again, end, closed = time.monotonic(), False, time.monotonic() + SEARCH_S, 0
        while (left := end - time.monotonic()) > 0 and closed < 4:
            if not again and not found and time.monotonic() - t0 > SEARCH_S / 3:      # UDP gets lost: UDA says to send it more than once
                again = True
                ask()
            s.settimeout(max(0.01, min(0.1, left)))
            try:
                data, who = s.recvfrom(4096)
            except ConnectionResetError:                 # Windows says so when nobody listens on that port
                closed += 1
                continue
            except OSError:
                continue
            h = devices_net.parse_ssdp(data) if who[0].split("%")[0] == ip.split("%")[0] and data.startswith(b"HTTP/1.1 200") else {}
            loc = _pin(h.get("location", ""), ip)
            if loc:
                sure = "MediaRenderer" in h.get("st", "") + h.get("usn", "")
                found[loc] = max(found.get(loc, 0), int(sure))
                if sure:
                    end = min(end, time.monotonic() + 0.15)
    return sorted(found, key=lambda u: -found[u])[:6]


async def _probe(net, urls: list[str]) -> tuple[bool, list[tuple[str, bytes]]]:
    """Try addresses side by side, a few at a time. (did anything answer, [(url, body)] of those that look like a description)"""
    gate, any_, got = asyncio.Semaphore(6), False, {}
    async def one(u):
        nonlocal any_
        async with gate:
            ok, body = await _get(net, u, PROBE_S)
            any_ = any_ or ok
            if b"serviceList" in body:
                got[u] = body
    await _within([one(u) for u in urls], PROBE_S * 1.5)
    return any_, [(u, got[u]) for u in urls if u in got]


async def _within(coros: list, limit: float) -> None:
    """Run them together, stop what is not ready in time, and leave no task behind."""
    tasks = [asyncio.ensure_future(c) for c in coros]
    try:
        if tasks:
            await asyncio.wait(tasks, timeout=limit)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _parse(raw: bytes, url: str, ip: str) -> dict | None:
    """The media renderer inside a device description, with addresses at the checked IP. None: this is something else (a server, a router)."""
    root = _xml(raw)
    if root is None:
        return None
    base = next((e.text.strip() for e in root if _tag(e) == "URLBase" and e.text and _pin(e.text, ip)), url)      # UDA 2.3: old devices still send it
    best = None
    for dev in (e for e in root.iter() if _tag(e) == "device"):
        svc = {}
        for s in (s for lst in dev if _tag(lst) == "serviceList" for s in lst):
            m = SERVICE.fullmatch(_kid(s, "serviceType"))
            ctl = _kid(s, "controlURL")
            ctl = _pin(urljoin(base, ctl), ip) if m and ctl else None
            if ctl and m[1] not in svc:
                scpd = _kid(s, "SCPDURL")
                svc[m[1]] = {"type": m[0], "url": ctl, "scpd": _pin(urljoin(base, scpd), ip) if scpd else None, "actions": {}, "vars": {}}
        renderer = ":MediaRenderer:" in _kid(dev, "deviceType")
        if (renderer or RC in svc) and (AVT in svc or RC in svc) and (best is None or renderer and not best["renderer"]):
            maker, model = _clean(_kid(dev, "manufacturer"), 40), _clean(_kid(dev, "modelName"), 40)
            best = {"location": url, "name": _clean(_kid(dev, "friendlyName"), 80), "model": model if maker.lower() in model.lower() else f"{maker} {model}".strip(), "renderer": renderer, "svc": svc, "sink": set(), "full": True}
    return best


def _parse_scpd(raw: bytes, s: dict) -> bool:
    root = _xml(raw)
    if root is None:
        return False
    for e in root.iter():
        name = _kid(e, "name")
        if _tag(e) == "action" and name:
            s["actions"][name] = [_kid(a, "name") for lst in e if _tag(lst) == "argumentList" for a in lst if _kid(a, "direction").lower() == "in"]
        elif _tag(e) == "stateVariable" and name:
            v = s["vars"][name] = {}
            for k in e:
                if _tag(k) == "allowedValueRange":
                    v.update({n: _int(_kid(k, n)) for n in ("minimum", "maximum", "step")})
                elif _tag(k) == "allowedValueList":
                    v["allowed"] = [(a.text or "").strip() for a in k if a.text]
    return bool(s["actions"])


async def _abilities(net, p: dict) -> None:
    """Read the lists of actions, and which formats the device takes."""
    async def one(name, s):
        ok, raw = await _get(net, s["scpd"], READ_S) if s["scpd"] else (False, b"")
        if not _parse_scpd(raw, s):
            p["full"] = False
            if name == AVT:
                s["actions"] = dict(MUST)
    await _within([one(n, s) for n, s in p["svc"].items()], READ_S + 0.5)
    if AVT in p["svc"] and not p["svc"][AVT]["actions"]:
        p["svc"][AVT]["actions"], p["full"] = dict(MUST), False
    if CM in p["svc"]:
        sink = (await _try(_soap(net, p["svc"][CM], "GetProtocolInfo", {}))).get("Sink", "")
        p["sink"] = {x.split(":")[2].strip().lower() for x in re.split(r"(?<!\\),", sink) if x.count(":") >= 3 and x.strip().startswith("http-get")}


async def _look(d: dict, ip: str, net, quick: bool) -> tuple[dict | None, bool]:
    """(the renderer, did anything answer). quick: only its name, for find()."""
    alive, port = False, (_int(d.get("port")) or 0) if d.get("kind", "dlna") == "dlna" else 0      # the port of another driver speaks another language: no page is asked for there
    async def first(pages):
        nonlocal alive
        for u, raw in pages:
            if raw is None:
                ok, raw = await _get(net, u, FETCH_S)
                alive = alive or ok
            if p := _parse(raw, u, ip):
                if not quick:
                    await _abilities(net, p)
                return p
        return None
    loc = _pin(str(d.get("location") or ""), ip)
    if loc and (p := await first([(loc, None)])):
        return p, True
    async def given():
        return await _probe(net, [f"http://{_host(ip)}:{port}{x}" for x in dict.fromkeys(PATHS + (SMP if port == 7676 else ()))]) if 0 < port < 65536 else (False, [])
    urls, (ok, pages) = await asyncio.gather(asyncio.to_thread(_search, ip), given())
    alive = alive or ok or bool(urls)
    if p := await first([(u, None) for u in urls if u != loc] + pages):
        return p, True
    ok, pages = await _probe(net, [f"http://{_host(ip)}:{n}{x}" for n, x in KNOWN])
    alive = alive or ok
    return await first(pages), alive


async def _locate(d: dict, net, fresh: bool = False) -> dict:
    """The device's profile, remembered for a while. fresh: look again even if there was nothing a moment ago."""
    if not d.get("host") and d.get("location"):
        with contextlib.suppress(ValueError):
            d = {**d, "host": urlsplit(str(d["location"])).hostname or ""}
    ip = await net.ip(d)
    key, now = (ip, str(d.get("port") or ""), str(d.get("location") or "")), time.monotonic()
    if (p := _seen.get(key)) and now - p["at"] < (KEEP_S if p["full"] else MISS_S):
        return p
    _seen.pop(key, None)
    miss = _missed.get(key)
    if miss and not fresh and now - miss[0] < MISS_S:
        p, alive = None, miss[1]
    else:
        p, alive = await _look(d, ip, net, False)
        if len(_seen) > 200 or len(_missed) > 200:
            _seen.clear()
            _missed.clear()
        _missed.pop(key, None)
    if p is None:
        if not miss or fresh or now - miss[0] >= MISS_S:
            _missed[key] = (time.monotonic(), alive)
        e = Trouble("The device answers, but it does not say how to control it. Switch it on fully, check in its settings that media sharing (DLNA) is on, then try again." if alive
                    else "The device does not answer. Is it switched on and in the same network?")
        e.alive = alive
        raise e
    p["at"], p["key"], p["ip"] = time.monotonic(), key, ip
    _seen[key] = p
    return p


# ── orders and answers ────────────────────────────────────────────
async def _soap(net, s: dict, action: str, args: dict, limit: float | None = None) -> dict:
    """One action. Every argument of the device's own list, in its order; the version of the service as the device named it (UDA 3.2.1)."""
    if action not in s["actions"]:
        raise Trouble(NOT_HERE)
    args = {"InstanceID": 0, **args}
    body = "".join(f"<{n}>{escape(NOT_XML.sub('', str(args.get(n, ''))))}</{n}>" for n in s["actions"][action])
    limit = limit or READ_S
    r = await asyncio.wait_for(net.http("POST", s["url"], timeout=limit, headers={"Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": f'"{s["type"]}#{action}"', "Accept-Encoding": "identity", "Connection": "close"},
        content=('<?xml version="1.0" encoding="utf-8"?>\r\n<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                 f'<u:{action} xmlns:u="{s["type"]}">{body}</u:{action}></s:Body></s:Envelope>').encode("utf-8")), limit + 0.5)
    x = _xml(r.content)
    names = {_tag(e): e for e in x.iter()} if x is not None else {}
    if "Fault" in names or r.status_code != 200:
        code = _int(names["errorCode"].text) if "errorCode" in names else None
        if code is None and r.status_code in (401, 403):
            code = 401001
        if code is None:
            raise Trouble(f"The device refused this (its answer: {r.status_code}).")
        raise Fault(code, SERVICE.fullmatch(s["type"])[1])
    if f"{action}Response" not in names:
        raise Trouble("The device gave an answer BUCS can't read.")
    return {_tag(e): e.text or "" for e in names[f"{action}Response"]}


async def _try(coro) -> dict:
    """A question that may go unanswered."""
    try:
        return await coro
    except (Trouble, OSError, asyncio.TimeoutError, httpx.HTTPError):
        return {}


def _svc(p: dict, name: str, action: str) -> dict | None:
    s = p["svc"].get(name)
    return s if s and action in s["actions"] else None


def _ask(net, p: dict, name: str, action: str, args: dict | None = None):
    s = p["svc"].get(name) or {"actions": {}}
    return _soap(net, s, action, args or {})


async def _read(net, p: dict) -> dict:
    """What the device says about itself now: {action: {argument: text}}. The first question decides whether it is there."""
    out: dict[str, dict] = {}
    wish = [(AVT, a, {}) for a in ("GetTransportInfo", "GetCurrentTransportActions", "GetPositionInfo", "GetMediaInfo", "GetTransportSettings")]
    wish += [(RC, a, {"Channel": "Master"}) for a in ("GetVolume", "GetMute")] + [(RC, "Get" + v, {}) for _, v in PICTURE if _svc(p, RC, "Set" + v)]
    wish = [w for w in wish if _svc(p, w[0], w[1])]
    if not wish:
        return out
    try:
        out[wish[0][1]] = await _ask(net, p, *wish[0])
    except Trouble:
        pass
    gate = asyncio.Semaphore(3)                          # small devices take few connections at a time
    async def one(w):
        async with gate:
            out[w[1]] = await _try(_ask(net, p, *w))
    await _within([one(w) for w in wish[1:]], READ_S + 0.5)
    return out


def _range(s: dict, var: str) -> tuple[int, int, int]:
    v = s["vars"].get(var) or {}
    lo, hi = v.get("minimum") or 0, v.get("maximum")
    return lo, hi if hi is not None and hi > lo else lo + 100, max(1, v.get("step") or 1)


def _seek_unit(p: dict) -> str | None:
    """REL_TIME is a place in the track, ABS_TIME one on the whole medium (AVT 2.2.28)."""
    s = _svc(p, AVT, "Seek")
    ok = (s["vars"].get("A_ARG_TYPE_SeekMode") or {}).get("allowed") if s else []
    return "REL_TIME" if s and (ok is None or "REL_TIME" in ok) else "ABS_TIME" if s and "ABS_TIME" in ok else None


def _state(got: dict) -> dict:
    pos, media = got.get("GetPositionInfo") or {}, got.get("GetMediaInfo") or {}
    title, artist = _title(pos.get("TrackMetaData", ""))
    if not title:
        title, artist = _title(media.get("CurrentURIMetaData", ""))
    return {"play": (got.get("GetTransportInfo") or {}).get("CurrentTransportState", "").strip().upper(), "title": title, "artist": artist, "position": _secs(pos.get("RelTime")),
            "duration": _secs(pos.get("TrackDuration")) or _secs(media.get("MediaDuration")) or None}


def _controls(p: dict, got: dict, st: dict) -> list[dict]:
    out, play = [], st["play"]
    now = {a.strip().lower() for a in (got.get("GetCurrentTransportActions") or {}).get("Actions", "").split(",") if a.strip()}
    def may(a: str) -> bool:                             # AVT 2.5.1: what is not in this list gets error 701
        return bool(_svc(p, AVT, a)) and play != "NO_MEDIA_PRESENT" and (not now or a.lower() in now)
    for key, action, label, fits in (("previous", "Previous", "Previous", True), ("play", "Play", "Play", play != "PLAYING"), ("pause", "Pause", "Pause", play in ("PLAYING", "TRANSITIONING", "")),
                                     ("stop", "Stop", "Stop", play != "STOPPED"), ("next", "Next", "Next", True)):
        if fits and may(action):
            out.append(control(key, "button", label, group="play"))
    if may("Seek") and _seek_unit(p) and st["duration"]:
        out.append(control("seek", "slider", "Place", min(st["position"] or 0, st["duration"]), min=0, max=st["duration"], step=1, unit="s", group="play"))
    if s := _svc(p, AVT, "SetPlayMode"):
        modes, mode = (s["vars"].get("CurrentPlayMode") or {}).get("allowed") or [], (got.get("GetTransportSettings") or {}).get("PlayMode", "")
        if mode in modes and len(modes) > 1:
            out.append(control("play_mode", "choice", "Play order", mode, options=[[m, PLAY_MODES.get(m) or _clean(m, 30).replace("_", " ").capitalize()] for m in modes[:20]], group="play"))
    if _svc(p, AVT, "SetAVTransportURI") and _svc(p, AVT, "Play"):
        kinds = [k for k in WORDS if not p["sink"] or _takes(p, k)]
        if kinds:
            out.append(control("show", "media", "Show here", group="play", accept=",".join(k + "/*" for k in kinds)))
    if (s := _svc(p, RC, "SetVolume")) and (v := _int((got.get("GetVolume") or {}).get("CurrentVolume"))) is not None:
        lo, hi, step = _range(s, "Volume")
        out.append(control("volume", "slider", "Volume", v, min=lo, max=hi, step=step, group="sound"))
    if _svc(p, RC, "SetMute") and (v := _yes((got.get("GetMute") or {}).get("CurrentMute"))) is not None:
        out.append(control("mute", "toggle", "Mute", v, group="sound"))
    for key, var in PICTURE:
        if (s := _svc(p, RC, "Set" + var)) and (v := _int((got.get("Get" + var) or {}).get("Current" + var))) is not None:
            lo, hi, step = _range(s, var)
            out.append(control(key, "slider", key.replace("_", " ").capitalize().replace("Color", "Colour"), v, min=lo, max=hi, step=step, group="picture"))
    return out


def _takes(p: dict, kind: str) -> bool:
    return any(m.startswith(kind + "/") or m in ("*", "*/*") for m in p["sink"])


def _detail(p: dict, st: dict) -> str:
    who = " · ".join(x for x in (st["title"], st["artist"]) if x)
    at = f" ({_clock(st['position'] or 0)} of {_clock(st['duration'])})" if st["duration"] else ""
    word = {"PLAYING": "Playing", "PAUSED_PLAYBACK": "Paused", "TRANSITIONING": "Loading", "RECORDING": "Recording", "PAUSED_RECORDING": "Recording paused"}.get(st["play"])
    if word:
        return f"{word}: {who}{at}" if who else word + at
    if AVT not in p["svc"]:
        return "Ready. It offers sound control only."
    return f"Stopped: {who}" if st["play"] == "STOPPED" and who else "Ready. Nothing is playing on it over the network."


async def _whole(d: dict, net) -> dict:
    p = await _locate(d, net)
    try:
        got = await _read(net, p)
    except (httpx.HTTPError, OSError, asyncio.TimeoutError):
        _seen.pop(p["key"], None)                        # it may have moved to another port: look anew next time
        raise
    st = _state(got)
    return {"online": True, "detail": _detail(p, st), "controls": _controls(p, got, st), "state": {**{k: v for k, v in st.items() if v not in (None, "")}, "name": p["name"], "model": p["model"], "location": p["location"]}}


async def status(d: dict, net) -> dict:
    try:
        return await _whole(d, net)
    except Trouble as e:
        if not hasattr(e, "alive"):
            raise
        return {"online": e.alive, "detail": str(e), "controls": []}


async def media_controls(d: dict, net) -> list[dict]:
    """For another driver whose device also has a renderer: its controls, or [] when it has none or does not answer. Keys: play, pause, stop, next, previous, seek, play_mode, show, volume, mute, brightness …"""
    try:
        return (await _whole(d, net))["controls"]
    except (Trouble, OSError, asyncio.TimeoutError, httpx.HTTPError):
        return []


async def find(ip: str, net) -> dict | None:
    """sure 0.5: a driver made for this very brand goes first."""
    ip = await net.ip({"host": ip})
    p, _ = await _look({}, ip, net, True)
    return {"kind": "dlna", "name": p["name"] or p["model"] or "Media player", "model": p["model"], "host": ip, "port": urlsplit(p["location"]).port, "location": p["location"], "sure": 0.5} if p else None


async def order(d: dict, key: str, value, net) -> dict:
    return await media_order(d, key, value, net)


async def media_order(d: dict, key: str, value, net) -> dict:
    """One press. Raises devdrive.Trouble with words for the owner when the device says no."""
    for again in (True, False):
        p = await _locate(d, net, fresh=True)
        try:
            return await _do(p, key, value, net)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            _seen.pop(p["key"], None)
            if not again:
                raise
    raise AssertionError


async def _until(ask, good, limit: float):
    """Ask again and again until the answer is good or the time is up. (is it good, the last answer)"""
    end, got = time.monotonic() + limit, {}
    while True:
        got = await _try(ask()) or got
        if got and good(got):
            return True, got
        if time.monotonic() + POLL_S >= end:
            return False, got
        await asyncio.sleep(POLL_S)


def _number(value, lo: int, hi: int, step: int, what: str) -> int:
    n = None if isinstance(value, bool) else _int(value)
    if n is None or not lo <= n <= hi:
        raise Trouble(f"{what} goes from {lo} to {hi} on this device. Choose a number in between.")
    return min(hi, lo + round((n - lo) / step) * step)


async def _do(p: dict, key: str, value, net) -> dict:
    def ask(name, action, args=None):
        return lambda: _ask(net, p, name, action, args)
    def send(name, action, args=None):
        if not _svc(p, name, action):
            raise Trouble(NOT_HERE)
        return _soap(net, p["svc"][name], action, args or {}, SEND_S)
    slide = {"volume": "Volume", **dict(PICTURE)}
    if key in slide:
        var, more = slide[key], {"Channel": "Master"} if key == "volume" else {}
        if not _svc(p, RC, "Set" + var):
            raise Trouble(NOT_HERE)
        n = _number(value, *_range(p["svc"][RC], var), key.replace("_", " ").capitalize().replace("Color", "Colour"))
        await send(RC, "Set" + var, {**more, "Desired" + var: n})
        ok, got = await _until(ask(RC, "Get" + var, more), lambda g: _int(g.get("Current" + var)) == n, SETTLE_S)
        now = _int(got.get("Current" + var))
        return {"ok": True} if ok else dict(UNSURE) if now is None else {"ok": False, "error": f"The device took the order but stays at {now}. " + (
            "Its sound may be set somewhere else, for example at a soundbar." if key == "volume" else "It may not allow this in its present picture mode.")}
    if key == "mute":
        want = _yes(value)
        if not _svc(p, RC, "SetMute"):
            raise Trouble(NOT_HERE)
        if want is None:
            was = _yes((await _try(_ask(net, p, RC, "GetMute", {"Channel": "Master"}))).get("CurrentMute"))
            if was is None or value is not None:
                raise Trouble("Say whether mute should be on or off.")
            want = not was
        await send(RC, "SetMute", {"Channel": "Master", "DesiredMute": int(want)})
        ok, got = await _until(ask(RC, "GetMute", {"Channel": "Master"}), lambda g: _yes(g.get("CurrentMute")) == want, SETTLE_S)
        return {"ok": True} if ok else dict(UNSURE) if _yes(got.get("CurrentMute")) is None else {"ok": False, "error": f"The device took the order but says it is still {'loud' if want else 'muted'}."}
    if key in ("play", "pause", "stop"):
        await send(AVT, key.capitalize(), {"Speed": 1} if key == "play" else {})
        want = {"play": ("PLAYING",), "pause": ("PAUSED_PLAYBACK",), "stop": ("STOPPED", "NO_MEDIA_PRESENT")}[key]
        ok, got = await _until(ask(AVT, "GetTransportInfo"), lambda g: g.get("CurrentTransportState") in want, START_S if key == "play" else SETTLE_S)
        st = got.get("CurrentTransportState", "")
        return {"ok": True} if ok else {"ok": True, "sure": False, "say": "The device accepted it and is still loading."} if st == "TRANSITIONING" else dict(UNSURE) if not st else {
            "ok": False, "error": f"The device took the order but did not {key}."}
    if key in ("next", "previous"):
        place = ask(AVT, "GetPositionInfo")
        def track(g):
            return g.get("Track"), g.get("TrackURI")
        was = track(await _try(place()))
        await send(AVT, key.capitalize())
        ok, _ = await _until(place, lambda g: track(g) != was, SETTLE_S) if was != (None, None) else (False, {})
        return {"ok": True} if ok else dict(UNSURE)
    if key == "seek":
        unit = _seek_unit(p)
        if not unit:
            raise Trouble(NOT_HERE)
        place = ask(AVT, "GetPositionInfo")
        was = await _try(place())
        end = _secs(was.get("TrackDuration"))
        n = _secs(value) if isinstance(value, str) and ":" in value else None if isinstance(value, bool) else _int(value)
        if n is None or n < 0 or (end and n > end):
            raise Trouble("Choose a place between the beginning and the end" + (f" ({_clock(end)})." if end else "."))
        await send(AVT, "Seek", {"Unit": unit, "Target": f"{n // 3600:02d}:{n // 60 % 60:02d}:{n % 60:02d}"})
        ok, got = await _until(place, lambda g: abs((_secs(g.get("RelTime")) if _secs(g.get("RelTime")) is not None else -999) - n) <= 10, SETTLE_S)      # films jump to the nearest full picture
        now = _secs(got.get("RelTime"))
        return {"ok": True} if ok else dict(UNSURE) if now is None else {"ok": False, "error": f"The device took the order but is at {_clock(now)}."}
    if key == "play_mode":
        modes = ((p["svc"].get(AVT) or {"vars": {}})["vars"].get("CurrentPlayMode") or {}).get("allowed") or []
        if value not in modes:
            raise Trouble("This device does not offer this play order." if modes else NOT_HERE)
        await send(AVT, "SetPlayMode", {"NewPlayMode": value})
        ok, got = await _until(ask(AVT, "GetTransportSettings"), lambda g: g.get("PlayMode") == value, SETTLE_S)
        return {"ok": True} if ok else dict(UNSURE) if not got.get("PlayMode") else {"ok": False, "error": "The device took the order but kept its play order."}
    if key == "show":
        return await _show(p, value, net)
    raise Trouble(NOT_HERE)


# ── showing something ─────────────────────────────────────────────
def _address(url: str, ip: str) -> str:
    """An address the device can fetch. BUCS itself never opens it."""
    url = str(url).strip()
    try:
        u = urlsplit(url)
        host, _ = u.hostname or "", u.port
    except ValueError:
        host, u = "", urlsplit("")
    if u.scheme.lower() not in ("http", "https") or not host or len(url) > 2000 or re.search(r"[\x00-\x1f\x7f]", url):
        raise Trouble("Give the full address of a picture, film or sound file. It begins with http:// or https://.")
    if u.username or u.password:
        raise Trouble("This address has a name or password in it. The device would pass it on openly, so BUCS does not send it.")
    if host.rstrip(".").lower() == "localhost" or host.startswith("127.") and not ip.startswith("127.") or host in ("::1", "0.0.0.0", "::"):
        raise Trouble("This address means this PC only, so the device can't open it. Choose the file itself instead.")
    return quote(url, safe="%/:=&?~#+!$,;'@()*[]")


def _mime(name: str, said: str = "") -> str:
    said = str(said or "").split(";")[0].strip().lower()
    return said if re.fullmatch(r"(image|video|audio)/[a-z0-9.+-]{1,60}", said) else MIME.get(name.rsplit(".", 1)[-1].lower(), "") if "." in name else ""


def _didl(url: str, mime: str, title: str, features: str, size: int | None) -> str:
    """What it is, for the device: one item, id 0, parent -1, as https://raw.githubusercontent.com/StevenLooman/async_upnp_client/development/async_upnp_client/profiles/dlna.py sends it."""
    q = {'"': "&quot;"}
    return ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">'
            f'<item id="0" parentID="-1" restricted="false"><dc:title>{escape(title)}</dc:title><upnp:class>{UPNP_CLASS[mime.split("/")[0]]}</upnp:class>'
            f'<res protocolInfo="http-get:*:{escape(mime, q)}:{escape(features, q)}"' + (f' size="{size}"' if size else "") + f'>{escape(url)}</res></item></DIDL-Lite>')


async def _parcel(p: dict, value, net) -> tuple[str, str, str, str, int | None]:
    """(address, kind of file, title, features, size) of what the owner chose. A file goes onto the shelf for this device only."""
    v = {"url": value} if isinstance(value, str) else value if isinstance(value, dict) else {}
    if v.get("url"):
        url = _address(v["url"], p["ip"])
        name = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
        return url, _mime(name, v.get("mime")), _clean(v.get("name") or name) or "BUCS", "*", None
    wrong = Trouble("BUCS sends only pictures, films and sound files to a screen. Choose a file such as JPG, PNG, MP4 or MP3.")
    if v.get("path"):
        try:
            f = await asyncio.to_thread(lambda: Path(str(v["path"])).resolve(strict=True))
            size = (await asyncio.to_thread(f.stat)).st_size if await asyncio.to_thread(f.is_file) else -1
        except (OSError, ValueError, RuntimeError):
            size = -1
        if size < 0:
            raise Trouble("BUCS can't find this file any more. Choose it again.")
        data, mime, name = f, _mime(f.name), _clean(v.get("name") or f.name)      # by the file's own name, not by what somebody calls it
        ending = f.suffix
    elif isinstance(v.get("data"), (bytes, bytearray)):
        data, name = bytes(v["data"]), _clean(v.get("name"))
        size, mime, ending = len(data), _mime(name, v.get("mime")), Path(name).suffix
    else:
        raise Trouble("Choose what the device should show: a file, or the address of a picture, film or sound.")
    if not mime:
        raise wrong
    if not size:
        raise Trouble("This file is empty. Choose another one.")
    if p["sink"] and not _takes(p, mime.split("/")[0]):
        raise Trouble(f"This device does not take {WORDS[mime.split('/')[0]]}. It says that it plays {' and '.join(w for k, w in WORDS.items() if _takes(p, k)) or 'none of the kinds BUCS sends'}.")
    url = await net.shelf.put(data, mime, p["ip"], name="x" + (ending if MIME.get(ending[1:].lower()) == mime else ""))
    return url, mime, name or "BUCS", dlna_features(mime), size


async def _show(p: dict, value, net) -> dict:
    if not _svc(p, AVT, "SetAVTransportURI") or not _svc(p, AVT, "Play"):
        raise Trouble(NOT_HERE)
    s = p["svc"][AVT]
    def ask(action):
        return _try(_soap(net, s, action, {}))
    url, mime, title, features, size = await _parcel(p, value, net)
    old, was = (await ask("GetMediaInfo")).get("CurrentURI", ""), (await ask("GetTransportInfo")).get("CurrentTransportState", "")
    meta = _didl(url, mime, title, features, size) if mime else ""      # AVT 2.4.1: empty is allowed
    for go in range(3):
        try:
            await _soap(net, s, "SetAVTransportURI", {"CurrentURI": url, "CurrentURIMetaData": meta}, SEND_S)
            break
        except Fault as e:
            if go == 2:
                raise
            if e.code in (701, 705, 715) and _svc(p, AVT, "Stop"):      # some want the old one stopped first
                await ask("Stop")
            elif meta and e.code in (402, 501, 600, 714):               # some stumble over the description of the item
                meta = ""
            else:
                raise
    async def on(proof: bool = False) -> bool:
        """Does the device play the new one? The old one may still be running. proof: only if it names the new address. A file it never came for can't be on the screen."""
        if size and net.shelf.taken(url) == 0:
            return False
        if (await ask("GetTransportInfo")).get("CurrentTransportState") not in (("PLAYING",) if proof or mime[:5] != "image" else ("PLAYING", "PAUSED_PLAYBACK")):
            return False
        now = (await ask("GetMediaInfo")).get("CurrentURI", "")
        return unquote(now) == unquote(url) or not proof and (now in ("", "NOT_IMPLEMENTED") or now != old)
    started, end = False, time.monotonic() + READY_S
    while _svc(p, AVT, "GetCurrentTransportActions"):    # not every device is ready for Play at once, and some start by themselves
        started = old != url and await on(True)
        acts = (await ask("GetCurrentTransportActions")).get("Actions", "").lower()
        if started or not acts.strip() or "play" in re.split(r"[,\s]+", acts) or time.monotonic() + POLL_S >= end:
            break
        await asyncio.sleep(POLL_S)
    if not started:
        for go in range(4):
            try:
                await _soap(net, s, "Play", {"Speed": 1}, SEND_S)
                break
            except Fault as e:
                if e.code != 701:
                    raise
                if go == 3:
                    if await on():
                        break
                    raise Trouble("The device took the order but did not start it. Press stop, then try again.") from None
                await asyncio.sleep(POLL_S * 2)          # still loading, or already running
                if await on(True):
                    break
    end, info = time.monotonic() + START_S, {}
    while True:
        if await on():
            if size is None and was in ("PLAYING", "TRANSITIONING") and not await on(True):      # it was playing before and does not name what it plays: that may still be the old one
                return {"ok": True, "sure": False, "say": "The device accepted it and is playing, but does not say what."}
            return {"ok": True, "say": "The device says it is showing it now." if mime[:5] != "audio" else "The device says it is playing it now."}
        info = await ask("GetTransportInfo") or info
        if info.get("CurrentTransportStatus") == "ERROR_OCCURRED" and info.get("CurrentTransportState") in ("STOPPED", "NO_MEDIA_PRESENT") or time.monotonic() + POLL_S >= end:
            break
        await asyncio.sleep(POLL_S)
    taken, st = net.shelf.taken(url) if size else None, info.get("CurrentTransportState", "")
    if taken == 0:
        return {"ok": False, "error": "The device took the order but never fetched the file from this PC. The firewall of this PC may block it: allow Python in private networks, then try again."}
    if info.get("CurrentTransportStatus") == "ERROR_OCCURRED":
        return {"ok": False, "error": "The device could not play it. Check the address and try a JPEG picture, an MP4 film or an MP3."}
    if st == "TRANSITIONING":
        return {"ok": True, "sure": False, "say": "The device accepted it and is still loading."}
    if not st:
        return dict(UNSURE)
    if size and taken and taken >= size:
        return {"ok": True, "sure": False, "say": "The device fetched the whole file but does not say that it is playing. A very short one may be over already."}
    return {"ok": False, "error": "The device took it but did not start it. It may not know this kind of file. Try a JPEG picture, an MP4 film or an MP3."}
