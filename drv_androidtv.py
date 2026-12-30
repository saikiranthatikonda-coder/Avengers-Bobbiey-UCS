"""ANDROID TV and GOOGLE TV (Sony, TCL, Xiaomi, OnePlus, Philips, many set-top boxes): the remote control that Google's own phone app uses, "Remote v2".

What it does: pairs once with the 6 characters the TV shows (port 6467), then presses keys, opens apps by their https address, types text and reads
power, volume, mute and the app in front (port 6466). Both sides prove themselves with a certificate; BUCS makes its own at pairing and remembers the TV's.
What it can't do: set the volume to a number (the protocol only has louder, quieter and mute), read whether something plays, start apps by name, or work with
Fire TV (it has no such service). The TV confirms power, volume, mute and the app in front. It never confirms a key, so BUCS says "sent" there.
Some TVs (Xiaomi, TCL) leave the network when they are off and can't be switched on from here.

A link is kept for a few seconds after an order, so that the next press is quick, and is then closed by a timer. close() ends everything at once.

Own code, written from these descriptions of the protocol:
  https://raw.githubusercontent.com/tronikos/androidtvremote2/main/src/androidtvremote2/polo.proto            (message numbers of the pairing, from Google's Apache-2.0 project)
  https://raw.githubusercontent.com/tronikos/androidtvremote2/main/src/androidtvremote2/remotemessage.proto   (message and key numbers)
  https://raw.githubusercontent.com/tronikos/androidtvremote2/main/src/androidtvremote2/remote.py             (order of messages, feature bits, pings)
  https://android.googlesource.com/platform/external/google-tv-pairing-protocol/+/refs/heads/master/java/src/com/google/polo/pairing/PoloChallengeResponse.java   (the secret)
  https://github.com/Aymkdn/assistant-freebox-cloud/wiki/Google-TV-(aka-Android-TV)-Remote-Control-(v2)       (bytes seen on the wire)"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import re
import secrets
import ssl
import tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from devdrive import Trouble, control, plain

PORT, PAIR_PORT = 6466, 6467      # …/androidtvremote2/androidtv_remote.py: api_port, pair_port
READY, CONFIRM, ANSWER, SETTLE, REFUSAL, WARM, PAIR_KEEP, WAKE = 6.0, 5.0, 2.5, 0.8, 0.12, 8.0, 180.0, 20.0      # seconds. The TV pings every 5 s and hangs up after 3 pings without an answer (remote.py), so WARM stays below that.
PING, KEY, IME, POWER, VOLUME, LINK = 1, 2, 4, 32, 64, 512      # what a TV can do: class Feature in remote.py
SHORT, HOLD, RELEASE = 3, 1, 2      # RemoteDirection in remotemessage.proto
UNSURE = {"ok": True, "sure": False, "say": "Sent. This device does not confirm it."}
F_MAC = re.compile(r"[0-9A-Fa-f]{2}([:-]?[0-9A-Fa-f]{2}){5}")

KINDS = {"androidtv": {"label": "Android TV / Google TV", "control": True, "icon": "tv", "pair": "code",
                       "note": "Sony, TCL, Xiaomi, OnePlus, Philips and many set-top boxes. Switch the TV on, press PAIR and type the 6 characters it shows. Not for Fire TV.",
                       "fields": [{"key": "host", "label": "IP / hostname", "type": "text", "required": True},
                                  {"key": "mac", "label": "Network address (MAC), optional: lets BUCS try to wake the TV", "type": "text"}]}}

# key: (number in RemoteKeyCode of remotemessage.proto, which are Android's own KeyEvent numbers; label; group)
KEYS = {"volume_up": (24, "Volume up", "sound"), "volume_down": (25, "Volume down", "sound"),
        "up": (19, "Up", "keys"), "left": (21, "Left", "keys"), "ok": (23, "OK", "keys"), "right": (22, "Right", "keys"), "down": (20, "Down", "keys"),
        "ok_long": (23, "Hold OK", "keys"), "back": (4, "Back", "keys"), "home": (3, "Home", "keys"), "settings": (176, "Settings", "keys"),
        "play_pause": (85, "Play or pause", "play"), "play": (126, "Play", "play"), "pause": (127, "Pause", "play"), "stop": (86, "Stop", "play"),
        "previous": (88, "Previous", "play"), "next": (87, "Next", "play"), "rewind": (89, "Rewind", "play"), "forward": (90, "Fast forward", "play"),
        "channel_up": (166, "Channel up", "keys"), "channel_down": (167, "Channel down", "keys"),
        **{f"digit_{n}": (7 + n, str(n), "keys") for n in range(10)},
        "source": (178, "Choose the input", "input")}
ASK = {"source": "the picture can change or go dark"}
ASK_OFF = "the TV goes dark, and some TVs can't be switched on again from here"

# Each address names the TV app as its own in https://<host>/.well-known/assetlinks.json (read 30 Dec 2026). Package names of the TV apps: python-androidtv (MIT), constants.py
APPS = [("https://www.youtube.com", "YouTube", "com.google.android.youtube.tv"), ("https://www.netflix.com", "Netflix", "com.netflix.ninja"),
        ("https://app.primevideo.com", "Prime Video", "com.amazon.amazonvideo.livingroom"), ("https://www.hotstar.com", "Hotstar", "in.startv.hotstar")]
NAMES = {**{p: n for _, n, p in APPS}, "com.google.android.tvlauncher": "Home screen", "com.google.android.apps.tv.launcherx": "Home screen", "com.android.tv.settings": "Settings", "org.droidtv.playtv": "Live TV"}


class NotPaired(Trouble):
    """The TV is there, but BUCS may not speak to it (any more)."""


class Gone(OSError):
    """The TV hung up."""


# ── protobuf by hand ──────────────────────────────────────────────  https://protobuf.dev/programming-guides/encoding/
def varint(n: int) -> bytes:
    out = b""
    while True:
        b, n = n & 127, n >> 7
        out += bytes([b | (128 if n else 0)])
        if not n:
            return out


def pb(*items) -> bytes:
    """(number, value) pairs as one message. Whole numbers go as varint, text and bytes with their length."""
    out = b""
    for num, v in items:
        if isinstance(v, int):
            out += varint(num << 3) + varint(v)
        else:
            v = v.encode() if isinstance(v, str) else v
            out += varint(num << 3 | 2) + varint(len(v)) + v
    return out


def _read_varint(b: bytes, i: int) -> tuple[int, int]:
    n = shift = 0
    while True:
        if i >= len(b):
            raise EOFError
        if shift > 63:
            raise ValueError("varint")
        n |= (b[i] & 127) << shift
        i, shift = i + 1, shift + 7
        if not b[i - 1] & 128:
            return n, i


def fields(b: bytes) -> dict:
    """{number: value}, the last one wins, as in protobuf. ValueError for anything that is not a message."""
    out, i = {}, 0
    try:
        while i < len(b):
            tag, i = _read_varint(b, i)
            num, wire = tag >> 3, tag & 7
            if wire == 0:
                out[num], i = _read_varint(b, i)
                continue
            size, i = _read_varint(b, i) if wire == 2 else ({1: 8, 5: 4}.get(wire, -1), i)
            if size < 0 or not num or i + size > len(b):
                raise ValueError("field")
            out[num], i = b[i:i + size], i + size
    except EOFError:
        raise ValueError("cut") from None
    return out


def sub(f: dict, num: int) -> dict:
    v = f.get(num, b"")
    return fields(v) if isinstance(v, bytes) else {}


def text(f: dict, num: int) -> str:
    v = f.get(num, b"")
    return "".join(c for c in v.decode("utf-8", "replace") if c.isprintable())[:120] if isinstance(v, bytes) else ""


def num(f: dict, n: int) -> int:
    v = f.get(n, 0)
    return v if isinstance(v, int) else 0


# ── certificates ──────────────────────────────────────────────────
def make_cert() -> tuple[str, str]:
    """A new RSA key and a certificate signed with it, as PEM text. Polo knows only RSA keys (PoloChallengeResponse.java)."""
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BUCS-" + secrets.token_hex(4))])      # own name each time, so that a TV can keep two of them apart
    now = datetime.now(timezone.utc)
    c = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(k.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=3650))
         .add_extension(x509.BasicConstraints(ca=True, path_length=0), False).add_extension(x509.SubjectAlternativeName([x509.DNSName("bucs")]), False).sign(k, hashes.SHA256()))
    return (c.public_bytes(serialization.Encoding.PEM).decode(),
            k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())


def _context(net, cert: str, key: str) -> ssl.SSLContext:
    """ssl reads certificates only from files. They live for a moment in a private folder, and the key is written there under a one-time password."""
    word = secrets.token_urlsafe(24).encode()
    k = serialization.load_pem_private_key(key.encode(), None, unsafe_skip_rsa_key_validation=True)      # it is our own key; checking it again would hold up everything for 0.1 s
    c = net.tls_own_cert()
    with tempfile.TemporaryDirectory(prefix="bucs-") as t:
        a, b = Path(t, "c.pem"), Path(t, "k.pem")
        a.write_text(cert)
        b.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.BestAvailableEncryption(word)))
        c.load_cert_chain(a, b, word)
    return c


def secret(client: x509.Certificate, server: x509.Certificate, code: str) -> bytes | None:
    """SHA-256 over both public keys and the last 4 characters. The first 2 characters are a check: None when they do not fit, so a typing mistake is found here."""
    h = hashlib.sha256()
    for c in (client, server):
        p = c.public_key()
        if not isinstance(p, rsa.RSAPublicKey):
            raise Trouble("This TV uses a kind of key BUCS can't pair with.")
        n = p.public_numbers()
        for x in (n.n, n.e):
            h.update(x.to_bytes((x.bit_length() + 7) // 8, "big"))
    h.update(bytes.fromhex(code[2:]))
    return h.digest() if h.digest()[0] == int(code[:2], 16) else None


def _peer(w: asyncio.StreamWriter) -> bytes:
    """The other side's certificate, or nothing when it has already hung up. The next read then says why."""
    try:
        return w.get_extra_info("ssl_object").getpeercert(True) or b""
    except (AttributeError, ValueError):
        return b""


