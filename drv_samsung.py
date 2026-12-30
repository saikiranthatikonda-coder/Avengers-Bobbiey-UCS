"""SAMSUNG: signage displays (kind "samsungmdc") and televisions from 2016 on (kind "samsungtv").

samsungmdc  Multiple Display Control, Samsung's own protocol for professional displays, TCP 1515. A frame is AA, command, device ID, length, data, checksum. The display
            answers every order with yes (A) or no (N) and tells its state, so BUCS reads back what it set. With "Secured Protocol" on, the same frames run inside TLS after a PIN.
samsungtv   the TV's websocket: 8002 with a token the TV gives after somebody pressed Allow, or 8001 without on older sets. The TV never confirms a key, so BUCS says "sent" there.
Both        also show the DLNA player of the same screen when drv_dlna is there and the screen answers it.

Limits. MDC has no question "which inputs do you have": BUCS offers the usual ones and drops each one the display refuses. Remote keys can't be asked for either; they are offered
when the display proves a protocol version that has them. The framing is from Samsung's "MDC Protocol" v15.0 (2020-11-06); the PIN part is not in that document and is written after
the facts in samsung-mdc. Consumer sets of 2014 and 2015 (H and J in the model name) want an encrypted pairing that is not built here. A cable MAC is not told by the TV (only wifiMac).

Sources: [MDC] https://vgavro.github.io/samsung-mdc/MDC-Protocol.pdf   [LIB] https://github.com/vgavro/samsung-mdc (BSD-3-Clause, (c) 2021 Victor Gavro; facts, no code taken)
[MAN] Samsung "Smart Signage User Manual (Common Use)", series QBN QBR QMR ..., https://inquirecontent2.ingrammicro.com/User-Manual/1059378728.pdf
[HA] https://github.com/home-assistant/core/tree/dev/homeassistant/components/samsungtv (Apache-2.0)   [TOX] https://github.com/Toxblh/samsung-tv-control/blob/master/src/helpers.ts (MIT)
[SMP] sample messages: https://github.com/xchwarze/samsung-tv-ws-api/tree/master/tests/fixtures (that library is LGPL; only the message shapes were read, no code taken)"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import hmac
import importlib
import json
import logging
import re
import ssl
import time
import weakref
from urllib.parse import quote, urlsplit

import httpx
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, WebSocketException

import devdrive
from devdrive import Trouble, control

MDC_PORT = 1515                     # [MDC] 1.2.2
REST_PORT, WS_TLS, WS_PLAIN = 8001, 8002, 8001      # [HA] const.py
CONNECT, OPEN, WAIT, PROBE = 3.0, 3.0, 2.5, 1.2     # seconds: a connection, TLS on it, one answer, one device ID
BANNER, GREET, LOOKUP = 2.5, 0.4, 2.5               # the greeting of a secured display, with a PIN stored and without; one web answer of a TV
LOOK = 7.5                          # one status reads at most this long
POWER_RETRY = 2.0                   # [MDC] 2.1.11: repeat a power order three times, every 2 seconds, until it is answered
ON_PAUSES, OFF_PAUSES = (10.0, 4.0, 4.0, 4.0), (1.5, 2.0, 3.0)      # [MDC] 2.1.11: after power on, connect again after 10 seconds
INPUT_PAUSES, READ_PAUSES = (0.5, 1.0, 1.5, 2.0), (0.0, 0.4, 0.8)
BAD_PIN, FORGET = 300.0, 600.0      # a refused PIN is not tried again for 5 minutes (the display blocks after some); a refused question not for 10
HELLO, PAIR_WAIT, KEY_REST, APP_WAIT, LAUNCH = 5.0, 32.0, 0.5, 2.0, 3.0
HOLD_STEP, DIGIT_STEP, STATE_STEP, STATE_TRIES, WAKE_TRIES = 0.1, 0.25, 1.0, 8, 20
WAKE_MDC, WAKE_TV = 28.0, 20.0      # so long BUCS looks whether a woken screen comes. A sleeping one uses up every time limit, and devdrive.order cuts everything off after 45 seconds

SETUP = ("At the display: HOME, ID Settings, PC Connection Cable: RJ45 (LAN). Then MENU, System, Security, Remote Management: Allow. "
         "And MENU, System, Power Control, Network Standby: On, so that BUCS can also switch it on.")      # [MAN] pages 47, 89, 98
F_HOST = {"key": "host", "label": "IP / hostname", "type": "text", "required": True}
F_MACF = {"key": "mac", "label": "Network address (MAC), optional: lets BUCS wake it", "type": "text"}
KINDS = {
    "samsungmdc": {"label": "Samsung signage display (QBR, QMR, OMR ...)", "control": True, "icon": "tv", "pair": None, "note": SETUP + " A PIN is needed only when Secured Protocol is on there.",
                   "fields": [F_HOST, {"key": "display_id", "label": "Device ID (0 to 253), empty: BUCS tries 0 and 1", "type": "text"},
                              {"key": "pin", "label": "PIN, only with Secured Protocol", "type": "password", "secret": True}, F_MACF]},
    "samsungtv": {"label": "Samsung TV (2016 and later)", "control": True, "icon": "tv", "pair": "allow",
                  "note": "Switch the TV on, press PAIR, then choose Allow on the TV with its own remote. If it asks every time: Device Connection Manager, Access Notification: First Time Only.",
                  "fields": [F_HOST, F_MACF]},
}
F_MAC = re.compile(r"(?:[0-9A-Fa-f]{2}[:-]?){5}[0-9A-Fa-f]{2}")
ASK_PIN = "{} has Secured Protocol on and wants its PIN. Add the PIN under EDIT."
SENT = {"ok": True, "sure": False, "say": "Sent. This device does not confirm it."}

_ids: dict[str, int] = {}                       # address → device ID that answered
_models: dict[str, str] = {}
_no: dict[tuple, float] = {}                    # (address, what) → until when BUCS does not ask or offer it again
_bad: dict[tuple, tuple[float, str]] = {}       # (address, fingerprint of the PIN) → when, what the display said
_macs: dict[str, str] = {}
_apps: dict[str, tuple[float, list]] = {}
_fresh: dict[tuple, str] = {}                   # (address, fingerprint of the old token) → the token the TV gave in its place
_locks: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_quiet = logging.Logger("samsung", logging.CRITICAL + 1)      # websockets would write the address with the token into a debug log


class Silent(Trouble):
    pass


class Cut(Trouble):
    pass


class Shut(Trouble):
    pass


class NeedPin(Trouble):
    pass


class NotPaired(Trouble):
    pass


def _lock(ip: str) -> asyncio.Lock:
    """One talk at a time with one screen."""
    return _locks.setdefault(asyncio.get_running_loop(), {}).setdefault(ip, asyncio.Lock())


def _mark(s) -> str:
    return hashlib.sha256(str(s).encode()).hexdigest()


async def _ip(d: dict, net) -> str:
    try:
        return await net.ip(d)
    except ValueError:
        raise Trouble("BUCS can't find this address in your own network. Check it under EDIT.") from None


def _flip(value) -> bool:
    return value is None or isinstance(value, str) and value.strip().lower() in ("", "toggle")


def _want(value, now: bool) -> bool:
    if _flip(value):
        return not now
    v = str(value).strip().lower() if isinstance(value, (str, int, float)) else ""
    if v in ("on", "true", "1", "yes", "off", "false", "0", "no"):
        return v in ("on", "true", "1", "yes")
    raise Trouble("Please say on or off.")      # a word BUCS does not know must not switch a screen off


def _mac(d: dict, ip: str) -> str:
    m = str(d.get("mac") or "").strip() or _macs.get(ip, "")
    return m if F_MAC.fullmatch(m) else ""


def _web(url, most: int = 2000) -> str:
    url = str(url or "").strip()
    try:
        u = urlsplit(url)
        good = u.scheme in ("http", "https") and u.hostname and not u.username and not u.password and len(url) <= most and url.isascii() and url.isprintable() and not set(url) & set(' "\\<>')
        _ = u.port
    except ValueError:
        good = False
    if not good:
        raise Trouble(f"Please give a full web address that begins with http:// or https://, up to {most} characters, without spaces.")
    return url


# ── MDC: one talk with a display ──────────────────────────────────
class Mdc:
    def __init__(self, r: asyncio.StreamReader, w: asyncio.StreamWriter, n: str) -> None:
        self.r, self.w, self.n, self.id, self.heard = r, w, n, 0, False

    async def ask(self, cmd: int, data: bytes = b"", wait: float | None = None) -> tuple[bool, bytes]:
        """Send one order or question → (yes or no, the value). Command C7 carries a sub command in its first byte, and the answer repeats it."""
        body = bytes([cmd, self.id, len(data)]) + data
        sub = data[:1] if cmd == 0xC7 else b""
        try:
            self.w.write(b"\xaa" + body + bytes([sum(body) & 255]))      # [MDC] 1.2.1: the checksum is the sum of everything after the header
            return await asyncio.wait_for(self._answer(cmd, sub), WAIT if wait is None else max(0.05, wait))
        except asyncio.TimeoutError:
            raise Silent(f"{self.n} did not answer in time. Try again in a moment.") from None
        except (asyncio.IncompleteReadError, ConnectionError):
            raise Cut(f"{self.n} closed the connection. Try again in a moment.") from None

    async def _answer(self, cmd: int, sub: bytes) -> tuple[bool, bytes]:
        await self.w.drain()
        for _ in range(8):
            head = await self.r.readexactly(4)
            if head == b"MDCS":      # [LIB] connection.py: a secured display greets with MDCSTART<<TLS>> and takes nothing in the open
                raise NeedPin(ASK_PIN.format(self.n))
            if head[0] != 0xAA or head[1] != 0xFF or head[3] < 2:
                break
            rest = await self.r.readexactly(head[3] + 1)
            if (sum(head[1:]) + sum(rest[:-1])) & 255 != rest[-1] or rest[0] not in (0x41, 0x4E):      # 'A' or 'N'
                break
            ok, val = rest[0] == 0x41, rest[2:-1]
            self.heard = self.heard or head[2] == self.id
            if head[2] != self.id or rest[1] != cmd or ok and sub and val[:1] != sub:
                continue      # the late answer to an earlier question, or another display on the same cable
            return ok, val[1:] if ok and sub else val
        raise Trouble(f"{self.n} gave an answer BUCS can't read. Is this really a Samsung signage display?")


async def _close(w: asyncio.StreamWriter) -> None:
    with contextlib.suppress(Exception):
        w.close()
        await asyncio.wait_for(w.wait_closed(), 0.5)
    with contextlib.suppress(Exception):
        w.transport.abort()


async def _secure(d: dict, ip: str, net, r, w, pin: str, n: str) -> None:
    """[LIB] connection.py _start_tls: the display says MDCSTART<<TLS>>, TLS begins, the PIN goes in as plain digits, the display says PASS or FAIL with a number."""
    if _refused(ip, "tls"):
        return
    try:
        hello = await asyncio.wait_for(r.readexactly(15), BANNER if pin else GREET)
    except asyncio.TimeoutError:
        _no[(ip, "tls")] = time.monotonic() + FORGET
        return      # Secured Protocol is off there. The PIN is not sent, and the frames go in the open as the display wants them.
    except asyncio.IncompleteReadError:
        raise Cut(f"{n} closed the connection. Try again in a moment.") from None
    if hello != b"MDCSTART<<TLS>>":
        raise Trouble(f"{n} gave an answer BUCS can't read. Is this really a Samsung signage display?")
    if not pin:
        raise NeedPin(ASK_PIN.format(n))
    try:
        await asyncio.wait_for(devdrive.start_tls(r, w, net.tls_own_cert()), OPEN)
        if d.get("tls_pin") and not hmac.compare_digest(hashlib.sha256(w.get_extra_info("ssl_object").getpeercert(True)).hexdigest(), str(d["tls_pin"])):
            raise Trouble(f"{n} shows another certificate than before, so BUCS did not send the PIN. If the display was replaced or reset, remove it here and add it again.")
        w.write(pin.zfill(4).encode())
        await w.drain()
        said = await asyncio.wait_for(r.readuntil(b">>"), WAIT)
    except asyncio.TimeoutError:
        raise Silent(f"{n} did not answer in time. Try again in a moment.") from None
    except ssl.SSLError:
        raise
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
        raise Cut(f"{n} closed the connection. Try again in a moment.") from None
    if said != b"MDCAUTH<<PASS>>":
        blocked = said == b"MDCAUTH<<FAIL:0002>>"      # [LIB] exceptions.py: 1 wrong PIN, 2 blocked
        text = f"{n} is blocked after too many wrong PINs. Wait some minutes or restart it, then check the PIN under EDIT." if blocked else f"{n} did not accept the PIN. Correct it under EDIT."
        if said.startswith(b"MDCAUTH<<FAIL:"):
            _bad[(ip, _mark(pin))] = (time.monotonic(), text)
        raise NeedPin(text)


@contextlib.asynccontextmanager
async def _mdc(d: dict, ip: str, net):
    n, pin = d.get("name") or "The display", str(d.get("pin") or "").strip()
    if pin and not (pin.isascii() and pin.isdigit() and len(pin) <= 8):
        raise NeedPin("The PIN has only digits, usually four. Correct it under EDIT.")
    old = _bad.get((ip, _mark(pin)))
    if old and time.monotonic() - old[0] < BAD_PIN:
        raise NeedPin(old[1] + " BUCS does not try the same PIN again for some minutes, so that the display does not lock itself.")
    fixed = str(d.get("display_id") if d.get("display_id") is not None else "").strip()
    if fixed and not (fixed.isascii() and fixed.isdigit() and int(fixed) <= 253):      # [MDC] 1.1.1
        raise Trouble("The Device ID is a number from 0 to 253. Correct it under EDIT.")
    async with _lock(ip):
        try:
            r, w = await net.tcp(ip, MDC_PORT, timeout=CONNECT)
        except (OSError, asyncio.TimeoutError):
            raise Shut(f"{n} takes no orders over the network at the moment. Is it on? " + SETUP) from None
        m = None
        try:
            await _secure(d, ip, net, r, w, pin, n)
            m = Mdc(r, w, n)
            if fixed:
                m.id = int(fixed)
            elif ip in _ids:
                m.id = _ids[ip]
            else:
                await _which(m, ip)
            yield m
        except Silent:
            _ids.pop(ip, None)      # perhaps somebody changed the number at the display
            if fixed and m and not m.heard:
                raise Silent(f"{n} is there but does not answer to Device ID {int(fixed)}. Look at the display under HOME, ID Settings, Device ID and correct the number under EDIT, or leave it empty there.") from None
            raise
        except NeedPin:
            if _no.pop((ip, "tls"), None) and pin:
                raise Silent(f"{n} has just switched Secured Protocol on. Try again.") from None
            raise
        finally:
            await _close(w)


async def _which(m: Mdc, ip: str) -> None:
    """[LIB] README: on most devices the ID is 0 or 1. A display is silent to a wrong number."""
    for m.id in (0, 1):
        with contextlib.suppress(Silent):
            await m.ask(0x11, wait=PROBE)
            _ids[ip] = m.id
            return
    raise Silent(f"{m.n} is there but does not answer to Device ID 0 or 1. Look at the display under HOME, ID Settings, Device ID and write that number under EDIT.")


# ── MDC: what the display can do ──────────────────────────────────
# [MDC] 2.1.14. The four HDMI codes with "_PC" are only ever read; they mean the same socket.
INPUTS = {0x21: ("hdmi1", "HDMI 1"), 0x23: ("hdmi2", "HDMI 2"), 0x31: ("hdmi3", "HDMI 3"), 0x33: ("hdmi4", "HDMI 4"), 0x25: ("dp1", "DisplayPort"), 0x26: ("dp2", "DisplayPort 2"), 0x18: ("dvi", "DVI"),
          0x14: ("pc", "PC (VGA)"), 0x40: ("tv", "TV"), 0x60: ("magicinfo", "MagicInfo / media player"), 0x61: ("mirroring", "Screen mirroring"), 0x62: ("usb", "USB / internal memory"),
          0x63: ("url", "URL Launcher"), 0x65: ("browser", "Web browser"), 0x66: ("workspace", "Remote workspace"), 0x55: ("hdbaset", "HDBaseT"), 0x50: ("module", "Plug-in module")}
SAME = {0x22: 0x21, 0x24: 0x23, 0x32: 0x31, 0x34: 0x33, 0x1F: 0x18}
READ_ONLY = {0x04: "S-Video", 0x08: "Component", 0x0C: "AV", 0x0D: "AV 2", 0x0E: "SCART", 0x1E: "BNC", 0x20: "MagicInfo", 0x27: "DisplayPort 3", 0x30: "TV", 0x56: "OCM", 0x64: "Whiteboard"}
MODES = {0x00: "Dynamic", 0x01: "Standard", 0x02: "Movie", 0x03: "Custom", 0x04: "Natural", 0x05: "Calibration", 0x10: "Entertain", 0x11: "Internet", 0x12: "Text", 0x13: "Custom", 0x14: "Advertisement",
         0x15: "Information", 0x16: "Calibration", 0x20: "Shop, video", 0x21: "Shop, text", 0x22: "Office, video", 0x23: "Office, text", 0x24: "Station, video", 0x25: "Station, text",
         0x26: "Video wall, video", 0x27: "Video wall, text"}      # [MDC] 2.1.71
LEVELS = {"volume": (0x12, "Volume", "sound"), "brightness": (0x25, "Brightness", "picture"), "contrast": (0x24, "Contrast", "picture"), "backlight": (0x58, "Backlight", "picture")}
ASKED = (("network_standby", 0xB5, b""), ("backlight", 0x58, b""), ("brightness", 0x25, b""), ("contrast", 0x24, b""), ("picture", 0xF9, b""), ("picture_mode", 0x71, b""),
         ("message", 0x63, b""), ("url", 0xC7, b"\x82"))
# [MDC] 2.1.B0. "On certain models 79 CONTENT works as Home."
REMOTE = {"up": (0x60, "Up", "keys"), "left": (0x65, "Left", "keys"), "ok": (0x68, "OK", "keys"), "right": (0x62, "Right", "keys"), "down": (0x61, "Down", "keys"), "back": (0x58, "Back", "keys"),
          "home": (0x79, "Home", "keys"), "menu": (0x1A, "Menu", "keys"), "exit": (0x2D, "Exit", "keys"), "info": (0x1F, "Info", "keys"), "channel_up": (0x12, "Channel up", "keys"),
          "channel_down": (0x10, "Channel down", "keys"), "play": (0x47, "Play", "play"), "pause": (0x4A, "Pause", "play"), "stop": (0x46, "Stop", "play"), "rewind": (0x45, "Rewind", "play"),
          "forward": (0x48, "Fast forward", "play")}
MDC_KEYS = {"power", "wake", "restart", "mute", "input", "picture", "picture_mode", "network_standby", "message", "url", *LEVELS, *REMOTE}
ASK_INPUT = "the picture goes dark if nothing is connected to that input"


def _refused(ip: str, what: str) -> bool:
    return _no.get((ip, what), 0) > time.monotonic()


def _name(code: int) -> str:
    code = SAME.get(code, code)
    return INPUTS[code][1] if code in INPUTS else READ_ONLY.get(code, "another input")


async def _look(d: dict, ip: str, net) -> dict:
    """Everything the display says about itself. What it refuses or marks FF ("not supported", [MDC] 2 Note 1) is left out."""
    end = time.monotonic() + LOOK
    async with _mdc(d, ip, net) as m:
        s: dict = {}
        ok, v = await m.ask(0x00)      # [MDC] 2.1.00: power, volume, mute, input, picture size, two old timers
        if ok and len(v) >= 4:
            s = {"power": v[0], "volume": v[1], "mute": v[2], "input": v[3]}
        else:
            ok, v = await m.ask(0x11)
            if not ok or not v:
                raise Trouble(f"{m.n} answers but does not tell whether it is on. Restart the display and look again.")
            s = {"power": v[0]}
        s["power"] = s["power"] == 1
        if s.get("volume", 255) > 100:
            s.pop("volume", 0)
        if s.get("mute", 255) > 1:
            s.pop("mute", 0)
        for what, cmd, data in ASKED if s["power"] else ASKED[:1]:
            if _refused(ip, what) or end - time.monotonic() < 0.1:
                continue
            try:
                ok, v = await m.ask(cmd, data, wait=min(WAIT, end - time.monotonic()))
            except Silent:
                _no[(ip, what)] = time.monotonic() + FORGET
                break
            if not ok:
                _no[(ip, what)] = time.monotonic() + FORGET
            elif what == "message":
                if len(v) >= 17:
                    s["message"] = v[17:].rstrip(b"\0").decode("utf-8", "replace") if v[0] == 1 else ""
            elif what == "url":
                s["url"] = v.rstrip(b"\0").decode("ascii", "replace")
            elif v and v[0] <= (100 if what in LEVELS else 0x90 if what == "picture_mode" else 1):
                s[what] = v[0]
        if ip not in _models and not _refused(ip, "model") and end - time.monotonic() > 0.1:
            try:
                ok, v = await m.ask(0x8A, wait=min(WAIT, end - time.monotonic()))
                _models[ip] = v.rstrip(b"\0 ").decode("ascii", "replace")[:40] if ok else ""
            except Trouble:
                _no[(ip, "model")] = time.monotonic() + FORGET
        s["model"], s["id"] = _models.get(ip, ""), m.id
        return s


def _mdc_controls(s: dict, ip: str) -> list[dict]:
    dark = "the screen goes off" + ("" if s.get("network_standby") != 0 else ", and BUCS may not be able to switch it on again, because Network Standby is off at this display")
    out = [control("power", "toggle", "Power", s["power"], group="power", ask=dark if s["power"] else None)]
    if "network_standby" in s:
        on = s["network_standby"] == 1
        out.append(control("network_standby", "toggle", "Can be switched on over the network", on, group="power", ask="without it BUCS can't switch this display on" if on else None))
    if not s["power"]:
        return out
    out.append(control("restart", "button", "Restart", group="power", ask="the screen goes off for about a minute"))
    if "volume" in s:
        out.append(control("volume", "slider", "Volume", s["volume"], min=0, max=100, group="sound"))
    if "mute" in s:
        out.append(control("mute", "toggle", "Mute", s["mute"] == 1, group="sound"))
    if "input" in s:
        now = SAME.get(s["input"], s["input"])
        opts = [[k, label] for code, (k, label) in INPUTS.items() if code == now or not _refused(ip, "input" + k)]
        if now not in INPUTS:
            opts.insert(0, ["now", _name(now)])
        out.append(control("input", "choice", "Input", INPUTS[now][0] if now in INPUTS else "now", options=opts, group="input", ask=ASK_INPUT))
    for k in ("backlight", "brightness", "contrast"):
        if k in s:
            out.append(control(k, "slider", LEVELS[k][1], s[k], min=0, max=100, group="picture"))
    if "picture" in s:
        out.append(control("picture", "toggle", "Picture", s["picture"] == 0, group="picture", ask="the picture goes dark, while the display itself stays on" if s["picture"] == 0 else None))
    if s.get("picture_mode") in MODES:
        now = s["picture_mode"]      # the table has blocks of modes, and the block of the present one fits. Signage has 16 (Calibration) together with 20 to 27 ([MDC] 2.1.71, note)
        fits = [c for c in MODES if (c >> 4 == 2 or c == 0x16 if now >> 4 == 2 or now == 0x16 else c >> 4 == now >> 4)]
        out.append(control("picture_mode", "choice", "Picture mode", str(now), options=[[str(c), MODES[c]] for c in fits if c == now or not _refused(ip, f"mode{c}")], group="picture"))
    if "message" in s:
        out.append(control("message", "text", "Message over the picture, empty: none", s["message"], group="picture", empty=True))
    if "url" in s:
        out.append(control("url", "text", "Address for the URL Launcher (a signage web app)", s["url"], group="input",
                           ask="the display changes to its URL Launcher, that becomes its player, and what it shows now goes away"))
    if "network_standby" in s and not _refused(ip, "remote"):      # that question came with protocol 11.1; the remote keys with 8.0 ([MDC] revision table)
        out += [control(k, "button", label, group=g) for k, (_, label, g) in REMOTE.items()]
    return out


# ── the DLNA player of the same screen ────────────────────────────
def _dlna():
    try:
        m = importlib.import_module("drv_dlna")
    except ImportError:
        return None
    return m if hasattr(m, "media_controls") and hasattr(m, "media_order") else None


async def _media(d: dict, net) -> list[dict]:
    m = _dlna()
    if not m:
        return []
    try:
        got = await asyncio.wait_for(m.media_controls(d, net), 5)
    except Exception:      # noqa: BLE001 - no player there, or not now: the screen itself still counts
        return []
    got = got.get("controls") if isinstance(got, dict) else got
    return [c for c in got or [] if isinstance(c, dict) and c.get("key") and c.get("type")] if isinstance(got, (list, tuple)) else []


def _join(own: list[dict], media: list[dict], mine: set) -> list[dict]:
    """One list without doubles. For playing, the player's own buttons win (it confirms); for everything else those of the screen."""
    have, out = {c["key"]: c for c in own}, []
    for c in media:
        k = c["key"]
        if k in have:
            if have[k].get("group") != "play":
                continue
            own = [o for o in own if o["key"] != k]
        out.append({**c, "key": "dlna_" + k} if k in mine else c)
    return own + out


