"""SAMSUNG displays and televisions against two emulators written from the documents, not from the driver.
The display follows Samsung's "MDC Protocol" v15.0: own Device ID or silence, checksum, length and range of every value, N with a number for what it does not have, a pause after power on.
The TV follows the published sample messages: it speaks first, wants a token or a person who presses Allow, checks every field of an order, and never confirms a key.
They prove that BUCS speaks as these documents say, not that a certain screen obeys. No packet leaves this PC."""

import asyncio
import base64
import contextlib
import datetime
import http
import json
import logging
import ssl
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx  # noqa: E402

import devdrive  # noqa: E402
import drv_samsung as sam  # noqa: E402
import websockets  # noqa: E402
from websockets.asyncio.server import serve  # noqa: E402

LO = "127.0.0.1"
REAL = {k: v for k, v in vars(sam).items() if k.isupper() and isinstance(v, (int, float, tuple))}      # the times of the real thing
LISTEN: set[int] = set()      # the emulators' open ports. Windows needs two seconds to notice a closed one, so the tests say "refused" for the others at once.
MUTE = logging.getLogger("test.samsung.emulator")
MUTE.propagate, MUTE.disabled = False, True


def own_cert(folder: str, name: str) -> tuple[str, str]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    k, n, now = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)]), datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
         .not_valid_after(now + datetime.timedelta(days=30)).sign(k, hashes.SHA256()))
    cf, kf = Path(folder, name + ".crt"), Path(folder, name + ".key")
    cf.write_bytes(c.public_bytes(serialization.Encoding.PEM))
    kf.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(cf), str(kf)


def server_tls(pair) -> ssl.SSLContext:
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.load_cert_chain(*pair)
    return c


def refuse(port, error=ConnectionRefusedError) -> None:
    if port not in LISTEN:
        raise error("refused")


class QuickNet(devdrive.Net):
    async def tcp(self, ip, port, tls=None, timeout=4.0):
        refuse(port)
        return await super().tcp(ip, port, tls, timeout)

    async def http(self, method, url, **kw):
        refuse(urlsplit(url).port, httpx.ConnectError)
        return await super().http(method, url, **kw)


def quick_connect(url, *, port, **kw):
    refuse(port)
    return websockets.connect(url, port=port, **kw)


class FakeDisplay:
    """One signage display. The values of `ranges` are the ones the document allows for that command."""

    def __init__(self, number=0, pin=None, tls=None):
        self.number, self.pin, self.tls = number, pin, tls
        self.v = {0x11: 1, 0x12: 20, 0x13: 0, 0x14: 0x21, 0x24: 50, 0x25: 45, 0x58: 80, 0x71: 0x16, 0xB5: 1, 0xF9: 0}
        self.ranges = {0x11: {0, 1, 2}, 0x12: set(range(101)), 0x13: {0, 1}, 0x14: {0x21, 0x23, 0x25, 0x60, 0x63, 0x65}, 0x24: set(range(101)), 0x25: set(range(101)), 0x58: set(range(101)),
                       0x71: {0x10, 0x11, 0x12, 0x13, 0x16}, 0xB5: {0, 1}, 0xF9: {0, 1}}
        self.model, self.ticker, self.url, self.via = b"QB55R", bytes([0, 12, 0, 1, 12, 0, 1, 0, 2, 1, 0, 1, 0, 0, 0, 5, 0]) + b"hello", b"", 0
        self.keys, self.log, self.faults, self.wrong, self.blocked, self.mode = [], [], [], 0, False, ""
        self.stuck, self.long_nak, self.boot, self.live, self.server, self.restarts, self.answers = set(), True, 0.0, set(), None, 0, 0

    async def start(self, port=0):
        self.server = await asyncio.start_server(self.talk, LO, port)
        self.port = self.server.sockets[0].getsockname()[1]
        LISTEN.add(self.port)
        return self

    async def stop(self):
        if self.server:
            self.shut()
        for w in list(self.live):
            with contextlib.suppress(Exception):
                w.transport.abort()
        await asyncio.sleep(0.01)

    def shut(self):
        self.server.close()
        self.server = None
        LISTEN.discard(self.port)

    async def talk(self, r, w):
        self.live.add(w)
        try:
            if self.pin is not None:
                w.write(b"MDCSTART<<TLS>>")
                await w.drain()
                if not await self.door(r, w):
                    return
            while True:
                head = await r.readexactly(4)
                body = await r.readexactly(head[3] + 1)
                if head[0] != 0xAA or sum(head[1:] + body[:-1]) % 256 != body[-1]:
                    self.faults.append(("frame", head + body))
                    return
                if head[2] != self.number:
                    continue      # another display's order
                if self.mode == "silent":
                    continue
                if self.mode == "garbage":
                    w.write(b"HTTP/1.0 400 Bad Request\r\n\r\n")
                    continue
                if self.mode == "cut":
                    w.write(b"\xaa\xff")
                    await w.drain()
                    return
                out = self.reply(head[1], body[:-1])
                if out is None:
                    return
                if self.mode == "badsum":
                    out = out[:-1] + bytes([out[-1] ^ 1])
                if self.mode == "late":      # an old answer comes first
                    w.write(self.frame(0x41, 0x83, b"\0\1"))
                self.answers += 1
                w.write(out)
                await w.drain()
                if self.server is None:
                    return
        except (asyncio.IncompleteReadError, ConnectionError, ssl.SSLError, OSError):
            pass
        finally:
            self.live.discard(w)
            with contextlib.suppress(Exception):
                w.close()

    def frame(self, kind, cmd, data):
        b = bytes([0xFF, self.number, len(data) + 2, kind, cmd]) + data
        return b"\xaa" + b + bytes([sum(b) % 256])

    def reply(self, cmd, data):
        self.log.append((cmd, data))
        yes, no = (lambda d: self.frame(0x41, cmd, d)), self.frame(0x4E, cmd, b"\1")
        if cmd == 0x00:
            return yes(bytes([self.v[0x11], self.v.get(0x12, 255), self.v.get(0x13, 255), self.v[0x14], 0x10, 0, 0])) if not data else no
        if cmd == 0x8A:
            return yes(self.model) if not data else no
        if not self.v[0x11] and cmd not in (0x11, 0xB5):
            return no
        if cmd == 0xB0:
            if len(data) != 1 or "remote" in self.stuck:
                return no
            self.keys.append(data[0])
            return yes(data)
        if cmd == 0x63:
            if self.ticker is None:
                return no
            if data:
                v = data
                good = len(v) >= 17 and v[0] < 2 and 1 <= v[1] <= 12 and v[2] < 60 and v[3] < 2 and 1 <= v[4] <= 12 and v[5] < 60 and v[6] < 2 and v[7] < 3 and v[8] < 3 and v[9] < 2 and v[10] < 4 and v[11] < 3 \
                    and v[12] < 3 and v[13] < 8 and v[14] < 8 and v[15] in (3, 4, 5) and v[16] < 3 and len(v) <= 17 + 232
                if not good:
                    self.faults.append(("ticker", v))
                    return no
                self.ticker = v[:17 + 25] if "ticker" in self.stuck else v
            return yes(self.ticker)
        if cmd == 0xC7:
            sub, val = data[:1], data[1:]
            if sub == b"\x82" and len(val) <= 200:
                self.url = val or self.url
                return yes(sub + self.url)
            if sub == b"\x81" and val in (b"", b"\0", b"\1", b"\2"):
                self.via = val[0] if val else self.via
                return yes(sub + bytes([self.via]))
            return self.frame(0x4E, cmd, sub + b"\1") if self.long_nak else no      # the document prints the sub command in a refusal, real displays may leave it out
        if cmd not in self.v or len(data) > 1:
            return no
        if data:
            if data[0] not in self.ranges[cmd]:
                return no
            if cmd == 0x11:
                return self.power(data[0], yes)
            if cmd not in self.stuck:
                self.v[cmd] = data[0]
            return yes(data)
        return yes(bytes([self.v[cmd]]))

    def power(self, to, yes):
        if to == 2:
            self.restarts += 1
            return yes(b"\2")
        if 0x11 not in self.stuck:
            self.v[0x11] = to
        if to == 0 and not self.v[0xB5]:
            self.shut()      # without Network Standby the network goes off with the screen
            return yes(b"\0") if self.mode != "drops" else None
        if to == 1 and self.boot:
            self.shut()
            asyncio.get_running_loop().call_later(self.boot, lambda: asyncio.ensure_future(self.start(self.port)))
        return yes(bytes([to]))


