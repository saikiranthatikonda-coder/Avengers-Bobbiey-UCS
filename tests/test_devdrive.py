"""devdrive.py: the shelf (one file for one screen), faults in words, status / order / identify, the net object. Everything on 127.0.0.1 with free ports, nothing on the real network."""

import asyncio
import hashlib
import socket
import ssl
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import devdrive  # noqa: E402
from devdrive import Net, Shelf, Trouble  # noqa: E402

ME = "127.0.0.1"
FILM = bytes(range(256)) * 20


async def ask(url, method="GET", headers=(), raw=None):
    """(status, headers, body) over a plain socket, so that nothing is tidied up on the way."""
    host, _, path = url.removeprefix("http://").partition("/")
    h, _, port = host.rpartition(":")
    r, w = await asyncio.open_connection(h.strip("[]"), int(port))
    try:
        w.write(raw if raw is not None else f"{method} /{path} HTTP/1.1\r\nHost: {host}\r\n{''.join(x + chr(13) + chr(10) for x in headers)}\r\n".encode())
        await w.drain()
        data = await asyncio.wait_for(r.read(), 10)
    finally:
        w.close()
    if not data:
        return 0, {}, b""
    head, _, body = data.partition(b"\r\n\r\n")
    first, *lines = head.decode().split("\r\n")
    return int(first.split()[1]), {k.lower(): v.strip() for k, _, v in (x.partition(":") for x in lines)}, body


def free(port):
    """Nobody listens there any more. (Windows takes two seconds to refuse a connection, so the port is taken instead.)"""
    with socket.socket() as s:
        if sys.platform != "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((ME, port))
            s.listen()
            return True
        except OSError:
            return False


class ShelfCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)
        self.s = Shelf()

    async def asyncTearDown(self):
        await self.s.close()

    async def test_whole_file_and_headers(self):
        u = await self.s.put(FILM, "video/mp4", ME, name="My film.mp4")
        self.assertTrue(u.startswith(f"http://{ME}:") and u.endswith(".mp4"), u)
        self.assertNotIn("film", u.lower())
        self.assertEqual(self.s.taken(u), 0)
        code, h, body = await ask(u)
        self.assertEqual((code, body), (200, FILM))
        self.assertEqual((h["content-length"], h["content-type"], h["accept-ranges"]), (str(len(FILM)), "video/mp4", "bytes"))
        self.assertEqual(h["transfermode.dlna.org"], "Streaming")
        self.assertIn("DLNA.ORG_OP=01", h["contentfeatures.dlna.org"])
        self.assertNotIn("content-range", h)
        self.assertEqual(self.s.taken(u), len(FILM))
        self.assertIsNone(self.s.taken("http://x/other"))
        _, h, _ = await ask(await self.s.put(b"p", "image/png", ME))
        self.assertEqual(h["transfermode.dlna.org"], "Interactive")
        self.assertRegex(h["contentfeatures.dlna.org"], r"DLNA\.ORG_FLAGS=00F0{6}0{23}")

    async def test_ranges(self):
        n = len(FILM)
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "a.mp4"
            f.write_bytes(FILM)
            for data in (FILM, f):
                u = await self.s.put(data, "video/mp4", ME)
                for rng, a, b in (("0-0", 0, 0), ("0-", 0, n - 1), ("100-299", 100, 299), (f"{n - 1}-", n - 1, n - 1), ("-10", n - 10, n - 1), (f"-{n * 9}", 0, n - 1), (f"5-{n * 9}", 5, n - 1)):
                    code, h, body = await ask(u, headers=[f"Range: bytes={rng}"])
                    self.assertEqual((code, body, h["content-range"], h["content-length"]), (206, FILM[a:b + 1], f"bytes {a}-{b}/{n}", str(b - a + 1)), rng)
                for rng in (f"{n}-", f"{n + 5}-{n + 9}", "-0"):
                    code, h, body = await ask(u, headers=[f"range:bytes={rng}"])
                    self.assertEqual((code, h["content-range"], body), (416, f"bytes */{n}", b""), rng)
                for bad in ("bytes=9-5", "bytes=-", "bytes=a-b", "bytes=1_0-", "bytes=--5", "bytes=0-1,4-5", "lines=0-4", "bytes=" + "9" * 40 + "-"):
                    code, h, body = await ask(u, headers=[f"Range: {bad}"])
                    self.assertEqual((code, body), (200, FILM), bad)
                    self.assertNotIn("content-range", h)

    async def test_head_sends_no_body_and_ignores_range(self):
        u = await self.s.put(FILM, "video/mp4", ME)
        for headers in ((), ("Range: bytes=0-9",)):
            code, h, body = await ask(u, "HEAD", headers)
            self.assertEqual((code, h["content-length"], body), (200, str(len(FILM)), b""))
        self.assertEqual(self.s.taken(u), 0)

    async def test_empty_file(self):
        u = await self.s.put(b"", "audio/mpeg", ME)
        for headers in ((), ("Range: bytes=0-",)):
            code, h, body = await ask(u, headers=headers)
            self.assertEqual((code, h["content-length"], body), (200, "0", b""))

    async def test_only_get_and_head(self):
        u = await self.s.put(FILM, "video/mp4", ME)
        for m in ("POST", "PUT", "DELETE", "OPTIONS", "get"):
            self.assertEqual((await ask(u, m))[0], 404, m)

    async def test_wrong_key_and_path_tricks(self):
        u = await self.s.put(FILM, "video/mp4", ME)
        root, key = u.rsplit("/", 1)
        k = key.split(".")[0]
        self.assertGreaterEqual(len(k), 32)
        for path in ("", "x", k[:-1], k + "x", k.swapcase(), "../devdrive.py", "..%2fdevdrive.py", f"{k}/../../devdrive.py", f"{k}%00", f"x/{k}", "C:/Windows/win.ini", "%2e%2e/%2e%2e/etc/passwd", "?" + k):
            code, _, body = await ask(f"{root}/{path}")
            self.assertEqual((code, body), (404, b""), path)
        self.assertEqual((await ask(f"{root}/{k}.anything?x=1"))[0], 200)       # some televisions add a query

    async def test_wrong_peer(self):
        with mock.patch.object(devdrive, "own_ip", return_value=ME):
            theirs = await self.s.put(b"private", "image/png", "192.168.77.7")
            mine = await self.s.put(b"mine", "image/png", ME)
        self.assertEqual(len(self.s.servers), 1)
        self.assertEqual(await ask(theirs), (404, {"content-length": "0", "connection": "close"}, b""))
        self.assertEqual((await ask(mine))[2], b"mine")
        self.assertEqual(self.s.taken(theirs), 0)

    async def test_two_files_at_once(self):
        a, b = await asyncio.gather(self.s.put(b"A" * 9000, "image/png", ME), self.s.put(b"B" * 9000, "image/png", ME))
        self.assertEqual(len(self.s.servers), 1)
        self.assertNotEqual(a, b)
        x, y = await asyncio.gather(ask(a), ask(b))
        self.assertEqual((x[2], y[2]), (b"A" * 9000, b"B" * 9000))

    async def test_two_doors_race(self):
        """put() waits while a door opens. Both callers must end up at one door, and the spare one is closed."""
        made, real = [], asyncio.start_server
        async def slow(*a, **k):
            one = await real(*a, **k)
            made.append(one)
            await asyncio.sleep(0.02)
            return one
        with mock.patch.object(devdrive.asyncio, "start_server", slow):
            await asyncio.gather(*(self.s.put(b"x", "image/png", ME) for _ in range(3)))
        self.assertEqual(sum(m.is_serving() for m in made), 1)

    async def test_expiry_closes_the_door(self):
        u = await self.s.put(b"x", "image/png", ME, minutes=0.2 / 60)
        port = int(u.split(":")[2].split("/")[0])
        self.assertFalse(free(port))
        self.assertEqual((await ask(u))[0], 200)
        with mock.patch.object(devdrive.time, "time", return_value=time.time() + 60):
            self.assertEqual((await ask(u))[0], 404)
        for _ in range(100):
            if not self.s.servers:
                break
            await asyncio.sleep(0.03)
        self.assertEqual((self.s.items, self.s.servers), ({}, {}))
        self.assertTrue(free(port))
        self.assertEqual((await ask(await self.s.put(b"y", "image/png", ME)))[2], b"y")      # and opens again

    async def test_one_long_and_one_short(self):
        long = await self.s.put(b"long", "image/png", ME)
        short = await self.s.put(b"short", "image/png", ME, minutes=0.1 / 60)
        for _ in range(100):
            if len(self.s.items) == 1:
                break
            await asyncio.sleep(0.03)
        self.assertEqual((await ask(short))[0], 404)
        self.assertEqual((await ask(long))[2], b"long")

    async def test_old_files_go(self):
        urls = [await self.s.put(b"x", "image/png", ME) for _ in range(devdrive.KEEP + 3)]
        self.assertEqual(len(self.s.items), devdrive.KEEP)
        self.assertEqual([(await ask(u))[0] for u in (urls[0], urls[2], urls[3], urls[-1])], [404, 404, 200, 200])

    async def test_big_file_slow_and_cut(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "big.mp4"
            block = hashlib.sha256(b"x").digest() * 32768           # 1 MiB
            f.write_bytes(block * 16)
            u = await self.s.put(f, "video/mp4", ME, name=f.name)
            _, h, body = await ask(u)
            self.assertEqual((h["content-length"], hashlib.sha256(body).digest()), (str(len(block) * 16), hashlib.sha256(block * 16).digest()))
            _, _, body = await ask(u, headers=["Range: bytes=11534331-11534346"])
            self.assertEqual(body, (block * 2)[1048571:1048587])
            # a device that stops reading: the file is not poured into memory, and close() lets go of it
            u = await self.s.put(f, "video/mp4", ME)
            host, port = u.split("/")[2].split(":")
            r, w = await asyncio.open_connection(host, int(port), limit=1024)
            w.write(f"GET /{u.rsplit('/', 1)[1]} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
            await r.readexactly(2000)
            await asyncio.sleep(0.2)
            self.assertLess(self.s.taken(u), len(block) * 16)
            self.assertEqual(len(self.s.open), 1)
            await self.s.close()
            for _ in range(100):
                if not self.s.open:
                    break
                await asyncio.sleep(0.02)
            self.assertFalse(self.s.open)
            w.close()
            await asyncio.sleep(0.05)
            f.unlink()                                             # Windows refuses this while somebody still holds the file

    async def test_stalled_past_its_time(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "big.mp4"
            f.write_bytes(bytes(16 << 20))
            u = await self.s.put(f, "video/mp4", ME, minutes=0.3 / 60)
            host, port = u.split("/")[2].split(":")
            r, w = await asyncio.open_connection(host, int(port), limit=1024)
            w.write(f"GET /{u.rsplit('/', 1)[1]} HTTP/1.1\r\n\r\n".encode())
            await r.readexactly(100)
            for _ in range(200):
                if not self.s.open:
                    break
                await asyncio.sleep(0.03)
            self.assertFalse(self.s.open)
            w.close()

    async def test_file_gone(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "a.png"
            f.write_bytes(b"x")
            u = await self.s.put(f, "image/png", ME)
            f.unlink()
            self.assertEqual((await ask(u))[0], 404)
            self.assertEqual((await ask(u, "HEAD"))[0], 404)

    async def test_only_the_file_that_was_chosen(self):
        """The door opens the file when the device comes. What lies under that name by then may be another file."""
        with tempfile.TemporaryDirectory() as t:
            f, other = Path(t) / "a.png", Path(t) / "private.txt"
            f.write_bytes(b"picture")
            other.write_bytes(b"private")
            u = await self.s.put(f, "image/png", ME)
            self.assertEqual((await ask(u))[2], b"picture")
            other.replace(f)
            for m in ("GET", "HEAD"):
                self.assertEqual((await ask(u, m))[::2], (404, b""), m)

    async def test_a_link_that_is_turned_round(self):
        with tempfile.TemporaryDirectory() as t:
            other = Path(t) / "private.txt"
            real, link = Path(t) / "b.png", Path(t) / "link.png"
            real.write_bytes(b"picture")
            other.write_bytes(b"private")
            try:
                link.symlink_to(real)
            except OSError:
                self.skipTest("no links here")
            u = await self.s.put(link, "image/png", ME)
            self.assertEqual((await ask(u))[2], b"picture")
            link.unlink()
            link.symlink_to(other)
            self.assertNotIn(b"private", (await ask(u))[2])

    async def test_a_folder_or_a_missing_file_gets_no_address(self):
        with tempfile.TemporaryDirectory() as t:
            for p in (Path(t), Path(t) / "gone.png"):
                with self.assertRaises(Trouble):
                    await self.s.put(p, "image/png", ME)
        self.assertEqual(self.s.items, {})

    async def test_nasty_names_and_kinds(self):
        for name in ("a.mp 4", "a.<b>", "a.é", "a.\r\nX: 1", "a." + "x" * 50, "..", "", "a/b\\c"):
            u = await self.s.put(b"x", "video/mp4", ME, name=name)
            self.assertRegex(u, r"^http://127\.0\.0\.1:\d+/[\w-]+(\.[A-Za-z0-9]{1,8})?$", name)
            self.assertEqual((await ask(u))[0], 200)
        _, h, _ = await ask(await self.s.put(b"x", "image/png\r\nX-Evil: 1", ME))
        self.assertEqual(h["content-type"], "application/octet-stream")
        self.assertNotIn("x-evil", h)

    async def test_rubbish_requests(self):
        u = await self.s.put(FILM, "video/mp4", ME)
        for raw in (b"\r\n\r\n", b"GET\r\n\r\n", b"\x16\x03\x01\x02\x00\r\n\r\n", b"GET /" + b"a" * 70000 + b" HTTP/1.1\r\n\r\n"):
            try:
                code, _, body = await ask(u, raw=raw)
            except ConnectionError:
                continue                                           # hung up on: fine as well
            self.assertIn(code, (0, 404))
            self.assertEqual(body, b"")
        r, w = await asyncio.open_connection(ME, int(u.split(":")[2].split("/")[0]))
        w.write(b"GET /half")
        w.close()
        self.assertEqual((await ask(u))[0], 200)

    async def test_close(self):
        u = await self.s.put(FILM, "video/mp4", ME)
        await self.s.close()
        await self.s.close()
        self.assertTrue(free(int(u.split(":")[2].split("/")[0])))

    async def test_ipv6(self):
        try:
            with socket.socket(socket.AF_INET6) as s:
                s.bind(("::1", 0))
        except OSError:
            self.skipTest("no IPv6 here")
        u = await self.s.put(b"six", "image/png", "::1")
        self.assertTrue(u.startswith("http://[::1]:"))
        self.assertEqual((await ask(u))[2], b"six")


class ShelfLoops(unittest.TestCase):
    def test_next_loop_gets_its_own_door(self):
        s = Shelf()
        async def once():
            try:
                return (await ask(await s.put(b"x", "image/png", ME)))[0]
            finally:
                for v in s.servers.values():
                    v.close()
                s._timer.cancel()                                  # as when an app stops without close()
        self.assertEqual([asyncio.run(once()), asyncio.run(once())], [200, 200])


class Words(unittest.TestCase):
    def test_plain(self):
        req = httpx.Request("GET", "http://192.168.1.2/secret")
        for e, bit in ((Trouble("Press Allow."), "Press Allow."), (asyncio.TimeoutError(), "in time"), (httpx.ReadTimeout("x", request=req), "in time"), (ConnectionRefusedError(10061, "WinError"), "can't be reached"),
                       (httpx.ConnectError("[Errno 111]", request=req), "can't be reached"), (ssl.SSLError(1, "CERT"), "secure connection"), (httpx.RemoteProtocolError("peer closed", request=req), "can't read"),
                       (KeyError("token"), "can't read"), (UnicodeDecodeError("utf-8", b"", 0, 1, "bad"), "can't read")):
            t = devdrive.plain(e, "The hall screen")
            self.assertIn(bit, t)
            for no in ("Errno", "WinError", "secret", "token", "Error", "(s)", "—", "CERT"):
                self.assertNotIn(no, t)
            if not isinstance(e, Trouble):
                self.assertTrue(t.startswith("The hall screen "))

    def test_control(self):
        self.assertEqual(devdrive.control("v", "slider", "Volume", 3, min=0, max=9, ask=None), {"key": "v", "type": "slider", "label": "Volume", "value": 3, "min": 0, "max": 9})
        with self.assertRaises(AssertionError):
            devdrive.control("v", "knob", "Volume")


class Driver:
    KINDS = {"fake": {"label": "Fake", "control": True, "note": "", "fields": []}}

    def __init__(self, does=None, found=None):
        self.does, self.found, self.seen = does, found, []

    async def status(self, d, net):
        return await self._go("status", d, net)

    async def order(self, d, key, value, net):
        return await self._go("order", d, net, key, value)

    async def _go(self, *a):
        self.seen.append(a)
        if isinstance(self.does, BaseException):
            raise self.does
        if self.does == "hang":
            await asyncio.sleep(60)
        return {"ok": True, "online": True}

    async def find(self, ip, net):
        if isinstance(self.found, BaseException):
            raise self.found
        if self.found == "hang":
            await asyncio.sleep(60)
        return self.found


class Desk(unittest.IsolatedAsyncioTestCase):
    def drivers(self, **k):
        p = mock.patch.dict(devdrive.DRIVERS, k, clear=True)
        p.start()
        self.addCleanup(p.stop)

    async def test_goes_to_the_right_driver(self):
        a, b, net = Driver(), Driver(), Net()
        self.drivers(a=a, b=b)
        self.assertTrue((await devdrive.status({"kind": "b"}, net))["online"])
        self.assertTrue((await devdrive.order({"kind": "a"}, "volume", 0, net))["ok"])
        self.assertEqual((a.seen, b.seen), ([("order", {"kind": "a"}, net, "volume", 0)], [("status", {"kind": "b"}, net)]))
        await devdrive.status({"kind": "b"})
        self.assertIs(b.seen[1][2], devdrive.NET)

    async def test_faults_become_words(self):
        for e, online in ((Trouble("Press Allow."), None), (ConnectionRefusedError(), False), (asyncio.TimeoutError(), False), (httpx.ConnectError("x"), False), (ssl.SSLError(1, "x"), None), (httpx.RemoteProtocolError("x"), None), (ValueError("x"), None)):
            self.drivers(a=Driver(e))
            s = await devdrive.status({"kind": "a", "name": "Hall"}, Net())
            self.assertEqual((s["online"], s["controls"], s["detail"]), (online, [], devdrive.plain(e, "Hall")), repr(e))
            o = await devdrive.order({"kind": "a", "name": "Hall"}, "x", None, Net())
            self.assertEqual(o, {"ok": False, "error": devdrive.plain(e, "Hall")})
        for d in ({"kind": "nobody"}, {}):
            self.assertFalse((await devdrive.order(d, "x", None, Net()))["ok"])
            self.assertEqual((await devdrive.status(d, Net()))["controls"], [])

    async def test_time_limits(self):
        self.drivers(a=Driver("hang", "hang"), b=Driver(found={"kind": "b"}))
        limits, real = [], asyncio.wait_for
        async def short(aw, t):
            limits.append(t)
            return await real(aw, 0.02)
        with mock.patch.object(devdrive.asyncio, "wait_for", short):
            self.assertIs((await devdrive.status({"kind": "a"}, Net()))["online"], False)
            self.assertIn("in time", (await devdrive.order({"kind": "a"}, "x", None, Net()))["error"])
            self.assertEqual(await devdrive.identify(ME, Net()), {"kind": "b"})
        self.assertEqual(limits, [12, 45, 6, 6])

    async def test_identify(self):
        self.drivers(a=Driver(found=None), b=Driver(found={"kind": "b", "sure": 0.5}), c=Driver(found=OSError()), d=Driver(found={"kind": "d"}), e=Driver(found={"kind": "e"}), f=object())
        self.assertEqual((await devdrive.identify(ME, Net()))["kind"], "d")       # surest first, then the order of the drivers
        self.drivers(a=Driver(found=None), b=Driver(found=ValueError()))
        self.assertIsNone(await devdrive.identify(ME, Net()))
        both = Driver(found={"kind": "x"})
        self.drivers(a=both, b=both)
        self.assertEqual((await devdrive.identify(ME, Net()))["kind"], "x")

    def test_load(self):
        with mock.patch.dict(devdrive.DRIVERS, clear=True), mock.patch.dict(devdrive.KINDS, clear=True), mock.patch.object(devdrive, "MODULES", ("drv_dlna", "drv_not_there")):
            devdrive.load()
            self.assertEqual(list(devdrive.KINDS), ["dlna"])
            self.assertTrue(devdrive.KINDS["dlna"]["control"])


class TheNet(unittest.IsolatedAsyncioTestCase):
    async def test_address(self):
        n = Net()
        self.assertEqual(await n.ip({"host": "192.168.1.9"}), "192.168.1.9")
        with mock.patch.object(devdrive.devices_net, "resolve", side_effect=lambda h: {"tv.local": ["192.168.1.9"], "evil.example": ["192.168.1.9", "8.8.8.8"]}.get(h, [h] if h[0].isdigit() else [])):
            self.assertEqual(await n.ip({"host": "tv.local"}), "192.168.1.9")
            for host, bit in (("8.8.8.8", "not in your own network"), ("169.254.169.254", "not in your own network"), ("evil.example", "not in your own network"), ("", "no address"), (None, "no address"), ("gone.local", "can't find"), ("a b", "can't find")):
                with self.assertRaises(Trouble) as c:
                    await n.ip({"host": host})
                self.assertIn(bit, str(c.exception), host)
                self.assertNotIn("—", str(c.exception))

    async def test_http(self):
        def answer(req):
            if req.url.path == "/big":
                return httpx.Response(200, content=(b"x" * 65536 for _ in range(400)))
            if req.url.path == "/go":
                return httpx.Response(302, headers={"location": "http://8.8.8.8/"})
            return httpx.Response(200, headers=[("set-cookie", "a=1"), ("set-cookie", "b=2")], json={"got": req.content.decode(), "h": req.headers.get("x-a")})
        n = Net(httpx.MockTransport(lambda r: answer(r)))
        class Sync(httpx.AsyncBaseTransport):
            async def handle_async_request(self, req):
                r = answer(req)
                async def body():
                    for x in r.iter_bytes():
                        yield x
                return httpx.Response(r.status_code, headers=r.headers, content=body())
        n = Net(Sync())
        r = await n.http("POST", "http://192.168.1.9/x", content=b"hi", headers={"X-A": "1"})
        self.assertEqual((r.status_code, r.json(), r.headers.get_list("set-cookie"), r.request.url.path), (200, {"got": "hi", "h": "1"}, ["a=1", "b=2"], "/x"))
        self.assertEqual((await n.http("GET", "http://192.168.1.9/go")).status_code, 302)      # never followed
        with self.assertRaises(Trouble):
            await n.http("GET", "http://192.168.1.9/big")

    async def test_no_proxy_of_this_pc_is_used(self):
        """What a device is told must not travel over a proxy that is set for the web."""
        async def serve(r, w):
            await r.readuntil(b"\r\n\r\n")
            w.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            await w.drain()
            w.close()
        srv = await asyncio.start_server(serve, ME, 0)
        try:
            with mock.patch.dict("os.environ", {k: "http://127.0.0.1:1" for k in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY")} | {"no_proxy": "", "NO_PROXY": ""}):
                self.assertEqual((await Net().http("GET", f"http://{ME}:{srv.sockets[0].getsockname()[1]}/")).content, b"ok")
        finally:
            srv.close()

    async def test_wake(self):
        sent = []
        class Fake:
            def __init__(self, *a): pass
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def setsockopt(self, *a): pass
            def bind(self, a): pass
            def sendto(self, data, to): sent.append((data, to))
        with mock.patch.object(devdrive.socket, "socket", Fake), mock.patch.object(devdrive.devices_net, "local_ipv4", return_value=["192.168.1.2"]):
            for mac in ("AA:bb:CC:00:11:22", "aa-bb-cc-00-11-22", "aabbcc001122"):
                sent.clear()
                await Net().wake(mac)
                self.assertEqual(sent, [(b"\xff" * 6 + bytes.fromhex("aabbcc001122") * 16, ("255.255.255.255", p)) for p in (9, 7)])
            sent.clear()
            for mac in ("", None, "zz:zz", "aa:bb"):
                with self.assertRaises(Trouble):
                    await Net().wake(mac)
            self.assertEqual(sent, [])

    def test_tls_own_cert(self):
        c = Net.tls_own_cert()
        self.assertEqual((c.check_hostname, c.verify_mode), (False, ssl.CERT_NONE))


class TimeLimit(unittest.IsolatedAsyncioTestCase):
    """The limit for Python 3.10 behaves like asyncio.timeout."""
    async def test_it_ends_what_takes_too_long_and_nothing_else(self):
        with self.assertRaises(asyncio.TimeoutError):
            async with devdrive._Limit(0.02):
                await asyncio.sleep(5)
        async with devdrive._Limit(0.02):
            pass
        await asyncio.sleep(0.05)                                   # the timer is gone: nothing comes later
        with self.assertRaises(ValueError):
            async with devdrive._Limit(5):
                raise ValueError

        async def inner():
            async with devdrive._Limit(5):
                await asyncio.sleep(5)
        t = asyncio.create_task(inner())
        await asyncio.sleep(0.01)
        t.cancel()
        with self.assertRaises(asyncio.CancelledError):              # stopped from outside stays "stopped"
            await t

if __name__ == "__main__":
    unittest.main()
