"""drv_cast.py against a Cast device made of code: a TLS server on 127.0.0.1 with its own certificate. It knows the rules by itself (own reader for the envelopes, no code of the driver)
and hangs up on everybody who breaks one: wrong length, a missing field, an order before CONNECT, a number used twice, a wrong session. `wrong` must stay empty after every test.
No real device was asked for any of this."""
import asyncio
import contextlib
import datetime
import json
import os
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import devdrive  # noqa: E402
import drv_cast  # noqa: E402

P = "urn:x-cast:com.google.cast."
CONN, BEAT, RECV, MEDIA, DISC = P + "tp.connection", P + "tp.heartbeat", P + "receiver", P + "media", P + "receiver.discovery"
PLAYER, YOUTUBE, BACKDROP = "CC1AD845", "233637DE", "E8C28D3C"
FILM = {"contentId": "http://192.168.1.9/film.mp4", "contentType": "video/mp4", "streamType": "BUFFERED", "duration": 600.5, "metadata": {"metadataType": 0, "title": "Big Bunny"},
        "tracks": [{"trackId": 1, "type": "TEXT", "name": "English"}, {"trackId": 2, "type": "TEXT", "language": "ta"}, {"trackId": 3, "type": "AUDIO", "name": "Stereo"}]}
TLS = None


def setUpModule():
    global TLS
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    name, now = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "a device")]), datetime.datetime(2026, 1, 1)
    cert = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(7).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=9000)).sign(key, hashes.SHA256())
    TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with tempfile.TemporaryDirectory() as t:
        f = os.path.join(t, "both.pem")
        with open(f, "wb") as o:
            o.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()) + cert.public_bytes(serialization.Encoding.PEM))
        TLS.load_cert_chain(f)


class Bad(Exception):
    pass


def read_msg(b: bytes) -> dict:
    """cast_channel.proto, proto2: fields 1 to 5 must be there, 1 and 5 are numbers, 2 3 4 6 are text."""
    names, out, i = {1: "version", 2: "src", 3: "dst", 4: "ns", 5: "kind", 6: "text", 7: "raw"}, {}, 0
    def num():
        nonlocal i
        v = s = 0
        while True:
            if i >= len(b):
                raise Bad("cut")
            v, s, i, more = v | (b[i] & 127) << s, s + 7, i + 1, b[i] & 128
            if not more:
                return v
    while i < len(b):
        t = num()
        f, w = t >> 3, t & 7
        if f not in names or w != (0 if f in (1, 5) else 2) or names[f] in out:
            raise Bad(f"field {f} wire {w}")
        v = num()
        if w == 2:
            if i + v > len(b):
                raise Bad("cut field")
            v, i = b[i:i + v].decode("utf-8", "strict"), i + v
        out[names[f]] = v
    if missing := {"version", "src", "dst", "ns", "kind", "text"} - set(out):
        raise Bad(f"missing {missing}")
    if out["version"] != 0 or out["kind"] != 0:
        raise Bad("version or kind")
    return out


def write_msg(src, dst, ns, body, raw=False) -> bytes:
    def num(n):
        o = b""
        while n > 127:
            o, n = o + bytes([n & 127 | 128]), n >> 7
        return o + bytes([n])
    parts = b"\x08\x00"
    for f, v in ((2, src), (3, dst), (4, ns)):
        parts += num(f << 3 | 2) + num(len(v)) + v.encode()
    t = json.dumps(body).encode()
    return parts + num(5 << 3) + num(0) + num((7 if raw else 6) << 3 | 2) + num(len(t)) + t