class SecureDisplay(FakeDisplay):
    """With Secured Protocol: greeting in the open, then TLS, then the PIN as digits, then PASS or FAIL with a number (1 wrong, 2 blocked)."""

    async def door(self, r, w):
        self.pins = getattr(self, "pins", [])
        try:
            await devdrive.start_tls(r, w, self.tls, server_side=True)
        except (ssl.SSLError, ConnectionError, OSError):
            self.faults.append(("no TLS",))
            return False
        pin = await r.readexactly(4)
        self.pins.append(pin)
        if self.blocked or pin != self.pin:
            self.wrong += 1
            self.blocked = self.blocked or self.wrong >= 3
            w.write(b"MDCAUTH<<FAIL:0002>>" if self.blocked else b"MDCAUTH<<FAIL:0001>>")
            await w.drain()
            return False
        w.write(b"MDCAUTH<<PASS>>")
        await w.drain()
        return True


class FakeTV:
    """One television with both doors: `plain` (8001) for the description and old sets, `secure` (8002) for the token."""

    def __init__(self, cert, **device):
        self.device = {"type": "Samsung SmartTV", "description": "Samsung DTV RCR", "modelName": "QE55Q60TAU", "name": "[TV] Living room", "networkType": "wireless", "wifiMac": "aa:bb:cc:dd:ee:01",
                       "TokenAuthSupport": "true", "PowerState": "on", "ImeSyncedSupport": "true", **device}
        self.device = {k: v for k, v in self.device.items() if v is not None}
        self.cert, self.answer, self.tokens, self.asked, self.keys, self.texts, self.faults, self.opened, self.links = cert, "allow", {"12345678"}, 0, [], [], [], [], 0
        self.apps = [{"appId": "111299001912", "app_type": 2, "icon": "/x.png", "is_lock": 0, "name": "YouTube"}, {"appId": "org.tizen.browser", "app_type": 4, "icon": "", "is_lock": 0, "name": "Internet"}]
        self.launch, self.visible, self.next_token, self.ports = 200, True, None, {}
        self.goes_off, self.leaves = True, False

    async def start(self):
        self.plain = await serve(lambda ws: self.talk(ws, False), LO, 0, process_request=self.rest, logger=MUTE, close_timeout=0.2)
        self.secure = await serve(lambda ws: self.talk(ws, True), LO, 0, process_request=self.rest, ssl=server_tls(self.cert), logger=MUTE, close_timeout=0.2)
        self.rest_port, self.tls_port = (s.sockets[0].getsockname()[1] for s in (self.plain, self.secure))
        LISTEN.update((self.rest_port, self.tls_port))
        return self

    async def stop(self):
        LISTEN.difference_update((self.rest_port, self.tls_port))
        for s in (self.plain, self.secure):
            s.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(s.wait_closed(), 2)

    def rest(self, ws, req):
        path = urlsplit(req.path).path
        if path.startswith("/api/v2/channels/"):
            return None
        if self.leaves and self.device.get("PowerState") == "standby":
            ws.transport.abort()
            return ws.respond(http.HTTPStatus.SERVICE_UNAVAILABLE, "")
        if path == "/api/v2/":
            return ws.respond(http.HTTPStatus.OK, json.dumps({"device": self.device, "id": "uuid:1", "name": self.device.get("name"), "type": self.device.get("type"), "version": "2.0.25"}))
        if path.startswith("/api/v2/applications/") and self.visible is not None:
            return ws.respond(http.HTTPStatus.OK, json.dumps({"id": path.rsplit("/", 1)[1], "name": "x", "running": self.visible, "version": "1.0.0", "visible": self.visible}))
        return ws.respond(http.HTTPStatus.NOT_FOUND, "")

    async def talk(self, ws, secure):
        self.links += 1
        u = urlsplit(ws.request.path)
        q = parse_qs(u.query)
        try:
            name = base64.b64decode(q["name"][0], validate=True).decode()
        except (KeyError, ValueError):
            name = ""
        if u.path != "/api/v2/channels/samsung.remote.control" or not name:
            self.faults.append(("address", u.path))
            return
        if self.answer == "garbage":
            return await ws.send("<html>hello</html>")
        data = {"clients": [], "id": "abc"}
        if self.device.get("TokenAuthSupport") == "true":
            if not secure:
                return await ws.send(json.dumps({"event": "ms.channel.unauthorized", "from": "host"}))
            if q.get("token", [""])[0] not in self.tokens:
                self.asked += 1
                if self.answer == "cut":
                    return
                if self.answer == "nobody":
                    return await ws.wait_closed()
                if self.answer == "deny":
                    return await ws.send(json.dumps({"event": "ms.channel.unauthorized", "from": "host"}))
                if self.answer == "timeout":
                    return await ws.send(json.dumps({"event": "ms.channel.timeOut"}))
                await asyncio.sleep(0.05)
                self.tokens.add("87654321")
                data["token"] = 87654321      # some sets send a number
            elif self.next_token:
                self.tokens = {self.next_token}
                data["token"] = self.next_token
        await ws.send(json.dumps({"event": "ed.edenTV.update", "data": {"update_type": "ed.edenApp.update"}}))
        await ws.send(json.dumps({"event": "ms.channel.connect", "from": "host", "data": data}))
        with contextlib.suppress(websockets.ConnectionClosed):
            async for raw in ws:
                await self.do(ws, raw)

    async def do(self, ws, raw):
        async def fault(text):
            self.faults.append(text)
            await ws.send(json.dumps({"event": "ms.error", "data": {"message": text}}))
        m = json.loads(raw)
        p = m.get("params") or {}
        if m.get("method") == "ms.channel.emit" and p.get("to") == "host":
            if p["event"] == "ed.installedApp.get":
                if self.apps is not None:
                    await ws.send(json.dumps({"event": "ed.installedApp.get", "from": "host", "data": {"data": self.apps}}))
            elif p["event"] == "ed.apps.launch" and set(p["data"]) <= {"appId", "action_type", "metaTag"} and p["data"]["action_type"] in ("DEEP_LINK", "NATIVE_LAUNCH"):
                self.opened.append(p["data"])
                if self.launch:
                    await ws.send(json.dumps({"event": "ed.apps.launch", "from": "host", "data": self.launch}))
            else:
                await fault("unknown event")
        elif m.get("method") == "ms.remote.control" and self.device.get("old"):
            await fault("unrecognized method value : ms.remote.control")
        elif m.get("method") == "ms.remote.control" and p.get("TypeOfRemote") == "SendRemoteKey" and p.get("Cmd") in ("Click", "Press", "Release") and p.get("Option") == "false" and str(p.get("DataOfCmd")).startswith("KEY_"):
            self.keys.append(p["DataOfCmd"] if p["Cmd"] == "Click" else p["Cmd"] + " " + p["DataOfCmd"])
            frame = self.device.get("FrameTVSupport") == "true"
            if p["DataOfCmd"] == "KEY_POWER" and self.goes_off and "PowerState" in self.device and (not frame or p["Cmd"] == "Release"):
                self.device["PowerState"] = "standby" if self.device["PowerState"] == "on" else "on"
        elif m.get("method") == "ms.remote.control" and p.get("TypeOfRemote") == "SendInputString" and p.get("DataOfCmd") == "base64":
            self.texts.append(base64.b64decode(p["Cmd"]).decode())
        else:
            await fault("unrecognized method value : " + str(m.get("method")))


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.certs = [own_cert(cls.tmp.name, n) for n in ("one", "two")]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        for c in (sam._ids, sam._models, sam._no, sam._bad, sam._macs, sam._apps, sam._fresh):
            c.clear()
        self.net, self.woken = QuickNet(), []

        async def wake(mac):
            self.woken.append(mac)
            if self.on_wake:
                await self.on_wake()
        self.net.wake, self.on_wake = wake, None
        # generous where an answer is expected, because that costs nothing; short only for pauses. A test about silence shortens its own wait with `brief`.
        fast = dict(CONNECT=8, OPEN=8, LOOKUP=8, WAIT=8, PROBE=0.4, BANNER=8, GREET=0.05, LOOK=30, READ_PAUSES=(0, 0.01), POWER_RETRY=0.02, ON_PAUSES=(0.05, 0.1, 0.3, 1.0), OFF_PAUSES=(0.02, 0.05),
                    INPUT_PAUSES=(0.01, 0.02), HELLO=8, PAIR_WAIT=8, KEY_REST=0.02, APP_WAIT=8, LAUNCH=8, HOLD_STEP=0.001, DIGIT_STEP=0.002, STATE_STEP=0.02, STATE_TRIES=4, WAKE_TRIES=4)
        no_player = types.SimpleNamespace(media_controls=mock.AsyncMock(return_value=[]), media_order=mock.AsyncMock(return_value={"ok": True}))
        self.player = no_player
        for p in (mock.patch.multiple(sam, **fast), mock.patch.object(sam, "connect", quick_connect), mock.patch.object(sam, "_dlna", lambda: self.player), mock.patch.dict(devdrive.DRIVERS, {"samsungmdc": sam, "samsungtv": sam})):
            p.start()
            self.addCleanup(p.stop)
        self.said = []

    def run_(self, make):
        """Runs one test, and looks that nothing is left behind."""
        async def go():
            await make()
            await asyncio.sleep(0.02)
            left = [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and "drv_samsung" in str(t.get_coro())]
            self.assertEqual(left, [])
        asyncio.run(go())

    async def st(self, d):
        s = await devdrive.status(d, self.net)
        self.said.append(json.dumps(s))
        for c in s["controls"]:
            self.assertIn(c["type"], devdrive.TYPES)
        self.assertEqual(len({c["key"] for c in s["controls"]}), len(s["controls"]))
        return s

    async def do(self, d, key, value=None):
        r = await devdrive.order(d, key, value, self.net)
        self.said.append(json.dumps(r))
        text = r.get("error") or r.get("say") or ""
        for bad in ("Error", "Traceback", "Exception", "(s)", "\u2014", "None", "errno"):
            self.assertNotIn(bad, text)
        self.assertTrue(r["ok"] or text)
        return r


