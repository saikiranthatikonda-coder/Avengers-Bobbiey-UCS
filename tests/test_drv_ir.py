"""Infrared boxes against emulators on 127.0.0.1, written from the protocol papers (python-broadlink's protocol.md, Tasmota, ESPHome and Home Assistant documentation).
They prove that BUCS keeps to those papers, not that a certain box or television obeys."""

import asyncio
import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import devdrive  # noqa: E402
import devices  # noqa: E402
import drv_ir as ir  # noqa: E402
import ircodes  # noqa: E402

KEY0, IV = bytes.fromhex("097628343fe99e23765c1513accf8b02"), bytes.fromhex("562e17996d093d28ddb3ba695a2e6f58")
MAC = bytes.fromhex("a043b0010203")


def aes(key, data, enc):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    c = Cipher(algorithms.AES(key), modes.CBC(IV))
    c = c.encryptor() if enc else c.decryptor()
    return c.update(data) + c.finalize()


def total(b):
    return sum(b, 0xBEAF) & 0xFFFF


class FakeBroadlink(asyncio.DatagramProtocol):
    """The box's side of the protocol, with its own bookkeeping."""

    def __init__(self, kind=0x648D, locked=False, lose=0):
        self.kind, self.locked, self.lose = kind, locked, lose
        self.key, self.id, self.sent, self.heard, self.learning, self.bad, self.auths = None, 0, [], None, False, [], 0
        self.expire = False

    async def start(self):
        self.tr, _ = await asyncio.get_running_loop().create_datagram_endpoint(lambda: self, local_addr=("127.0.0.1", 0))
        self.port = self.tr.get_extra_info("sockname")[1]
        return self

    def connection_made(self, tr):
        self.tr = tr

    def datagram_received(self, d, addr):
        if self.lose:
            self.lose -= 1
            return
        if len(d) == 0x30 and d[0x26] == 6:
            if int.from_bytes(d[0x20:0x22], "little") != total(d[:0x20] + b"\0\0" + d[0x22:]):
                self.bad.append("hello checksum")
                return
            r = bytearray(0x80)
            r[0x34:0x36], r[0x3A:0x40], r[0x40:0x48], r[0x7F] = self.kind.to_bytes(2, "little"), MAC[::-1], b"Hall box", int(self.locked)
            self.tr.sendto(bytes(r), addr)
            return
        if d[:8] != bytes.fromhex("5aa5aa555aa5aa55") or total(d[:0x20] + b"\0\0" + d[0x22:]) != int.from_bytes(d[0x20:0x22], "little") or d[0x2A:0x30] != MAC[::-1]:
            self.bad.append("packet")
            return
        what, key = int.from_bytes(d[0x26:0x28], "little"), KEY0
        if what == 0x6A:
            if self.expire or self.key is None or int.from_bytes(d[0x30:0x34], "little") != self.id:
                self.expire = False
                self.key = None
                return self.reply(d, addr, -7, b"", KEY0)
            key = self.key
        body = aes(key, d[0x38:], False)
        if what == 0x65:
            self.auths += 1
            if self.locked:
                return self.reply(d, addr, -1, b"", KEY0)
            self.key, self.id = bytes(range(16)), 0x01020304
            return self.reply(d, addr, 0, self.id.to_bytes(4, "little") + self.key, KEY0)
        new = self.kind >> 8 != 0x27
        if new:
            n = int.from_bytes(body[:2], "little")
            body = body[2:n + 2]
        order, data = int.from_bytes(body[:4], "little"), body[4:]
        if order == 2:
            self.sent.append(data)
            return self.reply(d, addr, 0, self.wrap(order, b"", new), key)
        if order == 3:
            self.learning = True
            return self.reply(d, addr, 0, self.wrap(order, b"", new), key)
        if order == 4:
            if self.heard is None or not self.learning:
                return self.reply(d, addr, -5, b"", key)
            return self.reply(d, addr, 0, self.wrap(order, self.heard, new), key)
        self.bad.append(order)

    @staticmethod
    def wrap(order, data, new):
        b = order.to_bytes(4, "little") + data
        return len(b).to_bytes(2, "little") + b if new else b

    def reply(self, d, addr, err, body, key):
        r = bytearray(0x38)
        r[:0x38] = d[:0x38]
        r[0x20:0x22] = b"\0\0"
        r[0x22:0x24] = err.to_bytes(2, "little", signed=True)
        if body:
            r += aes(key, body + bytes(-len(body) % 16), True)
        r[0x20:0x22] = total(r).to_bytes(2, "little")
        self.tr.sendto(bytes(r), addr)


