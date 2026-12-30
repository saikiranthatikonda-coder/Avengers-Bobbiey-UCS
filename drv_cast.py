"""GOOGLE CAST (v10.9): Chromecast, Google TV, televisions with "Chromecast built-in", Nest speakers and displays, and speaker groups. No pairing: whoever is in the same network may control them.

One TLS connection to port 8009 per question or order, closed afterwards. On it run small envelopes (CastMessage, a protobuf of seven fields, written by hand here) with JSON inside:
  CONNECT first, PING and PONG in between, then the receiver (volume, mute, which app, start and stop an app) and the running app's player (play, pause, stop, position, next, speed, subtitles).
What is offered comes from the device's own answers: its volume type, its capabilities (a speaker has no screen), the namespaces of the running app and the player's supportedMediaCommands.
Pictures, films and sound go through Google's own player on the device (Default Media Receiver). The device fetches the file itself: a file from this PC comes from net.shelf.

Limits: the protocol has no "power off" and no input change (starting something may wake a television and switch it to the Cast input by itself, through HDMI-CEC).
It shows only what runs over Cast: a film in a Google TV app or from an aerial is not reported. Apps without the common player (Netflix for example) can only be seen and closed.
Some devices leave Google's player by themselves after a while, so a picture need not stay up for ever.
The certificate is the device's own and may change, so it is not pinned: Cast itself has no secret that could be stolen here.

Own code. Facts from the Chromium/Open Screen sources (BSD), PyChromecast (MIT) and developers.google.com/cast; the addresses stand beside the numbers."""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import mimetypes
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

import devdrive
from devdrive import Trouble, control

# https://raw.githubusercontent.com/chromium/openscreen/main/cast/common/channel/message_util.h
NS = "urn:x-cast:com.google.cast."
CONNECTION, HEARTBEAT, RECEIVER, MEDIA, DISCOVERY = NS + "tp.connection", NS + "tp.heartbeat", NS + "receiver", NS + "media", NS + "receiver.discovery"
ME, DEVICE = "sender-0", "receiver-0"
PORT = 8009                    # https://raw.githubusercontent.com/home-assistant-libs/pychromecast/master/pychromecast/socket_client.py ; a speaker group has another port
EUREKA = (("http", 8008), ("https", 8443))      # https://raw.githubusercontent.com/home-assistant-libs/pychromecast/master/pychromecast/dial.py
MAX_BODY = 65536               # https://raw.githubusercontent.com/chromium/openscreen/main/cast/common/channel/message_framer.cc
PLAYER, BACKDROP = "CC1AD845", "E8C28D3C"       # https://raw.githubusercontent.com/home-assistant-libs/pychromecast/master/pychromecast/config.py
APPS = {"233637DE": "YouTube"}                  # same file. Offered only when the device says APP_AVAILABLE
VIDEO_OUT, AUDIO_OUT, GROUP = 1, 4, 32          # https://raw.githubusercontent.com/home-assistant-libs/pychromecast/master/pychromecast/const.py (CastCapability)
# https://developers.google.com/cast/docs/media/messages (supportedMediaCommands)
CAN_PAUSE, CAN_SEEK, CAN_NEXT, CAN_PREV, CAN_REPEAT_ALL, CAN_REPEAT_ONE, CAN_TRACKS, CAN_SPEED = 1, 2, 64, 128, 1024, 2048, 4096, 8192
REPEATS = {"REPEAT_OFF": "Off", "REPEAT_ALL": "Everything", "REPEAT_SINGLE": "This one"}      # https://developers.google.com/cast/docs/reference/web_receiver/cast.framework.messages#.RepeatMode
SPEEDS = (0.5, 0.75, 1, 1.25, 1.5, 2)
ALIVE = ("PLAYING", "BUFFERING", "PAUSED")

CONNECT_S, ANSWER_S, EXTRA_S, EUREKA_S = 3.0, 3.0, 1.2, 1.0      # together below the 12 seconds of devdrive.status
CONFIRM_S, LAUNCH_S, LOAD_S = 4.0, 16.0, 16.0                    # together below the 45 seconds of devdrive.order
PING_S, DEAD_S = 5.0, 15.0     # PyChromecast asks every 10 seconds and gives up after 20: https://raw.githubusercontent.com/home-assistant-libs/pychromecast/master/pychromecast/controllers/heartbeat.py

# What the device can show: https://developers.google.com/cast/docs/media . Own table first, because Windows lets any program change its list of file types.
MIMES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp", "apng": "image/apng",
         "mp4": "video/mp4", "m4v": "video/mp4", "webm": "video/webm", "ts": "video/mp2t", "ogv": "video/ogg", "mkv": "video/x-matroska", "mov": "video/quicktime",
         "m3u8": "application/x-mpegurl", "mpd": "application/dash+xml",
         "mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac", "flac": "audio/flac", "wav": "audio/wav", "ogg": "audio/ogg", "oga": "audio/ogg", "opus": "audio/ogg", "weba": "audio/webm"}
PICTURES = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp", "image/apng"}
STREAMS = {"application/x-mpegurl", "application/vnd.apple.mpegurl", "application/dash+xml"}