async def _media_order(d: dict, key: str, value, net) -> dict:
    m = _dlna()
    if not m:
        raise Trouble("This screen has no such button.")
    return await m.media_order(d, key.removeprefix("dlna_"), value, net)


# ── MDC: status and orders ────────────────────────────────────────
async def _mdc_status(d: dict, net) -> dict:
    ip = await _ip(d, net)
    s, media = await asyncio.gather(_look(d, ip, net), _media(d, net), return_exceptions=True)
    media = media if isinstance(media, list) else []
    if isinstance(s, BaseException):
        if not isinstance(s, (Trouble, OSError)):
            raise s
        text = str(s) if isinstance(s, Trouble) else f"{d.get('name') or 'The display'} answered, but no secure connection came about."
        if media:
            return {"online": True, "detail": "Playing on it works. Power, sound and input do not yet: " + text, "controls": _join([], media, MDC_KEYS), **({"auth": False} if isinstance(s, NeedPin) else {})}
        if isinstance(s, NeedPin):
            return {"online": True, "auth": False, "detail": text, "controls": []}
        wake = [control("wake", "button", "Try to wake the display", group="power")] if isinstance(s, Shut) and _mac(d, ip) else []
        return {"online": False if isinstance(s, Shut) else None if not isinstance(s, (Silent, Cut)) else True, "detail": text, "controls": wake}
    say = ["On" if s["power"] else "Off, waiting on the network"]
    if s["power"]:
        say += [_name(s["input"])] * ("input" in s) + [f"volume {s['volume']}" if "volume" in s else ""] + ["sound off"] * (s.get("mute") == 1) + ["picture off"] * (s.get("picture") == 1)
    if s.get("network_standby") == 0:
        say.append("Network Standby is off")
    return {"online": True, "detail": " · ".join(x for x in say if x), "controls": _join(_mdc_controls(s, ip), media, MDC_KEYS),
            "learned": {k: v for k, v in (("model", s["model"]), ("display_id", str(s["id"]))) if v},
            "state": {"on": s["power"], "volume": s.get("volume"), "muted": s["mute"] == 1 if "mute" in s else None, "input": _name(s["input"]) if "input" in s else None,
                      "model": s["model"] or None, "display_id": s["id"], "network_standby": s["network_standby"] == 1 if "network_standby" in s else None}}


