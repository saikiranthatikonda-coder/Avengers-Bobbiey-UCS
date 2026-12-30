"""ANDROID TV: the driver against an emulated television on 127.0.0.1, with real TLS and real certificates. No internet, no real device.

The emulator follows the published message files on its own: its own protobuf reader that refuses unknown fields and wrong types, the order of messages, the
secret computed from the certificate it really received, a client certificate it knows from pairing, pings that must be answered. What it can't prove is how a real TV behaves."""

import asyncio
import contextlib
import datetime
import hashlib
import itertools
import json
import socket
import ssl
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import devdrive  # noqa: E402
import drv_androidtv as drv  # noqa: E402

YOUTUBE, NETFLIX = "com.google.android.youtube.tv", "com.netflix.ninja"
MAC = "AA:BB:CC:DD:EE:FF"
CN = f"atvremote/BRAVIA_UR2/BRAVIA_UR2/BRAVIA 4K UR2/{MAC}"

# The messages a TV accepts: {number: (name, type)}, type = int, str, bytes, a nested table, or [table] for a repeated one. From polo.proto and remotemessage.proto.
ENC = {1: ("type", int), 2: ("symbol_length", int)}
POLO = {1: ("version", int), 2: ("status", int), 10: ("request", {1: ("service", str), 2: ("client", str)}), 20: ("options", {1: ("input", [ENC]), 2: ("output", [ENC]), 3: ("role", int)}),
        30: ("configuration", {1: ("encoding", ENC), 2: ("role", int)}), 40: ("secret", {1: ("secret", bytes)})}
INFO = {1: ("model", str), 2: ("vendor", str), 3: ("unknown1", int), 4: ("unknown2", str), 5: ("package", str), 6: ("version", str)}
EDIT = {1: ("insert", int), 2: ("object", {1: ("start", int), 2: ("end", int), 3: ("value", str)})}
REMOTE = {1: ("configure", {1: ("code1", int), 2: ("info", INFO)}), 2: ("set_active", {1: ("active", int)}), 9: ("pong", {1: ("val1", int)}), 10: ("key", {1: ("code", int), 2: ("direction", int)}),
          21: ("edit", {1: ("ime", int), 2: ("field", int), 3: ("infos", [EDIT])}), 90: ("link", {1: ("app_link", str)})}


class Stop(Exception):
    """The TV ended it as the specification says."""


class Bad(Exception):
    """The driver broke the specification."""


def enc(n):
    out = bytearray()
    while n > 127:
        out.append(n % 128 + 128)
        n //= 128
    return bytes(out) + bytes([n])


def msg(*parts):
    """(number, int | str | bytes) …, zero and empty values are left out as in proto3 unless given as bytes."""
    out = b""
    for n, v in parts:
        if isinstance(v, int):
            out += enc(n * 8) + enc(v) if v else b""
        else:
            v = v.encode() if isinstance(v, str) else v
            out += enc(n * 8 + 2) + enc(len(v)) + v
    return out