KINDS = {"cast": {"label": "Chromecast, Google TV or Nest", "control": True, "icon": "tv", "pair": None,
                  "note": "Also televisions with Chromecast built-in, Nest speakers and speaker groups. No code needed: it only has to be switched on and in the same network.",
                  "fields": [{"key": "host", "label": "IP / hostname", "type": "text", "required": True},
                             {"key": "port", "label": "Port (8009, only a speaker group has another)", "type": "number"}]}}


# ── the envelope ──────────────────────────────────────────────────
# Field numbers: https://raw.githubusercontent.com/chromium/openscreen/main/cast/common/channel/proto/cast_channel.proto
# 1 protocol_version, 2 source_id, 3 destination_id, 4 namespace, 5 payload_type (0 = text), 6 payload_utf8, 7 payload_binary
def _varint(n: int) -> bytes:
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    return bytes([*out, n])


def pack(ns: str, body: dict, to: str = DEVICE, src: str = ME) -> bytes:
    msg = b"\x08\x00"
    for no, text in ((2, src), (3, to), (4, ns), (5, None), (6, json.dumps(body, ensure_ascii=False))):
        raw = b"" if text is None else text.encode()
        msg += b"\x28\x00" if text is None else bytes([no << 3 | 2]) + _varint(len(raw)) + raw
    if len(msg) > MAX_BODY:
        raise Trouble("This is too long for the device.")
    return len(msg).to_bytes(4, "big") + msg


def unpack(msg: bytes) -> tuple[str, str, dict]:
    """→ (from, namespace, body). ValueError when it is no such envelope."""
    f, i = {}, 0

    def varint() -> int:
        nonlocal i
        n = shift = 0
        while True:
            if i >= len(msg) or shift > 63:
                raise ValueError("cut number")
            b = msg[i]
            i, n, shift = i + 1, n | (b & 127) << shift, shift + 7
            if b < 128:
                return n
    while i < len(msg):
        tag = varint()
        no, wire = tag >> 3, tag & 7
        if wire == 0:
            val = varint()
        elif wire in (1, 2, 5):
            size = {1: 8, 5: 4}.get(wire) or varint()
            if i + size > len(msg):
                raise ValueError("cut field")
            val, i = msg[i:i + size], i + size
        else:
            raise ValueError("unknown field")
        f[no] = val
    if not isinstance(f.get(2), bytes) or not isinstance(f.get(4), bytes):
        raise ValueError("no envelope")
    src, ns = f[2].decode(), f[4].decode()
    if f.get(5, 0) != 0:                     # binary payload: only the device's proof of being genuine comes like that, and nobody asked for it
        return src, ns, {}
    raw = f.get(6) or f.get(7) or b"{}"      # Open Screen's GetPayload: some devices fill the other field
    body = json.loads(raw) if isinstance(raw, bytes) else {}
    return src, ns, body if isinstance(body, dict) else {}