def _nak(n: str, what: str) -> dict:
    return {"ok": False, "error": f"{n} said no to {what}. Some orders work only while it is on and shows an input such as HDMI, and not every model has every one."}


async def _mdc_power(d: dict, ip: str, net, want: bool, n: str) -> dict:
    code, end, sent, last = bytes([want]), time.monotonic() + 38, False, None
    for i in range(3):
        if i:
            await asyncio.sleep(POWER_RETRY)
        try:
            async with _mdc(d, ip, net) as m:
                ok, v = await m.ask(0x11)
                if ok and v[:1] == code:
                    return {"ok": True, "say": f"{n} is {'on' if want else 'off'}." if sent else f"{n} is already {'on' if want else 'off'}."}
                sent = True
                ok, v = await m.ask(0x11, code)
                if ok:
                    break
                last = None
        except (Silent, Cut) as e:
            last = e
        except Shut:
            if sent:
                break
            if want and _mac(d, ip):
                return await _mdc_wake(d, ip, net, n)
            raise
    else:
        if last:
            raise last
        return _nak(n, "the power order")
    seen = None
    for p in ON_PAUSES if want else OFF_PAUSES:
        if time.monotonic() + p > end:
            break
        await asyncio.sleep(p)
        try:
            async with _mdc(d, ip, net) as m:
                ok, v = await m.ask(0x11)
                seen = v[:1] if ok else seen
        except Shut:
            seen = None      # gone from the network: what it said before that no longer counts
        except (Silent, Cut):
            pass
        if seen == code:
            return {"ok": True, "say": f"{n} is {'on' if want else 'off'}."}
    if seen is not None:
        return {"ok": False, "error": f"{n} took the order but says it is still {'off' if want else 'on'}. Look at the display and try again."}
    return {"ok": True, "sure": False, "say": f"{n} is starting. Look again in a minute." if want else f"Sent. {n} left the network, as it does when it goes off with Network Standby off."}