def dec(b, table):
    out, i = {}, 0
    def number():
        nonlocal i
        n = mul = 0
        for k in range(10):
            if i >= len(b):
                raise Bad("cut varint")
            c = b[i]
            i += 1
            n += (c % 128) << (7 * k)
            if c < 128:
                return n
        raise Bad("long varint")
    while i < len(b):
        tag = number()
        if tag // 8 not in table:
            raise Bad(f"unknown field {tag // 8}")
        name, kind = table[tag // 8]
        if (tag % 8) != (0 if kind is int else 2):
            raise Bad(f"wrong type of {name}")
        if kind is int:
            out[name] = number()
            continue
        size = number()
        v, i = b[i:i + size], i + size
        if len(v) != size:
            raise Bad("cut field")
        if isinstance(kind, list):
            out.setdefault(name, []).append(dec(v, kind[0]))
        else:
            out[name] = v if kind is bytes else v.decode("utf-8") if kind is str else dec(v, kind)
    return out


def certificate(subject, k=None):
    k = k or rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now, who = datetime.datetime.now(datetime.timezone.utc), x509.Name(subject)
    c = x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(k.public_key()).serial_number(7).not_valid_before(now - datetime.timedelta(days=2)).not_valid_after(now + datetime.timedelta(days=9)).sign(k, hashes.SHA256())
    return c, c.public_bytes(serialization.Encoding.PEM) + k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def alpha(client, server, nonce):
    """PoloChallengeResponse.getAlpha: SHA-256(client modulus, client exponent, server modulus, server exponent, nonce), without leading zero bytes."""
    h = b""
    for c in (client, server):
        n = c.public_key().public_numbers()
        for x in (n.n, n.e):
            h += bytes.fromhex(f"{x:x}".zfill(len(f"{x:x}") + len(f"{x:x}") % 2))
    return hashlib.sha256(h + nonce).digest()


class TV:
    def __init__(self, cert=None):
        self.cert, self.pem = cert or SERVER
        self.trust, self.known = [], []              # certificates the pairing port may see, certificates that finished pairing
        self.faults, self.keys, self.links, self.typed, self.pongs = [], [], [], [], 0
        self.on, self.level, self.max, self.muted, self.app = True, 12, 100, False, "com.google.android.apps.tv.launcherx"
        self.features, self.nonce, self.code, self.opened = 639, b"\x1f\xa2", "", 0
        self.silent = self.mute_volume = self.leave_when_off = self.garbage = self.slow = self.refuse = self.cut_at_start = self.echo = False
        self.pair_status, self.pair_silent, self.installed, self.stuck_mute = None, False, {YOUTUBE, NETFLIX}, False
        self.servers, self.live, self.late_counters = [], set(), False

    def context(self, trust):
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        with tempfile.TemporaryDirectory(dir=TMP) as t:
            p = Path(t, "s.pem")
            p.write_bytes(self.pem)
            c.load_cert_chain(p)
        c.verify_mode = ssl.CERT_REQUIRED            # a TV wants a client certificate on both ports
        for pem in trust:
            c.load_verify_locations(cadata=pem)
        return c

    async def start(self):
        self.pair_ctx, self.ctx = self.context(self.trust), self.context(self.known)
        self.servers = [await asyncio.start_server(self._guard(self.remote), "127.0.0.1", 0, ssl=self.ctx), await asyncio.start_server(self._guard(self.pairing), "127.0.0.1", 0, ssl=self.pair_ctx)]
        drv.PORT, drv.PAIR_PORT = (s.sockets[0].getsockname()[1] for s in self.servers)
        return self

    def expect(self, pair):
        """Python's ssl can't take an unknown client certificate and look at it, so the test tells the pairing port which one will come. The TLS handshake still proves the key."""
        self.pair_ctx.load_verify_locations(cadata=pair[0])
        return pair

    def paired(self, pem):
        self.known.append(pem)
        self.ctx.load_verify_locations(cadata=pem)

    async def stop(self):
        for s in self.servers:
            s.close()
        for w in list(self.live):
            w.transport.abort()
        for _ in range(100):
            if not self.live:
                break
            await asyncio.sleep(0.01)

    def _guard(self, talk):
        async def run(r, w):
            self.live.add(w)
            self.opened += 1
            try:
                with contextlib.suppress(Stop):
                    await talk(r, w)
                w.close()
                await asyncio.wait_for(w.wait_closed(), 1)
            except Bad as e:
                self.faults.append(str(e))
            except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError, asyncio.CancelledError):
                pass
            finally:
                self.live.discard(w)
                w.transport.abort()
        return run

    async def read(self, r, table):
        n = 0
        for k in range(5):
            c = (await r.readexactly(1))[0]
            n += (c % 128) << (7 * k)
            if c < 128:
                break
        if not 0 < n < 65536:
            raise Bad("wrong length in front")
        return dec(await r.readexactly(n), table)

    async def say(self, w, body):
        data = enc(len(body)) + body
        for i, part in enumerate([data[i:i + 1] for i in range(len(data))] if self.slow else [data]):
            w.write(part)
            await w.drain()
            if self.slow and i % 25 == 0:
                await asyncio.sleep(0.002)

    # ── port 6467 ──
    async def pairing(self, r, w):
        client = x509.load_der_x509_certificate(w.get_extra_info("ssl_object").getpeercert(True))
        async def step(name, answer):
            m = await self.read(r, POLO)
            if m.get("version") != 2 or m.get("status") != 200 or set(m) != {"version", "status", name}:
                raise Bad(f"expected {name}, got {sorted(m)}")
            if self.pair_silent:
                await r.read()
            if self.pair_status and self.pair_status[0] == name:
                await self.say(w, msg((1, 2), (2, self.pair_status[1])))
                raise Stop
            return m[name]
        ok = [(1, 2), (2, 200)]
        m = await step("request", 11)
        if m.get("service") != "atvremote" or not m.get("client"):
            raise Bad("pairing request")
        await self.say(w, msg(*ok, (11, msg((1, "BRAVIA")))))
        m = await step("options", 20)
        if m != {"input": [{"type": 3, "symbol_length": 6}], "role": 1}:
            raise Bad("options")
        await self.say(w, msg(*ok, (20, msg((1, msg((1, 3), (2, 6))), (3, 2)))))
        m = await step("configuration", 31)
        if m != {"encoding": {"type": 3, "symbol_length": 6}, "role": 1}:
            raise Bad("configuration")
        right = alpha(client, self.cert, self.nonce)
        self.code = (right[:1] + self.nonce).hex().upper()
        await self.say(w, msg(*ok, (31, b"")))
        m = await step("secret", 41)
        if m.get("secret") != right:
            await self.say(w, msg((1, 2), (2, 402)))
            return
        self.paired(client.public_bytes(serialization.Encoding.PEM).decode())
        await self.say(w, msg(*ok, (41, msg((1, right)))))

    # ── port 6466 ──
    def volume(self):
        return msg((50, msg((3, "BRAVIA"), (6, self.max), (7, self.level), (8, int(self.muted)))))

    def front(self):
        if self.late_counters:                       # some TVs name the counters only in remote_ime_batch_edit: RemoteProtocol._handle_message in remote.py
            return msg((20, msg((1, msg((12, self.app))))))
        return msg((20, msg((1, msg((1, 5), (12, self.app))), (2, msg((1, 9), (2, ""))))))

    async def remote(self, r, w):
        if self.cut_at_start:
            return
        if self.silent:
            await r.read()
        if self.garbage:
            w.write(b"\x05\xff\xff\xff\xff\xffHTTP/1.1 400")
            await r.read(1)
            return
        await self.say(w, msg((1, msg((1, self.features), (2, msg((1, "BRAVIA 4K UR2"), (2, "Sony"), (3, 1), (4, "14"), (5, "com.google.android.tv.remote.service"), (6, "6.2")))))))
        m = await self.read(r, REMOTE)
        i = m.get("configure", {}).get("info", {})
        active = m.get("configure", {}).get("code1", 0)
        if set(m) != {"configure"} or active & ~self.features or not i.get("package") or not i.get("version") or i.get("unknown1") != 1:
            raise Bad("configure")
        await self.say(w, msg((2, b"")))
        if await self.read(r, REMOTE) != {"set_active": {"active": active}}:
            raise Bad("set_active")
        await self.say(w, msg((8, msg((1, 77), (2, 3)))))
        if await self.read(r, REMOTE) != {"pong": {"val1": 77}}:
            raise Bad("ping not answered")
        self.pongs += 1
        await self.say(w, msg((40, msg((1, int(self.on))))))
        if active & 4:
            await self.say(w, self.front())
            if self.late_counters:
                await self.say(w, msg((21, msg((1, 5), (2, 9)))))
        if active & 64:
            await self.say(w, self.volume())
        while True:
            m = await self.read(r, REMOTE)
            if len(m) != 1:
                raise Bad("one order in one message")
            (what, v), = m.items()
            if self.refuse:
                await self.say(w, msg((3, msg((1, 1)))))
            elif what == "key":
                if not active & 2 or v.get("direction") not in (1, 2, 3) or not v.get("code"):
                    raise Bad("key")
                self.keys.append((v["code"], v["direction"]))
                if await self.pressed(w, v["code"], active):
                    return
            elif what == "link":
                if not active & 512 or not v.get("app_link", "").startswith("https://"):
                    raise Bad("link")
                self.links.append(v["app_link"])
                pkg = next((p for h, p in (("youtube", YOUTUBE), ("netflix", NETFLIX), ("hotstar", "in.startv.hotstar")) if h in v["app_link"]), "com.android.browser")
                if pkg in self.installed or pkg == "com.android.browser":
                    self.app = pkg
                    await self.say(w, self.front())
            elif what == "edit":
                if v.get("ime") != 5 or v.get("field") != 9 or len(v.get("infos", [])) != 1 or v["infos"][0].get("insert") != 1:
                    raise Bad("edit")
                o = v["infos"][0]["object"]
                if o["start"] != len(o["value"]) or o["end"] != len(o["value"]):
                    raise Bad("edit length")
                self.typed.append(o["value"])
            else:
                raise Bad(f"{what} was not asked for")

    async def pressed(self, w, code, active):
        if code == 26:
            self.on = not self.on
            if self.leave_when_off:
                return True
            await self.say(w, msg((40, msg((1, int(self.on))))))
        if code in (24, 25, 164) and self.on and not self.mute_volume:
            was = (self.level, self.muted)
            self.level = max(0, min(self.max, self.level + {24: 1, 25: -1}.get(code, 0)))
            self.muted ^= code == 164 and not self.stuck_mute
            if (self.level, self.muted) != was or self.stuck_mute:
                await self.say(w, self.volume())
        return False