# ── one connection ────────────────────────────────────────────────
class Link:
    """One conversation. Everything that arrives is kept: `status` is the newest word of the device, `media` that of the running app's player."""

    def __init__(self, r: asyncio.StreamReader, w: asyncio.StreamWriter, name: str) -> None:
        self.r, self.w, self.name = r, w, name
        self.n, self.size, self.heard = 0, None, time.monotonic()
        self.status: dict | None = None
        self.media: dict[str, dict | None] = {}
        self.open: set[str] = set()

    async def send(self, ns: str, body: dict, to: str = DEVICE) -> None:
        self.w.write(pack(ns, body, to))
        try:
            await asyncio.wait_for(self.w.drain(), ANSWER_S)
        except ConnectionError as e:
            raise Trouble(f"{self.name} ended the connection in the middle. Try again in a moment.") from e

    async def connect(self, to: str = DEVICE) -> None:
        if to not in self.open:
            self.open.add(to)
            # connType 0 = a normal connection: https://raw.githubusercontent.com/chromium/openscreen/main/cast/common/channel/virtual_connection.h
            await self.send(CONNECTION, {"type": "CONNECT", "origin": {}, "userAgent": "BUCS", "connType": 0}, to)

    async def request(self, ns: str, body: dict, to: str = DEVICE) -> int:
        await self.connect(to)
        self.n += 1
        await self.send(ns, {**body, "requestId": self.n}, to)
        return self.n

    async def next(self, until: float) -> tuple[str, str, dict] | None:
        """The next message, or None when the time is over. Answers the device's PING, and asks PING itself when it is quiet for long."""
        while (left := until - time.monotonic()) > 0:
            try:
                async with devdrive.limit(min(left, PING_S)):
                    if self.size is None:
                        self.size = int.from_bytes(await self.r.readexactly(4), "big")
                        if not 0 < self.size <= MAX_BODY:
                            raise Trouble(f"{self.name} does not speak Google Cast at this address.")
                    raw = await self.r.readexactly(self.size)
            except asyncio.TimeoutError:
                if time.monotonic() - self.heard > DEAD_S:
                    raise
                if until - time.monotonic() > 0:
                    await self.send(HEARTBEAT, {"type": "PING"})
                continue
            except (asyncio.IncompleteReadError, OSError) as e:
                raise Trouble(f"{self.name} ended the connection in the middle. Try again in a moment.") from e
            self.size, self.heard = None, time.monotonic()
            try:
                src, ns, body = unpack(raw)
            except (ValueError, RecursionError) as e:
                raise Trouble(f"{self.name} does not speak Google Cast at this address.") from e
            kind = body.get("type")
            if ns == HEARTBEAT:
                if kind == "PING":
                    await self.send(HEARTBEAT, {"type": "PONG"}, src)
                continue
            if ns == CONNECTION and kind == "CLOSE":
                self.open.discard(src)
                self.media.pop(src, None)
                if src == DEVICE:
                    raise Trouble(f"{self.name} ended the connection. Try again in a moment.")
            if ns == RECEIVER and kind == "RECEIVER_STATUS" and isinstance(body.get("status"), dict):
                self.status = body["status"]
            if ns == MEDIA and kind == "MEDIA_STATUS" and isinstance(body.get("status"), list):
                self._player(src, body["status"])
            return src, ns, body
        return None

    def _player(self, src: str, status: list) -> None:
        new, old = next((s for s in status if isinstance(s, dict)), None), self.media.get(src)
        if new and old and old.get("mediaSessionId") == new.get("mediaSessionId"):
            new = {**{k: v for k, v in old.items() if k not in ("idleReason", "extendedStatus")}, **new}      # `media` comes only when it changed
        self.media[src] = new

    async def ask(self, ns: str, body: dict, to: str = DEVICE, secs: float | None = None) -> dict | None:
        """One question, its own answer, or None when none came."""
        no, until = await self.request(ns, body, to), time.monotonic() + (ANSWER_S if secs is None else secs)
        while (m := await self.next(until)) and not (m[2].get("requestId") == no and m[1] == ns):
            if to != DEVICE and to not in self.open:
                raise Trouble(f"The app on {self.name} closed in the meantime.")
        return m[2] if m else None

    async def settle(self, good, again, secs: float | None = None) -> bool:
        """Waits until the device itself reports it. Some send the news by themselves, others only when asked."""
        until = time.monotonic() + (CONFIRM_S if secs is None else secs)
        while not good():
            if time.monotonic() >= until:
                return False
            if not await self.next(min(until, time.monotonic() + 0.7)) and time.monotonic() < until:
                await again()
        return True

    async def close(self) -> None:
        # Only the platform gets a CLOSE. The app does not: some apps end when the last sender says goodbye, and looking at a film must not stop it.
        with contextlib.suppress(Exception):
            self.w.write(pack(CONNECTION, {"type": "CLOSE"}))
        self.w.close()
        try:
            await asyncio.wait_for(self.w.wait_closed(), 0.5)
        except Exception:      # noqa: BLE001 - it is over either way
            self.w.transport.abort()


@contextlib.asynccontextmanager
async def _link(d: dict, net, secs: float | None = None):
    ip = await net.ip(d)
    try:
        port = int(d.get("port") or PORT)
    except (TypeError, ValueError):
        port = 0
    if not 0 < port < 65536:
        raise Trouble("This port can't be right. Leave it empty under EDIT.")
    link = Link(*await net.tcp(ip, port, net.tls_own_cert(), secs or CONNECT_S), d.get("name") or "The device")
    link.ip, link.port = ip, port
    try:
        yield link
    finally:
        await link.close()


# ── what is there ─────────────────────────────────────────────────
def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf") else None


def _text(v, most: int = 80) -> str:
    return " ".join(v.split())[:most] if isinstance(v, str) else ""


def _app(status: dict) -> dict | None:
    """The app that was started over Cast, or None: the idle picture is no app."""
    a = next((x for x in status.get("applications") or [] if isinstance(x, dict)), None) if isinstance(status.get("applications"), list) else None
    return a if a and a.get("isIdleScreen") is not True and a.get("appId") != BACKDROP else None


def _has_player(app: dict | None) -> bool:
    return bool(app and isinstance(app.get("transportId"), str) and app["transportId"]
                and any(isinstance(n, dict) and n.get("name") == MEDIA for n in app.get("namespaces") or []))


async def _eureka(ip: str, net) -> dict:
    for scheme, port in EUREKA:
        with contextlib.suppress(Exception):      # many devices have only one of the two, some have neither
            r = await asyncio.wait_for(net.http("GET", f"{scheme}://{f'[{ip}]' if ':' in ip else ip}:{port}/setup/eureka_info?params=name,device_info", timeout=EUREKA_S, verify=False), EUREKA_S + 0.3)
            j = r.json() if r.status_code == 200 and len(r.content) < 200_000 else None
            if isinstance(j, dict):
                return j
    return {}