async def _mdc_wake(d: dict, ip: str, net, n: str) -> dict:
    await net.wake(_mac(d, ip))      # [MDC] 2.1.11: with Network Standby off only Wake-on-LAN can switch it on
    end = time.monotonic() + WAKE_MDC
    for _ in range(WAKE_TRIES):
        if time.monotonic() >= end:
            break
        await asyncio.sleep(STATE_STEP * 2)
        with contextlib.suppress(Silent, Cut, Shut):
            async with _mdc(d, ip, net) as m:
                ok, v = await m.ask(0x11)
                if ok and v[:1] == b"\1":
                    return {"ok": True, "say": f"{n} is on."}
                if ok:
                    await m.ask(0x11, b"\1")
    return {"ok": True, "sure": False, "say": f"The wake-up call was sent, but {n} does not answer yet. Look again in a minute. If it stays off, switch it on by hand and set Network Standby to On."}


async def _read(m: Mdc, cmd: int, good, pauses: tuple = ()) -> bytes | None:
    """Read back until it is as wanted → the last value the display gave."""
    v = None
    for p in pauses or READ_PAUSES:
        await asyncio.sleep(p)
        ok, got = await m.ask(cmd)
        v = got if ok else v
        if v is not None and good(v):
            break
    return v


async def _mdc_order(d: dict, key: str, value, net) -> dict:
    ip, n = await _ip(d, net), d.get("name") or "The display"
    if key == "power":
        if _flip(value):
            async with _mdc(d, ip, net) as m:
                ok, v = await m.ask(0x11)
                if not ok:
                    raise Trouble(f"{n} does not tell whether it is on. Choose on or off.")
                value = v[:1] != b"\1"
        return await _mdc_power(d, ip, net, _want(value, False), n)
    if key == "wake":
        if not _mac(d, ip):
            raise Trouble("BUCS needs the network address (MAC) of this display to wake it. Add it under EDIT.")
        return await _mdc_wake(d, ip, net, n)
    if key in LEVELS:
        try:
            level = round(float(value))
        except (TypeError, ValueError, OverflowError):
            level = -1
        if not 0 <= level <= 100:
            raise Trouble("Please give a number from 0 to 100.")
    elif key == "input":
        code = next((c for c, (k, label) in INPUTS.items() if str(value).strip().lower() in (k, label.lower())), None)
        if code is None:
            raise Trouble("Please choose one of the inputs in the list.")
    elif key == "picture_mode":
        code = next((c for c in MODES if str(c) == str(value).strip()), None)
        if code is None:
            raise Trouble("Please choose one of the picture modes in the list.")
    elif key == "message":
        value = str(value or "").strip()
        if len(value.encode()) > 232 or not (value.isprintable() or not value):      # [MDC] 2.1.63: up to 232 bytes
            raise Trouble("Please write one line of up to 232 letters. Letters outside English count two or three times.")
    elif key == "url":
        value = _web(value, 200)      # [MDC] 2.1.C7.82: ASCII, 200 characters
    async with _mdc(d, ip, net) as m:
        if key == "restart":
            ok, _ = await m.ask(0x11, b"\2")
            return {"ok": True, "sure": False, "say": f"{n} accepted it and starts again. Look again in about a minute."} if ok else _nak(n, "the restart")
        if key in LEVELS:
            cmd, label, _ = LEVELS[key]
            ok, _ = await m.ask(cmd, bytes([level]))
            if not ok:
                return _nak(n, label.lower())
            v = await _read(m, cmd, lambda v: v[:1] == bytes([level]))
            if v is None or not v or v[0] > 100:
                return {"ok": True, "sure": False, "say": f"{n} accepted it, but does not tell the value."}
            return {"ok": True, "say": f"{label} {v[0]}."} if v[0] == level else {"ok": False, "error": f"{n} took the order, but {label.lower()} is still {v[0]}."}
        if key in ("mute", "picture", "network_standby"):
            cmd, turn, words = {"mute": (0x13, 0, ("The sound is off.", "The sound is on.")), "picture": (0xF9, 1, ("The picture is on.", "The picture is off.")),
                                "network_standby": (0xB5, 0, ("BUCS can now switch it on over the network.", "BUCS can't switch it on over the network any more."))}[key]
            ok, v = await m.ask(cmd)
            if not ok or not v or v[0] > 1:
                return _nak(n, "this")
            want = _want(value, bool(v[0] ^ turn))      # F9 counts the other way round: 0 is on
            code = bytes([want ^ turn])
            ok, _ = await m.ask(cmd, code)
            if not ok:
                return _nak(n, "this")
            v = await _read(m, cmd, lambda v: v[:1] == code)
            return {"ok": True, "say": words[0 if want else 1]} if v and v[:1] == code else {"ok": False, "error": f"{n} took the order, but nothing changed."}
        if key == "input":
            return await _input(m, ip, code, n)
        if key == "picture_mode":
            ok, _ = await m.ask(0x71, bytes([code]))
            if not ok:
                _no[(ip, f"mode{code}")] = time.monotonic() + FORGET
                return {"ok": False, "error": f"{n} does not offer {MODES[code]} for what it shows now."}
            v = await _read(m, 0x71, lambda v: v[:1] == bytes([code]))
            return {"ok": True, "say": f"Picture mode {MODES[code]}."} if v and v[0] == code else {"ok": False, "error": f"{n} took the order, but the picture mode did not change."}
        if key == "message":
            return await _message(m, value, n)
        if key == "url":
            return await _launcher(m, ip, value, n)
        if key in REMOTE:
            ok, _ = await m.ask(0xB0, bytes([REMOTE[key][0]]))
            if not ok:
                _no[(ip, "remote")] = time.monotonic() + FORGET
                return {"ok": False, "error": f"{n} does not take remote keys over the network."}
            return {"ok": True}      # the display confirms that it took the key; what the key did can't be read
    raise Trouble("This display has no such button.")