class Net(devdrive.Net):
    """The real way to the network, but a wake-up call goes to the emulator instead of into the air."""
    def __init__(self, on_wake=None):
        super().__init__()
        self.woken, self.on_wake, self.away = [], on_wake, False

    async def tcp(self, *a, **k):
        if self.away:                                # Windows needs 2 s to find a closed port, so the refusal is made here
            raise ConnectionRefusedError(10061, "refused")
        return await super().tcp(*a, **k)

    async def wake(self, mac):
        self.woken.append(mac)
        if self.on_wake:
            await self.on_wake()


def setUpModule():
    global SERVER, OTHER, CLIENT, TMP, _tmp, KEY
    KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _tmp = tempfile.TemporaryDirectory()
    TMP = _tmp.name
    SERVER, OTHER = (certificate([x509.NameAttribute(NameOID.COMMON_NAME, CN)], k) for k in (KEY, None))
    CLIENT = drv.make_cert()


def tearDownModule():
    _tmp.cleanup()


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)      # the test class switches it on, which only makes everything slower
        self.scratch = tempfile.TemporaryDirectory(dir=TMP)
        real = drv.make_cert
        for p in (mock.patch.multiple(drv, PORT=0, PAIR_PORT=0, READY=8, CONFIRM=8, ANSWER=8, SETTLE=8, REFUSAL=0.01, WAKE=8), mock.patch.object(tempfile, "tempdir", self.scratch.name),
                  mock.patch.object(drv, "make_cert", lambda: self.tv.expect(real())), mock.patch.dict(devdrive.DRIVERS, {"androidtv": drv})):
            p.start()
            self.addCleanup(p.stop)
        self.tv, self.net = await TV().start(), Net()
        self.tv.paired(CLIENT[0])
        self.d = {"id": "a1", "kind": "androidtv", "name": "Hall TV", "host": "127.0.0.1", "cert": CLIENT[0], "cert_key": CLIENT[1], "tls_pin": hashlib.sha256(SERVER[0].public_bytes(serialization.Encoding.DER)).hexdigest()}

    async def asyncTearDown(self):
        await drv.close()
        await self.tv.stop()
        await asyncio.sleep(0.02)
        self.assertEqual(self.tv.faults, [], "the driver broke the specification")
        self.assertEqual(list(Path(self.scratch.name).iterdir()), [], "a certificate file was left behind")
        self.assertEqual(asyncio.all_tasks() - {asyncio.current_task()}, set(), "a task was left behind")
        self.scratch.cleanup()

    async def status(self):
        return await devdrive.status(self.d, self.net)

    async def order(self, key, value=None):
        return await devdrive.order(self.d, key, value, self.net)

    async def wait(self, want):
        for _ in range(200):
            if want():
                return
            await asyncio.sleep(0.01)
        self.fail("the TV did not get it")