def by(s):
    return {c["key"]: c for c in s["controls"]}


def brief(**k):
    return mock.patch.multiple(sam, **k)


class Display(Base):
    @contextlib.asynccontextmanager
    async def display(self, cls=FakeDisplay, **kw):
        f = await cls(**kw).start()
        with mock.patch.object(sam, "MDC_PORT", f.port):
            try:
                yield f, {"kind": "samsungmdc", "name": "Lobby", "host": LO}
            finally:
                await f.stop()
        self.assertEqual([x for x in f.faults], [])

    def test_frame_is_the_one_in_the_document(self):
        async def go():
            seen = asyncio.StreamReader()
            w = types.SimpleNamespace(write=seen.feed_data, drain=mock.AsyncMock())
            m = sam.Mdc(asyncio.StreamReader(), w, "x")
            m.id = 0xFE
            with self.assertRaises(sam.Silent):
                await m.ask(0x11, b"\1", wait=0.01)
            self.assertEqual(await seen.readexactly(6), bytes.fromhex("AA11FE010111"))      # MDC Protocol 1.2.1: 11+FE+01+01 = 111, the first digit is dropped
        self.run_(go)

    def test_status_shows_only_what_the_display_said(self):
        async def go():
            async with self.display() as (f, d):
                s = await self.st(d)
                c = by(s)
                self.assertTrue(s["online"])
                self.assertEqual(s["detail"], "On · HDMI 1 · volume 20")
                self.assertEqual((c["power"]["value"], c["volume"]["value"], c["mute"]["value"], c["input"]["value"]), (True, 20, False, "hdmi1"))
                self.assertEqual((c["brightness"]["value"], c["contrast"]["value"], c["backlight"]["value"], c["picture"]["value"], c["picture_mode"]["value"]), (45, 50, 80, True, "22"))
                self.assertEqual({k for k, x in c.items() if x.get("ask")}, {"power", "restart", "input", "picture", "url", "network_standby"})
                self.assertEqual(s["learned"], {"model": "QB55R", "display_id": "0"})
                self.assertEqual(c["message"]["value"], "")
                f.v.update({0x12: 255, 0x13: 255})      # a model without sound
                for k in (0x24, 0x25, 0x71, 0xB5):
                    del f.v[k]
                f.ticker = None
                sam._no.clear()
                c = by(await self.st(d))
                self.assertFalse({"volume", "mute", "contrast", "brightness", "picture_mode", "message", "network_standby", "up"} & set(c))
                n = len(f.log)
                await self.st(d)
                self.assertNotIn(0x24, [x[0] for x in f.log[n:]])      # not asked again at once
        self.run_(go)

    def test_every_setting_is_read_back(self):
        async def go():
            async with self.display() as (f, d):
                for key, value, cmd, raw in (("volume", 33, 0x12, 33), ("volume", "0", 0x12, 0), ("brightness", 100, 0x25, 100), ("contrast", 1, 0x24, 1), ("backlight", 55.4, 0x58, 55), ("mute", True, 0x13, 1),
                                             ("mute", None, 0x13, 0), ("picture", False, 0xF9, 1), ("picture", "on", 0xF9, 0), ("network_standby", False, 0xB5, 0), ("network_standby", True, 0xB5, 1),
                                             ("picture_mode", "18", 0x71, 0x12), ("input", "hdmi2", 0x14, 0x23), ("input", "Web browser", 0x14, 0x65)):
                    r = await self.do(d, key, value)
                    self.assertTrue(r["ok"], (key, r))
                    self.assertNotIn("sure", r)
                    self.assertEqual(f.v[cmd], raw, key)
                f.stuck = {0x12, 0x13, 0x14, 0x71}      # says yes and does nothing
                for key, value in (("volume", 77), ("mute", True), ("input", "hdmi1"), ("picture_mode", 17)):
                    self.assertFalse((await self.do(d, key, value))["ok"], key)
                self.assertIn("still 0", (await self.do(d, "volume", 77))["error"])
        self.run_(go)

    def test_wrong_values_never_leave(self):
        async def go():
            async with self.display() as (f, d):
                for key, value in (("volume", 101), ("volume", -1), ("volume", "loud"), ("volume", None), ("volume", float("nan")), ("input", "hdmi9"), ("picture_mode", "x"), ("message", "a\nb"), ("message", "x" * 233),
                                   ("url", "file:///etc"), ("url", "http://u:p@x/"), ("url", "http://x/" + "a" * 200)):
                    self.assertFalse((await self.do(d, key, value))["ok"], (key, value))
                self.assertEqual(f.log, [])
        self.run_(go)

    def test_refused_input_leaves_the_list(self):
        async def go():
            async with self.display() as (f, d):
                self.assertIn("dvi", dict(by(await self.st(d))["input"]["options"]))
                r = await self.do(d, "input", "dvi")
                self.assertIn("has no DVI", r["error"])
                self.assertEqual(f.v[0x14], 0x21)
                self.assertNotIn("dvi", dict(by(await self.st(d))["input"]["options"]))
                f.v[0x14] = 0x22      # HDMI1_PC is only ever read
                self.assertEqual(by(await self.st(d))["input"]["value"], "hdmi1")
                f.v[0x14] = 0x0C
                c = by(await self.st(d))["input"]
                self.assertEqual((c["value"], c["options"][0]), ("now", ["now", "AV"]))
        self.run_(go)

    def test_remote_keys(self):
        async def go():
            async with self.display() as (f, d):
                self.assertIn("up", by(await self.st(d)))
                for k in ("up", "ok", "home", "play"):
                    self.assertTrue((await self.do(d, k))["ok"])
                self.assertEqual(f.keys, [0x60, 0x68, 0x79, 0x47])
                f.stuck = {"remote"}
                self.assertFalse((await self.do(d, "down"))["ok"])
                self.assertNotIn("up", by(await self.st(d)))
        self.run_(go)

    def test_message_over_the_picture(self):
        async def go():
            async with self.display() as (f, d):
                self.assertTrue((await self.do(d, "message", "Dinner is ready ✓"))["ok"])
                self.assertEqual(f.ticker[17:].decode(), "Dinner is ready ✓")
                self.assertEqual(f.ticker[1:7], bytes([12, 0, 1, 11, 59, 0]))      # MDC Protocol 2.1.63: 0 is PM and 1 is AM, so 12:00 AM to 11:59 PM
                self.assertEqual((f.ticker[0], f.ticker[7:12], f.ticker[13:15]), (1, bytes([0, 2, 1, 0, 1]), b"\1\0"))      # its place stays; not black on black
                self.assertEqual(by(await self.st(d))["message"]["value"], "Dinner is ready ✓")
                self.assertTrue((await self.do(d, "message", ""))["ok"])
                self.assertEqual(f.ticker[0], 0)
                f.stuck = {"ticker"}
                self.assertIn("first 25", (await self.do(d, "message", "a" * 60))["say"])
        self.run_(go)

    def test_url_launcher(self):
        async def go():
            async with self.display() as (f, d):
                r = await self.do(d, "url", "http://192.168.1.5:8765/display")
                self.assertTrue(r["ok"], r)
                self.assertEqual((f.url, f.via, f.v[0x14]), (b"http://192.168.1.5:8765/display", 1, 0x63))
                f.ranges[0x14] = {0x21}
                self.assertFalse((await self.do(d, "url", "http://192.168.1.5/"))["ok"])
        self.run_(go)

    def test_power_off_and_on_with_network_standby(self):
        async def go():
            async with self.display() as (f, d):
                r = await self.do(d, "power", False)
                self.assertEqual((r, f.v[0x11]), ({"ok": True, "say": "Lobby is off."}, 0))
                s = await self.st(d)
                self.assertEqual((s["online"], by(s)["power"]["value"], set(by(s))), (True, False, {"power", "network_standby"}))
                self.assertNotIn("ask", by(s)["power"])
                f.boot = 0.1      # gone for a moment, as the document says
                r = await self.do(d, "power", True)
                self.assertEqual((r, f.v[0x11]), ({"ok": True, "say": "Lobby is on."}, 1))
                self.assertEqual((await self.do(d, "power", True))["say"], "Lobby is already on.")
                f.stuck = {0x11}
                self.assertIn("still on", (await self.do(d, "power", False))["error"])
                r = await self.do(d, "restart")
                self.assertEqual((r["ok"], r["sure"], f.restarts), (True, False, 1))
        self.run_(go)

    def test_power_off_without_network_standby_says_it_is_not_sure(self):
        async def go():
            for mode in ("", "drops"):
                async with self.display() as (f, d):
                    f.v[0xB5], f.mode = 0, mode
                    self.assertIn("Network Standby is off", by(await self.st(d))["power"]["ask"])
                    r = await self.do(d, "power", False)
                    self.assertEqual((r["ok"], r["sure"]), (True, False))
                    s = await self.st(d)
                    self.assertEqual((s["online"], s["controls"]), (False, []))
                    self.assertIn("PC Connection Cable", s["detail"])
                    self.assertFalse((await self.do(d, "power", True))["ok"])
                    self.assertEqual(self.woken, [])
                    d["mac"] = "aa:bb:cc:dd:ee:02"
                    self.assertEqual(set(by(await self.st(d))), {"wake"})

                    async def woken():
                        await f.start(f.port)
                    self.on_wake = woken      # it comes back in standby; BUCS then gives the power order
                    r = await self.do(d, "power" if mode else "wake", True)
                    self.assertEqual((r["ok"], r.get("say"), f.v[0x11], self.woken), (True, "Lobby is on.", 1, ["aa:bb:cc:dd:ee:02"]))
                    self.woken.clear()
                    self.on_wake = None
        self.run_(go)

    def test_off_and_gone_after_it_still_said_on(self):
        """The screen takes the order, says "on" once more while it shuts down, then leaves the network. That is no failure."""
        async def go():
            async with self.display() as (f, d):
                real, told = f.reply, []

                def reply(cmd, data):
                    if cmd != 0x11 or not data and not told:
                        return real(cmd, data)
                    told.append(data)
                    if not data:
                        f.shut()
                    return f.frame(0x41, 0x11, data or b"\1")
                f.reply = reply
                r = await self.do(d, "power", False)
                self.assertEqual((told, r["ok"], r.get("sure")), ([b"\0", b""], True, False), r)
        self.run_(go)

    def test_waking_ends_before_the_order_is_cut_off(self):
        """devdrive.order stops everything after 45 seconds. A sleeping screen lets every connection run into its time limit, and the person must still hear what to do."""
        for kind, key in (("samsungmdc", "wake"), ("samsungmdc", "power"), ("samsungtv", "wake"), ("samsungtv", "power")):
            now = [1000.0]
            real_sleep = asyncio.sleep

            async def sleep(s, *a):
                now[0] += s
                await real_sleep(0)

            class Dead(devdrive.Net):
                async def tcp(self, ip, port, tls=None, timeout=4.0):
                    now[0] += timeout
                    raise asyncio.TimeoutError

                async def http(self, method, url, *, timeout=5.0, **kw):
                    now[0] += timeout
                    raise httpx.ConnectTimeout("x")

                async def wake(self, mac):
                    pass

            async def go():
                return await sam.order({"kind": kind, "name": "Lobby", "host": LO, "mac": "aa:bb:cc:dd:ee:02"}, key, True, Dead())
            clock = types.SimpleNamespace(monotonic=lambda: now[0])
            with mock.patch.multiple(sam, **REAL), mock.patch.object(sam, "time", clock), mock.patch.object(sam.asyncio, "sleep", sleep):
                r = asyncio.run(go())
            self.assertLess(now[0] - 1000, 43, (kind, key))
            self.assertIn("wake-up call was sent", r.get("error") or r["say"])

    def test_picture_modes_of_a_signage_display(self):
        """MDC Protocol 2.1.71, note: a signage model has 16 (Calibration) and 20 to 27, not 10 to 15."""
        async def go():
            async with self.display() as (f, d):
                f.ranges[0x71] = {0x16, *range(0x20, 0x28)}
                for now in (0x16, 0x22):
                    f.v[0x71] = now
                    c = by(await self.st(d))["picture_mode"]
                    self.assertEqual({int(k) for k, _ in c["options"]}, f.ranges[0x71], hex(now))
                    self.assertEqual(c["value"], str(now))
                    for k, _ in c["options"]:
                        self.assertTrue((await self.do(d, "picture_mode", k))["ok"])
        self.run_(go)

    def test_words_for_on_and_off(self):
        async def go():
            async with self.display() as (f, d):
                for value, raw in (("toggle", 1), ("toggle", 0), ("ON", 1), ("off", 0), (1, 1), (0, 0), ("true", 1), ("false", 0)):
                    self.assertTrue((await self.do(d, "mute", value))["ok"])
                    self.assertEqual(f.v[0x13], raw, value)
                for key in ("power", "picture", "network_standby", "mute"):
                    before = dict(f.v)
                    self.assertFalse((await self.do(d, key, "banana"))["ok"], key)      # an unknown word must not switch the screen off
                    self.assertEqual(f.v, before)
                f.v[0x11] = 0
                self.assertTrue((await self.do(d, "power", "toggle"))["ok"])
                self.assertEqual(f.v[0x11], 1)
        self.run_(go)

    def test_codes_are_those_of_the_document(self):
        """Typed off MDC Protocol v15.0, 2.1.14, 2.1.B0 and 2.1.71, not taken from the driver."""
        inputs = {"hdmi1": 0x21, "hdmi2": 0x23, "hdmi3": 0x31, "hdmi4": 0x33, "dp1": 0x25, "dp2": 0x26, "dvi": 0x18, "pc": 0x14, "tv": 0x40, "magicinfo": 0x60, "mirroring": 0x61, "usb": 0x62, "url": 0x63, "browser": 0x65,
                  "workspace": 0x66, "hdbaset": 0x55, "module": 0x50}
        keys = {"up": 0x60, "down": 0x61, "right": 0x62, "left": 0x65, "ok": 0x68, "back": 0x58, "home": 0x79, "menu": 0x1A, "exit": 0x2D, "info": 0x1F, "channel_up": 0x12, "channel_down": 0x10, "play": 0x47, "pause": 0x4A,
                "stop": 0x46, "rewind": 0x45, "forward": 0x48}

        async def go():
            async with self.display() as (f, d):
                f.ranges[0x14] = set(inputs.values())
                offered = {k for k, _ in by(await self.st(d))["input"]["options"]}
                self.assertEqual(offered, set(inputs))
                for k, code in inputs.items():
                    self.assertTrue((await self.do(d, "input", k))["ok"], k)
                    self.assertEqual(f.v[0x14], code, k)
                for k, code in keys.items():
                    self.assertTrue((await self.do(d, k))["ok"], k)
                    self.assertEqual(f.keys[-1], code, k)
                self.assertEqual(set(keys), set(sam.REMOTE))
        self.run_(go)

    def test_a_silent_question_is_not_asked_every_time(self):
        """A display that does not know "what model are you" must not cost every status the whole waiting time."""
        async def go():
            async with self.display() as (f, d):
                real = f.reply
                f.reply = lambda cmd, data: b"" if cmd == 0x8A and not f.log.append((cmd, data)) else real(cmd, data)
                with brief(WAIT=0.3):
                    for _ in range(3):
                        self.assertIn("volume", by(await self.st(d)))
                self.assertEqual([x[0] for x in f.log].count(0x8A), 1)
        self.run_(go)

    def test_changed_device_id_is_named(self):
        """BUCS stores the number it found. When somebody changes it at the display, the text must lead there."""
        async def go():
            async with self.display(number=3) as (f, d):
                with brief(WAIT=0.05):
                    s = await self.st({**d, "display_id": "0"})
                self.assertEqual((s["online"], s["controls"]), (True, []))
                self.assertIn("Device ID", s["detail"])
        self.run_(go)

    def test_with_the_real_player_module(self):
        """The display and the DLNA player of one screen, each with its real driver: one list, and every order at the right door."""
        import drv_dlna
        import test_drv_dlna as dlna

        async def go():
            drv_dlna._seen.clear()
            drv_dlna._missed.clear()
            async with self.display() as (f, d), dlna.Screen(state="PLAYING", uri="http://192.168.1.5/a.mp4") as p:
                with mock.patch.multiple(drv_dlna, SSDP_PORT=p.sport, **dlna.FAST):
                    self.player = drv_dlna
                    self.net.http = lambda *a, **k: devdrive.Net.http(self.net, *a, **k)      # the player's port is not on the list of open ports
                    s = by(await self.st(d))
                    self.assertTrue({"power", "volume", "input", "show", "dlna_pause", "dlna_stop", "seek"} <= set(s), set(s))
                    self.assertFalse({"dlna_volume", "dlna_mute", "pause", "stop"} & set(s))
                    self.assertTrue((await self.do(d, "volume", 31))["ok"])
                    self.assertEqual((f.v[0x12], p.vol), (31, 20))
                    self.assertTrue((await self.do(d, "dlna_pause"))["ok"])
                    self.assertEqual((p.state, f.keys), ("PAUSED_PLAYBACK", []))
                    r = await self.do(d, "show", {"data": b"\xff\xd8\xff picture", "mime": "image/jpeg", "name": "a.jpg"})
                    self.assertTrue(r["ok"], r)
                    self.assertEqual(p.fetched[-1][::2], (206, b"\xff\xd8\xff picture"))
                    self.assertEqual(p.faulty, [])
                    f.shut()
                    s = await self.st(d)
                    self.assertEqual(s["online"], True)
                    self.assertTrue((await self.do(d, "dlna_volume", 7))["ok"])
                    self.assertEqual(p.vol, 7)
                    await self.net.shelf.close()
        self.run_(go)

    def test_wake_without_answer_is_not_a_success(self):
        async def go():
            async with self.display() as (f, d):
                f.shut()
                r = await self.do({**d, "mac": "aa-bb-cc-dd-ee-02"}, "wake")
                self.assertEqual((r["ok"], r["sure"]), (True, False))
                self.assertFalse((await self.do(d, "wake"))["ok"])
        self.run_(go)

    def test_device_id(self):
        async def go():
            async with self.display(number=1) as (f, d):
                self.assertEqual((await self.st(d))["state"]["display_id"], 1)      # found by itself
            sam._ids.clear()
            async with self.display(number=7) as (f, d):
                with brief(PROBE=0.05):
                    s = await self.st(d)
                self.assertEqual((s["online"], s["controls"]), (True, []))
                self.assertIn("ID Settings", s["detail"])
                self.assertTrue((await self.do({**d, "display_id": "7"}, "volume", 5))["ok"])
                with brief(WAIT=0.05):
                    self.assertFalse((await self.do({**d, "display_id": "254"}, "volume", 6))["ok"])      # FE means every display and is never answered
                self.assertEqual(f.v[0x12], 5)
        self.run_(go)

    def test_faults_become_words(self):
        async def go():
            async with self.display() as (f, d):
                for mode, word in (("garbage", "can't read"), ("badsum", "can't read"), ("cut", "closed the connection"), ("silent", "Device ID")):
                    f.mode = mode
                    sam._ids.clear()
                    with brief(PROBE=0.05 if mode == "silent" else 8):
                        r = await self.do(d, "volume", 9)
                        self.assertFalse(r["ok"])
                        self.assertIn(word, r["error"], mode)
                        self.assertEqual((await self.st(d))["controls"], [])
                    f.mode = ""
                    sam._ids.clear()
                    self.assertIn("volume", by(await self.st(d)))
                f.mode = "late"
                self.assertTrue((await self.do(d, "volume", 9))["ok"])
                f.v[0x11] = 0      # asleep: it answers, and says no
                f.mode = ""
                self.assertIn("said no", (await self.do(d, "volume", 10))["error"])
                self.assertFalse((await self.do({**d, "host": "8.8.8.8"}, "volume", 9))["ok"])
        self.run_(go)

    def test_two_at_once_take_turns(self):
        async def go():
            async with self.display() as (f, d):
                got = await asyncio.gather(*(self.do(d, "volume", 10 + i) for i in range(5)), self.st(d))
                self.assertTrue(all(r["ok"] for r in got[:5]))
        self.run_(go)

    def test_secured_protocol(self):
        async def go():
            async with self.display(SecureDisplay, pin=b"0427", tls=server_tls(self.certs[0])) as (f, d):
                s = await self.st({**d, "pin": "0427"})
                self.assertEqual((s["online"], by(s)["volume"]["value"], f.pins), (True, 20, [b"0427"]))
                self.assertTrue((await self.do({**d, "pin": "427"}, "volume", 8))["ok"])      # a leading zero lost on the way
                self.assertEqual(f.v[0x12], 8)
                n = len(f.pins)
                r = await self.do({**d, "pin": "0427", "tls_pin": "0" * 64}, "volume", 9)
                self.assertIn("another certificate", r["error"])
                self.assertEqual((f.v[0x12], len(f.pins)), (8, n))      # nothing was sent
                bad = {**d, "pin": "9999"}
                s = await self.st(bad)
                self.assertEqual((s["online"], s["auth"], s["controls"]), (True, False, []))
                for _ in range(5):
                    await self.st(bad)
                    self.assertFalse((await self.do(bad, "volume", 1))["ok"])
                self.assertEqual(f.pins.count(b"9999"), 1)      # BUCS does not get the display blocked
                f.blocked = True
                self.assertIn("blocked", (await self.do({**d, "pin": "0427"}, "volume", 1))["error"])
                self.assertFalse((await self.do({**d, "pin": "12a"}, "volume", 1))["ok"])
                f.faults.clear()      # the refused certificate ended one talk before the PIN
            self.assertNotIn("0427", " ".join(self.said))
            self.assertNotIn("9999", " ".join(self.said))
        self.run_(go)

    def test_secured_display_without_pin_and_plain_display_with_pin(self):
        async def go():
            async with self.display(SecureDisplay, pin=b"0427", tls=server_tls(self.certs[0])) as (f, d):
                s = await self.st(d)
                self.assertEqual((s["auth"], s["controls"]), (False, []))
                self.assertIn("PIN", s["detail"])
                self.assertEqual(getattr(f, "pins"), [])
                f.faults.clear()      # it noted the open question, as it should
            async with self.display() as (f, d):
                with brief(BANNER=0.05):
                    self.assertTrue((await self.do({**d, "pin": "0427"}, "volume", 8))["ok"])
                self.assertNotIn(b"0427", b"".join(x[1] for x in f.log))
        self.run_(go)

    def test_player_of_the_same_screen(self):
        async def go():
            c = devdrive.control
            self.player.media_controls.return_value = [c("play", "button", "Play", group="play"), c("show", "media", "Show here", group="play"), c("volume", "slider", "Volume", 3, group="sound")]
            async with self.display() as (f, d):
                s = by(await self.st(d))
                self.assertEqual(s["volume"]["value"], 20)      # the display's own
                self.assertTrue({"show", "dlna_play"} <= set(s) and "play" not in s and "dlna_volume" not in s)
                await self.do(d, "dlna_play")
                await self.do(d, "show", "http://x/")
                self.assertEqual([x.args[1:3] for x in self.player.media_order.await_args_list], [("play", None), ("show", "http://x/")])
                f.shut()      # network control not switched on at the display: playing still works, and BUCS says what is missing
                s = await self.st(d)
                self.assertEqual((s["online"], set(by(s))), (True, {"dlna_play", "show", "dlna_volume"}))
                self.assertIn("Remote Management", s["detail"])
                await self.do(d, "dlna_volume", 5)
                self.assertEqual(self.player.media_order.await_args.args[1:3], ("volume", 5))
                self.player.media_controls.side_effect = RuntimeError("x")
                self.assertFalse((await self.st(d))["online"])
            self.player = None
            self.assertFalse((await self.do(d, "show", "x"))["ok"])
        self.run_(go)