async def _input(m: Mdc, ip: str, code: int, n: str) -> dict:
    k, label = INPUTS[code]
    ok, _ = await m.ask(0x14, bytes([code]))
    if not ok:
        _no[(ip, "input" + k)] = time.monotonic() + FORGET
        return {"ok": False, "error": f"{n} has no {label}, or can't change to it now. BUCS takes it off the list for a while."}
    for x in [x for x in _no if x[0] == ip and x[1] in LEVELS | {"picture_mode": 0, "picture": 0}]:
        del _no[x]      # what can be set in the picture depends on the input
    v = await _read(m, 0x14, lambda v: bool(v) and SAME.get(v[0], v[0]) == code, INPUT_PAUSES)
    if v and SAME.get(v[0], v[0]) == code:
        return {"ok": True, "say": f"{n} shows {label}."}
    return {"ok": False, "error": f"{n} took the order, but shows {_name(v[0])}. Is something connected to {label} and switched on?"} if v else {"ok": True, "sure": False, "say": f"{n} accepted it, but does not tell its input."}


async def _message(m: Mdc, text: str, n: str) -> dict:
    """[MDC] 2.1.63: on, start and end as hour (1 to 12), minute, 0 PM or 1 AM, then place, motion, size and colours, then the text."""
    ok, v = await m.ask(0x63)
    if not ok or len(v) < 17:
        return _nak(n, "the message")
    if text:
        look = bytearray(v[7:17])      # the place and the colours chosen at the display stay
        if look[6] == look[7]:
            look[6], look[7] = 1, 0      # white on black instead of black on black
        if look[8] not in (3, 4, 5):
            look[8] = 5      # not flashing
        data = b"\1" + bytes([12, 0, 1, 11, 59, 0]) + bytes(look) + text.encode()      # from 12:00 AM to 11:59 PM: all day
    else:
        data = b"\0" + v[1:]
    ok, _ = await m.ask(0x63, data)
    if not ok:
        return _nak(n, "the message")
    v = await _read(m, 0x63, lambda v: len(v) >= 17 and v[0] == bool(text)) or b""
    got = v[17:].rstrip(b"\0")
    if len(v) < 17 or v[0] != bool(text) or text and not (got and text.encode().startswith(got)):
        return {"ok": False, "error": f"{n} took the message, but does not show it."}
    if not text:
        return {"ok": True, "say": "The message is gone."}
    return {"ok": True, "say": "The message is on the screen." if got == text.encode() else f"The message is on the screen, but this display shows only its first {len(got.decode('utf-8', 'ignore'))} letters."}


async def _launcher(m: Mdc, ip: str, url: str, n: str) -> dict:
    """[MDC] 2.1.C7: the address (82), then the player (81: 1 is the URL Launcher), then the input. [MAN] page 54: the launcher works only when "Play via" is set to it."""
    ok, _ = await m.ask(0xC7, b"\x82" + url.encode())
    if ok:
        ok, v = await m.ask(0xC7, b"\x82")
    if not ok or v.rstrip(b"\0") != url.encode():
        return {"ok": False, "error": f"{n} did not keep this address. Change to HDMI first and try again."}
    ok, v = await m.ask(0xC7, b"\x81")
    if ok and v[:1] != b"\1":
        ok, _ = await m.ask(0xC7, b"\x81\1")
        if not ok:
            return {"ok": False, "error": f"The address is stored, but {n} can't change its player while that is running. Change to HDMI and try again."}
    r = await _input(m, ip, 0x63, n)
    return {**r, "say": f"{n} opens its URL Launcher with this address. A display of this kind wants the address of a signage web app; a normal page may stay empty."} if r["ok"] else r