class Proto(unittest.TestCase):
    def test_bytes_as_seen_on_real_wires(self):      # the examples of the wiki page named in the driver
        self.assertEqual(drv.pb((1, drv.pb((1, 639)))), bytes([10, 3, 8, 255, 4]))
        self.assertEqual(drv.pb((2, drv.pb((1, 622)))), bytes([18, 3, 8, 238, 4]))
        self.assertEqual(drv.pb((10, drv.pb((1, 24), (2, 1)))), bytes([82, 4, 8, 24, 16, 1]))
        self.assertEqual(drv.pb((10, drv.pb((1, 166), (2, 3)))), bytes([82, 5, 8, 166, 1, 16, 3]))
        self.assertEqual(drv.pb((90, b""))[:2], bytes([210, 5]))
        self.assertEqual(drv.fields(bytes([194, 2, 2, 8, 1])), {40: b"\x08\x01"})

    def test_garbage_is_refused(self):
        for b in (b"\x08", b"\x0a\x05ab", b"\x0b\x01", b"\x08" + b"\xff" * 11, b"\x02\x01a", b"\x09\x01"):
            with self.assertRaises(ValueError, msg=b):
                drv.fields(b)
        self.assertEqual(drv.fields(b"\x0d\x00\x00\x00\x01\x11" + b"\x00" * 8 + b"\x18\x05"), {1: b"\x00\x00\x00\x01", 2: b"\x00" * 8, 3: 5})

    def test_links(self):
        self.assertEqual(drv.check_link(" https://www.youtube.com/watch?v=abc "), "https://www.youtube.com/watch?v=abc")
        for u in ("http://a.com", "market://launch?id=x", "intent://x", "https://", "https://u:p@a.com", "https://a.com/a b", "https://a.com:x", "https://a.com/\nb", "https://localhost", None, "https://a.com/" + "x" * 2000):
            with self.assertRaises(drv.Trouble, msg=u):
                drv.check_link(u)