class Television(Base):
    @contextlib.asynccontextmanager
    async def tv(self, paired=True, **device):
        t = await FakeTV(self.certs[0], **device).start()
        d = {"kind": "samsungtv", "name": "Den", "host": LO}
        if paired:
            d.update(token="12345678", tls_pin=self.pin(0))
        with mock.patch.multiple(sam, REST_PORT=t.rest_port, WS_PLAIN=t.rest_port, WS_TLS=t.tls_port):
            try:
                yield t, d
            finally:
                await t.stop()

    def pin(self, i):
        import hashlib
        return hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(self.certs[i][0]).read_text())).hexdigest()

    def tearDown(self):
        for secret in ("12345678", "87654321", "55555555", self.pin(0)):
            self.assertNotIn(secret, " ".join(self.said))

    def test_pairing_with_allow(self):
        async def go():
            async with self.tv(paired=False) as (t, d):
                s = await self.st(d)
                self.assertEqual((s["online"], s["auth"], s["controls"], t.links), (True, False, [], 0))      # looking never puts a question on the TV
                r = await sam.pair_start(d, self.net)
                self.assertTrue(r["ok"] and "Allow" in r["wait"] and t.links == 0)
                r = await sam.pair_finish(d, "", self.net)
                self.assertEqual(r, {"ok": True, "secrets": {"token": "87654321", "tls_pin": self.pin(0)}, "learned": {"mac": "aa:bb:cc:dd:ee:01"}})
                d.update(r["secrets"])
                s = await self.st(d)
                self.assertNotIn("auth", s)
                self.assertEqual(dict(by(s)["app"]["options"]), {"111299001912": "YouTube", "org.tizen.browser": "Internet"})
                self.assertTrue((await self.do(d, "volume_up"))["ok"])
                self.assertEqual((t.asked, t.keys), (1, ["KEY_VOLUP"]))
        self.run_(go)

    def test_pairing_refused_or_ignored(self):
        async def go():
            async with self.tv(paired=False) as (t, d):
                for answer in ("deny", "timeout", "nobody", "cut", "garbage"):
                    t.answer = answer
                    with brief(PAIR_WAIT=0.3 if answer == "nobody" else 8):
                        r = await sam.pair_finish(d, "", self.net)
                    self.assertFalse(r["ok"], answer)
                    self.assertNotIn("secrets", r)
                    self.assertGreater(len(r["error"]), 30)
                t.device["PowerState"] = "standby"
                self.assertFalse((await sam.pair_start(d, self.net))["ok"])
            self.assertFalse((await sam.pair_start(d, self.net))["ok"])
        self.run_(go)

    def test_keys_are_sent_and_never_called_sure(self):
        async def go():
            async with self.tv() as (t, d):
                for k, (name, _, _) in sam.KEYS.items():
                    r = await self.do(d, k)
                    self.assertEqual((r["ok"], r["sure"], t.keys[-1]), (True, False, name))
                r = await self.do(d, "number", "105")
                self.assertEqual((r["ok"], t.keys[-4:]), (True, ["KEY_1", "KEY_0", "KEY_5", "KEY_ENTER"]))
                self.assertTrue((await self.do(d, "type", "Grüße"))["ok"])
                self.assertEqual((t.texts, t.faults), (["Grüße"], []))
                n = t.links
                for k, v in (("number", "1x"), ("type", ""), ("type", "a\nb"), ("app", "nope"), ("link", "javascript:x"), ("link", None)):
                    self.assertFalse((await self.do(d, k, v))["ok"], k)
                self.assertEqual(t.links, n)
                c = by(await self.st(d))
                self.assertEqual({k for k, x in c.items() if x.get("ask")}, {"power", "hdmi", "tv"})
                t.device["old"] = True
                with brief(KEY_REST=8):
                    self.assertIn("older kind", (await self.do(d, "up"))["error"])
        self.run_(go)

    def test_web_address_and_apps(self):
        async def go():
            async with self.tv() as (t, d):
                url = "http://192.168.1.5:8765/display?a=1"
                r = await self.do(d, "link", url)
                self.assertEqual((r["ok"], "sure" in r, t.opened[-1]), (True, False, {"appId": "org.tizen.browser", "action_type": "NATIVE_LAUNCH", "metaTag": url}))
                self.assertTrue((await self.do(d, "app", "111299001912"))["ok"])
                self.assertEqual(t.opened[-1], {"appId": "111299001912", "action_type": "DEEP_LINK"})
                t.launch = 404
                self.assertFalse((await self.do(d, "link", url))["ok"])
                t.launch = None      # no answer: the TV's list of open apps decides
                with brief(LAUNCH=0.1):
                    self.assertTrue((await self.do(d, "link", url))["ok"])
                    t.visible = False
                    self.assertIn("did not open", (await self.do(d, "link", url))["error"])
                    t.visible = None
                    self.assertIs((await self.do(d, "link", url))["sure"], False)
        self.run_(go)

    def test_power_is_read_back(self):
        async def go():
            async with self.tv() as (t, d):
                r = await self.do(d, "power", False)
                self.assertEqual((r, t.keys), ({"ok": True, "say": "Den is off."}, ["KEY_POWER"]))
                self.assertEqual((await self.do(d, "power", False))["say"], "Den is already off.")
                s = await self.st(d)
                self.assertEqual((s["detail"], set(by(s)), by(s)["power"]["value"]), ("Off, waiting on the network · QE55Q60TAU", {"power"}, False))
                self.assertIn("is off", (await self.do(d, "volume_up"))["error"])
                self.assertEqual(t.keys, ["KEY_POWER"])

                async def woken():
                    t.device["PowerState"] = "on"
                self.on_wake = woken
                r = await self.do(d, "power", True)
                self.assertEqual((r["say"], t.keys, self.woken), ("Den is on.", ["KEY_POWER"], ["aa:bb:cc:dd:ee:01"]))      # the key switches over, so it did not go out again
                self.on_wake, t.device["PowerState"] = None, "standby"
                self.assertEqual(((await self.do(d, "power", True))["say"], t.keys), ("Den is on.", ["KEY_POWER"] * 2))
                t.goes_off = False
                self.assertIn("still on", (await self.do(d, "power", False))["error"])
                t.goes_off = t.leaves = True      # goes off the network altogether
                self.assertTrue((await self.do(d, "power", False))["ok"])
                self.assertEqual(set(by(await self.st(d))), {"wake"})
                self.assertFalse((await self.do(d, "wake"))["ok"])
                sam._macs.clear()
                self.assertEqual((await self.st(d))["controls"], [])
        self.run_(go)

    def test_power_of_a_frame_and_of_a_set_that_does_not_tell(self):
        async def go():
            async with self.tv(FrameTVSupport="true") as (t, d):
                self.assertEqual((await self.do(d, "power", False))["say"], "Den is off.")
                self.assertEqual((t.keys.count("Press KEY_POWER"), t.keys[-1]), (40, "Release KEY_POWER"))
            async with self.tv(PowerState=None) as (t, d):
                c = by(await self.st(d))["power"]
                self.assertEqual((c["type"], c["ask"]), ("button", "the TV goes off"))
                r = await self.do(d, "power")
                self.assertEqual((r["ok"], r["sure"], t.keys), (True, False, ["KEY_POWER"]))
        self.run_(go)

    def test_frame_that_goes_off_while_the_key_is_held(self):
        """The line breaks because the order worked. "Try again" would switch the TV on again."""
        async def go():
            async with self.tv(FrameTVSupport="true") as (t, d):
                real = t.do

                async def do(ws, raw):
                    await real(ws, raw)
                    if t.keys.count("Press KEY_POWER") == 5:
                        t.device["PowerState"] = "standby"
                        ws.transport.abort()
                t.do = do
                with brief(HOLD_STEP=0.02):
                    r = await self.do(d, "power", False)
                self.assertEqual(r, {"ok": True, "say": "Den is off."})
        self.run_(go)

    def test_keys_are_those_of_the_list(self):
        """Typed off https://www.home-assistant.io/integrations/samsungtv/ , not taken from the driver."""
        names = {"volume_up": "VOLUP", "volume_down": "VOLDOWN", "mute": "MUTE", "up": "UP", "left": "LEFT", "ok": "ENTER", "right": "RIGHT", "down": "DOWN", "back": "RETURN", "home": "HOME", "menu": "MENU", "exit": "EXIT", "info": "INFO",
                 "guide": "GUIDE", "source": "SOURCE", "hdmi": "HDMI", "tv": "TV", "play": "PLAY", "pause": "PAUSE", "stop": "STOP", "rewind": "REWIND", "forward": "FF", "channel_up": "CHUP", "channel_down": "CHDOWN", **{f"digit_{i}": str(i) for i in range(10)}}
        self.assertEqual({k: v[0] for k, v in sam.KEYS.items()}, {k: "KEY_" + v for k, v in names.items()})

    def test_description_that_drips(self):
        """One byte now and then keeps every single read alive. The question as a whole must end too."""
        async def go():
            async def drip(r, w):
                with contextlib.suppress(Exception):
                    w.write(b"HTTP/1.1 200 OK\r\nContent-Length: 9999\r\n\r\n")
                    for _ in range(100):
                        w.write(b" ")
                        await w.drain()
                        await asyncio.sleep(0.05)
                w.close()
            srv = await asyncio.start_server(drip, LO, 0)
            port = srv.sockets[0].getsockname()[1]
            LISTEN.add(port)
            try:
                with mock.patch.multiple(sam, REST_PORT=port, WS_TLS=1, LOOKUP=0.3):
                    self.assertFalse((await asyncio.wait_for(sam.pair_start({"kind": "samsungtv", "host": LO}, self.net), 3))["ok"])
            finally:
                LISTEN.discard(port)
                srv.close()
                await asyncio.sleep(0.1)
        self.run_(go)

    def test_old_door_without_token(self):
        async def go():
            async with self.tv(paired=False, TokenAuthSupport=None, modelName="UE43KU6000") as (t, d):
                LISTEN.discard(t.tls_port)
                self.assertIn("up", by(await self.st(d)))
                self.assertTrue((await self.do(d, "up"))["ok"])
                self.assertEqual(t.keys, ["KEY_UP"])
                r = await self.do({**d, "token": "12345678"}, "up")      # a paired TV is never spoken to in the open
                self.assertFalse(r["ok"])
                self.assertEqual(t.keys, ["KEY_UP"])
            async with self.tv(modelName="UE48JU6400") as (t, d):
                self.assertEqual((await self.st(d))["controls"], [])
                self.assertFalse((await self.do(d, "up"))["ok"])
                self.assertFalse((await sam.pair_start(d, self.net))["ok"])
        self.run_(go)

    def test_token_changes_and_token_refused(self):
        async def go():
            async with self.tv() as (t, d):
                t.next_token = "55555555"
                self.assertTrue((await self.do(d, "up"))["ok"])
                t.next_token = None
                self.assertTrue((await self.do(d, "up"))["ok"])      # the old one is not valid any more; BUCS took the new one
                self.assertEqual(t.asked, 0)
                sam._fresh.clear()
                t.answer = "deny"
                self.assertIn("Press PAIR", (await self.do(d, "up"))["error"])
                t.answer = "nobody"
                with brief(HELLO=0.3):
                    self.assertIn("choose Allow", (await self.do(d, "up"))["error"])
                self.assertEqual(t.keys, ["KEY_UP"] * 2)
        self.run_(go)

    def test_other_certificate_gets_no_token(self):
        async def go():
            async with self.tv() as (t, d):
                r = await self.do({**d, "tls_pin": self.pin(1)}, "up")
                self.assertIn("another certificate", r["error"])
                self.assertEqual((t.links, t.keys), (0, []))      # the address with the token never went out
        self.run_(go)

    def test_token_is_not_logged(self):
        async def go():
            async with self.tv() as (t, d):
                root, seen = logging.getLogger(), []
                h = logging.Handler()
                h.emit = lambda rec: seen.append(rec.getMessage())
                level = root.level
                root.addHandler(h)
                root.setLevel(logging.DEBUG)
                try:
                    self.assertTrue((await self.do(d, "up"))["ok"])
                finally:
                    root.removeHandler(h)
                    root.setLevel(level)
                self.assertNotIn("12345678", " ".join(seen))
        self.run_(go)

    def test_real_volume_from_the_player(self):
        async def go():
            c = devdrive.control
            self.player.media_controls.return_value = [c("volume", "slider", "Volume", 12, group="sound"), c("mute", "toggle", "Mute", False, group="sound"), c("play", "button", "Play", group="play")]
            async with self.tv() as (t, d):
                s = by(await self.st(d))
                self.assertEqual((s["volume"]["value"], s["mute"]["type"]), (12, "button"))
                self.assertTrue("dlna_play" in s and "play" not in s)
                await self.do(d, "volume", 15)
                self.assertEqual(self.player.media_order.await_args.args[1:3], ("volume", 15))
        self.run_(go)