# ── TV: the websocket ─────────────────────────────────────────────
class _Pinned(ClientConnection):
    """Looks at the TV's certificate after TLS stands and before the address with the token goes out."""
    want, seen = "", ""

    async def handshake(self, *a, **k) -> None:
        o = self.transport.get_extra_info("ssl_object")
        self.seen = hashlib.sha256(o.getpeercert(True)).hexdigest() if o else ""
        if self.want and not hmac.compare_digest(self.want, self.seen):
            raise NotPaired("This TV shows another certificate than when it was paired, so BUCS did not send its key. If the TV was reset or replaced, press PAIR again.")
        await super().handshake(*a, **k)


def _event(raw) -> dict:
    try:
        e = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        e = None
    if not isinstance(e, dict):
        raise Trouble("The TV gave an answer BUCS can't read. Is this really a Samsung TV from 2016 or later?")
    return e


@contextlib.asynccontextmanager
async def _tv(d: dict, ip: str, net, wait: float):
    """An open channel. The TV speaks first: ms.channel.connect (with the token), or ms.channel.unauthorized, or ms.channel.timeOut ([SMP], [HA] bridge.py)."""
    n, token = d.get("name") or "The TV", str(d.get("token") or "")
    token = _fresh.get((ip, _mark(token)), token)
    name = quote(base64.b64encode(b"BUCS").decode(), safe="")
    host = f"[{ip}]" if ":" in ip else ip
    ways = [(True, WS_TLS)] + ([] if token or d.get("tls_pin") else [(False, WS_PLAIN)])      # a paired TV is never spoken to in the open
    async with _lock(ip):
        ws = None
        for secure, port in ways:
            def make(*a, _s=secure, **k):
                c = _Pinned(*a, **k)
                c.want = str(d.get("tls_pin") or "") if _s else ""
                return c
            url = f"{'wss' if secure else 'ws'}://{host}:{port}/api/v2/channels/samsung.remote.control?name={name}" + (f"&token={quote(token, safe='')}" if token and secure else "")
            try:      # host and port are given once more, so that no redirect can lead anywhere else
                ws = await connect(url, host=ip, port=port, ssl=net.tls_own_cert() if secure else None, create_connection=make, open_timeout=OPEN, close_timeout=0.5, ping_interval=None, proxy=None,
                                   compression=None, max_size=1 << 20, user_agent_header=None, logger=_quiet)
                break
            except Trouble:
                raise
            except (OSError, asyncio.TimeoutError, WebSocketException, EOFError):
                continue
        if ws is None:
            raise Shut(f"{n} takes no orders over the network at the moment. Is it on? BUCS must be in the same network part as the TV.")
        try:
            ws.data = await _hello(ws, wait, n)
            new = str(ws.data.get("token") or "")
            if new and token and new != token:
                _fresh[(ip, _mark(d.get("token")))] = new
            yield ws
        except ConnectionClosed:
            raise Cut(f"{n} closed the connection. Try again in a moment.") from None
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(ws.close(), 1.5)
            with contextlib.suppress(Exception):
                ws.transport.abort()


async def _hello(ws, wait: float, n: str) -> dict:
    end = time.monotonic() + wait
    while True:
        try:
            e = _event(await asyncio.wait_for(ws.recv(), max(0.01, end - time.monotonic())))
        except asyncio.TimeoutError:
            raise Silent(f"{n} did not let BUCS in. If it asks on its screen, choose Allow there and try again.") from None
        except ConnectionClosed:
            raise NotPaired(f"{n} closed the door. On the TV open Device Connection Manager, Device List, allow BUCS or remove it there, then press PAIR again.") from None
        what = e.get("event")
        if what == "ms.channel.connect":
            return e["data"] if isinstance(e.get("data"), dict) else {}
        if what == "ms.channel.unauthorized":
            raise NotPaired(f"{n} does not allow BUCS. Press PAIR and choose Allow on the TV. If it does not ask: Device Connection Manager, Device List, remove BUCS there.")
        if what == "ms.channel.timeOut":
            raise NotPaired(f"{n} waited, but nobody chose Allow. Wake the TV with its own remote, then press PAIR and choose Allow.")


async def _hear(ws, seconds: float, what: str = "") -> dict | None:
    """Listen for one event. A fault the TV reports becomes words."""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        try:
            e = _event(await asyncio.wait_for(ws.recv(), left))
        except asyncio.TimeoutError:
            break
        if e.get("event") == "ms.error":
            said = str((e.get("data") if isinstance(e.get("data"), dict) else {}).get("message") or "")
            if "ms.remote.control" in said:      # [HA] bridge.py _remote_event: such a set wants the encrypted PIN pairing
                raise Trouble("This TV wants an older kind of pairing that BUCS can't do. If the TV also offers DLNA or SmartThings, use Home Assistant for its keys.")
            raise Trouble("The TV did not understand this order.")
        if what and e.get("event") == what:
            return e
    return None


async def _press(ws, key: str, cmd: str = "Click") -> None:
    await ws.send(json.dumps({"method": "ms.remote.control", "params": {"Cmd": cmd, "DataOfCmd": key, "Option": "false", "TypeOfRemote": "SendRemoteKey"}}))      # [TOX] getCommandByKey


async def _emit(ws, event: str, data) -> None:
    await ws.send(json.dumps({"method": "ms.channel.emit", "params": {"event": event, "to": "host", "data": data}}))      # [TOX] getMsgInstalledApp, getMsgLaunchApp


async def _list_apps(ws, ip: str) -> None:
    """Asked once in an hour, on a connection that is open anyway. Some TVs never answer it ([HA] media_player.py APP_LIST_DELAY)."""
    if time.monotonic() - _apps.get(ip, (-1e9, []))[0] < 3600:
        return
    await _emit(ws, "ed.installedApp.get", "")
    e = await _hear(ws, APP_WAIT, "ed.installedApp.get")
    data = e.get("data") if e else None
    data = data.get("data") if isinstance(data, dict) else None
    apps = [(str(a["appId"])[:80], str(a["name"])[:60], a.get("app_type")) for a in data if isinstance(a, dict) and a.get("appId") and a.get("name")] if isinstance(data, list) else []
    _apps[ip] = (time.monotonic(), sorted(apps, key=lambda a: a[1].lower())[:120])


# ── TV: what it tells about itself ────────────────────────────────
async def _info(ip: str, net) -> dict | None:
    """http://ip:8001/api/v2/ needs no pairing and shows nothing on the TV. None: nobody answers there."""
    host = f"[{ip}]" if ":" in ip else ip
    for url in (f"http://{host}:{REST_PORT}/api/v2/", f"https://{host}:{WS_TLS}/api/v2/"):      # [HA] async_get_device_info tries both
        try:
            r = await asyncio.wait_for(net.http("GET", url, timeout=LOOKUP, verify=False), LOOKUP + 0.5)      # the TV signs its own certificate; nothing secret is asked or sent here
            j = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, OSError, ValueError, asyncio.TimeoutError):
            continue
        if isinstance(j, dict) and isinstance(j.get("device"), dict):
            mac = str(j["device"].get("wifiMac") or "")
            if F_MAC.fullmatch(mac):
                _macs[ip] = mac
            return j
    return None


def _on(info: dict) -> bool | None:
    s = info["device"].get("PowerState")
    return None if s is None else s == "on"


def _old(info: dict) -> bool:
    """[HA] model_requires_encryption: H and J in the fifth place of the model name (UE48JU6400)."""
    return str(info["device"].get("modelName") or "")[4:5] in ("H", "J")


def _yes(info: dict, what: str) -> bool | None:
    v = info["device"].get(what)
    if v is None:
        with contextlib.suppress(ValueError, TypeError):
            j = json.loads(info.get("isSupport") or "{}")
            v = j.get(what) if isinstance(j, dict) else None
    return None if v is None else str(v).lower() == "true"