async def _about(link: Link, net, info: dict | None) -> dict:
    """→ {"name", "model", "screen", "sound"}: True or False as the device says it, None when it does not say."""
    info = info or {}
    caps = info.get("deviceCapabilities")
    out = {"name": _text(info.get("friendlyName")), "model": _text(info.get("deviceModel"), 60), "screen": None, "sound": None}
    if isinstance(caps, int) and not isinstance(caps, bool) and caps > 0:
        return {**out, "screen": bool(caps & VIDEO_OUT) and not caps & GROUP, "sound": bool(caps & AUDIO_OUT)}
    if link.port != PORT:                         # only groups live on other ports, and only speakers form groups (dial.py, get_cast_type)
        return {**out, "screen": False, "sound": True}
    j = await _eureka(link.ip, net)
    i = j.get("device_info") if isinstance(j.get("device_info"), dict) else {}
    c = i.get("capabilities") if isinstance(i.get("capabilities"), dict) else {}
    shown = c.get("display_supported")
    return {"name": out["name"] or _text(j.get("name") or i.get("name")), "model": out["model"] or _text(i.get("model_name"), 60),
            "screen": shown if isinstance(shown, bool) else None, "sound": True if isinstance(shown, bool) else None}


async def _look(link: Link, net, full: bool = True, player: bool = True, secs: float | None = None) -> dict:
    """Asks once and collects. `full` also asks what the device is and which apps it can run, `player` what the running app plays."""
    await link.request(RECEIVER, {"type": "GET_STATUS"})
    want = {}
    if full:
        want = {await link.request(DISCOVERY, {"type": "GET_DEVICE_INFO"}): "info", await link.request(RECEIVER, {"type": "GET_APP_AVAILABILITY", "appId": [PLAYER, *APPS]}): "apps"}
    got, until = {}, time.monotonic() + (secs or ANSWER_S)
    while (link.status is None or want) and (m := await link.next(until)):
        if (k := want.pop(m[2].get("requestId"), None)):
            got[k] = m[2]
        if link.status is not None:
            until = min(until, time.monotonic() + EXTRA_S)
    if link.status is None:
        raise Trouble(f"{link.name} took the connection but does not answer. Unplug it for ten seconds and plug it in again.")
    avail = got.get("apps", {}).get("availability")
    look = {"full": full, "avail": avail if isinstance(avail, dict) else {}, "about": await _about(link, net, got.get("info")) if full else {}, "to": None}
    if player and _has_player(app := _app(link.status)):
        look["to"] = app["transportId"]
        with contextlib.suppress(Trouble):        # the app may close in this very moment
            await link.ask(MEDIA, {"type": "GET_STATUS"}, look["to"], EXTRA_S + 0.6)
    return look


def _player(link: Link, look: dict) -> dict | None:
    p = link.media.get(look["to"]) if look["to"] else None
    return p if p and p.get("playerState") in ALIVE and _num(p.get("mediaSessionId")) is not None else None


def _info(p: dict) -> dict:
    m = p.get("media")
    if not isinstance(m, dict):
        x = p.get("extendedStatus")
        m = x.get("media") if isinstance(x, dict) else None
    return m if isinstance(m, dict) else {}


def _meta(p: dict) -> dict:
    m = _info(p).get("metadata")
    return m if isinstance(m, dict) else {}


def _still(p: dict) -> bool:
    return _meta(p).get("metadataType") == 4 or str(_info(p).get("contentType") or "").startswith("image/")


def _clock(s: float) -> str:
    s = int(max(0, s))
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def _length(p: dict) -> float | None:
    n = _num(_info(p).get("duration"))
    return n if n and n > 0 and _info(p).get("streamType") != "LIVE" else None


def _tracks(p: dict) -> list[list]:
    t = _info(p).get("tracks")
    return [[str(x["trackId"]), _text(x.get("name")) or _text(x.get("language")) or f"Track {x['trackId']}"] for x in (t if isinstance(t, list) else [])
            if isinstance(x, dict) and x.get("type") == "TEXT" and isinstance(x.get("trackId"), int)][:40]


def _track_on(p: dict) -> str:
    on, ids = p.get("activeTrackIds"), [k for k, _ in _tracks(p)]
    return next((str(x) for x in (on if isinstance(on, list) else []) if str(x) in ids), "")


def _volume(link: Link) -> dict:
    v = link.status.get("volume")
    return v if isinstance(v, dict) else {}