class FakeWeb:
    """Tasmota or ESPHome on a small web server."""

    def __init__(self, way="tasmota", password="", stock=False):
        self.way, self.password, self.stock, self.orders, self.log, self.presses = way, password, stock, [], [], []

    async def start(self):
        self.server = await asyncio.start_server(self.serve, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def serve(self, r, w):
        try:
            head = (await r.readuntil(b"\r\n\r\n")).decode().split("\r\n")
            method, path, _ = head[0].split(" ")
            u, auth = urlsplit(path), next((h.split(": ", 1)[1] for h in head if h.lower().startswith("authorization:")), "")
            code, kind, out = 404, "text/plain", ""
            if self.way == "tasmota":
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                if u.path == "/cm":
                    code, kind, out = 200, "application/json", json.dumps(self.cm(q))
                elif u.path == "/cs":
                    if self.password and auth != "Basic " + base64.b64encode(f"admin:{self.password}".encode()).decode():
                        code = 401
                    else:
                        at = int(q.get("c2", 0))
                        code, out = 200, f"{len(self.log)}}}1{0}}}1" + "\n".join(self.log[at:]) + "}1"
            elif u.path == "/events" and method == "GET":
                w.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n")
                for e in ({"id": "sensor-uptime", "state": "5"}, {"name_id": "button/TV Power", "id": "button-tv_power", "name": "TV Power"}, {"id": "button-volume_up", "name": "Volume Up"}):
                    w.write(f"event: state\ndata: {json.dumps(e)}\n\n".encode())
                await w.drain()
                await asyncio.sleep(8)
                return
            elif method == "POST" and u.path.startswith("/button/"):
                self.presses.append(unquote(u.path))
                code, out = 200, "OK"
            w.write(f"HTTP/1.1 {code} X\r\nContent-Type: {kind}\r\nContent-Length: {len(out.encode())}\r\nConnection: close\r\n\r\n{out}".encode())
            await w.drain()
        except (OSError, asyncio.IncompleteReadError):
            pass
        finally:
            w.close()

    def cm(self, q):
        if self.password and q.get("password") != self.password:
            return {"WARNING": "Need user=<username>&password=<password>"}
        c = q.get("cmnd", "")
        if self.stock and c.lower().startswith("ir"):
            return {"Command": "Unknown"}
        if c.startswith("IRhvac"):
            j = json.loads(c[7:])
            if j.get("Vendor") not in ("DAIKIN", "VOLTAS"):
                return {"IRHVAC": "Wrong Vendor (COOLIX|DAIKIN|VOLTAS)"}
            self.orders.append(c)
            return {"IRHVAC": j}
        if c.startswith("IRsend "):
            self.orders.append(c)
            return {"IRSend": "Done"}
        return {"Status": {}}


class Case(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.t = 1_800_000_000.0
        ir._book, ir._boxes = ir.Book(Path(self.dir.name) / "ir.json", now=lambda: self.t), {}
        ir._learning.clear()
        self.net = devdrive.Net()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(setattr, ir, "_book", None)

    def dev(self, port, **k):
        return {"id": "box1", "kind": "irbox", "name": "Hall box", "host": "127.0.0.1", "port": port, **k}


class Broadlink(Case):
    async def box(self, *a, **k):
        b = await FakeBroadlink(*a, **k).start()
        self.addCleanup(b.tr.close)
        return b, self.dev(b.port)

    async def test_an_order_reaches_old_and_new_boxes_as_the_same_signal(self):
        for kind in (0x2737, 0x648D):
            b, d = await self.box(kind)
            await ir.send(d, {"p": "nec", "a": 4, "c": 8}, self.net)
            self.assertEqual(ircodes.read(ircodes.from_broadlink(b.sent[0]))["c"], 8, hex(kind))
            self.assertEqual(b.bad, [])
            ir._boxes.clear()

    async def test_a_lost_packet_is_sent_again(self):
        b, d = await self.box(lose=1)
        await ir.send(d, {"p": "nec", "a": 4, "c": 8}, self.net)
        self.assertEqual(len(b.sent), 1)

    async def test_an_expired_key_is_renewed_once(self):
        b, d = await self.box()
        await ir.send(d, {"p": "nec", "a": 4, "c": 8}, self.net)
        b.expire = True
        await ir.send(d, {"p": "nec", "a": 4, "c": 9}, self.net)
        self.assertEqual((len(b.sent), b.auths), (2, 2))

    async def test_a_locked_box_says_what_to_switch_off(self):
        _, d = await self.box(locked=True)
        with self.assertRaisesRegex(devdrive.Trouble, "Lock device"):
            await ir.send(d, {"p": "nec", "a": 4, "c": 8}, self.net)

    async def test_another_broadlink_device_is_not_an_infrared_box(self):
        _, d = await self.box(0x2711)                        # their plug SP2
        with self.assertRaisesRegex(devdrive.Trouble, "not one that sends infrared"):
            await ir.box(d, self.net)

    async def test_learning_waits_for_the_press_and_names_the_code(self):
        b, d = await self.box()
        job = asyncio.create_task(ir.learn(d, self.net, 5, step=0.05))
        await asyncio.sleep(0.3)
        self.assertFalse(job.done())
        b.heard = ircodes.to_broadlink(ircodes.button("samsung", 7, 2)[1])
        c = (await job)["code"]
        self.assertEqual((c["p"], c["a"], c["c"]), ("samsung", 7, 2))
        await ir.send(d, c, self.net)
        self.assertEqual(ircodes.read(ircodes.from_broadlink(b.sent[0]))["c"], 2)

    async def test_learning_knows_an_air_conditioner_by_one_press(self):
        b, d = await self.box()
        b.heard = ircodes.to_broadlink(ircodes.climate("daikin", ircodes.state(temp=26))["us"])
        got = await ir.learn(d, self.net, 5, step=0.05)
        self.assertEqual(got["family"], "daikin")

    async def test_learning_can_be_stopped_and_ends_by_itself_and_runs_once(self):
        _, d = await self.box()
        job = asyncio.create_task(ir.learn(d, self.net, 9, step=0.05))
        await asyncio.sleep(0.3)
        with self.assertRaisesRegex(devdrive.Trouble, "listening already"):
            await ir.learn(d, self.net, 1)
        self.assertEqual(ir.stop_learning(), 1)
        with self.assertRaisesRegex(devdrive.Trouble, "Stopped"):
            await job
        with self.assertRaisesRegex(devdrive.Trouble, "No signal came"):
            await ir.learn(d, self.net, 0.2, step=0.05)

    async def test_looking_around_lists_the_box(self):
        b, _ = await self.box()
        self.assertEqual([x["host"] for x in await ir.around(0.5, "127.0.0.1", b.port)], ["127.0.0.1"])

    async def test_hello_has_the_date_as_the_paper_says(self):
        import time
        p = ir.hello(time.strptime("2026-12-30 07:05", "%Y-%m-%d %H:%M"), "10.0.0.7", 5000)
        self.assertEqual((p[0x0C:0x0E], p[0x0E], p[0x0F], p[0x10], p[0x11], p[0x12], p[0x13]), ((2026).to_bytes(2, "little"), 5, 7, 26, 3, 30, 12))
        self.assertEqual((p[0x18:0x1C], p[0x1C:0x1E]), (bytes([7, 0, 0, 10]), (5000).to_bytes(2, "little")))

    async def test_status_and_a_box_that_went_away(self):
        b, d = await self.box()
        s = await ir.status(d, self.net)
        self.assertEqual((s["online"], s["learned"]["mac"]), (True, "a0:43:b0:01:02:03"))
        b.tr.close()
        await asyncio.sleep(0.05)
        with mock.patch.dict(devdrive.DRIVERS, {"irbox": ir}):
            s = await devdrive.status(d, self.net)
        self.assertFalse(s["online"])


class Tasmota(Case):
    async def box(self, **k):
        b = await FakeWeb(**k).start()
        self.addCleanup(b.server.close)
        return b, self.dev(b.port, **({"password": k["password"]} if k.get("password") else {}))

    async def test_it_sends_raw_signals_and_whole_states(self):
        b, d = await self.box()
        await ir.send(d, {"p": "nec", "a": 4, "c": 8}, self.net)
        hz, raw = b.orders[0][7:].split(",", 1)
        self.assertEqual((hz, ircodes.read(ircodes.from_tasmota(raw))["c"]), ("38000", 8))
        await ir.send(d, ir.ac_code("tas:VOLTAS", ircodes.state(temp=23, fan="low")), self.net)
        j = json.loads(b.orders[1][7:])
        self.assertEqual((j["Vendor"], j["Power"], j["Mode"], j["Temp"], j["FanSpeed"]), ("VOLTAS", "On", "Cool", 23, "Low"))
        self.assertIn("VOLTAS", (await ir.box(d, self.net))["vendors"])

    async def test_a_plain_tasmota_plug_is_no_infrared_box(self):
        _, d = await self.box(stock=True)
        with self.assertRaisesRegex(devdrive.Trouble, "no infrared box"):
            await ir.box(d, self.net)

    async def test_the_password_is_used_and_asked_for(self):
        b, d = await self.box(password="made-up")
        await ir.send(d, {"p": "nec", "a": 4, "c": 8}, self.net)
        self.assertEqual(len(b.orders), 1)
        ir._boxes.clear()
        with self.assertRaisesRegex(devdrive.Trouble, "password"):
            await ir.box({**d, "password": ""}, self.net)

    async def test_learning_from_the_console(self):
        b, d = await self.box(password="made-up")
        b.log = ["old line", '10:00:00 RSL: RESULT = {"IrReceived":{"Protocol":"NEC","Bits":32,"Data":"0x20DF10EF"}}']
        job = asyncio.create_task(ir.learn(d, self.net, 5, step=0.05))
        await asyncio.sleep(0.4)
        self.assertFalse(job.done(), "a signal from before must not be learned")
        b.log.append('10:00:09 RSL: RESULT = {"IrReceived":{"Protocol":"NEC","Bits":32,"Data":"0x20DF10EF","DataLSB":"0x04FB08F7"}}')
        c = (await job)["code"]
        self.assertEqual((c["p"], c["a"], c["c"]), ("nec", 4, 8))

    async def test_what_the_console_says(self):
        raw = ",".join(map(str, ircodes.climate("coolix", ircodes.state())["us"][:-1]))
        got = ir._received('x {"IrReceived":{"Protocol":"COOLIX","Bits":24,"Data":"0xB21FD8","RawData":[' + raw + '],"IRHVAC":{"Vendor":"COOLIX","Mode":"Cool"}}}')
        self.assertEqual((ircodes.family_of(ircodes.learned(got["us"])["us"]), got["vendor"]), ("coolix", "COOLIX"))
        self.assertEqual(ir._received('{"IrReceived":{"Protocol":"PANASONIC","Bits":48,"Data":"0x40040100BCBD"}}')["tas"]["Bits"], 48)
        self.assertIsNone(ir._received("10:00 MQT: something else"))
        with self.assertRaisesRegex(devdrive.Trouble, "SetOption58"):
            ir._received('{"IrReceived":{"Protocol":"UNKNOWN","Bits":14,"Data":"0x1234"}}')

    async def test_a_code_too_long_for_the_firmware_is_not_sent(self):
        b, d = await self.box()
        import random
        g = random.Random(4)                                 # a fixed row, only to make a long irregular signal
        with self.assertRaisesRegex(devdrive.Trouble, "too long"):
            await ir.send(d, {"hz": 38000, "us": [g.randrange(300, 3000) for _ in range(800)]}, self.net)
        self.assertEqual(b.orders, [])


class Others(Case):
    async def test_esphome_brings_its_own_buttons(self):
        b = await FakeWeb("esphome").start()
        self.addCleanup(b.server.close)
        d = self.dev(b.port)
        bx = await ir.box(d, self.net)
        self.assertEqual([x["path"] for x in bx["presses"]], ["button/TV Power", "button/volume_up"])
        await ir.send(d, {"press": "button/TV Power"}, self.net)
        self.assertEqual(b.presses, ["/button/TV Power/press"])
        with self.assertRaisesRegex(devdrive.Trouble, "only the buttons"):
            await ir.send(d, {"p": "nec", "a": 1, "c": 2}, self.net)

    async def test_home_assistant_uses_the_token_that_is_already_there(self):
        seen = []

        def answer(q: httpx.Request):
            seen.append((q.url.path, q.headers.get("authorization"), json.loads(q.content or b"{}")))
            return httpx.Response(200, json=[])
        home = {"id": "ha", "kind": "homeassistant", "name": "Home", "url": "http://192.168.7.9:8123", "token": "made-up-token", "enabled": True}
        d = {"id": "box1", "kind": "irbox", "name": "HA remote", "host": "192.168.7.9", "entity": "remote.hall"}
        with mock.patch.dict(devices._devices, {"ha": home}, clear=True), mock.patch.object(devices, "_TRANSPORT", httpx.MockTransport(answer)):
            await ir.send(d, {"p": "nec", "a": 4, "c": 8}, self.net)
            got = await ir.learn(d, self.net, 5, name="Hall TV", label="POWER")
        path, auth, body = seen[0]
        self.assertEqual((path, auth, body["entity_id"]), ("/api/services/remote/send_command", "Bearer made-up-token", "remote.hall"))
        self.assertEqual(ircodes.read(ircodes.from_broadlink(base64.b64decode(body["command"][4:])))["c"], 8)
        self.assertEqual((seen[1][0], got["sure"]), ("/api/services/remote/learn_command", False))
        with mock.patch.dict(devices._devices, {}, clear=True), self.assertRaisesRegex(devdrive.Trouble, "Add your Home Assistant"):
            await ir.send(d, {"p": "nec", "a": 4, "c": 8}, self.net)


class Remotes(Case):
    async def asyncSetUp(self):
        self.box = await FakeBroadlink().start()
        self.addCleanup(self.box.tr.close)
        self.d = self.dev(self.box.port)

    def heard(self, i=-1):
        return ircodes.from_broadlink(self.box.sent[i])

    async def test_an_air_conditioner_keeps_its_state_and_sends_it_whole(self):
        r = ir.book().add("box1", "Bedroom AC", "ac", family="daikin")
        k = r["id"]
        a = await ir.order(self.d, k + ".temp", 22, self.net)
        self.assertEqual(self.box.sent, [], "setting the degrees while it is off must not start it")
        self.assertIn("press ON", a["say"])
        a = await ir.order(self.d, k + ".on", None, self.net)
        self.assertIs(a["sure"], False)
        self.assertEqual(self.heard()[:-1], ircodes.from_broadlink(ircodes.to_broadlink(ircodes.climate("daikin", ircodes.state(temp=22))["us"]))[:-1])
        await ir.order(self.d, k + ".mode", "dry", self.net)
        self.assertEqual((len(self.box.sent), r["ac"]["state"]["mode"], r["ac"]["sent"]), (2, "dry", self.t))
        again = ir.Book(Path(self.dir.name) / "ir.json")
        self.assertEqual(again.get(k)["ac"]["state"]["temp"], 22)

    async def test_a_state_that_was_not_sent_is_not_shown_as_sent(self):
        r = ir.book().add("box1", "Bedroom AC", "ac", family="lg")
        with mock.patch.object(ir, "send", side_effect=devdrive.Trouble("no")), self.assertRaises(devdrive.Trouble):
            await ir.order(self.d, r["id"] + ".on", None, self.net)
        self.assertEqual((r["ac"]["state"]["on"], r["ac"]["sent"]), (False, 0.0))

    async def test_a_heater_is_only_switched_off(self):
        r = ir.book().add("box1", "Hall heater", "heater")
        power = ir.book().button(r, "power", {"p": "nec", "a": 1, "c": 1})
        off = ir.book().button(r, "off", {"p": "nec", "a": 1, "c": 2}, off=True)
        self.assertEqual([c["key"] for c in ir.buttons_of(r)], [f"{r['id']}.{off['id']}"])
        with self.assertRaisesRegex(devdrive.Trouble, "only by hand"):
            await ir.order(self.d, f"{r['id']}.{power['id']}", None, self.net)
        await ir.order(self.d, f"{r['id']}.{off['id']}", None, self.net)
        self.assertEqual([ircodes.read(self.heard(i))["c"] for i in range(len(self.box.sent))], [2])

    def test_no_remote_for_gas_or_medical_things(self):
        for load in ("gas", "medical"):
            with self.assertRaisesRegex(devdrive.Trouble, "never switches"):
                ir.book().add("box1", "Thing", load)

    def test_risky_things_carry_their_question(self):
        r = ir.book().add("box1", "Gate", "door")
        ir.book().button(r, "OPEN", {"p": "nec", "a": 1, "c": 1})
        self.assertTrue(ir.buttons_of(r)[0]["ask"])
        r = ir.book().add("box1", "TV", "tv", table="lg")
        self.assertFalse(any(c.get("ask") for c in ir.buttons_of(r)))
        self.assertEqual(next(c for c in ir.buttons_of(r) if c["label"].endswith("POWER"))["group"], "power")

    async def test_a_remote_of_another_box_is_refused(self):
        r = ir.book().add("box2", "TV", "tv", table="lg")
        with self.assertRaisesRegex(devdrive.Trouble, "another box"):
            await ir.order(self.d, f"{r['id']}.t0", None, self.net)

    async def test_rc5_flips_its_bit_with_every_press(self):
        r = ir.book().add("box1", "Old TV", "tv")
        b = ir.book().button(r, "OK", {"p": "rc5", "a": 0, "c": 12})
        for _ in range(2):
            await ir.order(self.d, f"{r['id']}.{b['id']}", None, self.net)
        self.assertNotEqual(self.heard(0), self.heard(1))
        self.assertEqual(ircodes.read(self.heard(0)), ircodes.read(self.heard(1)))

    async def test_it_works_through_the_device_layer(self):
        r = ir.book().add("box1", "TV", "tv", table="samsung")
        with mock.patch.dict(devdrive.DRIVERS, {"irbox": ir}):
            s = await devdrive.status(self.d, self.net)
            a = await devdrive.order(self.d, s["controls"][0]["key"], None, self.net)
        self.assertTrue(s["online"] and a["ok"])
        self.assertIn("TV", s["detail"])
        self.assertEqual(len(self.box.sent), 1)
        self.assertNotIn("code", ir.public(r)["buttons"][0])


class Codes(unittest.TestCase):
    # what a real receiver heard, from the test files of infrared-protocols (MIT, ircodes.NOTICE)
    def test_air_conditioners_match_their_known_frames(self):
        def lg(us):
            return int("".join("1" if us[i] > 1000 else "0" for i in range(3, 59, 2)), 2)
        off = ircodes.climate("lg", ircodes.state(on=False))["us"]
        self.assertEqual(lg(off), 0x88C0051)
        cool = ircodes.climate("coolix", ircodes.state(on=False))["us"]
        bits = "".join("1" if cool[i] > 1000 else "0" for i in range(3, 99, 2))
        self.assertEqual("".join(bits[i:i + 8] for i in (0, 16, 32)), f"{0xB27BE0:024b}")
        self.assertEqual("".join(bits[i + 8:i + 16] for i in (0, 16, 32)), f"{0xB27BE0 ^ 0xFFFFFF:024b}")

    def test_every_family_knows_its_own_states(self):
        for f, (_, _, _, modes, _) in ircodes.FAMILIES.items():
            for m in modes:
                for t in (17, 24, 30):
                    us = ircodes.climate(f, ircodes.state(mode=m, temp=t))["us"]
                    self.assertIn(ircodes.family_of(us), {f, "lg"} if f == "lg-older" else {f}, (f, m, t))

    def test_every_button_of_every_table_reads_back(self):
        for brand in ircodes.BRANDS:
            for b in ircodes.table(brand):
                hz, us = ircodes.times(b["code"])
                got = ircodes.read(us)
                self.assertEqual((ircodes.times(got), got["c"]), ((hz, us), b["code"]["c"]), (brand, b["label"]))

    def test_the_ways_of_writing_a_code(self):
        us = ircodes.button("nec", 4, 8)[1]
        for back in (ircodes.from_broadlink(ircodes.to_broadlink(us)), ircodes.from_tasmota(ircodes.to_tasmota(us, 38000).replace("38000,", "", 1))):
            self.assertEqual(ircodes.read(back)["c"], 8)
        pronto = "0000 006D 0022 0000 " + " ".join(f"{max(1, round(x / 26.3)):04X}" for x in us[:67]) + " 0600"
        for text in (pronto, base64.b64encode(ircodes.to_broadlink(us)).decode(), ", ".join(map(str, us)), " ".join(f"{'-' if i % 2 else '+'}{x}" for i, x in enumerate(us))):
            self.assertEqual(ircodes.pasted(text).get("c"), 8, text[:30])
        for junk in ("", "hello there", "12", "0000 006D", "<script>"):
            with self.assertRaises(ValueError):
                ircodes.pasted(junk)

    def test_a_flicker_is_not_learned(self):
        with self.assertRaises(ValueError):
            ircodes.learned([300, 200, 100])

    def test_an_unknown_maker_gets_learning(self):
        self.assertEqual(ircodes.family_for("Nobody Cooling"), [])
        with self.assertRaisesRegex(devdrive.Trouble, "teach BUCS"):
            ir.ac_code("nobody", ircodes.state())


if __name__ == "__main__":
    unittest.main()