# key → (key of the TV, label, group). Names: https://www.home-assistant.io/integrations/samsungtv/ "Full keycodes list"
KEYS = {"volume_up": ("KEY_VOLUP", "Volume up", "sound"), "volume_down": ("KEY_VOLDOWN", "Volume down", "sound"), "mute": ("KEY_MUTE", "Mute or sound on", "sound"),
        "up": ("KEY_UP", "Up", "keys"), "left": ("KEY_LEFT", "Left", "keys"), "ok": ("KEY_ENTER", "OK", "keys"), "right": ("KEY_RIGHT", "Right", "keys"), "down": ("KEY_DOWN", "Down", "keys"),
        "back": ("KEY_RETURN", "Back", "keys"), "home": ("KEY_HOME", "Home", "keys"), "menu": ("KEY_MENU", "Menu", "keys"), "exit": ("KEY_EXIT", "Exit", "keys"), "info": ("KEY_INFO", "Info", "keys"),
        "guide": ("KEY_GUIDE", "Guide", "keys"), "source": ("KEY_SOURCE", "Show the list of inputs", "input"), "hdmi": ("KEY_HDMI", "Change to HDMI", "input"), "tv": ("KEY_TV", "Change to TV", "input"),
        "play": ("KEY_PLAY", "Play", "play"), "pause": ("KEY_PAUSE", "Pause", "play"), "stop": ("KEY_STOP", "Stop", "play"), "rewind": ("KEY_REWIND", "Rewind", "play"), "forward": ("KEY_FF", "Fast forward", "play"),
        "channel_up": ("KEY_CHUP", "Channel up", "keys"), "channel_down": ("KEY_CHDOWN", "Channel down", "keys"), **{f"digit_{i}": (f"KEY_{i}", str(i), "keys") for i in range(10)}}
TV_KEYS = {"power", "wake", "number", "type", "link", "app", *KEYS}
BROWSER = "org.tizen.browser"


async def _tv_status(d: dict, net) -> dict:
    ip, n = await _ip(d, net), d.get("name") or "The TV"
    info, media = await asyncio.gather(_info(ip, net), _media(d, net))
    if info is None:
        wake = [control("wake", "button", "Try to wake the TV", group="power")] if _mac(d, ip) else []
        if media:
            return {"online": True, "detail": "Playing on it works, but it takes no remote keys", "controls": _join([], media, TV_KEYS)}
        return {"online": False, "detail": f"{n} does not answer. Is it switched on and in the same network?", "controls": wake}
    on, dev = _on(info), info["device"]
    model = str(dev.get("modelName") or "")[:60]
    more = {"state": {"on": on, "model": model or None}, "learned": {k: v for k, v in (("mac", _macs.get(ip)), ("model", model)) if v}}
    if _old(info):
        return {"online": True, "detail": "This TV is from 2014 or 2015 and wants an older kind of pairing that BUCS can't do", "controls": _join([], media, TV_KEYS), **more}
    if _yes(info, "TokenAuthSupport") and not (d.get("token") or d.get("tls_pin")):
        return {"online": True, "auth": False, "detail": "Not paired yet. Press PAIR and choose Allow on the TV", "controls": _join([], media, TV_KEYS), **more}
    if _yes(info, "remote_available") is False:
        return {"online": True, "detail": "This TV says that it takes no remote keys", "controls": _join([], media, TV_KEYS), **more}
    own = [control("power", "button", "Power off", group="power", ask="the TV goes off") if on is None else control("power", "toggle", "Power", on, group="power", ask="the TV goes off" if on else None)]
    if on is not False:
        own += [control(k, "button", label, group=g, ask=ASK_INPUT if k in ("hdmi", "tv") else None) for k, (_, label, g) in KEYS.items()]
        own.append(control("number", "text", "Channel number", group="keys"))
        own.append(control("link", "text", "Open a web address in the TV browser", group="play"))
        if _yes(info, "ImeSyncedSupport"):
            own.append(control("type", "text", "Type into the open text field", group="keys"))
        if apps := _apps.get(ip, (0, []))[1]:
            own.append(control("app", "choice", "Open an app", options=[[a, t] for a, t, _ in apps], group="play"))
    return {"online": True, "detail": ("On" if on else "Off, waiting on the network" if on is False else "Answers") + (f" · {model}" if model else ""),
            "controls": _join(own, media, TV_KEYS), **more}


# ── TV: orders ────────────────────────────────────────────────────
async def _until(ip: str, net, want: bool, tries: int) -> bool | None:
    """Watch PowerState. None: the TV does not tell it, or does not answer."""
    on, end = None, time.monotonic() + WAKE_TV
    for _ in range(tries):
        if time.monotonic() >= end:
            break
        await asyncio.sleep(STATE_STEP)
        info = await _info(ip, net)
        on = _on(info) if info else None
        if on is want or info is None and not want:
            break
    return on