def _controls(link: Link, look: dict) -> list[dict]:
    out, v, p, app, a = [], _volume(link), _player(link, look), _app(link.status), look["about"]
    if v.get("controlType") != "fixed":           # https://developers.google.com/cast/docs/reference/web_sender/chrome.cast (VolumeControlType)
        if (lv := _num(v.get("level"))) is not None:
            out.append(control("volume", "slider", "Volume", round(min(max(lv, 0), 1) * 100), min=0, max=100, group="sound"))
        if isinstance(v.get("muted"), bool):
            out.append(control("mute", "toggle", "Mute", v["muted"], group="sound"))
    if p:
        bits = p.get("supportedMediaCommands")
        bits = bits if isinstance(bits, int) else 0
        if bits & CAN_PAUSE and not _still(p):
            out += [control("play", "button", "Play", group="play"), control("pause", "button", "Pause", group="play")]
        out.append(control("stop", "button", "Take the picture off" if _still(p) else "Stop", group="play"))
        if bits & CAN_PREV:
            out.append(control("previous", "button", "Previous", group="play"))
        if bits & CAN_NEXT:
            out.append(control("next", "button", "Next", group="play"))
        if bits & CAN_SEEK and (n := _length(p)):
            out.append(control("seek", "slider", "Position", int(min(max(_num(p.get("currentTime")) or 0, 0), n)), min=0, max=int(n), unit="s", group="play"))
        if bits & CAN_SPEED and not _still(p) and _info(p).get("streamType") != "LIVE":
            rate = _num(p.get("playbackRate"))
            out.append(control("speed", "choice", "Speed", f"{rate if rate is not None else 1:g}", options=[[f"{x:g}", f"{x:g} x"] for x in SPEEDS], group="play"))
        if bits & CAN_TRACKS and (t := _tracks(p)):
            out.append(control("subtitles", "choice", "Subtitles", _track_on(p), options=[["", "Off"], *t], group="play"))
        modes = [m for m, bit in (("REPEAT_ALL", CAN_REPEAT_ALL), ("REPEAT_SINGLE", CAN_REPEAT_ONE)) if bits & bit]
        if modes and p.get("repeatMode"):
            out.append(control("repeat", "choice", "Repeat", p["repeatMode"], options=[[m, REPEATS[m]] for m in ("REPEAT_OFF", *modes)], group="play"))
    if app and app.get("sessionId"):
        out.append(control("quit", "button", f"Close {_text(app.get('displayName'), 40) or 'the app'}", group="play"))
    if (a.get("screen") or a.get("sound")) and look["avail"].get(PLAYER) != "APP_UNAVAILABLE":
        out.append(control("show", "media", "Show a picture, film or sound" if a["screen"] else "Play a sound file", group="play",
                           accept="image/jpeg,image/png,image/gif,image/webp,image/bmp,video/*,audio/*" if a["screen"] else "audio/*"))
    if (apps := [[i, n] for i, n in APPS.items() if look["avail"].get(i) == "APP_AVAILABLE"]):
        out.append(control("open", "choice", "Open an app", app["appId"] if app and app.get("appId") in APPS else None, options=apps, group="play"))
    return out


def _detail(link: Link, look: dict) -> str:
    app, p, s = _app(link.status), _player(link, look), link.status
    if app:
        name = _text(app.get("displayName")) or "An app"
        if p:
            title = _text(_meta(p).get("title"))
            who = _text(_meta(p).get("artist"))
            out = f"{name}: " + ("shows" if _still(p) else {"PLAYING": "plays", "PAUSED": "paused at", "BUFFERING": "loads"}[p["playerState"]]) + f" {title or ('a picture' if _still(p) else 'something')}" + (f" by {who}" if who and title else "")
            if (n := _length(p)) and not _still(p):
                out += f", {_clock(_num(p.get('currentTime')) or 0)} of {_clock(n)}"
        else:
            out = f"{name} is open" + (f": {t}" if (t := _text(app.get("statusText"))) and t != name else "")
    else:
        out = "On standby, ready" if s.get("isStandBy") is True else "Ready, nothing is playing over Cast"
    if s.get("isActiveInput") is False and s.get("isStandBy") is not True:
        out += ". The television shows another input"
    if look["full"] and look["about"]["screen"] is None:
        out += ". It did not say if it has a screen, so BUCS offers no pictures"
    return out


async def status(d: dict, net) -> dict:
    async with _link(d, net) as link:
        look = await _look(link, net)
        app, p, v, a = _app(link.status), _player(link, look), _volume(link), look["about"]
        lv = _num(v.get("level"))
        return {"online": True, "detail": _detail(link, look), "controls": _controls(link, look),
                "state": {"app": _text(app.get("displayName")) if app else "", "app_id": _text(app.get("appId")) if app else "", "player": p["playerState"].lower() if p else "",
                          "title": _text(_meta(p).get("title")) if p else "", "position": _num(p.get("currentTime")) if p else None, "length": _length(p) if p else None,
                          "volume": round(lv * 100) if lv is not None else None, "muted": v.get("muted") if isinstance(v.get("muted"), bool) else None,
                          "name": a["name"], "model": a["model"], "screen": a["screen"]}}


async def find(ip: str, net) -> dict | None:
    """Is there a Cast device? It has to answer the Cast way; an open port alone is not enough."""
    try:
        async with _link({"host": ip}, net, 1.5) as link:
            a = (await _look(link, net, player=False, secs=2.0))["about"]
    except Exception:      # noqa: BLE001 - nothing there, something else there, silence: all of it means "not mine"
        return None
    return {"kind": "cast", "name": a["name"] or a["model"] or "Google Cast device", "model": a["model"], "host": ip, "screen": a["screen"], "sure": 2}


# ── orders ────────────────────────────────────────────────────────
UNSURE = {"ok": True, "sure": False, "say": "Sent. This device does not confirm it."}


def _whole(value, low: float, high: float) -> float:
    try:
        n = _num(float(value)) if not isinstance(value, bool) else None
    except (TypeError, ValueError, OverflowError):
        n = None
    if n is None or not low <= n <= high:
        raise Trouble(f"Choose a number from {low:g} to {high:g}.")
    return n


def _onoff(value, now: bool) -> bool:
    if value is None or value in ("", "toggle"):
        return not now
    if isinstance(value, str) and value.lower() in ("on", "true", "1", "off", "false", "0"):
        return value.lower() in ("on", "true", "1")
    if value in (0, 1):
        return bool(value)
    raise Trouble("Mute can only be on or off.")