class Finding(Base):
    def test_find_tells_them_apart(self):
        async def go():
            t, f = await FakeTV(self.certs[0]).start(), await FakeDisplay(number=1).start()
            none = 1
            try:
                with mock.patch.multiple(sam, REST_PORT=t.rest_port, WS_TLS=t.tls_port, MDC_PORT=none):
                    self.assertEqual(await sam.find(LO, self.net), {"kind": "samsungtv", "name": "Living room", "model": "QE55Q60TAU", "sure": 3, "mac": "aa:bb:cc:dd:ee:01"})
                    for model, kind in (("QB55R", "samsungmdc"), ("LH55QBRBGCXXL", "samsungmdc"), ("QE43R", "samsungmdc"), ("QE43LS03A", "samsungtv"), ("QN55Q80T", "samsungtv"), ("UE48JU6400", None)):
                        t.device["modelName"] = model
                        got = await sam.find(LO, self.net)
                        self.assertEqual(got and got["kind"], kind, model)
                        self.assertEqual("note" in (got or {}), kind == "samsungmdc")      # network control is off there: say what to switch on
                    t.device.update(type="Speaker", description="Other")
                    self.assertIsNone(await sam.find(LO, self.net))
                with mock.patch.multiple(sam, REST_PORT=none, WS_TLS=none, MDC_PORT=f.port):
                    before = dict(f.v)
                    self.assertEqual(await sam.find(LO, self.net), {"kind": "samsungmdc", "model": "QB55R", "display_id": "1", "sure": 3, "name": "Samsung QB55R"})
                    self.assertEqual((before, t.links), (f.v, 0))
                    f.number = 0
                    for f.mode in ("garbage", "silent", "cut"):
                        sam._ids.clear()
                        with brief(PROBE=0.05 if f.mode == "silent" else 8):
                            self.assertIsNone(await sam.find(LO, self.net))
            finally:
                await t.stop()
                await f.stop()
            s = await SecureDisplay(pin=b"0000", tls=server_tls(self.certs[0])).start()
            try:
                with mock.patch.multiple(sam, REST_PORT=none, WS_TLS=none, MDC_PORT=s.port):
                    got = await sam.find(LO, self.net)
                    self.assertEqual((got["kind"], got["needs_pin"]), ("samsungmdc", True))
            finally:
                await s.stop()
        self.run_(go)

    def test_find_stays_in_the_own_network(self):
        async def go():
            self.net.tcp, self.net.http = mock.AsyncMock(side_effect=OSError), mock.AsyncMock(side_effect=OSError)
            self.assertIsNone(await sam.find("8.8.8.8", self.net))
            self.assertEqual((self.net.tcp.await_count, self.net.http.await_count), (0, 0))
        self.run_(go)

    def test_shape(self):
        for k, a in sam.KINDS.items():
            self.assertTrue(a["control"] and a["label"] and a["note"] and a["icon"])
            self.assertIn(a["pair"], (None, "allow", "code"))
            self.assertEqual(a["fields"][0]["key"], "host")
            for f in a["fields"]:
                self.assertEqual(f["key"] in devdrive.SECRETS, bool(f.get("secret")))

    def test_the_real_player_module_fits(self):
        """drv_dlna is another file; when it is there, it must have the two doors this driver uses."""
        try:
            import drv_dlna
        except ImportError:
            self.skipTest("drv_dlna is not here")
        import inspect
        self.assertEqual(list(inspect.signature(drv_dlna.media_controls).parameters), ["d", "net"])
        self.assertEqual(list(inspect.signature(drv_dlna.media_order).parameters), ["d", "key", "value", "net"])


if __name__ == "__main__":
    unittest.main()