class Pairing(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        for k in ("cert", "cert_key", "tls_pin"):
            self.d.pop(k)

    async def begin(self):
        r = await drv.pair_start(self.d, self.net)
        self.assertTrue(r["ok"], r)
        self.assertNotIn("secrets", r)
        self.assertRegex(self.tv.code, r"^[0-9A-F]{6}$")

    async def test_whole_way(self):
        s = await self.status()
        self.assertEqual((s["online"], s["auth"], s["controls"]), (True, False, []))
        await self.begin()
        typo = f"{int(self.tv.code[:2], 16) ^ 1:02X}" + self.tv.code[2:]
        for wrong in (typo, "12345", "GGGGGG", "", None):      # a typing mistake does not end the pairing
            r = await drv.pair_finish(self.d, wrong, self.net)
            self.assertFalse(r["ok"])
            self.assertNotIn("secrets", r)
        r = await drv.pair_finish(self.d, f" {self.tv.code[:3].lower()} {self.tv.code[3:]} ", self.net)
        self.assertTrue(r["ok"], r)
        self.assertEqual(set(r["secrets"]), {"cert", "cert_key", "tls_pin"})
        self.assertEqual(r["secrets"]["tls_pin"], hashlib.sha256(SERVER[0].public_bytes(serialization.Encoding.DER)).hexdigest())
        k = x509.load_pem_x509_certificate(r["secrets"]["cert"].encode()).public_key()
        self.assertEqual((type(k).__name__, k.key_size), (type(CLIENT_KEY()).__name__, 2048))
        self.d.update(r["secrets"])
        s = await self.status()
        self.assertTrue(s["online"] and s["controls"], s)
        self.assertFalse(drv._pairs)

    async def test_tv_refuses_a_wrong_secret(self):
        await self.begin()
        client = x509.load_pem_x509_certificate(drv._pairs["127.0.0.1"]["cert"].encode())
        nonce = next(b for b in (bytes(x) for x in itertools.product(range(256), repeat=2)) if b != self.tv.nonce and alpha(client, SERVER[0], b)[0] == int(self.tv.code[:2], 16))
        r = await drv.pair_finish(self.d, self.tv.code[:2] + nonce.hex(), self.net)      # the check digits fit by chance, only the TV can see it is wrong
        self.assertFalse(r["ok"])
        self.assertIn("did not accept the characters", r["error"])
        self.assertIn("not open any more", (await drv.pair_finish(self.d, self.tv.code, self.net))["error"])
        self.assertEqual(len(self.tv.known), 1)

    async def test_tv_stops_or_is_silent_or_leaves(self):
        for name in ("request", "options", "configuration"):
            self.tv.pair_status = (name, 400)
            self.assertIn("stopped the pairing", (await drv.pair_start(self.d, self.net))["error"])
        self.tv.pair_status = None
        await self.begin()
        for w in list(self.tv.live):
            w.transport.abort()                      # somebody pressed Cancel on the TV
        self.assertIn("closed the pairing", (await drv.pair_finish(self.d, self.tv.code, self.net))["error"])
        self.tv.pair_silent = True
        real = drv.Wire.next
        with mock.patch.object(drv.Wire, "next", lambda w, s: real(w, 0.1)):
            self.assertIn("did not answer in time", (await drv.pair_start(self.d, self.net))["error"])
        self.assertFalse(drv._pairs)

    async def test_the_pairing_ends_by_itself(self):
        with mock.patch.object(drv, "PAIR_KEEP", 0.15):
            await self.begin()
            await self.wait(lambda: not drv._pairs and not self.tv.live)
        self.assertIn("not open any more", (await drv.pair_finish(self.d, self.tv.code, self.net))["error"])
        await self.begin()
        await self.begin()                           # a second start replaces the first
        await self.wait(lambda: len(self.tv.live) == 1)
        self.assertEqual(len(drv._pairs), 1)

    async def test_not_an_android_tv(self):
        self.net.away = True
        r = await drv.pair_start(self.d, self.net)
        self.assertFalse(r["ok"])
        self.assertNotRegex(r["error"], r"Errno|WinError|Error|Exception")
        r = await drv.pair_start({**self.d, "host": "8.8.8.8"}, self.net)      # refused before anything is sent
        self.assertIn("your own network", r["error"])


def CLIENT_KEY():
    return x509.load_pem_x509_certificate(CLIENT[0].encode()).public_key()


class Remote(Base):
    async def test_status_and_controls(self):
        s = await self.status()
        self.assertEqual(s["state"], {"on": True, "app": "Home screen", "app_id": self.tv.app, "volume": 12, "volume_max": 100, "muted": False, "model": "BRAVIA 4K UR2", "maker": "Sony"})
        self.assertEqual(s["detail"], "On · Home screen · volume 12 of 100")
        c = {x["key"]: x for x in s["controls"]}
        self.assertEqual(len(c), len(s["controls"]))
        self.assertTrue(all(x["group"] in "power sound picture input play keys print".split() for x in c.values()))
        self.assertEqual({k for k, x in c.items() if x.get("ask")}, {"power", "source"})
        self.assertEqual((c["power"]["value"], c["mute"]["type"], c["mute"]["value"], c["app"]["value"]), (True, "toggle", False, None))
        self.assertEqual([n for _, n in c["app"]["options"]], ["YouTube", "Netflix", "Prime Video", "Hotstar"])
        blob = json.dumps(s)
        for hidden in (self.d["tls_pin"], CLIENT[1][40:80], "BEGIN"):
            self.assertNotIn(hidden, blob)

    async def test_only_what_the_tv_says_it_can(self):
        for features, there, missing in ((1 | 2, {"up", "volume_up", "mute"}, {"power", "app", "link", "type"}), (1 | 512, {"app", "link"}, {"power", "up", "mute", "type"}), (1 | 2 | 4 | 32, {"power", "type"}, {"app"})):
            await drv.close()
            self.tv.features = features
            keys = {c["key"]: c for c in (await self.status())["controls"]}
            self.assertTrue(there <= set(keys) and not missing & set(keys), (features, sorted(keys)))
            if "mute" in keys:
                self.assertEqual(keys["mute"]["type"], "button")      # this TV does not tell its volume
        await drv.close()
        self.tv.features = 1 | 512
        for key, v in (("up", None), ("power", True), ("type", "a")):
            self.assertIn("says it can't do this", (await self.order(key, v))["error"])
        self.assertEqual(self.tv.keys, [])

    async def test_every_key_arrives(self):
        want = {"up": 19, "down": 20, "left": 21, "right": 22, "ok": 23, "back": 4, "home": 3, "play_pause": 85, "play": 126, "pause": 127, "next": 87, "previous": 88, "stop": 86, "rewind": 89, "forward": 90,
                "channel_up": 166, "channel_down": 167, "settings": 176, "source": 178, **{f"digit_{n}": 7 + n for n in range(10)}}      # android.view.KeyEvent
        for key, code in want.items():
            r = await self.order(key)
            self.assertEqual((r["ok"], r["sure"], r["say"]), (True, False, "Sent. This device does not confirm it."), key)
            await self.wait(lambda: self.tv.keys and self.tv.keys[-1] == (code, 3))
        self.assertEqual(self.tv.opened, 1, "one link serves quick presses")
        self.assertEqual(set(want) | {"ok_long", "volume_up", "volume_down"}, set(drv.KEYS))
        self.tv.keys.clear()
        await self.order("number", "105")
        await self.order("ok_long")
        await self.wait(lambda: len(self.tv.keys) == 5)
        self.assertEqual(self.tv.keys, [(8, 3), (7, 3), (12, 3), (23, 1), (23, 2)])

    async def test_volume_and_mute_are_read_back(self):
        self.assertEqual(await self.order("volume_up"), {"ok": True, "say": "Volume 13 of 100."})
        self.assertEqual(await self.order("volume_down"), {"ok": True, "say": "Volume 12 of 100."})
        self.assertEqual((await self.order("mute", True))["say"], "The sound is off.")
        self.assertTrue(self.tv.muted)
        n = len(self.tv.keys)
        self.assertEqual((await self.order("mute", True))["say"], "The sound is already off.")
        self.assertEqual(len(self.tv.keys), n, "a second press would switch the sound on")
        self.assertEqual((await self.order("mute"))["say"], "The sound is on.")
        self.tv.stuck_mute = True
        with mock.patch.object(drv, "ANSWER", 0.3):
            self.assertFalse((await self.order("mute", True))["ok"])

    async def test_volume_without_an_answer(self):
        self.tv.mute_volume = True
        with mock.patch.object(drv, "ANSWER", 0.1):
            for key, v in (("volume_up", None), ("mute", True)):
                self.assertFalse((await self.order(key, v))["sure"])
            await drv.close()
            self.tv.level = 100
            self.assertIn("highest", (await self.order("volume_up"))["say"])

    async def test_power(self):
        self.assertEqual((await self.order("power", True))["say"], "Hall TV is already on.")
        self.assertEqual(self.tv.keys, [])
        self.assertEqual(await self.order("power", False), {"ok": True, "say": "Hall TV is off."})
        s = await self.status()
        self.assertEqual((s["online"], s["state"]["on"], [c["key"] for c in s["controls"]], "ask" in s["controls"][0]), (True, False, ["power"], False))
        self.assertIn("says it is off", (await self.order("up"))["say"])
        self.assertEqual((await self.order("power"))["say"], "Hall TV is on.")

    async def test_tv_that_leaves_when_off(self):
        self.tv.leave_when_off = True
        r = await self.order("power", False)
        self.assertEqual((r["ok"], r["sure"]), (True, False))
        self.assertFalse(drv._warm)

    async def test_apps_and_links(self):
        r = await self.order("app", "https://www.youtube.com")
        self.assertEqual(r, {"ok": True, "say": "YouTube is open on the TV."})
        self.assertEqual(next(c["value"] for c in (await self.status())["controls"] if c["key"] == "app"), "https://www.youtube.com")
        self.assertIn("already open", (await self.order("app", "https://www.youtube.com"))["say"])
        with mock.patch.object(drv, "CONFIRM", 0.2):
            r = await self.order("app", "https://www.hotstar.com")      # not installed on this TV
        self.assertEqual((r["ok"], r["sure"]), (True, False))
        self.assertIn("Is Hotstar installed", r["say"])
        self.assertEqual((await self.order("link", "https://example.org/show"))["say"], "com.android.browser is open on the TV.")
        n = len(self.tv.links)
        self.assertFalse((await self.order("app", "https://evil.example"))["ok"])
        self.assertIn("https://", (await self.order("link", "market://launch?id=x"))["error"])
        self.assertEqual(len(self.tv.links), n)

    async def test_typing(self):
        self.assertFalse((await self.order("type", "Дом 7 हिन्दी"))["sure"])
        await self.wait(lambda: self.tv.typed == ["Дом 7 हिन्दी"])
        await drv.close()
        self.tv.late_counters = True
        self.assertFalse((await self.order("type", "seven"))["sure"])
        await self.wait(lambda: self.tv.typed[1:] == ["seven"])
        for bad in ("", None, "a\nb", "x" * 301, 7):
            self.assertFalse((await self.order("type", bad))["ok"])
        for key, bad in (("number", "12a"), ("number", ""), ("number", None), ("number", "1234567"), ("number", "١"), ("nonsense", None)):
            self.assertFalse((await self.order(key, bad))["ok"], (key, bad))
        self.assertEqual(self.tv.keys, [])

    async def test_refused_by_the_tv(self):
        self.tv.refuse = True
        for key, v in (("up", None), ("app", "https://www.youtube.com")):
            with mock.patch.object(drv, "REFUSAL", 5):
                r = await self.order(key, v)
            self.assertFalse(r["ok"], key)
            self.assertIn("did not accept", r["error"])


class Faults(Base):
    async def test_unknown_or_missing_certificate(self):
        self.d["cert"], self.d["cert_key"] = drv.make_cert()       # the TV was reset, or this one never paired
        s = await self.status()
        self.assertEqual((s["online"], s["auth"], s["controls"]), (True, False, []), s)
        self.assertIn("press PAIR", s["detail"])
        self.assertIn("press PAIR", (await self.order("up"))["error"])
        self.d["cert_key"] = "broken"
        self.assertFalse((await self.status())["auth"])
        self.assertEqual(self.tv.keys, [])

    async def test_the_tv_gives_the_reason(self):
        """asyncio servers hang up without a TLS alert, real ones send it. So here a plain blocking TLS server turns the certificate down."""
        s = socket.create_server(("127.0.0.1", 0))
        s.settimeout(5)
        ctx = self.tv.context([OTHER[1].decode().split("-----BEGIN PRIVATE")[0]])
        def once():
            c, _ = s.accept()
            c.settimeout(5)
            try:
                ctx.wrap_socket(c, server_side=True).close()
            except ssl.SSLError as e:
                c.close()
                return e.reason
        with mock.patch.object(drv, "PORT", s.getsockname()[1]):
            why, st = await asyncio.gather(asyncio.to_thread(once), self.status())
        s.close()
        self.assertIn("auth", st, st)
        self.assertEqual((why, st["auth"]), ("CERTIFICATE_VERIFY_FAILED", False))
        self.assertRegex(st["detail"], "[Pp]ress PAIR")

    async def test_another_device_at_this_address(self):
        self.d["tls_pin"] = "0" * 64
        s = await self.status()
        self.assertFalse(s["auth"])
        self.assertIn("another identity", s["detail"])
        self.assertFalse((await self.order("up"))["ok"])
        self.assertNotIn("0" * 64, json.dumps(s))
        self.assertEqual(self.tv.pongs, 0, "nothing was said to it")

    async def test_silence_garbage_cut_and_slow(self):
        self.tv.silent = True
        t = time.monotonic()
        with mock.patch.object(drv, "READY", 0.2):
            s = await self.status()
        self.assertLess(time.monotonic() - t, 6)
        self.assertIn("not ready", s["detail"])
        self.tv.silent, self.tv.garbage = False, True
        s = await self.status()
        self.assertIsNone(s["online"])
        self.assertIn("can't read", s["detail"])
        self.tv.garbage, self.tv.cut_at_start = False, True
        self.assertIn("hung up", (await self.order("up"))["error"])
        self.tv.cut_at_start, self.tv.slow = False, True
        self.assertEqual((await self.status())["state"]["volume"], 12)
        for x in (s,):
            self.assertNotRegex(json.dumps(x), r"Errno|WinError|Exception|Traceback")

    async def test_a_dead_link_is_replaced(self):
        await self.status()
        for w in list(self.tv.live):
            w.transport.abort()
        await self.wait(lambda: not self.tv.live)
        self.assertTrue((await self.order("volume_up"))["ok"])
        self.assertEqual((self.tv.opened, self.tv.level), (2, 13))

    async def test_the_link_closes_by_itself(self):
        with mock.patch.object(drv, "WARM", 0.1):
            await self.status()
            self.assertEqual(len(drv._warm), 1)
            await self.wait(lambda: not drv._warm and not self.tv.live)

    async def test_two_at_once(self):
        r = await asyncio.gather(self.status(), self.order("up"), self.order("down"))
        self.assertTrue(r[0]["online"] and r[1]["ok"] and r[2]["ok"], r)
        self.assertEqual(len(drv._warm), 1)
        await self.wait(lambda: len(self.tv.live) == 1)

    async def test_plain_text_server(self):
        async def http(r, w):
            await r.read(100)
            w.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
            w.close()
        s = await asyncio.start_server(http, "127.0.0.1", 0)
        with mock.patch.object(drv, "PORT", s.sockets[0].getsockname()[1]):
            self.assertIn("not the way an Android TV does", (await self.status())["detail"])
        s.close()

    async def test_away_and_wake(self):
        self.net.away = True
        s = await self.status()
        self.assertEqual((s["online"], s["controls"]), (False, []))
        self.assertIn("Use its own remote", (await self.order("power", True))["error"])
        self.d["mac"] = MAC
        self.assertEqual([c["key"] for c in (await self.status())["controls"]], ["wake"])
        with mock.patch.object(drv, "WAKE", 0.3):
            self.assertIn("does not answer", (await self.order("wake"))["error"])
        self.tv.on = False
        async def rise():
            self.net.away = False
        self.net = Net(rise)
        self.net.away = True
        self.assertEqual(await self.order("power", True), {"ok": True, "say": "Hall TV is on."})
        self.assertEqual((self.net.woken, self.tv.on), ([MAC], True))


class Find(Base):
    async def test_find(self):
        with mock.patch.object(drv, "_finder", []), mock.patch.object(drv, "make_cert", lambda: self.tv.expect(CLIENT)):
            self.assertEqual(await drv.find("127.0.0.1", self.net), {"kind": "androidtv", "name": "BRAVIA 4K UR2", "model": "BRAVIA 4K UR2", "host": "127.0.0.1", "sure": 3})
            self.assertEqual(self.tv.code, "", "nothing appears on the TV")
            await self.tv.stop()
            for subject, name in (([(NameOID.COMMON_NAME, f"atvremote/{MAC}"), (NameOID.DN_QUALIFIER, "fugu/fugu/Nexus Player/")], "Nexus Player"), ([(NameOID.COMMON_NAME, "router.local")], None)):
                drv._finder.clear()
                self.tv = await TV(certificate([x509.NameAttribute(o, v) for o, v in subject], KEY)).start()
                r = await drv.find("127.0.0.1", self.net)
                self.assertEqual(r and r["name"], name)
                await self.tv.stop()

    def test_shape(self):
        k = drv.KINDS["androidtv"]
        self.assertEqual((k["pair"], k["control"], k["fields"][0]["key"]), ("code", True, "host"))


if __name__ == "__main__":
    unittest.main()