async def _sound(link: Link, key: str, value) -> dict:
    was = _volume(link)
    if key == "volume":
        want = round(_whole(value, 0, 100)) / 100
        step = min(_num(was.get("stepInterval")) or 0, 0.2)
        body, good = {"level": want}, lambda: abs((_num(_volume(link).get("level")) or 0) - want) <= max(step, 0.011) + 1e-6
    else:
        want = _onoff(value, bool(was.get("muted")))
        body, good = {"muted": want}, lambda: _volume(link).get("muted") is want
    r = await link.ask(RECEIVER, {"type": "SET_VOLUME", "volume": body})
    if r is None:
        return dict(UNSURE)
    if r.get("type") != "RECEIVER_STATUS":
        raise Trouble(f"{link.name} did not accept that.")
    ok = await link.settle(good, lambda: link.request(RECEIVER, {"type": "GET_STATUS"}))
    v = _volume(link)
    if key == "volume":
        now = round((_num(v.get("level")) or 0) * 100)
        return {"ok": True, "say": f"The volume is {now} now." + (" The sound is still muted." if v.get("muted") is True else "")} if ok else {"ok": False, "error": f"{link.name} left the volume at {now}."}
    return {"ok": True, "say": "It is muted now." if want else "The sound is on again."} if ok else {"ok": False, "error": f"{link.name} did not change that. Try the volume instead."}


REFUSED = {"INVALID_PLAYER_STATE": "can't do that at this moment. Try again when something is playing.", "INVALID_REQUEST": "does not know this order for what is playing."}


async def _play(link: Link, look: dict, key: str, value) -> dict:
    p, to = _player(link, look), look["to"]
    sid, item, spot, t0 = p["mediaSessionId"], (p.get("currentItemId"), _info(p).get("contentId")), _num(p.get("currentTime")) or 0, time.monotonic()

    def now() -> dict:
        return _player(link, look) or {}
    if key == "play":
        body, good, say = {"type": "PLAY"}, lambda: now().get("playerState") in ("PLAYING", "BUFFERING"), "It plays."
    elif key == "pause":
        body, good, say = {"type": "PAUSE"}, lambda: now().get("playerState") == "PAUSED", "It is paused."
    elif key == "stop":
        body, good, say = {"type": "STOP"}, lambda: now().get("mediaSessionId") != sid, "It has stopped."
    elif key == "seek":
        want = _whole(value, 0, int(_length(p)))
        # https://developers.google.com/cast/docs/media/messages (Seek): without resumeState it goes on as it was
        body, say = {"type": "SEEK", "currentTime": want}, f"It is at {_clock(want)} now."

        def good():                               # films jump to the next full picture, so a few seconds beside it are right
            at = _num(now().get("currentTime"))
            return at is not None and -10 <= at - want <= 10 + time.monotonic() - t0
    elif key in ("next", "previous"):
        # https://developers.google.com/cast/docs/reference/web_receiver/cast.framework.messages (QUEUE_NEXT is QUEUE_UPDATE with a jump of 1)
        body, say = {"type": "QUEUE_UPDATE", "jump": 1 if key == "next" else -1}, "That is the next one." if key == "next" else "That is the one before."

        def good():                               # "previous" often means: this one again from the start
            n = now()
            return bool(n) and ((n.get("currentItemId"), _info(n).get("contentId")) != item or n["mediaSessionId"] != sid or key == "previous" and (_num(n.get("currentTime")) or 0) < spot - 3)
    elif key == "speed":
        want = _whole(value, SPEEDS[0], SPEEDS[-1])
        if want not in SPEEDS:
            raise Trouble("Choose one of the speeds in the list.")
        body, good, say = {"type": "SET_PLAYBACK_RATE", "playbackRate": want}, lambda: _num(now().get("playbackRate")) == want, f"The speed is {want:g} now."
    elif key == "subtitles":
        value, names = str(value or ""), dict(_tracks(p))
        if value and value not in names:
            raise Trouble("Choose one of the subtitles in the list.")
        body, good = {"type": "EDIT_TRACKS_INFO", "activeTrackIds": [int(value)] if value else []}, lambda: bool(now()) and _track_on(now()) == value
        say = f"Subtitles: {names[value]}." if value else "The subtitles are off."
    else:
        if value not in [o[0] for c in _controls(link, look) if c["key"] == "repeat" for o in c["options"]]:
            raise Trouble("Choose one of the ways to repeat in the list.")
        body, good, say = {"type": "QUEUE_UPDATE", "repeatMode": value}, lambda: now().get("repeatMode") == value, f"Repeat: {REPEATS[value]}."
    try:
        r = await link.ask(MEDIA, {**body, "mediaSessionId": sid}, to)
    except Trouble:
        if key == "stop" and to not in link.open:      # some apps end together with what they play
            return {"ok": True, "say": say}
        raise
    if r is None:
        return dict(UNSURE)
    if r.get("type") != "MEDIA_STATUS":
        raise Trouble(f"{link.name} " + REFUSED.get(r.get("type"), "did not accept that."))
    if await link.settle(good, lambda: link.request(MEDIA, {"type": "GET_STATUS"}, to)):
        return {"ok": True, "say": say}
    return {"ok": False, "error": {"play": f"{link.name} did not start playing.", "pause": f"{link.name} did not pause.", "stop": f"{link.name} did not stop."}.get(key, f"{link.name} took the order but nothing changed.")}