async def _tv_on(d: dict, ip: str, net, n: str) -> dict:
    mac, info = _mac(d, ip), await _info(ip, net)
    if info and _on(info) is not False:
        return {"ok": True, "say": f"{n} is already on."}
    if not mac and not info:
        raise Trouble(f"{n} does not answer, and BUCS does not know its network address (MAC) to wake it. Switch it on once with its own remote, or add the address under EDIT.")
    if mac:
        await net.wake(mac)
        on = await _until(ip, net, True, WAKE_TRIES if not info else STATE_TRIES // 2)
        info = await _info(ip, net)
        if on or info and _on(info) is not False:
            return {"ok": True, "say": f"{n} is on."}
    if info:      # in standby but still on the network: the power key switches over, so it goes out only right after the TV said "standby"
        async with _tv(d, ip, net, HELLO) as ws:
            info = await _info(ip, net)
            if info and _on(info) is False:
                await _press(ws, "KEY_POWER")
                await _hear(ws, KEY_REST)
        if await _until(ip, net, True, STATE_TRIES):
            return {"ok": True, "say": f"{n} is on."}
    return {"ok": False, "error": f"The wake-up call was sent, but {n} does not answer. Switch it on with its own remote. Some TVs must allow it: Settings, Network, Expert Settings, Power On with Mobile. A TV on a network cable needs the MAC of its cable socket under EDIT."}


async def _tv_off(d: dict, ip: str, net, info: dict, n: str) -> dict:
    async with _tv(d, ip, net, HELLO) as ws:
        if _yes(info, "FrameTVSupport"):      # [HA] _async_send_power_off: a short press only changes a Frame to its art; it wants the key held for 4 seconds
            with contextlib.suppress(ConnectionClosed):      # it may go off, and hang up, while the key is still held
                for _ in range(40):
                    await _press(ws, "KEY_POWER", "Press")
                    await asyncio.sleep(HOLD_STEP)
                await _press(ws, "KEY_POWER", "Release")
        else:
            await _press(ws, "KEY_POWER")      # since 2016 the key for off is KEY_POWER too
        with contextlib.suppress(ConnectionClosed):
            await _hear(ws, KEY_REST)
    on = await _until(ip, net, False, STATE_TRIES)
    if on:
        return {"ok": False, "error": f"{n} took the key but says it is still on. Try again, or use its own remote."}
    if on is False or _on(info) is not None:
        return {"ok": True, "say": f"{n} is off."}
    return {"ok": True, "sure": False, "say": f"Sent. {n} does not tell whether it is off."}


async def _launch(ws, ip: str, net, app: str, kind: str, meta: str, what: str) -> dict:
    await _emit(ws, "ed.apps.launch", {"appId": app, "action_type": kind, **({"metaTag": meta} if meta else {})})
    e = await _hear(ws, LAUNCH, "ed.apps.launch")      # [SMP] event_ed_apps_launch.json: data 200 is a yes
    no = {"ok": False, "error": f"The TV did not open {what}. Some newer Samsung TVs refuse this over the network; open it with the remote instead."}
    if e and e.get("data") == 200:
        return {"ok": True, "say": f"The TV opened {what}."}
    if e and isinstance(e.get("data"), int):
        return no
    host = f"[{ip}]" if ":" in ip else ip
    with contextlib.suppress(httpx.HTTPError, OSError, ValueError, asyncio.TimeoutError):
        r = await asyncio.wait_for(net.http("GET", f"http://{host}:{REST_PORT}/api/v2/applications/{quote(app, safe='.')}", timeout=LOOKUP, verify=False), LOOKUP + 0.5)      # [SMP] rest_app_status.json
        j = r.json() if r.status_code == 200 else {}
        if isinstance(j, dict) and isinstance(j.get("visible"), bool):
            return {"ok": True, "say": f"{what[:1].upper() + what[1:]} is open on the TV."} if j["visible"] else no
    return {"ok": True, "sure": False, "say": "Sent. The TV did not say whether it opened. Newer Samsung TVs may refuse it."}


async def _tv_order(d: dict, key: str, value, net) -> dict:
    ip, n = await _ip(d, net), d.get("name") or "The TV"
    if key == "wake":
        return await _tv_on(d, ip, net, n)
    if key == "link":
        value = _web(value)
    elif key == "number" and not re.fullmatch(r"[0-9]{1,5}", value := str(value if value is not None else "").strip()):
        raise Trouble("Please type a channel number, for example 105.")
    elif key == "type" and (not isinstance(value, str) or not 0 < len(value) <= 300 or not value.isprintable()):
        raise Trouble("Please type a text of 1 to 300 characters in one line.")
    app = next((a for a in _apps.get(ip, (0, []))[1] if str(value) in a[:2]), None) if key == "app" else None
    if key == "app" and not app:
        raise Trouble("Please choose one of the apps in the list. If the list is empty, press any key first; BUCS then asks the TV for its apps.")
    info = await _info(ip, net)
    on = _on(info) if info else False
    if key == "power":
        want = _want(value, on is not False)
        if want:
            return await _tv_on(d, ip, net, n)
        if on is False:
            return {"ok": True, "say": f"{n} is already off."} if info else {"ok": True, "sure": False, "say": f"{n} does not answer, so it is most likely off already."}
        return await _tv_off(d, ip, net, info, n)
    if not info:
        raise Trouble(f"{n} does not answer. Is it switched on and in the same network?")
    if on is False:
        raise Trouble(f"{n} is off. Switch it on first.")
    if _old(info):
        raise Trouble("This TV is from 2014 or 2015 and wants an older kind of pairing that BUCS can't do.")
    async with _tv(d, ip, net, HELLO) as ws:
        res = dict(SENT)
        if key == "link":
            res = await _launch(ws, ip, net, BROWSER, "NATIVE_LAUNCH", value, "the web address")
        elif key == "app":
            res = await _launch(ws, ip, net, app[0], "DEEP_LINK" if app[2] == 2 else "NATIVE_LAUNCH", "", app[1])      # [TOX] getMsgLaunchApp
        elif key == "type":
            await ws.send(json.dumps({"method": "ms.remote.control", "params": {"Cmd": base64.b64encode(value.encode()).decode(), "DataOfCmd": "base64", "TypeOfRemote": "SendInputString"}}))      # [TOX]
            await _hear(ws, KEY_REST)
            res["say"] = "Sent. It appears only when a text field is open on the TV."
        else:
            for i, k in enumerate([f"KEY_{c}" for c in value] + ["KEY_ENTER"] if key == "number" else [KEYS[key][0]]):
                await asyncio.sleep(DIGIT_STEP if i else 0)
                await _press(ws, k)
            await _hear(ws, KEY_REST)      # also gives the TV time to take the key before the line closes
        with contextlib.suppress(Trouble, ConnectionClosed):
            await _list_apps(ws, ip)
        return res


# ── the shape every driver has ────────────────────────────────────
async def status(d: dict, net) -> dict:
    return await (_mdc_status if d.get("kind") == "samsungmdc" else _tv_status)(d, net)


async def order(d: dict, key: str, value, net) -> dict:
    mdc, key = d.get("kind") == "samsungmdc", str(key)
    if key not in (MDC_KEYS if mdc else TV_KEYS):
        return await _media_order(d, key, value, net)
    return await (_mdc_order if mdc else _tv_order)(d, key, value, net)


async def pair_start(d: dict, net) -> dict:
    """Only looks whether the TV can be paired. The question appears on the TV when pair_finish calls it."""
    ip = await _ip(d, net)
    info = await _info(ip, net)
    if not info:
        return {"ok": False, "error": "The TV does not answer. Switch it on with its own remote and try again."}
    if _old(info):
        return {"ok": False, "error": "This TV is from 2014 or 2015 and wants an older kind of pairing that BUCS can't do."}
    if _on(info) is False:
        return {"ok": False, "error": "The TV is off. Switch it on with its own remote, so that you can see its question, and try again."}
    return {"ok": True, "wait": "Look at the TV. It asks whether BUCS may connect. Choose Allow with its own remote within 30 seconds."}


async def pair_finish(d: dict, code: str, net) -> dict:
    """Waits while the person chooses. Returns the token and the fingerprint of the TV's certificate, and under "learned" the plain fields BUCS found out."""
    ip = await _ip(d, net)
    try:
        async with _tv({"name": d.get("name")}, ip, net, PAIR_WAIT) as ws:
            token = str(ws.data.get("token") or "")
            with contextlib.suppress(Trouble, ConnectionClosed):
                await _list_apps(ws, ip)
            out = {"ok": True, "secrets": {k: v for k, v in (("token", token), ("tls_pin", ws.seen)) if v}}
    except Trouble as e:
        return {"ok": False, "error": str(e)}
    return {**out, "learned": {"mac": _macs[ip]}} if ip in _macs else out


# ── finding ───────────────────────────────────────────────────────
# Signage begins with other letters than televisions (UE, UN, QE, QN, GU ...). Series from the model table in [MDC] 2.1.10; "QE" is both, a signage one ends after the size letter (QE43R, QE55T).
SIGNAGE = re.compile(r"LH\d\d|(?:QB|QM|QH|QP|OM|OH|DB|DM|DH|DC|PM|PH|VM|VH|SH|BE)\d\d|QE\d\d[NRT](?![A-Z0-9])", re.I)


async def _find_mdc(ip: str, net) -> dict | None:
    """Port 1515 is asked for the power state with the two usual IDs. That changes nothing."""
    try:
        async with _mdc({}, ip, net) as m:
            ok, v = await m.ask(0x8A)
            return {"kind": "samsungmdc", "model": v.rstrip(b"\0 ").decode("ascii", "replace")[:40] if ok else "", "display_id": str(m.id), "sure": 3}
    except NeedPin:
        return {"kind": "samsungmdc", "model": "", "needs_pin": True, "sure": 3}
    except Trouble:
        return None


async def find(ip: str, net) -> dict | None:
    try:
        ip = await _ip({"host": ip}, net)
    except Trouble:
        return None
    mdc, info = await asyncio.gather(_find_mdc(ip, net), _info(ip, net))
    dev = info["device"] if info else {}
    samsung = "samsung" in " ".join(str(x) for x in (dev.get("type"), dev.get("description"), info.get("type"))).lower() if info else False
    model = str(dev.get("modelName") or "")[:60]
    more = {"mac": _macs[ip]} if samsung and ip in _macs else {}
    if mdc:
        model = mdc["model"] or model
        return {**mdc, **more, "model": model, "name": f"Samsung {model}".strip() if model else "Samsung display"}
    if not samsung:
        return None
    if SIGNAGE.match(model):      # a signage display whose network control is still off: say it now, with what to switch on there
        return {"kind": "samsungmdc", "name": f"Samsung {model}", "model": model, "note": SETUP, "sure": 2, **more}
    if _old(info):
        return None
    name = str(dev.get("name") or info.get("name") or "").removeprefix("[TV] ").strip()[:60]
    return {"kind": "samsungtv", "name": name or "Samsung TV", "model": model, "sure": 3, **more}