# ── one connection ────────────────────────────────────────────────
class Wire:
    """Messages with their length in front, over TLS."""

    def __init__(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        self.r, self.w, self.buf, self.loop, self.timer = r, w, b"", asyncio.get_running_loop(), None
        self.server = _peer(w)
        self.pin = hashlib.sha256(self.server).hexdigest()

    def send(self, msg: bytes) -> None:
        self.w.write(varint(len(msg)) + msg)

    async def next(self, secs: float) -> bytes | None:
        """The next message, or None when the time is over."""
        end = self.loop.time() + secs
        while True:
            try:
                size, i = _read_varint(self.buf, 0)
                if size > 1 << 20:
                    raise ValueError("size")
                if len(self.buf) >= i + size:
                    msg, self.buf = self.buf[i:i + size], self.buf[i + size:]
                    return msg
            except EOFError:
                pass
            if (left := end - self.loop.time()) <= 0:
                return None
            try:
                chunk = await asyncio.wait_for(self.r.read(65536), left)
            except asyncio.TimeoutError:
                return None
            if not chunk:
                raise Gone("closed")
            self.buf += chunk

    def cut(self) -> None:
        if self.timer:
            self.timer.cancel()
        if not self.loop.is_closed():
            self.w.transport.abort()


class Link(Wire):
    """The remote control on port 6466 and everything the TV said on it."""

    def __init__(self, r, w) -> None:
        super().__init__(r, w)
        self.can = self.active = self.level = self.max = self.ime = self.field = 0
        self.on = None
        self.model = self.maker = self.app = ""
        self.muted, self.seen, self.key = False, Counter(), None

    def take(self, msg: bytes) -> None:
        f = fields(msg)
        for n in f:
            self.seen[n] += 1
        if 1 in f:      # remote_configure {code1 = features, device_info {model 1, vendor 2}}. The answer names what both can.
            c = sub(f, 1)
            i = sub(c, 2)
            self.can, self.model, self.maker = num(c, 1), text(i, 1), text(i, 2)
            self.active = self.can & (PING | KEY | IME | POWER | VOLUME | LINK)
            self.send(pb((1, pb((1, self.active), (2, pb((3, 1), (4, "1"), (5, "atvremote"), (6, "1.0.0")))))))
        if 2 in f:      # remote_set_active
            self.send(pb((2, pb((1, self.active)))))
        if 8 in f:      # remote_ping_request {val1} wants the same number back
            self.send(pb((9, pb((1, num(sub(f, 8), 1))))))
        if 20 in f:     # remote_ime_key_inject {app_info {counter 1, app_package 12}, text_field_status {counter_field 1}}
            a = sub(sub(f, 20), 1)
            self.app, self.ime, self.field = text(a, 12), num(a, 1), num(sub(sub(f, 20), 2), 1)
        if 22 in f and 2 in sub(f, 22):      # remote_ime_show_request: a text field was opened
            self.field = num(sub(sub(f, 22), 2), 1)
        if 21 in f:     # remote_ime_batch_edit {ime_counter 1, field_counter 2} counts only where the two messages above said nothing (remote.py)
            b = sub(f, 21)
            self.ime, self.field = self.ime or num(b, 1), self.field or num(b, 2)
        if 40 in f:     # remote_start {started}: is the TV on
            self.on = bool(num(sub(f, 40), 1))
        if 50 in f:     # remote_set_volume_level {volume_max 6, volume_level 7, volume_muted 8}: only ever from the TV
            v = sub(f, 50)
            self.max, self.level, self.muted = num(v, 6), num(v, 7), bool(num(v, 8))

    async def pump(self, want, secs: float) -> bool:
        """Listen, and answer what has to be answered, until want() or the time is over."""
        end = self.loop.time() + secs
        while not want():
            m = await self.next(end - self.loop.time())
            if m is None:
                return False
            self.take(m)
            if self.loop.time() > end:
                return want()
        return True

    async def press(self, code: int, how: int = SHORT) -> None:
        self.send(pb((10, pb((1, code), (2, how)))))      # remote_key_inject {key_code, direction}
        await self.w.drain()

    @property
    def app_name(self) -> str:
        return NAMES.get(self.app, self.app)


_warm: dict[tuple, Link] = {}
_pairs: dict[str, dict] = {}
_finder: list[ssl.SSLContext] = []


async def close() -> None:
    """End every link and every open pairing."""
    for x in [*_warm.values(), *(p["wire"] for p in _pairs.values())]:
        x.cut()
    _warm.clear()
    _pairs.clear()
    await asyncio.sleep(0)


async def _ip(d: dict, net) -> str:
    try:
        return await net.ip(d)
    except ValueError:
        raise Trouble("BUCS can't find this address in your own network. Check it under EDIT.") from None


async def _open(d: dict, net) -> Link:
    n = d.get("name") or "The TV"
    ip = await _ip(d, net)
    if not d.get("cert") or not d.get("cert_key"):
        (await net.tcp(ip, PORT))[1].close()
        raise NotPaired(f"{n} is not paired yet. Press PAIR and type the 6 characters it shows.")
    key = (ip, PORT, hashlib.sha256(d["cert"].encode()).hexdigest())
    if (l := _warm.pop(key, None)):
        l.timer.cancel()
        with contextlib.suppress(OSError, ValueError):
            if l.loop is asyncio.get_running_loop() and (not d.get("tls_pin") or l.pin == d["tls_pin"]):
                await l.pump(lambda: False, 0.02)      # the pings and the news that came in the meantime
                return l
        l.cut()
    again = NotPaired(f"{n} does not know BUCS any more. Press PAIR and type the 6 characters it shows.")
    try:
        ctx = await asyncio.to_thread(_context, net, d["cert"], d["cert_key"])
    except (ValueError, TypeError, ssl.SSLError):
        raise again from None
    l = None
    try:
        l = Link(*await net.tcp(ip, PORT, ctx))
        l.key = key
        if not l.server:
            await l.next(1)
            raise Gone("closed")
        if d.get("tls_pin") and not hmac.compare_digest(l.pin, str(d["tls_pin"])):
            raise NotPaired(f"{n} shows another identity than on the day you paired it. If you reset the TV, press PAIR again. If not, check which device has this address now.")
        if not await l.pump(lambda: l.on is not None and l.can, READY):
            raise Trouble(f"{n} answered, but its remote service is not ready. Restart the TV and try again.")
        return l
    except BaseException as e:
        if l:
            l.cut()
        if isinstance(e, ssl.SSLError):      # a TV that does not know the certificate ends the handshake with an alert
            raise again if "ALERT" in str(e.reason or e).upper() else Trouble(f"{n} answered, but not the way an Android TV does. Check the address under EDIT.") from None
        if l and isinstance(e, (Gone, ConnectionError)) and not l.seen:      # some TVs end it without giving the reason
            raise NotPaired(f"{n} hung up without a word. Most often it does not know BUCS any more: press PAIR again. If you have just switched it on, wait a minute first.") from None
        if l and isinstance(e, (Gone, ConnectionError)):
            raise Trouble(f"{n} closed the connection. Try again. If it stays like this, restart the TV and press PAIR again.") from None
        raise


@contextlib.asynccontextmanager
async def _link(d: dict, net):
    l = await _open(d, net)
    try:
        yield l
    except BaseException:
        l.cut()
        raise
    if (old := _warm.pop(l.key, None)):
        old.cut()
    if l.w.is_closing():
        l.cut()
        return
    def end():
        if _warm.get(l.key) is l:
            del _warm[l.key]
        l.cut()
    l.timer, _warm[l.key] = l.loop.call_later(WARM, end), l


# ── what the page shows ───────────────────────────────────────────
def _controls(l: Link) -> list[dict]:
    out, keys = [], l.can & KEY
    if keys and l.can & POWER:
        out.append(control("power", "toggle", "Power", l.on, group="power", ask=ASK_OFF if l.on else None))
    if not l.on:
        return out
    if keys:
        b = [control(k, "button", label, group=g, ask=ASK.get(k)) for k, (_, label, g) in KEYS.items()]
        out += b[:2] + [control("mute", "toggle", "Mute", l.muted, group="sound") if l.max else control("mute", "button", "Mute or sound on", group="sound")] + b[2:]
        out.append(control("number", "text", "Channel number", group="keys"))
    if l.can & LINK:
        out += [control("app", "choice", "Open an app", next((u for u, _, p in APPS if p == l.app), None), options=[[u, n] for u, n, _ in APPS], group="play"),
                control("link", "text", "Open an https address on the TV", group="play")]
    if l.can & IME:
        out.append(control("type", "text", "Type into the open text field", group="keys"))
    return out


async def status(d: dict, net) -> dict:
    try:
        async with _link(d, net) as l:
            await l.pump(lambda: (l.seen[20] or not l.can & IME) and (l.seen[50] or not l.can & VOLUME), SETTLE if l.on else 0.1)
            say = ["On" if l.on else "Off, but it answers"]
            if l.on:
                say += [l.app_name] * bool(l.app) + ([f"volume {l.level} of {l.max}" + (", muted" if l.muted else "")] if l.max else [])
            if not l.can & KEY:
                say.append("it takes no keys. On the TV open Settings, Apps, Android TV Remote Service and clear its storage, then pair again")
            return {"online": True, "detail": " · ".join(say), "controls": _controls(l),
                    "state": {"on": l.on, "app": l.app_name or None, "app_id": l.app or None, "volume": l.level if l.max else None, "volume_max": l.max or None,
                              "muted": l.muted if l.max else None, "model": l.model or None, "maker": l.maker or None}}
    except NotPaired as e:
        return {"online": True, "auth": False, "detail": str(e), "controls": []}
    except (OSError, asyncio.TimeoutError) as e:
        wake = [control("wake", "button", "Try to wake the TV", group="power")] if F_MAC.fullmatch(str(d.get("mac") or "")) else []
        return {"online": False, "detail": plain(e, d.get("name") or "The TV"), "controls": wake}


# ── orders ────────────────────────────────────────────────────────
def _want(value, now: bool) -> bool:
    if value is None or value == "":
        return not now
    return value.strip().lower() in ("on", "true", "1", "yes") if isinstance(value, str) else bool(value)


def check_link(url) -> str:
    """Only a plain https address, never another kind of link: those can start anything on the TV."""
    url = str(url or "").strip()
    try:
        u = urlsplit(url)
        good = u.scheme == "https" and u.hostname and "." in u.hostname and not u.username and not u.password and len(url) <= 2000 and url.isprintable() and " " not in url and "\\" not in url
        _ = u.port
    except ValueError:
        good = False
    if not good:
        raise Trouble("Please give a full address that begins with https://, for example https://www.youtube.com.")
    return url


async def _power(l: Link, want: bool, n: str) -> dict:
    if l.on == want:
        return {"ok": True, "say": f"{n} is already {'on' if want else 'off'}."}
    await l.press(26)      # KEYCODE_POWER switches over, so it is pressed only when the TV says it is in the other state
    try:
        if await l.pump(lambda: l.on == want, CONFIRM):
            return {"ok": True, "say": f"{n} is {'on' if want else 'off'}."}
    except (Gone, ConnectionError):
        l.w.close()
        if not want:
            return {"ok": True, "sure": False, "say": f"Sent. {n} left the network, as many TVs do when they go off."}
        raise
    return dict(UNSURE)


async def _wake(d: dict, net, n: str) -> dict:
    if not F_MAC.fullmatch(str(d.get("mac") or "")):
        raise Trouble(f"{n} can't be reached, so BUCS can't switch it on. Use its own remote. If you add its network address (MAC) under EDIT, BUCS can try to wake it.")
    await net.wake(d["mac"])
    loop = asyncio.get_running_loop()
    end = loop.time() + WAKE
    while loop.time() < end:
        try:
            async with _link(d, net) as l:
                return await _power(l, True, n)
        except NotPaired:
            raise
        except (OSError, asyncio.TimeoutError, Trouble):
            await asyncio.sleep(min(1, WAKE / 10))
    return {"ok": False, "error": f"The wake-up call was sent, but {n} does not answer. Switch it on with its own remote. Some TVs have a setting that allows waking over the network."}


async def _open_app(l: Link, url: str, n: str) -> dict:
    name, pkg = next(((a, p) for u, a, p in APPS if u == url), ("", ""))
    was, bad = l.app, l.seen[3]
    l.send(pb((90, pb((1, url)))))      # remote_app_link_launch_request {app_link}
    await l.w.drain()
    if pkg and was == pkg:
        return {"ok": True, "say": f"{name} is already open on the TV."}
    if await l.pump(lambda: l.seen[3] > bad or (l.app == pkg if pkg else was and l.app not in ("", was)), CONFIRM) and l.seen[3] == bad:
        return {"ok": True, "say": f"{l.app_name} is open on the TV."}
    if l.seen[3] > bad:
        return {"ok": False, "error": f"{n} did not accept this address."}
    if l.app and l.app != was:
        return {"ok": True, "sure": False, "say": f"Sent. The TV now shows {l.app_name}."}
    return {"ok": True, "sure": False, "say": f"Sent, but the TV did not say that it opened. Is {name or 'an app for this address'} installed on it?"}


async def order(d: dict, key: str, value, net) -> dict:
    n = d.get("name") or "The TV"
    if key == "wake":
        return await _wake(d, net, n)
    if key == "link":
        value = check_link(value)
    elif key == "app" and value not in [u for u, _, _ in APPS]:
        raise Trouble("Please choose one of the apps in the list.")
    elif key == "number" and not re.fullmatch(r"[0-9]{1,6}", value := str(value if value is not None else "").strip()):
        raise Trouble("Please type a channel number, for example 105.")
    elif key == "type" and (not isinstance(value, str) or not 0 < len(value) <= 300 or not value.isprintable()):
        raise Trouble("Please type a text of 1 to 300 characters in one line.")
    elif key not in KEYS and key not in ("power", "mute", "link", "app", "number", "type"):
        raise Trouble("This TV has no such button.")
    try:
        async with _link(d, net) as l:
            need = LINK if key in ("link", "app") else IME if key == "type" else KEY
            if not l.can & need or key == "power" and not l.can & POWER:
                raise Trouble(f"{n} says it can't do this. If it should, open Settings, Apps, Android TV Remote Service on the TV, clear its storage and pair again.")
            if key == "power":
                return await _power(l, _want(value, l.on), n)
            res, bad = await _do(l, key, value, n), l.seen[3]
            if res.get("sure", True) or not res["ok"]:
                return res
            if not await l.pump(lambda: l.seen[3] > bad, REFUSAL) and not l.on:
                return {**res, "say": f"Sent. {n} says it is off, so it may not react. Switch it on first."}
            return {"ok": False, "error": f"{n} did not accept this."} if l.seen[3] > bad else res
    except (OSError, asyncio.TimeoutError):
        if key == "power" and _want(value, False):
            return await _wake(d, net, n)
        raise


async def _do(l: Link, key: str, value, n: str) -> dict:
    if key in ("link", "app"):
        await l.pump(lambda: l.seen[20] or not l.can & IME, SETTLE)
        return await _open_app(l, value, n)
    if key == "type":      # remote_ime_batch_edit {ime_counter 1, field_counter 2, edit_info 3 {insert 1, text_field_status 2 {start 1, end 2, value 3}}}: send_text in remote.py
        await l.pump(lambda: l.seen[20] and (l.ime and l.field or l.seen[21]), SETTLE)
        l.send(pb((21, pb((1, l.ime), (2, l.field), (3, pb((1, 1), (2, pb((1, len(value)), (2, len(value)), (3, value)))))))))
        await l.w.drain()
        return {**UNSURE, "say": "Sent. It appears only when a text field is open on the TV."}
    if key == "number":
        for i, c in enumerate(value):
            await asyncio.sleep(0.1 if i else 0)      # a TV can lose digits that come without a pause (Home Assistant, androidtv_remote/media_player.py)
            await l.press(7 + int(c))
        return dict(UNSURE)
    if key == "ok_long":
        await l.press(23, HOLD)
        await l.pump(lambda: False, 0.8)
        await l.press(23, RELEASE)
        return dict(UNSURE)
    if key not in ("mute", "volume_up", "volume_down"):
        await l.press(KEYS[key][0])
        return dict(UNSURE)
    await l.pump(lambda: l.seen[50] or not l.can & VOLUME, SETTLE)
    known, before = l.max > 0, l.seen[50]
    if key == "mute":
        want = _want(value, l.muted)
        if known and l.muted == want:
            return {"ok": True, "say": "The sound is already off." if want else "The sound is already on."}
        await l.press(164)      # KEYCODE_VOLUME_MUTE. 91 is the microphone.
        if known and await l.pump(lambda: l.seen[50] > before and l.muted == want, ANSWER):
            return {"ok": True, "say": "The sound is off." if want else "The sound is on."}
        return {"ok": False, "error": f"{n} answered, but the sound did not change. Try again."} if known and l.seen[50] > before else dict(UNSURE)
    await l.press(KEYS[key][0])
    if known and await l.pump(lambda: l.seen[50] > before, ANSWER):
        return {"ok": True, "say": f"Volume {l.level} of {l.max}."}
    if known and l.level == (l.max if key == "volume_up" else 0):
        return {"ok": True, "say": f"The volume is already at its {'highest' if key == 'volume_up' else 'lowest'}."}
    return dict(UNSURE)


# ── pairing ───────────────────────────────────────────────────────
def _polo(n: int, body: bytes) -> bytes:
    return pb((1, 2), (2, 200), (n, body))      # OuterMessage {protocol_version 2, status 200 = OK, …} in polo.proto


async def _ask(w: Wire, n: int, body: bytes, answer: int) -> None:
    """One step: send it and take only the one answer that may follow."""
    w.send(_polo(n, body))
    await w.w.drain()
    m = await w.next(10)
    if m is None:
        raise Trouble("The TV did not answer in time. Start the pairing again.")
    f = fields(m)
    if num(f, 2) == 402:
        raise Trouble("The TV did not accept the characters. Start the pairing again; it shows new ones.")
    if num(f, 2) != 200 or answer not in f:
        raise Trouble("The TV stopped the pairing. Start it again. If it stays like this, restart the TV.")


def _forget(ip: str, p: dict) -> None:
    if _pairs.get(ip) is p:
        del _pairs[ip]
    p["wire"].cut()


async def pair_start(d: dict, net) -> dict:
    n, w = d.get("name") or "The TV", None
    try:
        ip = await _ip(d, net)
        if (old := _pairs.get(ip)):
            _forget(ip, old)
        cert, key = await asyncio.to_thread(make_cert)
        w = Wire(*await net.tcp(ip, PAIR_PORT, await asyncio.to_thread(_context, net, cert, key)))
        await _ask(w, 10, pb((1, "atvremote"), (2, "BUCS")), 11)      # pairing_request {service_name, client_name}
        await _ask(w, 20, pb((1, pb((1, 3), (2, 6))), (3, 1)), 20)    # options {input_encodings {HEXADECIMAL, 6 characters}, preferred_role INPUT}
        await _ask(w, 30, pb((1, pb((1, 3), (2, 6))), (2, 1)), 31)    # configuration {encoding, client_role INPUT}. Now the TV shows the characters.
        p = {"wire": w, "cert": cert, "key": key}
        w.timer, _pairs[ip] = w.loop.call_later(PAIR_KEEP, _forget, ip, p), p
        return {"ok": True, "wait": f"Look at {n if d.get('name') else 'the TV'}. Type the 6 characters it shows, within 3 minutes."}
    except BaseException as e:
        if w:
            w.cut()
        if not isinstance(e, Exception):
            raise
        return {"ok": False, "error": _why(e, n)}


def _why(e: Exception, n: str) -> str:
    if isinstance(e, Gone) or isinstance(e, ConnectionError) and not isinstance(e, ConnectionRefusedError):
        return f"{n} closed the pairing. Start it again."
    if isinstance(e, ConnectionRefusedError):
        return f"{n} does not offer pairing. Is it an Android TV or Google TV, and is it on? Fire TV can't do this."
    return plain(e, n)


async def pair_finish(d: dict, code: str, net) -> dict:
    n, p = d.get("name") or "The TV", None
    try:
        ip = await _ip(d, net)
        p = _pairs.get(ip)
        if not p or p["wire"].loop is not asyncio.get_running_loop():
            return {"ok": False, "error": "The pairing is not open any more. Start it again; the TV shows new characters."}
        code = re.sub(r"[\s-]", "", str(code or "")).upper()
        if not re.fullmatch(r"[0-9A-F]{6}", code):
            return {"ok": False, "error": "It must be exactly the 6 characters on the TV: numbers and the letters A to F. Type them again."}
        w = p["wire"]
        s = secret(x509.load_pem_x509_certificate(p["cert"].encode()), x509.load_der_x509_certificate(w.server), code)
        if not s:
            return {"ok": False, "error": "These are not the characters on the TV. Look again and type them once more."}
        w.timer.cancel()
        _pairs.pop(ip)
        await _ask(w, 40, pb((1, s)), 41)      # secret → secret_ack. The Java source says some TVs do not send the secret back, so any acknowledgment counts.
        out = {"cert": p["cert"], "cert_key": p["key"]}
        pin = await _learn({**d, **out, "tls_pin": None}, net)
        if pin:
            out["tls_pin"] = pin
        return {"ok": True, "secrets": out}
    except BaseException as e:
        if p:
            _forget(ip, p)
        if not isinstance(e, Exception):
            raise
        return {"ok": False, "error": _why(e, n)}
    finally:
        if p and p["wire"].timer.cancelled():
            p["wire"].cut()


async def _learn(d: dict, net) -> str | None:
    """Use the new pairing at once: this proves it works, and the certificate of port 6466 is remembered from the moment the owner stood in front of the TV."""
    for wait in (0, 1):
        await asyncio.sleep(wait)
        with contextlib.suppress(OSError, asyncio.TimeoutError, Trouble, ValueError):
            async with _link(d, net) as l:
                return l.pin
    return None


async def find(ip: str, net) -> dict | None:
    """Port 6467 shows a certificate whose name begins with "atvremote" (_parse_name_and_mac in androidtv_remote.py). Asking for it shows nothing on the TV."""
    if not _finder:
        pair = await asyncio.to_thread(make_cert)
        _finder[:] = [await asyncio.to_thread(_context, net, *pair)]
    _, w = await net.tcp(ip, PAIR_PORT, _finder[0], 3)
    try:
        if not (der := _peer(w)):
            return None
        c = x509.load_der_x509_certificate(der)
    finally:
        w.transport.abort()
    cn, dn = (next((str(a.value) for a in c.subject.get_attributes_for_oid(o)), "") for o in (NameOID.COMMON_NAME, NameOID.DN_QUALIFIER))
    if "atvremote" not in cn.split("/"):
        return None
    parts = cn.split("/")
    name = "".join(x for x in (dn.rstrip("/").split("/")[-1] if dn else parts[-2] if len(parts) > 2 else "") if x.isprintable())[:60]      # "CN=atvremote/darcy/darcy/SHIELD Android TV/XX:XX:…", older ones carry the model in dnQualifier
    return {"kind": "androidtv", "name": name or "Android TV", "model": name, "host": ip, "sure": 3}