async def _quit(link: Link) -> dict:
    app = _app(link.status)
    sid, name = app["sessionId"], _text(app.get("displayName"), 40) or "The app"
    r = await link.ask(RECEIVER, {"type": "STOP", "sessionId": sid}, secs=CONFIRM_S)
    if r is not None and r.get("type") != "RECEIVER_STATUS":
        raise Trouble(f"{name} is no longer the app that runs there. Look again.")
    if await link.settle(lambda: (_app(link.status) or {}).get("sessionId") != sid, lambda: link.request(RECEIVER, {"type": "GET_STATUS"})):
        return {"ok": True, "say": f"{name} is closed."}
    return dict(UNSURE) if r is None else {"ok": False, "error": f"{name} is still open on {link.name}."}


async def _launch(link: Link, app_id: str, name: str, player: bool) -> dict:
    """Starts an app, or takes the one that runs already. → its entry in the status."""
    def there():
        a = _app(link.status)
        return a if a and a.get("appId") == app_id and a.get("sessionId") and (not player or _has_player(a)) else None
    if there():
        return there()
    until, tries, asked = time.monotonic() + LAUNCH_S, 0, False
    no = await link.request(RECEIVER, {"type": "LAUNCH", "appId": app_id})
    while not there():
        m = await link.next(min(until, time.monotonic() + 2))
        if m is None:
            if time.monotonic() >= until:
                raise Trouble(f"{link.name} asks on its screen if this is allowed. Say yes there, then try again." if asked else f"{link.name} did not open {name} in time. Try again.")
            await link.request(RECEIVER, {"type": "GET_STATUS"})
            continue
        b = m[2]
        # LAUNCH_STATUS names the request in launchRequestId: https://raw.githubusercontent.com/chromium/openscreen/main/cast/receiver/application_agent.cc
        if b.get("type") == "LAUNCH_STATUS" and b.get("launchRequestId", no) == no:
            asked = b.get("status") == "USER_PENDING_AUTHORIZATION"
            if b.get("status") == "USER_NOT_ALLOWED":
                raise Trouble(f"Somebody said no on the screen of {link.name}.")
        elif b.get("requestId") == no and b.get("type") in ("LAUNCH_ERROR", "INVALID_REQUEST"):
            if b.get("reason") == "CANCELLED" and not tries:      # PyChromecast tries this one once more (controllers/receiver.py)
                tries, no = 1, await link.request(RECEIVER, {"type": "LAUNCH", "appId": app_id})
                continue
            raise Trouble(f"{link.name} can't open {name}." + (" It does not have it." if b.get("reason") == "NOT_FOUND" else " Try again in a moment."))
    return there()


async def _open(link: Link, value) -> dict:
    if not isinstance(value, str) or value not in APPS:
        raise Trouble("Choose one of the apps in the list.")
    await _launch(link, value, APPS[value], False)
    return {"ok": True, "say": f"{APPS[value]} is open on {link.name}."}


def _mime(name: str, given="") -> str:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    m = str(given or "").split(";")[0].strip().lower()
    m = {"image/jpg": "image/jpeg", "audio/mp3": "audio/mpeg", "audio/x-wav": "audio/wav", "audio/wave": "audio/wav", "audio/x-m4a": "audio/mp4", "video/x-m4v": "video/mp4"}.get(m, m)
    return m if m in STREAMS or m.split("/")[0] in ("image", "video", "audio") else MIMES.get(ext) or mimetypes.guess_type("x." + ext)[0] or ""