class Device:
    """A Chromecast as the published sources describe it. `mode` holds the ways in which it may misbehave."""

    def __init__(self, **mode):
        self.mode = {"caps": 4101, "apps": {PLAYER, YOUTUBE}, "volume": {"controlType": "attenuation", "level": 0.4, "muted": False, "stepInterval": 0.05}, **mode}
        self.volume, self.app, self.player, self.wrong, self.log, self.n, self.fetched = dict(self.mode["volume"]), None, None, [], [], 0, None
        self.tasks: set = set()

    async def start(self):
        self.server = await asyncio.start_server(self._talk, "127.0.0.1", 0, ssl=TLS)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def stop(self):
        self.server.close()
        for t in list(self.tasks):
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def run(self, app_id, name, player=None, spaces=(MEDIA,)):
        self.n += 1
        self.app = {"appId": app_id, "displayName": name, "sessionId": f"s-{self.n}", "transportId": f"web-{self.n}", "statusText": name, "isIdleScreen": app_id == BACKDROP, "namespaces": [{"name": x} for x in spaces]}
        self.player = player and {"mediaSessionId": 1, "playbackRate": 1, "playerState": "PLAYING", "currentTime": 65.2, "supportedMediaCommands": 12303 | 64 | 128 | 3072, "volume": {"level": 1, "muted": False},
                                  "currentItemId": 5, "repeatMode": "REPEAT_OFF", "activeTrackIds": [], **player}

    def status(self, no=0):
        s = {"volume": self.volume, "userEq": {}, **self.mode.get("status", {})}
        if self.app:
            s["applications"] = [self.app]
        return {"type": "RECEIVER_STATUS", "requestId": no, "status": s}

    def media(self, no=0, **more):
        return {"type": "MEDIA_STATUS", "requestId": no, "status": [{**self.player, **more}] if self.player else []}

    async def _talk(self, r, w):
        self.tasks.add(t := asyncio.current_task())
        try:
            await self._serve(r, w)
        except Bad as e:
            self.wrong.append(str(e))
        except (asyncio.IncompleteReadError, OSError, asyncio.CancelledError):
            pass
        finally:
            self.tasks.discard(t)
            w.close()

    async def _serve(self, r, w):
        m, joined, numbers, waits = self.mode, set(), set(), False
        async def say(ns, body, src="receiver-0", dst="sender-0"):
            if m.get("silent") and ns != BEAT:
                return
            data = write_msg(src, dst, ns, body, m.get("raw", False))
            data = len(data).to_bytes(4, "big") + data
            if m.get("cut"):
                w.write(data[:len(data) // 2])
                await w.drain()
                raise ConnectionError
            for part in [data[i:i + 40] for i in range(0, len(data), 40)] if m.get("slow") else [data]:
                w.write(part)
                await w.drain()
                if m.get("slow"):
                    await asyncio.sleep(0.004)
        self.tell = say
        if m.get("garbage"):
            await r.readexactly(4)
            w.write(m["garbage"])
            await w.drain()
            await r.read()
            return
        late = []                                  # what waits until the PONG is there
        while True:
            if late and not waits:
                msg = late.pop(0)
            else:
                size = int.from_bytes(await r.readexactly(4), "big")
                if not 0 < size <= 65536:
                    raise Bad(f"length {size}")
                msg = read_msg(await r.readexactly(size))
                if waits and msg["ns"] != BEAT:
                    late.append(msg)
                    continue
            b, ns, dst = json.loads(msg["text"]), msg["ns"], msg["dst"]
            kind, no = b.get("type"), b.get("requestId")
            self.log.append((ns.rsplit(".", 1)[-1], kind))
            if msg["src"] != "sender-0" or not isinstance(b, dict):
                raise Bad("sender")
            if ns == CONN:
                if kind == "CONNECT" and (dst == "receiver-0" or self.app and dst == self.app["transportId"]):
                    joined.add(dst)
                    if m.get("ping") and dst == "receiver-0":
                        waits = True
                        await say(BEAT, {"type": "PING"})
                elif kind == "CLOSE" and dst == "receiver-0":
                    return
                else:
                    raise Bad(f"{kind} to {dst}")
                continue
            if dst not in joined:
                raise Bad(f"{kind} before CONNECT to {dst}")
            if ns == BEAT:
                if kind == "PONG":
                    if not waits:
                        raise Bad("PONG without PING")
                    waits = False
                elif kind == "PING" and not m.get("dead"):
                    await say(BEAT, {"type": "PONG"})
                continue
            if type(no) is not int or no <= 0 or no in numbers:
                raise Bad(f"requestId {no}")
            numbers.add(no)
            if ns == DISC and kind == "GET_DEVICE_INFO":
                if m.get("info") == "refuse":
                    await say(ns, {"type": "INVALID_REQUEST", "requestId": no, "reason": "INVALID_COMMAND"})
                elif m.get("info") != "silent":
                    await say(ns, {"type": "DEVICE_INFO", "requestId": no, "deviceCapabilities": m["caps"], "deviceModel": "Chromecast", "friendlyName": "Kitchen TV", "deviceId": "x"})
            elif ns == RECV:
                await self._receiver(b, kind, no, say)
            elif ns == MEDIA and self.app and dst == self.app["transportId"]:
                if not any(x["name"] == MEDIA for x in self.app["namespaces"]):
                    raise Bad("this app has no player")
                await self._media(b, kind, no, lambda x, d="sender-0", s=dst: say(MEDIA, x, s, d))
            else:
                raise Bad(f"{ns} {kind}")

    async def _receiver(self, b, kind, no, say):
        m = self.mode
        if kind == "GET_STATUS":
            await say(RECV, self.status(no))
        elif kind == "GET_APP_AVAILABILITY":
            if not isinstance(b.get("appId"), list):
                raise Bad("appId")
            await say(RECV, {"responseType": kind, "requestId": no, "availability": {a: "APP_AVAILABLE" if a in m["apps"] else "APP_UNAVAILABLE" for a in b["appId"]}})
        elif kind == "SET_VOLUME":
            v = b.get("volume")
            if not isinstance(v, dict) or len(v) != 1 or not ("level" in v and type(v["level"]) in (int, float) and 0 <= v["level"] <= 1 or type(v.get("muted")) is bool):
                raise Bad("volume")
            if m.get("sound") == "mute me":
                return
            old = self.status(no)
            old["status"]["volume"] = dict(self.volume)
            if m.get("sound") != "stuck":
                self.volume.update(v)
            await say(RECV, old if m.get("sound") == "late" else self.status(no))
            if m.get("sound") == "late":
                await asyncio.sleep(0.03)
                await say(RECV, self.status())
        elif kind == "STOP":
            if not self.app or b.get("sessionId") != self.app["sessionId"]:
                return await say(RECV, {"type": "INVALID_REQUEST", "requestId": no, "reason": "INVALID_SESSION_ID"})
            if m.get("stay"):
                return await say(RECV, self.status(no))
            gone = self.app["transportId"]
            self.run(BACKDROP, "Backdrop", spaces=("urn:x-cast:com.google.cast.sse",))
            await say(CONN, {"type": "CLOSE"}, gone)
            await say(RECV, self.status(no))
        elif kind == "LAUNCH":
            how = m.get("launch")
            if isinstance(how, list):
                how = how.pop(0) if how else None
            if b.get("appId") not in m["apps"]:
                how = "NOT_FOUND"
            if how in ("NOT_FOUND", "CANCELLED", "SYSTEM_ERROR"):
                return await say(RECV, {"type": "LAUNCH_ERROR", "requestId": no, "reason": how})
            if how in ("pending", "no", "ask"):
                await say(RECV, {"type": "LAUNCH_STATUS", "launchRequestId": no, "status": "USER_PENDING_AUTHORIZATION"})
                if how == "pending":
                    return
                await asyncio.sleep(0.02)
                if how == "no":
                    return await say(RECV, {"type": "LAUNCH_STATUS", "launchRequestId": no, "status": "USER_NOT_ALLOWED"})
            await say(RECV, {"type": "LAUNCH_STATUS", "launchRequestId": no, "status": "USER_ALLOWED"})
            self.run(b["appId"], "Default Media Receiver" if b["appId"] == PLAYER else "YouTube")
            whole, self.app = self.app, {**self.app, "namespaces": []}      # first the bare app, a moment later the one that can talk
            self.app.pop("transportId")
            await say(RECV, self.status())
            self.app = whole
            await asyncio.sleep(0.02)
            await say(RECV, self.status(no))
        else:
            raise Bad(f"receiver {kind}")

    async def _media(self, b, kind, no, say):
        m, p = self.mode, self.player
        if kind == "GET_STATUS":
            return await say(self.media(no))
        if kind == "LOAD":
            return await self._load(b, no, say)
        if not p or b.get("mediaSessionId") != p["mediaSessionId"]:
            return await say({"type": "INVALID_PLAYER_STATE", "requestId": no})
        if m.get("play") == "silent":
            return
        if m.get("play") == "refuse":
            return await say({"type": "INVALID_REQUEST", "requestId": no, "reason": "INVALID_COMMAND"})
        if m.get("play") == "goes with it" and kind == "STOP":      # the app closes before it answers
            gone, self.player = self.app["transportId"], None
            self.run(BACKDROP, "Backdrop", spaces=())
            return await self.tell(CONN, {"type": "CLOSE"}, gone)
        if m.get("play") != "ignore":
            if kind == "PLAY":
                p["playerState"] = "PLAYING"
            elif kind == "PAUSE":
                p["playerState"] = "PAUSED"
            elif kind == "STOP":
                await say({"type": "MEDIA_STATUS", "requestId": no, "status": [{"mediaSessionId": p["mediaSessionId"], "playerState": "IDLE", "idleReason": "CANCELLED", "currentTime": 0, "playbackRate": 1, "supportedMediaCommands": 0}]})
                self.player = None
                return
            elif kind == "SEEK":
                if not 0 <= b["currentTime"] <= p["media"]["duration"]:
                    raise Bad("seek")
                p["currentTime"] = b["currentTime"] + 1.8
            elif kind == "QUEUE_UPDATE" and "jump" in b:
                p.update(currentItemId=p["currentItemId"] + b["jump"], currentTime=0)
            elif kind == "QUEUE_UPDATE" and b.get("repeatMode") in ("REPEAT_OFF", "REPEAT_ALL", "REPEAT_SINGLE", "REPEAT_ALL_AND_SHUFFLE"):
                p["repeatMode"] = b["repeatMode"]
            elif kind == "SET_PLAYBACK_RATE" and b["playbackRate"] > 0:
                p["playbackRate"] = b["playbackRate"]
            elif kind == "EDIT_TRACKS_INFO" and all(type(x) is int for x in b["activeTrackIds"]):
                p["activeTrackIds"] = b["activeTrackIds"]
            else:
                raise Bad(f"media {kind}")
        s = self.media(no)
        s["status"][0].pop("media", None)           # it comes only when it changed
        await say(s)

    async def _load(self, b, no, say):
        i, how = b["media"], self.mode.get("load")
        if not {"contentId", "contentType", "streamType"} <= set(i) or i["streamType"] not in ("NONE", "BUFFERED", "LIVE") or len(i["contentId"]) > 1024 or i["contentId"].startswith("file:"):
            raise Bad("MediaInformation")
        if how in ("LOAD_FAILED", "LOAD_CANCELLED"):
            return await say({"type": how, "requestId": no, "detailedErrorCode": 104})
        if how == "silent":
            return
        if "127.0.0.1" in i["contentId"]:             # the device fetches it itself, as a real one does
            async with httpx.AsyncClient(trust_env=False, verify=False) as c:      # plain http; verify=False only saves loading the certificates
                f = await c.get(i["contentId"])
            self.fetched = (f.status_code, f.headers.get("content-type"), f.content)
            if f.status_code != 200 or f.headers["content-type"] != i["contentType"]:
                return await say({"type": "LOAD_FAILED", "requestId": no, "detailedErrorCode": 103})
        self.player = {"mediaSessionId": 9, "playbackRate": 1, "playerState": "IDLE", "currentTime": 0, "supportedMediaCommands": 15, "volume": {"level": 1, "muted": False}, "currentItemId": 1}
        await say(self.media(0, extendedStatus={"playerState": "LOADING", "media": i}), "*")
        self.player["media"] = {**i, "duration": 12.5} if i["streamType"] != "NONE" else i
        if how == "late error":
            await say(self.media(no))
            self.player = None
            return await say({"type": "MEDIA_STATUS", "requestId": 0, "status": [{"mediaSessionId": 9, "playerState": "IDLE", "idleReason": "ERROR", "currentTime": 0, "playbackRate": 1, "supportedMediaCommands": 0}]}, "*")
        self.player["playerState"] = "BUFFERING"
        await say(self.media(no))
        if how != "loading":
            self.player["playerState"] = "PLAYING"
            s = self.media()
            s["status"][0].pop("media")
            await say(s, "*")


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)      # the test runner switches it on, and it makes every step ten times slower

    async def device(self, **mode):
        self.dev = await Device(**mode).start()
        self.addAsyncCleanup(self.dev.stop)
        self.net = devdrive.Net()
        self.addAsyncCleanup(self.net.shelf.close)
        self.d = {"id": "1", "kind": "cast", "name": "Kitchen", "host": "127.0.0.1"}
        self.patch(PORT=self.dev.port, EUREKA=())
        p = mock.patch.dict(devdrive.DRIVERS, cast=drv_cast)
        p.start()
        self.addCleanup(p.stop)
        return self.dev

    def patch(self, **kw):
        for k, v in kw.items():
            p = mock.patch.object(drv_cast, k, v)
            p.start()
            self.addCleanup(p.stop)

    async def asyncTearDown(self):
        if hasattr(self, "dev"):
            self.assertEqual(self.dev.wrong, [])

    async def look(self):
        s = await devdrive.status(self.d, self.net)
        return s, {c["key"]: c for c in s["controls"]}

    async def do(self, key, value=None):
        r = await devdrive.order(self.d, key, value, self.net)
        self.assertNotRegex(json.dumps(r), r"Error|Exception|Traceback|\(s\)|—")
        return r


class Envelope(unittest.TestCase):
    def test_bytes_as_google_protobuf_writes_them(self):
        # made once with Google's own protobuf package from cast_channel.proto
        want = "000000550800120873656e6465722d301a0a72656365697665722d30222775726e3a782d636173743a636f6d2e676f6f676c652e636173742e74702e686561727462656174280032107b2274797065223a202250494e47227d"
        self.assertEqual(drv_cast.pack(BEAT, {"type": "PING"}).hex(), want)
        self.assertEqual(drv_cast.unpack(bytes.fromhex(want)[4:]), ("sender-0", BEAT, {"type": "PING"}))

    def test_long_and_foreign_letters(self):
        body = {"t": "தமிழ் é" * 90}
        m = drv_cast.pack(RECV, body, "web-1")
        self.assertEqual(json.loads(read_msg(m[4:])["text"]), body)
        self.assertEqual(drv_cast.unpack(m[4:])[2], body)

    def test_unknown_fields_are_skipped_and_rubbish_is_refused(self):
        m = write_msg("a", "b", RECV, {"x": 1}, raw=True)
        self.assertEqual(drv_cast.unpack(m + b"\x40\x01\x4a\x02hi\x51" + b"0" * 8 + b"\x5d" + b"0" * 4)[2], {"x": 1})
        self.assertEqual(drv_cast.unpack(b"\x12\x01a\x22\x01b\x28\x01\x3a\x02\xff\xfe"), ("a", "b", {}))
        for bad in (b"", b"\x12", b"\x12\x7fabc", b"\xff" * 12, m[:-3], b"\x0b\x0c", b"\x12\x01a\x22\x01b\x32\x03{,}"):
            with self.assertRaises(ValueError):
                drv_cast.unpack(bad)


class Reading(Base):
    async def test_kind_fits_the_add_form(self):
        k = drv_cast.KINDS["cast"]
        self.assertTrue(k["control"] and k["label"] and k["note"])
        self.assertEqual([f["key"] for f in k["fields"]], ["host", "port"])

    async def test_nothing_runs(self):
        (await self.device()).run(BACKDROP, "Backdrop", spaces=())
        s, c = await self.look()
        self.assertIs(s["online"], True)
        self.assertEqual(s["detail"], "Ready, nothing is playing over Cast")
        self.assertEqual(list(c), ["volume", "mute", "show", "open"])
        self.assertEqual((c["volume"]["value"], c["mute"]["value"], c["open"]["options"]), (40, False, [[YOUTUBE, "YouTube"]]))
        self.assertIn("image/png", c["show"]["accept"])
        self.assertEqual((s["state"]["name"], s["state"]["screen"], s["state"]["app"]), ("Kitchen TV", True, ""))

    async def test_a_film_runs(self):
        (await self.device()).run(YOUTUBE, "YouTube", {"media": FILM})
        s, c = await self.look()
        self.assertEqual(s["detail"], "YouTube: plays Big Bunny, 1:05 of 10:00")
        self.assertEqual(list(c), ["volume", "mute", "play", "pause", "stop", "previous", "next", "seek", "speed", "subtitles", "repeat", "quit", "show", "open"])
        self.assertEqual((c["seek"]["value"], c["seek"]["max"], c["speed"]["value"], c["quit"]["label"]), (65, 600, "1", "Close YouTube"))
        self.assertEqual(c["subtitles"]["options"], [["", "Off"], ["1", "English"], ["2", "ta"]])
        self.assertFalse([x for x in c.values() if x.get("ask")])
        self.assertNotIn(("connection", "CLOSE"), self.dev.log[:-1])      # only the platform hears goodbye, never the app

    async def test_only_what_the_player_can(self):
        (await self.device()).run("X", "Radio", {"media": {"contentId": "a", "contentType": "audio/mpeg", "streamType": "LIVE", "metadata": {"title": "News", "artist": "FM"}}, "supportedMediaCommands": 0})
        s, c = await self.look()
        self.assertEqual(s["detail"], "Radio: plays News by FM")
        self.assertEqual([k for k in c if c[k]["group"] == "play"], ["stop", "quit", "show", "open"])
        for k in ("pause", "seek", "next", "speed"):
            self.assertFalse((await self.do(k, 1))["ok"])
        self.assertNotIn(("media", "PAUSE"), self.dev.log)

    async def test_app_without_player(self):
        (await self.device()).run("CA", "Netflix", spaces=("urn:x-cast:other",))
        s, c = await self.look()
        self.assertEqual(s["detail"], "Netflix is open")
        self.assertIn("quit", c)
        self.assertNotIn("stop", c)

    async def test_speaker_has_no_pictures(self):
        await self.device(caps=4)
        _, c = await self.look()
        self.assertEqual((c["show"]["label"], c["show"]["accept"]), ("Play a sound file", "audio/*"))
        r = await self.do("show", {"data": b"x", "mime": "image/png", "name": "a.png"})
        self.assertEqual(r, {"ok": False, "error": "Kitchen has no screen. Choose a sound file."})
        self.assertNotIn(("receiver", "LAUNCH"), self.dev.log)

    async def test_group_is_sound_only(self):
        await self.device(caps=4 | 1 | 32)
        self.assertEqual((await self.look())[1]["show"]["accept"], "audio/*")
        await self.device(info="refuse")
        self.patch(PORT=1)
        self.d["port"] = self.dev.port              # another port than the usual one: a group
        self.assertEqual((await self.look())[1]["show"]["accept"], "audio/*")

    async def eureka(self, body):
        async def serve(r, w):
            head = await r.readuntil(b"\r\n\r\n")
            ok = head.startswith(b"GET /setup/eureka_info?params=name,device_info HTTP/1.1") and body is not None
            out = json.dumps(body).encode() if ok else b"no"
            w.write(b"HTTP/1.1 %d X\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % (200 if ok else 404, len(out)) + out)
            await w.drain()
            w.close()
        srv = await asyncio.start_server(serve, "127.0.0.1", 0)
        self.addCleanup(srv.close)
        self.patch(EUREKA=(("http", srv.sockets[0].getsockname()[1]),))

    async def test_second_way_to_learn_about_the_screen(self):
        await self.device(info="silent")
        self.patch(EXTRA_S=0.1)
        for says, accept in ((True, "video/*"), (False, "audio/*")):
            await self.eureka({"name": "Hall", "device_info": {"model_name": "Mini", "capabilities": {"display_supported": says}}})
            s, c = await self.look()
            self.assertEqual((s["state"]["name"], s["state"]["model"], s["state"]["screen"]), ("Hall", "Mini", says))
            self.assertEqual("video/*" in c["show"]["accept"], accept == "video/*")

    async def test_unknown_stays_unknown(self):
        await self.device(info="refuse")
        await self.eureka(None)
        s, c = await self.look()
        self.assertNotIn("show", c)
        self.assertIn("offers no pictures", s["detail"])

    async def test_fixed_volume_has_no_slider(self):
        await self.device(volume={"controlType": "fixed", "level": 1, "muted": False})
        _, c = await self.look()
        self.assertFalse({"volume", "mute"} & set(c))
        self.assertFalse((await self.do("volume", 10))["ok"])
        self.assertNotIn(("receiver", "SET_VOLUME"), self.dev.log)

    async def test_other_input_and_standby(self):
        await self.device(status={"isActiveInput": False, "isStandBy": False})
        self.assertIn("another input", (await self.look())[0]["detail"])
        self.dev.mode["status"] = {"isActiveInput": False, "isStandBy": True}
        self.assertEqual((await self.look())[0]["detail"], "On standby, ready")

    async def test_device_without_googles_player(self):
        await self.device(apps=set())
        self.assertEqual(list((await self.look())[1]), ["volume", "mute"])

    async def test_strange_numbers_do_no_harm(self):
        (await self.device(volume={"level": "loud", "muted": 1})).run("X", "A" * 300, {"media": {"duration": "x", "tracks": 5, "metadata": 7}, "currentTime": None, "playbackRate": None, "activeTrackIds": 3})
        s, c = await self.look()
        self.assertIs(s["online"], True)
        self.assertFalse({"volume", "mute", "seek", "subtitles"} & set(c))
        self.assertLess(len(s["detail"]), 140)

    async def test_find(self):
        await self.device()
        self.assertEqual(await drv_cast.find("127.0.0.1", self.net), {"kind": "cast", "name": "Kitchen TV", "model": "Chromecast", "host": "127.0.0.1", "screen": True, "sure": 2})
        self.assertIsNone(await drv_cast.find("8.8.8.8", self.net))
        self.dev.mode["garbage"] = b"HTTP/1.1 400 Bad Request\r\n\r\n"
        self.assertIsNone(await drv_cast.find("127.0.0.1", self.net))


class Sound(Base):
    async def test_volume_and_mute_are_read_back(self):
        await self.device()
        self.assertEqual(await self.do("volume", 72), {"ok": True, "say": "The volume is 72 now."})
        self.assertEqual(self.dev.volume["level"], 0.72)
        self.assertEqual(await self.do("mute", True), {"ok": True, "say": "It is muted now."})
        self.assertIn("still muted", (await self.do("volume", "15"))["say"])
        self.assertTrue((await self.do("mute"))["ok"])
        self.assertIs(self.dev.volume["muted"], False)
        self.assertTrue((await self.do("volume", 0))["ok"])

    async def test_the_news_may_come_later(self):
        await self.device(sound="late")
        self.assertTrue((await self.do("volume", 90))["ok"])
        self.assertTrue((await self.do("mute", "on"))["ok"])

    async def test_device_that_does_not_obey(self):
        await self.device(sound="stuck")
        self.patch(CONFIRM_S=0.2)
        self.assertEqual(await self.do("volume", 90), {"ok": False, "error": "Kitchen left the volume at 40."})
        self.assertFalse((await self.do("mute", True))["ok"])

    async def test_device_that_says_nothing(self):
        await self.device(sound="mute me")
        self.patch(ANSWER_S=0.3)
        self.assertEqual(await self.do("volume", 90), drv_cast.UNSURE)

    async def test_wrong_values_are_not_sent(self):
        await self.device()
        for v in (101, -1, "loud", None, True, float("nan"), [1]):
            self.assertEqual((await self.do("volume", v))["error"], "Choose a number from 0 to 100.")
        self.assertFalse((await self.do("mute", "maybe"))["ok"])
        self.assertFalse((await self.do("power", "off"))["ok"])
        self.assertNotIn(("receiver", "SET_VOLUME"), self.dev.log)


class Playing(Base):
    async def film(self, **mode):
        (await self.device(**mode)).run(YOUTUBE, "YouTube", {"media": json.loads(json.dumps(FILM))})

    async def test_every_button(self):
        await self.film()
        p = self.dev.player
        for key, value, field, want in (("pause", None, "playerState", "PAUSED"), ("play", None, "playerState", "PLAYING"), ("seek", 300, "currentTime", 301.8), ("next", None, "currentItemId", 6), ("previous", None, "currentItemId", 5),
                                        ("speed", "1.5", "playbackRate", 1.5), ("subtitles", "2", "activeTrackIds", [2]), ("subtitles", "", "activeTrackIds", []), ("repeat", "REPEAT_SINGLE", "repeatMode", "REPEAT_SINGLE")):
            r = await self.do(key, value)
            self.assertEqual((r["ok"], r.get("sure"), p[field]), (True, None, want), (key, r))
        self.assertEqual(await self.do("stop"), {"ok": True, "say": "It has stopped."})
        self.assertIsNone(self.dev.player)
        self.assertIn("Start something first", (await self.do("pause"))["error"])

    async def test_wrong_values(self):
        await self.film()
        n = len(self.dev.log)
        for key, value in (("seek", 601), ("seek", "x"), ("speed", "9"), ("speed", 1.1), ("subtitles", "3"), ("repeat", "REPEAT_ALL_AND_SHUFFLE"), ("open", "CC1AD845"), ("open", [1])):
            self.assertFalse((await self.do(key, value))["ok"], key)
        self.assertFalse({k for _, k in self.dev.log[n:]} & {"SEEK", "SET_PLAYBACK_RATE", "EDIT_TRACKS_INFO", "QUEUE_UPDATE", "LAUNCH"})

    async def test_refused_ignored_silent(self):
        await self.film(play="refuse")
        self.patch(CONFIRM_S=0.2, ANSWER_S=0.3)
        self.assertEqual((await self.do("pause"))["error"], "Kitchen does not know this order for what is playing.")
        self.dev.mode["play"] = "ignore"
        self.assertEqual(await self.do("pause"), {"ok": False, "error": "Kitchen did not pause."})
        self.assertFalse((await self.do("next"))["ok"])
        self.assertFalse((await self.do("seek", 300))["ok"])
        self.dev.mode["play"] = "silent"
        self.assertEqual(await self.do("pause"), drv_cast.UNSURE)

    async def test_an_app_that_ends_with_its_film(self):
        await self.film(play="goes with it")
        self.assertEqual(await self.do("stop"), {"ok": True, "say": "It has stopped."})

    async def test_close_the_app(self):
        await self.film()
        self.assertEqual(await self.do("quit"), {"ok": True, "say": "YouTube is closed."})
        self.assertEqual(self.dev.app["appId"], BACKDROP)
        await self.film(stay=True)
        self.patch(CONFIRM_S=0.2)
        self.assertEqual(await self.do("quit"), {"ok": False, "error": "YouTube is still open on Kitchen."})

    async def test_open_an_app(self):
        await self.device()
        self.assertEqual(await self.do("open", YOUTUBE), {"ok": True, "say": "YouTube is open on Kitchen."})
        self.assertEqual(self.dev.app["appId"], YOUTUBE)


class Showing(Base):
    async def test_picture_from_memory(self):
        (await self.device()).run(BACKDROP, "Backdrop", spaces=())
        r = await self.do("show", {"data": b"\x89PNG picture", "mime": "image/png", "name": "My holiday.png"})
        self.assertEqual(r, {"ok": True, "say": "The picture is on Kitchen."})
        self.assertEqual(self.dev.fetched, (200, "image/png", b"\x89PNG picture"))
        i = self.dev.player["media"]
        self.assertEqual((i["streamType"], i["metadata"]), ("NONE", {"metadataType": 4, "title": "My holiday"}))
        s, c = await self.look()
        self.assertEqual(s["detail"], "Default Media Receiver: shows My holiday")
        self.assertEqual(c["stop"]["label"], "Take the picture off")
        self.assertNotIn("pause", c)
        self.assertNotIn(i["contentId"], json.dumps(s))      # the secret address of the file is nobody's business

    async def test_film_from_disk_then_a_second_one(self):
        await self.device()
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "clip one.mp4"
            f.write_bytes(b"film" * 1000)
            self.assertEqual(await self.do("show", {"path": str(f), "name": "clip one.mp4"}), {"ok": True, "say": "The film plays on Kitchen."})
            self.assertEqual(self.dev.fetched[1:], ("video/mp4", b"film" * 1000))
            self.assertTrue((await self.do("show", {"path": str(f)}))["ok"])
        self.assertEqual(self.dev.log.count(("receiver", "LAUNCH")), 1)      # the player that is there is used again
        self.assertIn("not there any more", (await self.do("show", {"path": str(f)}))["error"])

    async def test_sound_on_a_speaker_and_links(self):
        await self.device(caps=4)
        self.assertEqual(await self.do("show", "https://example.com/a/song%20one.mp3?x=1"), {"ok": True, "say": "The sound plays on Kitchen."})
        i = self.dev.player["media"]
        self.assertEqual((i["contentId"], i["contentType"], i["metadata"]["title"]), ("https://example.com/a/song%20one.mp3?x=1", "audio/mpeg", "song one"))
        self.assertTrue((await self.do("show", {"data": "data:audio/mp3;base64,SUQz", "mime": "audio/mp3"}))["ok"])
        self.assertEqual(self.dev.fetched, (200, "audio/mpeg", b"ID3"))

    async def test_what_can_not_be_shown_is_said_before(self):
        await self.device()
        for v, words in ((None, "Choose a file"), ({}, "Choose a file"), (5, "Choose a file"), ("ftp://x/a.mp4", "no web link"), ("http://localhost:8765/a.mp4", "only on this PC"), ("http://127.0.0.1/a.mp4", "only on this PC"),
                         ("http://nas.local/a.mp4", ".local"), ("http://192.168.1.2/page", "can't tell"), ("http://[bad/a.mp4", "no web link"), ("http://h.example/" + "a" * 1200 + ".mp4", "too long"),
                         ({"data": b"x", "name": "a.heic", "mime": "image/heic"}, "JPG or PNG"), ({"data": "%%%", "name": "a.png"}, "damaged"), ({"data": b"x", "name": "a.docx", "mime": "application/pdf"}, "can't tell")):
            r = await self.do("show", v)
            self.assertFalse(r["ok"])
            self.assertIn(words, r["error"], v)
        self.assertNotIn(("receiver", "LAUNCH"), self.dev.log)

    async def test_a_file_is_judged_by_its_own_name(self):
        """Not by what somebody calls it: a file with keys must not go out as a picture."""
        await self.device()
        with tempfile.TemporaryDirectory() as t:
            for name in (".env", "keys.json", "notes"):
                f = Path(t) / name
                f.write_bytes(b"SECRET=1")
                for more in ({"name": "x.png"}, {"mime": "image/png"}, {"name": "x.png", "mime": "image/png"}):
                    r = await self.do("show", {"path": str(f), **more})
                    self.assertFalse(r["ok"], (name, more))
                    self.assertIn("can't tell", r["error"])
        self.assertEqual((self.net.shelf.items, self.dev.fetched), ({}, None))

    async def test_more_that_can_not_be_shown(self):
        await self.device()
        for v, words in (({"data": 5_000_000, "name": "a.png"}, "damaged"), ({"data": [1, 2], "name": "a.png"}, "damaged"), ("http://localhost./a.mp4", "only on this PC"), ("http://0.0.0.0/a.mp4", "only on this PC"),
                         ("http://[::]/a.mp4", "only on this PC"), ("http://nas.local./a.mp4", ".local"), ("http://me:pass@192.168.1.2/a.mp4", "password")):
            r = await self.do("show", v)
            self.assertFalse(r["ok"], v)
            self.assertIn(words, r["error"], v)
        self.assertNotIn(("receiver", "LAUNCH"), self.dev.log)

    async def test_device_can_not_play_it(self):
        await self.device(load="LOAD_FAILED")
        r = await self.do("show", "http://192.168.1.9/a.mp4")
        self.assertIn("could not play this", r["error"])
        self.assertIn("firewall", (await self.do("show", {"data": b"x", "mime": "video/mp4", "name": "a.mp4"}))["error"])      # it never came for the file
        self.dev.mode["load"] = "late error"
        self.assertIn("does not know this kind", (await self.do("show", {"data": b"x", "mime": "video/mp4", "name": "a.mp4"}))["error"])
        self.assertIn("could not play this", (await self.do("show", "http://192.168.1.9/a.mp4"))["error"])
        self.dev.mode["load"] = "LOAD_CANCELLED"
        self.assertIn("Something else", (await self.do("show", "http://192.168.1.9/a.mp4"))["error"])
        self.dev.mode["load"] = "loading"
        self.patch(CONFIRM_S=0.2, LOAD_S=0.2)
        self.assertEqual(await self.do("show", "http://192.168.1.9/a.mp4"), {"ok": True, "sure": False, "say": "Kitchen is still loading it."})
        self.dev.mode["load"] = "silent"
        self.assertEqual(await self.do("show", "http://192.168.1.9/a.mp4"), drv_cast.UNSURE)

    async def test_starting_the_player(self):
        await self.device(launch=["CANCELLED"])
        self.assertTrue((await self.do("show", "http://192.168.1.9/a.jpg"))["ok"])      # tried once more
        for how, words in ((["CANCELLED", "CANCELLED"], "Try again"), ("SYSTEM_ERROR", "can't open"), ("no", "said no"), ("pending", "Say yes there")):
            await self.device(launch=how)
            self.patch(LAUNCH_S=0.3)
            self.assertIn(words, (await self.do("show", "http://192.168.1.9/a.jpg"))["error"])
        await self.device(launch="ask")
        self.assertTrue((await self.do("show", "http://192.168.1.9/a.jpg"))["ok"])


class BadLines(Base):
    async def test_slow_pieces_pings_and_the_other_field(self):
        for mode in ({"slow": True}, {"ping": True}, {"raw": True}):
            (await self.device(**mode)).run(YOUTUBE, "YouTube", {"media": FILM})
            s, c = await self.look()
            self.assertIn("Big Bunny", s["detail"], mode)
            self.assertIn("show", c)
            self.assertTrue((await self.do("volume", 33))["ok"])
            self.assertEqual(self.dev.wrong, [])

    async def test_it_pings_when_it_is_quiet_and_gives_up_on_the_dead(self):
        await self.device(silent=True)
        self.patch(PING_S=0.05, ANSWER_S=0.4)
        s, _ = await self.look()
        self.assertGreater(self.dev.log.count(("heartbeat", "PING")), 2)
        self.assertIn("does not answer", s["detail"])
        self.dev.mode["dead"] = True
        self.patch(DEAD_S=0.1)
        s, _ = await self.look()
        self.assertIs(s["online"], False)
        self.assertIn("did not answer in time", s["detail"])

    async def test_rubbish_and_a_cut_line(self):
        for mode, words in (({"garbage": b"HTTP/1.1 400 Bad Request\r\n\r\n"}, "does not speak Google Cast"), ({"garbage": b"\0\0\0\0"}, "does not speak"), ({"garbage": b"\0\0\0\x05\xff\xff\xff\xff\xff"}, "does not speak"), ({"cut": True}, "ended the connection")):
            await self.device(**mode)
            s, c = await self.look()
            self.assertIn(words, s["detail"])
            self.assertFalse(c)
            self.assertIsNot(s["online"], True)
            self.assertFalse((await self.do("volume", 5))["ok"])
            self.dev.wrong.clear()

    async def test_nobody_there_and_foreign_addresses(self):
        await self.device()
        await self.dev.stop()
        self.patch(CONNECT_S=0.3)
        s, c = await self.look()
        self.assertEqual((s["online"], c), (False, {}))
        self.d["host"] = "8.8.8.8"
        self.assertIn("own network", (await self.look())[0]["detail"])
        self.d.update(host="127.0.0.1", port="99999")
        self.assertIn("port can't be right", (await self.look())[0]["detail"])

    async def test_plain_text_server_on_the_port(self):
        await self.device()
        async def serve(r, w):
            with contextlib.suppress(Exception):
                await r.read(10)
                w.write(b"220 hello\r\n")
                await w.drain()
            w.close()
        srv = await asyncio.start_server(serve, "127.0.0.1", 0)
        self.addCleanup(srv.close)
        self.d["port"] = srv.sockets[0].getsockname()[1]
        s, c = await self.look()
        self.assertIsNot(s["online"], True)
        self.assertEqual((s["detail"], c), ("Kitchen answered, but no secure connection came about.", {}))

    async def test_nothing_is_left_running(self):
        await self.device()
        await self.look()
        await self.do("volume", 50)
        await self.dev.stop()
        await asyncio.sleep(0.05)
        self.assertEqual({t for t in asyncio.all_tasks() if not t.done()}, {asyncio.current_task()})


if __name__ == "__main__":
    unittest.main()