async def _media(value, ip: str, net, screen: bool, name: str) -> tuple[str, str, str]:
    """→ (address the device fetches, file type, title)"""
    if isinstance(value, str):
        value = {"url": value}
    if not isinstance(value, dict):
        raise Trouble("Choose a file or a link first.")
    url, path, data = value.get("url"), value.get("path"), value.get("data")
    if url:
        try:
            u = urlsplit(str(url).strip())
            host = (u.hostname or "").lower().rstrip(".")
        except ValueError:
            host, u = "", urlsplit("")
        if u.scheme not in ("http", "https") or not host:
            raise Trouble("That is no web link. It has to start with http:// or https://.")
        if u.username or u.password:
            raise Trouble("This link has a name or password in it. The device would pass it on openly, so BUCS does not send it.")
        if host == "localhost" or host.startswith("127.") or host in ("::1", "::", "0.0.0.0"):
            raise Trouble("This link works only on this PC. Choose the file itself instead, then BUCS hands it over.")
        if host.endswith(".local"):               # https://www.home-assistant.io/integrations/cast/ : Cast devices ask Google's DNS, which does not know such names
            raise Trouble("Cast devices can't find names that end in .local. Use the number address (like 192.168.1.20) in the link.")
        label = str(value.get("name") or unquote(u.path.rsplit("/", 1)[-1]))
        mime = _mime(u.path, value.get("mime"))
        if len(u.geturl()) > 1000:                # https://developers.google.com/cast/docs/media/messages (contentId, 1k maximum)
            raise Trouble("This link is too long for the device.")
    elif path:
        try:
            path = await asyncio.to_thread(lambda: Path(str(path)).resolve(strict=True))
            there = await asyncio.to_thread(path.is_file)
        except (OSError, ValueError, RuntimeError):
            there = False
        if not there:
            raise Trouble("This file is not there any more. Choose it again.")
        label, mime = str(value.get("name") or path.name), _mime(path.name)      # by the file's own name: whatever somebody calls it, a file with keys is no picture
    elif data:
        label = str(value.get("name") or "file")
        mime = _mime(label, value.get("mime"))
        if isinstance(data, str):
            try:
                data = base64.b64decode(data.split(",", 1)[-1], validate=True)
            except (binascii.Error, ValueError) as e:
                raise Trouble("This file arrived damaged. Choose it again.") from e
        if not isinstance(data, (bytes, bytearray)):
            raise Trouble("This file arrived damaged. Choose it again.")
    else:
        raise Trouble("Choose a file or a link first.")
    family = "video" if mime in STREAMS else mime.split("/")[0]
    if family not in ("image", "video", "audio"):
        raise Trouble("BUCS can't tell what this is. Use a picture (JPG, PNG), a film (MP4) or a sound (MP3), or a link that ends like that.")
    if family != "audio" and not screen:
        raise Trouble(f"{name} has no screen. Choose a sound file.")
    if family == "image" and mime not in PICTURES:
        raise Trouble("Cast devices can't show this kind of picture. Save it as JPG or PNG first.")
    if not url:
        url = await net.shelf.put(path if path else bytes(data), mime, ip, "file." + next((e for e, m in MIMES.items() if m == mime), "bin"))
    else:
        url = u.geturl()
    return url, mime, _text(label.rsplit(".", 1)[0] if "." in label else label, 120)


def _no_play(name: str, took: int | None) -> dict:
    """`took`: what the shelf knows. 0 = the device never came for the file, None = it was a link."""
    if took == 0:
        return {"ok": False, "error": f"{name} could not fetch the file from this PC. Let BUCS through the firewall of this PC for your home network, then try again."}
    return {"ok": False, "error": f"{name} could not play this. " + ("It does not know this kind of file." if took else "Either the link does not work for it, or it does not know this kind of file.") + " JPG, PNG, MP4 and MP3 work best."}


async def _show(link: Link, look: dict, value, net) -> dict:
    url, mime, title = await _media(value, link.ip, net, bool(look["about"].get("screen")), link.name)
    family = "video" if mime in STREAMS else mime.split("/")[0]
    app = await _launch(link, PLAYER, "Google's player", True)
    to = app["transportId"]
    # https://developers.google.com/cast/docs/media/messages : LOAD, MediaInformation; metadataType 0 general, 3 music, 4 photo
    body = {"type": "LOAD", "autoplay": True, "currentTime": 0, "sessionId": app["sessionId"],
            "media": {"contentId": url, "contentType": mime, "streamType": "NONE" if family == "image" else "BUFFERED", "metadata": {"metadataType": {"image": 4, "audio": 3}.get(family, 0), "title": title}}}
    r = await link.ask(MEDIA, body, to, LOAD_S)
    if r is None:
        return dict(UNSURE)
    if r.get("type") == "LOAD_CANCELLED":
        raise Trouble("Something else was started there in the meantime.")

    def mine() -> dict:
        p = link.media.get(to) or {}
        return p if _info(p).get("contentId") in (url, None) else {}

    def failed() -> bool:
        return mine().get("idleReason") == "ERROR"
    if r.get("type") != "MEDIA_STATUS":
        return _no_play(link.name, net.shelf.taken(url))
    done = ("PLAYING", "PAUSED") if family != "image" else ALIVE
    await link.settle(lambda: failed() or mine().get("playerState") in done, lambda: link.request(MEDIA, {"type": "GET_STATUS"}, to))
    now = mine().get("playerState")
    if failed():
        return _no_play(link.name, net.shelf.taken(url))
    if now in done:
        return {"ok": True, "say": {"image": f"The picture is on {link.name}.", "video": f"The film plays on {link.name}.", "audio": f"The sound plays on {link.name}."}[family]}
    if now == "BUFFERING":
        return {"ok": True, "sure": False, "say": f"{link.name} is still loading it."}
    return dict(UNSURE)


async def order(d: dict, key: str, value, net) -> dict:
    async with _link(d, net) as link:
        look = await _look(link, net, key in ("show", "open"))
        if key not in {c["key"] for c in _controls(link, look)}:
            if key in ("play", "pause", "stop", "next", "previous", "seek", "speed", "subtitles", "repeat", "quit"):
                raise Trouble(f"Nothing that can do this is running on {link.name} now. Start something first.")
            raise Trouble(f"{link.name} does not offer this.")
        if key in ("volume", "mute"):
            return await _sound(link, key, value)
        if key == "quit":
            return await _quit(link)
        if key == "open":
            return await _open(link, value)
        if key == "show":
            return await _show(link, look, value, net)
        return await _play(link, look, key, value)
