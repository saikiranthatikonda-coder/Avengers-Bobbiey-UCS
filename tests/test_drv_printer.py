"""PRINTERS over IPP: the driver against a small printer made here, on 127.0.0.1 with free ports. No real printer, no internet, no paper.
The emulator has its own reader and writer for IPP, HTTP sign-in, PDF and PWG-Raster and refuses what the documents forbid (wrong order, wrong value types, wrong address, missing sign-in)."""

import asyncio
import base64
import contextlib
import datetime
import hashlib
import io
import json
import re
import socket
import ssl
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import devdrive  # noqa: E402
import drv_printer as p  # noqa: E402
from PIL import Image  # noqa: E402

I, B, E, O, R, Z, T, N, K, U, M = 0x21, 0x22, 0x23, 0x30, 0x33, 0x32, 0x41, 0x42, 0x44, 0x45, 0x49
# value types a client must use: RFC 8011 sections 4 and 5.2, PWG 5100.13 sections 5.1 and 6.2
TYPES = {"attributes-charset": 0x47, "attributes-natural-language": 0x48, "printer-uri": U, "requesting-user-name": N, "requested-attributes": K, "job-id": I, "job-name": N, "document-format": M, "limit": I, "which-jobs": K,
         "copies": I, "sides": K, "media": K, "print-color-mode": K, "print-quality": E, "print-scaling": K, "identify-actions": K, "message": T}
OPERATION = {0x02: {"job-name", "document-format"}, 0x08: {"job-id"}, 0x09: {"job-id", "requested-attributes"}, 0x0A: {"limit", "which-jobs", "requested-attributes"}, 0x0B: {"requested-attributes"}, 0x3C: {"identify-actions", "message"}}
SILENT, CUT, GARBAGE, OTHER_ID, HTTP500 = "silent", "cut", "garbage", "other id", "http 500"


def office(**more) -> dict:
    """An office machine: colour, both sides, three trays."""
    a = {"printer-name": (N, ["multi"]), "printer-info": (T, ["Office printer"]), "printer-make-and-model": (T, ["NORTHWIND multi C300"]), "printer-location": (0x13, [b""]), "printer-state": (E, [3]),
         "printer-state-reasons": (K, ["none"]), "printer-is-accepting-jobs": (B, [True]), "operations-supported": (E, [2, 4, 8, 9, 0x0A, 0x0B, 0x3C]), "color-supported": (B, [True]),
         "document-format-supported": (M, ["application/octet-stream", "application/pdf", "image/jpeg"]), "copies-supported": (R, [(1, 9999)]), "sides-supported": (K, ["one-sided", "two-sided-long-edge", "two-sided-short-edge"]),
         "sides-default": (K, ["one-sided"]), "print-color-mode-supported": (K, ["auto", "color", "monochrome", "process-monochrome"]), "print-color-mode-default": (K, ["auto"]), "print-quality-supported": (E, [4]),
         "print-scaling-supported": (K, ["auto", "fit", "none"]), "media-supported": (K, ["iso_a4_210x297mm", "iso_a3_297x420mm", "na_letter_8.5x11in"]), "media-ready": (K, ["iso_a4_210x297mm", "iso_a3_297x420mm"]),
         "media-default": (K, ["iso_a4_210x297mm"]), "printer-impressions-completed": (I, [48211]), "identify-actions-supported": (K, ["flash", "sound"]),
         "printer-supply": (O, ["type=toner;maxcapacity=100;level=56;colorantname=black;unit=percent;", "type=toner;maxcapacity=11000;level=880;colorantname=cyan;", "type=toner;maxcapacity=100;level=-3;colorantname=magenta;",
                                "type=wasteToner;maxcapacity=100;level=3;colorantname=no-color;"]),
         "printer-input-tray": (O, ["type=sheetFeedAutoRemovableTray;mediafeed=297000;mediaxfeed=210000;maxcapacity=500;level=250;status=0;name=Tray1;medianame=iso_a4_210x297mm;", "type=sheetFeedAutoRemovableTray;maxcapacity=500;level=0;name=Tray2;",
                                    "type=sheetFeedManual;maxcapacity=-2;level=-2;name=Bypass;"])}
    for k, v in more.items():
        k = k.replace("_", "-")
        a.pop(k, None) if v is None else a.__setitem__(k, v)
    return a


class Bad(Exception):
    pass


def read_ipp(raw: bytes) -> tuple:
    """Strict reader for requests, written from RFC 8010 section 3 only."""
    f = io.BytesIO(raw)
    def take(n):
        b = f.read(n)
        if len(b) != n:
            raise Bad("cut short")
        return b
    version, op, rid = tuple(take(2)), int.from_bytes(take(2), "big"), int.from_bytes(take(4), "big")
    if not 0 < rid < 2**31:
        raise Bad("request-id")
    groups = []
    while (tag := take(1)[0]) != 3:
        if tag < 0x10:
            if tag not in (1, 2) or (groups and tag <= groups[-1][0]):
                raise Bad("group order")
            groups.append((tag, []))
            continue
        name = take(int.from_bytes(take(2), "big")).decode("ascii")
        val = take(int.from_bytes(take(2), "big"))
        if not groups:
            raise Bad("value before a group")
        if not name:
            if not groups[-1][1] or groups[-1][1][-1][1] != tag:
                raise Bad("extra value")
            groups[-1][1][-1][2].append(val)
        else:
            if name in [x[0] for x in groups[-1][1]]:
                raise Bad("twice " + name)
            groups[-1][1].append((name, tag, [val]))
    for _, attrs in groups:
        for name, tag, vals in attrs:
            if TYPES.get(name) != tag:
                raise Bad(f"type of {name}")
            for i, v in enumerate(vals):
                if tag in (I, E):
                    if len(v) != 4:
                        raise Bad("integer")
                    vals[i] = int.from_bytes(v, "big", signed=True)
                else:
                    if len(v) > 255 or not v:
                        raise Bad(f"length of {name}")
                    vals[i] = v.decode("utf-8")
                    if tag in (K, M) and not re.fullmatch(r"[a-z0-9][A-Za-z0-9._/+-]*", vals[i]):
                        raise Bad(f"keyword {vals[i]}")
    return version, op, rid, groups, f.read()


def write_ipp(version, status, rid, groups) -> bytes:
    def val(t, v):
        if isinstance(v, dict):      # a collection, RFC 8010 3.1.6
            return b"".join(b"\x4a\0\0" + len(k).to_bytes(2, "big") + k.encode() + one(mt, b"", mv) for k, (mt, mv) in v.items()) + b"\x37\0\0\0\0"
        return v if isinstance(v, bytes) else v.to_bytes(4, "big", signed=True) if t in (I, E) else bytes([v]) if t == B else struct.pack(">ii", *v) if t == R else struct.pack(">iib", *v) if t == Z else v.encode()
    def one(t, name, v):
        x = val(t, v)
        head = bytes([t]) + len(name).to_bytes(2, "big") + name
        return head + b"\0\0" + x if isinstance(v, dict) else head + len(x).to_bytes(2, "big") + x
    out = bytes(version) + status.to_bytes(2, "big") + rid.to_bytes(4, "big")
    for g, attrs in groups:
        out += bytes([g])
        for name, (t, vals) in attrs.items():
            for i, v in enumerate(vals):
                out += one(t, name.encode() if i == 0 else b"", v)
    return out + b"\x03"


def read_pdf(doc: bytes) -> int:
    """Pages of a PDF whose table of contents must be right."""
    if not doc.startswith(b"%PDF-1.") or not doc.endswith(b"%%EOF\n"):
        raise Bad("pdf")
    start = int(re.search(rb"startxref\n(\d+)\n", doc)[1])
    head = re.match(rb"xref\n0 (\d+)\n0000000000 65535 f \n", doc[start:])
    for i in range(1, int(head[1])):
        row = doc[start + len(head[0]) + 20 * (i - 1):][:20]
        if not re.fullmatch(rb"\d{10} 00000 n \n", row) or not doc[int(row[:10]):].startswith(b"%d 0 obj\n" % i):
            raise Bad("xref")
    for s in re.finditer(rb"/Length (\d+)>>stream\n", doc):
        if doc[s.end() + int(s[1]):][:10] != b"\nendstream":
            raise Bad("stream length")
    n = len(re.findall(rb"/Type/Page/", doc))
    if int(re.search(rb"/Count (\d+)", doc)[1]) != n or not n:
        raise Bad("page count")
    return n


def read_pwg(doc: bytes) -> list:
    """[(head, pixels)] of a PWG-Raster file, PWG 5102.4 section 4."""
    f, pages = io.BytesIO(doc), []
    if f.read(4) != b"RaS2":
        raise Bad("sync word")
    while h := f.read(1796):
        if len(h) != 1796 or h[:64] != b"PwgRaster".ljust(64, b"\0"):
            raise Bad("page head")
        w, hh, bpc, bpp, bpl, order, space, n = *struct.unpack(">II", h[372:380]), *struct.unpack(">IIIII", h[384:404]), int.from_bytes(h[420:424], "big")
        if (bpc, bpp, order, space, n) not in ((8, 8, 0, 18, 1), (8, 24, 0, 19, 3)) or bpl != (bpp * w + 7) // 8 or any(h[256:268] + h[284:300] + h[404:420] + h[424:452]):
            raise Bad("page head values")
        rows = []
        while len(rows) < hh:
            same, row, size = f.read(1)[0] + 1, b"", bpp // 8
            while len(row) < bpl:
                c = f.read(1)[0]
                if c == 128:
                    raise Bad("code 128")
                row += f.read(size) * (c + 1) if c < 128 else f.read(size * (257 - c))
            if len(row) != bpl:
                raise Bad("line too long")
            rows += [row] * same
        if len(rows) != hh:
            raise Bad("too many lines")
        pages.append((h, Image.frombytes("L" if n == 1 else "RGB", (w, hh), b"".join(rows))))
    return pages


class Printer:
    def __init__(self, attrs=None, paths=("/ipp/print",), auth=None, tls=None, versions=((2, 0), (1, 1)), listed=None, anywhere=False, old=0x0503, closed_paths=()):
        self.attrs, self.paths, self.auth, self.tls, self.versions, self.listed, self.anywhere = attrs or office(), paths, auth, tls, versions, listed, anywhere
        self.ops, self.docs, self.faults, self.jobs, self.how, self.script, self.got, self.nonce, self.reveal = [], [], [], {}, {}, [], [], "n0nce", True
        self.last, self.anonymous, self.old, self.closed_paths = 40, 0, old, closed_paths

    async def __aenter__(self):
        self.server = await asyncio.start_server(self.serve, "127.0.0.1", 0, ssl=self.tls)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *a):
        self.server.close()

    def job(self, name, user="somebody", state=5):
        self.last += 1
        self.jobs[self.last] = {"job-id": (I, [self.last]), "job-name": (N, [name]), "job-originating-user-name": (N, [user]), "job-state": (E, [state]), "job-state-reasons": (K, ["job-printing" if state == 5 else "none"])}
        return self.last

    def signed(self, head: str, body: bytes) -> bool:
        a = re.search(r"(?im)^authorization: (.*?)\r?$", head)
        if self.auth in ("basic", "both in one line"):
            return bool(a) and a[1] == "Basic " + base64.b64encode(b"asha:s3cret-word").decode()
        if not a or not a[1].startswith("Digest "):
            return False
        v = {k: x or y for k, x, y in re.findall(r'(\w+)=(?:"([^"]*)"|([^\s,]+))', a[1])}
        md = lambda s: hashlib.md5(s.encode()).hexdigest()      # noqa: E731 - RFC 7616 section 3.4
        uri = head.split(" ")[1]
        return v["nonce"] == self.nonce and v["uri"] == uri and v["username"] == "asha" and v["response"] == md(f"{md('asha:printer:s3cret-word')}:{self.nonce}:{v['nc']}:{v['cnonce']}:auth:{md('POST:' + uri)}")

    async def serve(self, r, w):
        try:
            first = await r.readexactly(1)
            if first == b"\x16" and not self.tls:      # a TLS hello at a plain web server
                return
            head = (first + await r.readuntil(b"\r\n\r\n")).decode("latin-1")
            method, path, _ = head.split("\r\n")[0].split(" ")
            size = re.search(r"(?im)^content-length: (\d+)", head)
            body = await r.readexactly(int(size[1])) if size else b""
            out = await self.answer(method, path, head, body)
            if out is None:
                return
            code, ctype, data, *more = out
            w.write(f"HTTP/1.1 {code}\r\nContent-Type: {ctype}\r\nContent-Length: {len(data)}\r\nConnection: close\r\n{''.join(x + chr(13) + chr(10) for x in more)}\r\n".encode() + data)
            await w.drain()
        except (asyncio.IncompleteReadError, OSError):
            pass
        except Exception as e:      # noqa: BLE001 - shown by the test
            self.faults.append(repr(e))
        finally:
            with contextlib.suppress(Exception):
                w.close()

    async def answer(self, method, path, head, body):
        page = ("404 Not Found", "text/html", b"<title>404</title>")
        if method != "POST":
            return "301 Moved", "text/html", b"", "Location: https://127.0.0.1/wcd/"
        if not re.search(r"(?im)^content-type: application/ipp\r?$", head):
            self.faults.append("content type")
            return "415 Unsupported", "text/html", b""
        if path in self.closed_paths:
            return "403 Forbidden", "text/html", b"<title>403</title>"
        if path not in self.paths and not self.anywhere:
            return page
        if self.auth and not self.signed(head, body):
            self.anonymous += 1
            if self.auth == "both in one line":                                              # RFC 9110 section 11.6.1 allows a list
                return "401 Unauthorized", "text/html", b"", 'WWW-Authenticate: Basic realm="printer", Digest realm="printer", qop="auth", algorithm=MD5, nonce="x"'
            return "401 Unauthorized", "text/html", b"", 'WWW-Authenticate: Basic realm="printer"' if self.auth == "basic" else f'WWW-Authenticate: Digest realm="printer", qop="auth", algorithm=MD5, nonce="{self.nonce}"'
        try:
            version, op, rid, groups, doc = read_ipp(body)
        except Bad as e:
            self.faults.append(str(e))
            return "200 OK", "application/ipp", write_ipp((1, 1), 0x0400, 1, [])
        self.ops.append(op)
        how = self.how.get(op)
        if how == SILENT:
            await asyncio.sleep(1)
            return None
        if how == CUT:
            return None
        if how == GARBAGE:
            return "200 OK", "application/ipp", b"\x02\x00\x00\x00" + rid.to_bytes(4, "big") + b"\x01\x47\xff\xff??"
        if how == HTTP500:
            return "500 Fault", "text/html", b"oops"
        status, out = (self.old, []) if version not in self.versions else (how, []) if isinstance(how, int) else self.do(op, path, groups, doc)
        return "200 OK", "application/ipp", write_ipp(version if version in self.versions else self.versions[0], status, rid + (how == OTHER_ID), [(1, {"attributes-charset": (0x47, ["utf-8"]), "attributes-natural-language": (0x48, ["en"])}), *out])

    def do(self, op, path, groups, doc):
        def bad(why):
            self.faults.append(why)
            return 0x0400, []
        if not groups or groups[0][0] != 1:
            return bad("no operation group")
        names, a = [x[0] for x in groups[0][1]], {n: v for n, _, v in groups[0][1]}
        scheme = "ipps" if self.tls else "ipp"
        if names[:3] != ["attributes-charset", "attributes-natural-language", "printer-uri"] or a["attributes-charset"] != ["utf-8"]:      # RFC 8011 4.1.4, 4.1.5
            return bad("order of the first three")
        if a["printer-uri"] != [f"{scheme}://127.0.0.1:{self.port}{path}"]:
            return bad(f"printer-uri {a['printer-uri']}")
        if "job-id" in a and names[3] != "job-id":
            return bad("job-id must follow printer-uri")
        if op not in self.attrs["operations-supported"][1]:
            return 0x0501, []
        if set(names) - OPERATION[op] - {"attributes-charset", "attributes-natural-language", "printer-uri", "requesting-user-name"} or (op != 2 and (len(groups) > 1 or doc)):
            return bad(f"something that does not belong into operation {op}")
        if path not in self.paths and op != 0x0B:
            return 0x0406, []
        user = a.get("requesting-user-name", [""])[0]
        if op == 0x0B:
            shown = {**self.attrs, "printer-uri-supported": (U, [f"{scheme}://printer.local:{self.port}{x}" for x in self.listed or self.paths]), "queued-job-count": (I, [len(self.jobs)]),
                     "media-col-ready": (0x34, [{"media-size": (0x34, {"x-dimension": (I, 21000), "y-dimension": (I, 29700)}), "media-source": (K, "tray-1")}, {"media-source": (K, "tray-2")}])}
            return 0, [(4, {k: v for k, v in shown.items() if k in a["requested-attributes"] or k == "media-col-ready"})]
        if op == 0x02:
            job = dict((n, v[0]) for g, x in groups[1:] for n, _, v in x)
            fmt = a.get("document-format", ["application/octet-stream"])[0]
            if fmt not in self.attrs["document-format-supported"][1]:
                return 0x040A, []
            try:
                pages = read_pdf(doc) if fmt == "application/pdf" and b"bucs-made-elsewhere" not in doc else read_pwg(doc) if fmt == "image/pwg-raster" else Image.open(io.BytesIO(doc)).load() and 1 if fmt == "image/jpeg" else doc
            except (Bad, TypeError, OSError) as e:
                return bad(f"document {e!r}")
            no = {k: v for k, v in job.items() if k + "-supported" not in self.attrs or (k != "copies" and v not in self.attrs[k + "-supported"][1])}
            self.docs.append((fmt, doc, job, pages))
            self.job(a["job-name"][0], user, 3)
            return (1 if no else 0), ([(5, {k: (0x10, [b""]) for k in no})] if no else []) + [(2, {k: v for k, v in self.jobs[self.last].items() if k in ("job-id", "job-state", "job-state-reasons")} | {"job-uri": (U, [f"ipp://x/{self.last}"])})]
        if op == 0x0A:
            return 0, [(2, {k: v for k, v in j.items() if k in a["requested-attributes"] and (self.reveal or k in ("job-id", "job-state"))}) for j in self.jobs.values() if j["job-state"][1][0] < 7]
        if op == 0x3C:
            self.got.append(a.get("identify-actions"))
            return 0, []
        j = self.jobs.get(a["job-id"][0])
        if not j:
            return 0x0406, []
        if op == 0x08:
            if j["job-originating-user-name"][1][0] != user:
                return 0x0403, []
            if j["job-state"][1][0] >= 7:
                return 0x0404, []
            j["job-state"], j["job-state-reasons"] = (E, [7]), (K, ["job-canceled-by-user"])
            return 0, []
        if self.script:
            st, why, pst, pwhy = self.script.pop(0) if len(self.script) > 1 else self.script[0]
            if st is None:
                return 0x0406, []
            j["job-state"], j["job-state-reasons"], self.attrs["printer-state"], self.attrs["printer-state-reasons"] = (E, [st]), (K, why), (E, [pst]), (K, pwhy)
        return 0, [(2, {k: j[k] for k in a["requested-attributes"] if k in j})]


DONE = [(5, ["job-printing"], 4, ["none"]), (9, ["job-completed-successfully"], 3, ["none"])]


class Net(devdrive.Net):
    """Windows needs two seconds to say that a port of this PC is closed; here it is known at once."""
    closed = ()

    async def tcp(self, ip, port, tls=None, timeout=4.0):
        if port in self.closed:
            raise ConnectionRefusedError
        return await super().tcp(ip, port, tls, timeout)


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.held = [socket.socket() for _ in range(4)]      # taken, but nobody listens: a port that is surely closed
        for s in self.held:
            s.bind(("127.0.0.1", 0))
        ports = dict(zip(("IPP", "IPPS", "WEB", "RAW"), (s.getsockname()[1] for s in self.held)))
        for k, v in {**ports, "KNOCK": 3.0, "ASK": 3.0, "SEND": 3.0, "LOOK": 5.0, "STEP": 0.02}.items():
            q = mock.patch.object(p, k, v)
            q.start()
            self.addCleanup(q.stop)
        p._known.clear()
        Net.closed = tuple(ports.values())
        self.net, self.d = Net(), {"kind": "printer", "host": "127.0.0.1", "name": "Office printer"}

    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)          # it makes every step ten times slower

    def tearDown(self):
        for s in self.held:
            s.close()
        p._known.clear()

    def port(self, name, value):
        q = mock.patch.object(p, name, value)
        q.start()
        self.addCleanup(q.stop)

    @contextlib.asynccontextmanager
    async def printer(self, strict=True, at="IPP", fresh=True, **kw):
        if fresh:
            p._known.clear()
        async with Printer(**kw) as e:
            self.port(at, e.port)
            yield e
        if strict:
            self.assertEqual(e.faults, [])

    async def status(self):
        s = await p.status(self.d, self.net)
        json.dumps(s)
        for c in s["controls"]:
            self.assertIn(c["type"], devdrive.TYPES)
            if c["key"].startswith("print_"):
                self.assertIn("paper", c["ask"])
        return s, {c["key"]: c for c in s["controls"]}

    async def order(self, key, value=None):
        return await devdrive.order(self.d, key, value, self.net)

    def run(self, result=None):
        with mock.patch.dict(devdrive.DRIVERS, {"printer": p}):
            return super().run(result)


class Language(unittest.TestCase):
    RFC = bytes.fromhex("0101" "0002" "00000001" "01") + b"\x47\0\x12attributes-charset\0\5utf-8" + b"\x48\0\x1battributes-natural-language\0\5en-us" + b"\x45\0\x0bprinter-uri\0\x2cipp://printer.example.com/ipp/print/pinetree" + \
        b"\x42\0\x08job-name\0\6foobar" + b"\x22\0\x16ipp-attribute-fidelity\0\1\1" + b"\2" + b"\x21\0\6copies\0\4\0\0\0\x14" + b"\x44\0\5sides\0\x13two-sided-long-edge" + b"\3" + b"%!PDF..."

    def test_the_example_of_the_standard(self):      # RFC 8010 appendix A.1, byte for byte
        got = p.encode(2, [(1, [(0x47, "attributes-charset", "utf-8"), (0x48, "attributes-natural-language", "en-us"), (U, "printer-uri", "ipp://printer.example.com/ipp/print/pinetree"), (N, "job-name", "foobar"),
                               (B, "ipp-attribute-fidelity", True)]), (2, [(I, "copies", 20), (K, "sides", "two-sided-long-edge")])], (1, 1), 1, b"%!PDF...")
        self.assertEqual(got, self.RFC)

    def test_reading(self):
        a = p.decode(self.RFC)
        self.assertEqual((a["version"], a["status"], a["rid"], a["groups"][1]), ((1, 1), 2, 1, (2, {"copies": [20], "sides": ["two-sided-long-edge"]})))
        raw = write_ipp((2, 0), 0, 7, [(4, {"x": (K, ["a", "b"]), "r": (Z, [(600, 600, 3)]), "none": (0x13, [b""]), "lang": (0x36, [b"\0\2de\0\3T\xc3\xbc"]),
                                           "col": (0x34, [{"size": (0x34, {"w": (I, 1), "h": (I, -2)}), "s": (K, "t")}, {"s": (K, "u")}]), "after": (B, [False])})])
        self.assertEqual(p.decode(raw)["groups"], [(4, {"x": ["a", "b"], "r": [(600, 600, 3)], "none": [None], "lang": ["Tü"], "col": [{"size": [{"w": [1], "h": [-2]}], "s": ["t"]}, {"s": ["u"]}], "after": [False]})])

    def test_damaged_answers_are_never_read(self):
        raw = write_ipp((2, 0), 0, 7, [(4, {"x": (K, ["a", "b"]), "n": (I, [5]), "col": (0x34, [{"s": (K, "t")}])})])
        for n in range(len(raw)):
            with self.assertRaises(ValueError):
                p.decode(raw[:n])
        for junk in (b"<html>nope</html>", b"\x02\0\0\0\0\0\0\1\x44\0\1x\0\1y\3", b"\x02\0\0\0\0\0\0\1\4\x21\0\1x\0\2yy\3", b"\x02\0\0\0\0\0\0\1\4\x37\0\0\0\0\3", b"\x02\0\0\0\0\0\0\1\4\x44\0\0\0\1y\3", b"\x02\0\0\0\0\0\0\1\4" + b"\x34\0\1x\0\0" * 40 + b"\3"):
            with self.assertRaises(ValueError):
                p.decode(junk)

    def test_raster_lines_as_in_the_standard(self):      # PWG 5102.4 section 4.4.2, figure 3 (an 8 x 8 picture) and 4.4.1
        w, y, g, r = b"\xff\xff\xff", b"\xff\xff\0", b"\0\xff\0", b"\xff\0\0"
        self.assertEqual(p._row(w + y * 3 + w * 4, 3), b"\0" + w + b"\2" + y + b"\3" + w)
        self.assertEqual(p._row(y * 2 + w * 3 + g * 3, 3), b"\1" + y + b"\2" + w + b"\2" + g)
        self.assertEqual(p._row(y * 3 + w * 3 + g + w, 3), b"\2" + y + b"\2" + w + b"\xff" + g + w)
        self.assertEqual(p._row(r * 8, 3), b"\7" + r)
        self.assertEqual(p._row(b"\x8f\x78\xf7", 1), b"\xfe\x8f\x78\xf7")
        im = Image.effect_noise((300, 40), 90)
        im.paste(7, (0, 5, 300, 30))
        h, back = read_pwg(p._pwg([im], 595, 842, 300, 1))[0]
        self.assertEqual((back.tobytes(), h[276:284], h[352:360]), (im.tobytes(), struct.pack(">II", 300, 300), struct.pack(">II", 595, 842)))

    def test_words(self):
        self.assertEqual(p._words(["media-empty-error", "cover-open", "none", "strange-new-thing-warning", "<b>"], p.REASONS), ["out of paper", "a cover is open", "strange new thing"])
        self.assertEqual([p._paper(x) for x in ("iso_a4_210x297mm", "na_letter_8.5x11in", "jis_b5_182x257mm", "na_index-4x6_4x6in")], ["A4", "Letter", "JIS B5", "Index 4x6"])
        self.assertEqual([round(x) for x in p._size("na_letter_8.5x11in")], [612, 792])
        self.assertIsNone(p._size("letter"))
        a = {"marker-names": ["Black", "Waste"], "marker-levels": [4, 90], "marker-types": ["toner", "waste-toner"]}
        self.assertEqual(p.supplies(a), [{"name": "Black", "level": 4, "low": True, "waste": False}, {"name": "Waste", "level": 90, "low": False, "waste": True}])

    def test_layout_loses_no_letter(self):
        text = "one two " * 400 + "\n\n" + "W" * 500 + "\n  indented\fnew page"
        pages = p._layout(text, 595, 842, p._wide)
        self.assertEqual("".join("".join(x) for x in pages).replace(" ", ""), re.sub(r"\s", "", text))
        self.assertTrue(all(p._wide(ln.rstrip()) <= 595 - 2 * p.MARGIN for x in pages for ln in x))
        self.assertEqual(pages[-1], ["new page"])
        with self.assertRaises(devdrive.Trouble):
            p._layout("x\n" * 9000, 595, 842, p._wide)


class Reading(Base):
    async def test_what_an_office_printer_says(self):
        async with self.printer(attrs=office(printer_state_reasons=(K, ["marker-supply-low-warning", "media-low-report"]))) as e:
            e.job("Salary list of Ravi", "ravi")
            s, c = await self.status()
        self.assertEqual((s["online"], s["detail"]), (True, "Ready: toner or ink is low · cyan toner 8 % · 1 job"))
        self.assertEqual(list(c), ["print_test", "print_text", "print_file", "copies", "color", "sides", "paper", "identify"])
        self.assertEqual((c["copies"]["min"], c["copies"]["max"], c["copies"]["value"]), (1, 20, 1))
        self.assertEqual((c["color"]["value"], c["color"]["options"]), ("auto", [["auto", "The printer decides"], ["color", "Colour"], ["monochrome", "Black and white"]]))
        self.assertEqual(c["paper"]["options"], [["iso_a4_210x297mm", "A4"], ["iso_a3_297x420mm", "A3"]])
        self.assertEqual(c["print_test"]["ask"], "This prints 1 page, 1 copy, and uses paper.")
        t = s["state"]
        self.assertEqual((t["name"], t["model"], t["place"], t["color"], t["duplex"], t["pages_printed"], t["jobs"], t["own_jobs"]), ("Office printer", "NORTHWIND multi C300", "", True, True, 48211, 1, []))
        self.assertEqual([(x["name"], x["level"], x["low"]) for x in t["supplies"]], [("black toner", 56, False), ("cyan toner", 8, True), ("magenta toner", None, False), ("waste toner", 3, False)])
        self.assertEqual(t["trays"], [{"name": "Tray 1", "paper": "A4", "left": 250}, {"name": "Tray 2", "paper": "", "left": 0}, {"name": "Bypass", "paper": "", "left": None}])
        self.assertNotIn("Salary", json.dumps(s))      # what other people print is not BUCS's business

    async def test_only_what_the_printer_offers(self):
        plain = office(print_color_mode_supported=None, sides_supported=(K, ["one-sided"]), copies_supported=(R, [(1, 1)]), media_ready=None, operations_supported=(E, [2, 0x0B]), color_supported=(B, [False]))
        async with self.printer(attrs=plain):
            s, c = await self.status()
            self.assertEqual(list(c), ["print_test", "print_text", "print_file"])
            for key, value in (("copies", 2), ("print_test", {"copies": 2}), ("sides", "two-sided-long-edge"), ("color", "color"), ("identify", None), ("cancel", None), ("off", None)):
                r = await self.order(key, value)
                self.assertFalse(r["ok"], key)
                self.assertRegex(r["error"], r"printer")
        self.assertFalse(s["state"]["duplex"] or s["state"]["color"])

    async def test_no_print_buttons_without_a_format_or_when_closed(self):
        for change, keys in (({"document_format_supported": (M, ["application/vnd.hp-pcl", "image/urf"])}, ["identify"]), ({"printer_is_accepting_jobs": (B, [False])}, ["identify"]), ({"operations_supported": (E, [0x0B])}, [])):
            async with self.printer(attrs=office(**change)) as e:
                s, c = await self.status()
                self.assertEqual(list(c), keys)
                self.assertFalse((await self.order("print_test"))["ok"])
                self.assertEqual(e.docs, [])
            p._known.clear()

    async def test_stopped(self):
        async with self.printer(attrs=office(printer_state=(E, [5]), printer_state_reasons=(K, ["media-empty-error", "cover-open-error"]))):
            self.assertEqual((await self.status())[0]["detail"].split(" · ")[0], "Stopped: out of paper, a cover is open")


class Printing(Base):
    async def test_test_page(self):
        async with self.printer() as e:
            e.script = list(DONE)
            self.assertTrue((await self.order("copies", 3))["ok"])
            self.assertTrue((await self.order("sides", "two-sided-long-edge"))["ok"])
            s, c = await self.status()
            self.assertEqual((c["copies"]["value"], c["sides"]["value"], c["print_test"]["ask"]), (3, "two-sided-long-edge", "This prints 1 page, 3 copies, and uses paper."))
            self.assertEqual(p.question(self.d, "print_text", "x\n" * 60), "This prints 2 pages, 3 copies, and uses paper.")
            self.assertEqual(e.docs, [])                                                     # choosing prints nothing
            r = await self.order("print_test")
            self.assertEqual(r, {"ok": True, "say": "Printed.", "pages": 1, "copies": 3})
            fmt, doc, job, pages = e.docs[0]
            self.assertEqual((fmt, pages, job), ("application/pdf", 1, {"copies": 3, "sides": "two-sided-long-edge", "media": "iso_a4_210x297mm"}))
            self.assertIn(b"multi C300", doc)
            c = (await self.status())[1]
            self.assertEqual((c["copies"]["value"], c["sides"]["value"]), (1, "two-sided-long-edge"))

    async def test_text(self):
        self.port("LOOK", 0.05)                                                              # it goes on printing: BUCS need not watch long
        async with self.printer() as e:
            e.script = [(5, ["job-printing"], 4, ["none"])]
            r = await self.order("print_text", {"text": "Milk (2) \\ 50 \u20b9\nGr\u00fc\u00dfe\n" + "line\n" * 70, "color": "monochrome", "copies": 2, "paper": "iso_a3_297x420mm"})
            self.assertEqual((r["ok"], r["say"], r["pages"]), (True, "Printing.", 1 + (72 > int((1190.55 - 113.4) // 15))))
            _, doc, job, _ = e.docs[0]
            self.assertEqual(job, {"copies": 2, "print-color-mode": "monochrome", "media": "iso_a3_297x420mm"})
            self.assertIn(b"(Milk \\(2\\) \\\\ 50 Rs )", doc)
            self.assertIn("Grüße".encode("cp1252"), doc)
            for bad in ("", "  \n ", None, {"text": ""}):
                self.assertEqual((await self.order("print_text", bad))["error"], "Type some text first.")
            r = await self.order("print_text", "\u0c28\u0c2e\u0c38\u0c4d\u0c24\u0c47")          # Telugu needs a layout engine: said, not printed wrongly
            self.assertIn("as a PDF", r["error"])
            self.assertEqual(len(e.docs), 1)

    async def test_what_becomes_of_the_job(self):
        cases = [([(5, ["job-printing"], 4, ["none"]), (6, ["printer-stopped"], 5, ["media-empty-error"])], True, "waiting: out of paper."), ([(3, ["none"], 5, ["cover-open"])], True, "waiting: a cover is open."),
                 ([(4, ["account-info-needed"], 3, ["none"])], True, "waiting: it wants an account code or a sign-in."), ([(4, ["job-incoming"], 3, ["none"])], True, "but it is waiting. Look at its display."),
                 ([(4, ["job-incoming"], 3, ["none"]), (9, ["none"], 3, ["none"])], True, "Printed."), ([(3, ["none"], 4, ["none"])], True, "It waits for its turn."),
                 ([(8, ["aborted-by-system", "document-format-error"], 3, ["none"])], False, "did not print it: it could not read the file."), ([(7, ["job-canceled-at-device"], 3, ["none"])], False, "somebody stopped it at the printer."),
                 ([(9, ["job-completed-with-errors"], 3, ["none"])], True, "reported a fault")]
        for script, ok, text in cases:
            async with self.printer() as e:
                e.script = script
                with mock.patch.object(p, "LOOK", 0.05 if "its turn" in text or "but it is" in text else 5.0):
                    r = await self.order("print_test")
                self.assertEqual(r["ok"], ok, r)
                self.assertIn(text, r.get("say") or r["error"])
                self.assertNotIn("sure", r)
        for script in ([(9, ["queued-in-device"], 3, ["none"])], [(None,) * 4]):                 # nobody confirms it, so BUCS does not claim it
            async with self.printer() as e:
                e.script = script
                r = await self.order("print_test")
                self.assertEqual((r["ok"], r["sure"]), (True, False))

    async def test_refusals(self):
        for code, text in ((0x0506, "takes no jobs"), (0x0507, "busy"), (0x041E, "limit"), (0x040B, "settings"), (0x0403, "this user"), (0x7FFF, "Look at its display")):
            async with self.printer() as e:
                e.how[2] = code
                r = await self.order("print_test")
                self.assertFalse(r["ok"])
                self.assertIn(text, r["error"])
                self.assertEqual(e.ops.count(2), 1)

    async def test_ignored_setting_is_said(self):
        async with self.printer(attrs=office(media_supported=(K, ["iso_a4_210x297mm"]))) as e:
            e.script = list(DONE)
            r = await self.order("print_test", {"paper": "iso_a3_297x420mm"})
            self.assertEqual(r["say"], "Printed. It did not take this setting: the paper.")

    async def test_a_job_is_never_sent_twice(self):
        for how in (SILENT, CUT, GARBAGE, OTHER_ID, HTTP500):
            async with self.printer() as e:
                e.how[2] = how
                with mock.patch.object(p, "SEND", 0.4 if how == SILENT else 3.0):
                    r = await self.order("print_test")
                self.assertFalse(r["ok"], how)
                self.assertIn("Look at the printer before you print again", r["error"])
                self.assertEqual(e.ops.count(2), 1, how)
        async with self.printer() as e:                                                      # it said yes, then it fell silent
            e.how[9] = CUT
            self.assertEqual(await self.order("print_test"), {"ok": True, "sure": False, "say": "Sent. This device does not confirm it.", "pages": 1, "copies": 1})

    async def test_the_look_afterwards_ends_in_time(self):
        """devdrive.py breaks an order off after 45 seconds and says "did not answer". A job that the printer has must never end like that."""
        async with self.printer() as e:
            e.script = [(3, ["none"], 3, ["none"])]
            with mock.patch.multiple(p, ALL=1.5, LAST=0.2):
                t = time.monotonic()
                r = await self.order("print_test")
            self.assertEqual((r["ok"], len(e.docs)), (True, 1))
            self.assertLess(time.monotonic() - t, 3.5)

    async def test_raster_too_large_for_the_memory(self):
        a = office(document_format_supported=(M, ["image/pwg-raster"]), pwg_raster_document_resolution_supported=(Z, [(300, 300, 3)]), pwg_raster_document_type_supported=(K, ["sgray_8"]))
        async with self.printer(attrs=a) as e:
            with mock.patch.object(p, "MAX_DOTS", 20_000_000):                               # A4 at 300 dots per inch: 8.7 million
                self.assertIn("at most 2 pages", (await self.order("print_text", "a\fb\fc"))["error"])
            self.assertEqual(e.docs, [])

    async def test_jpeg_only(self):
        async with self.printer(attrs=office(document_format_supported=(M, ["image/jpeg"]))) as e:
            e.script = list(DONE)
            r = await self.order("print_text", "one\ftwo\fthree")
            self.assertEqual((r["ok"], r["pages"], [x[0] for x in e.docs]), (True, 3, ["image/jpeg"] * 3))      # a JPEG has one page
            im = Image.open(io.BytesIO(e.docs[0][1]))
            self.assertEqual((im.size, im.mode, e.docs[0][2]["print-scaling"]), ((1654, 2339), "L", "fit"))
            self.assertLess(im.getextrema()[0], 60)                                          # there is ink on it
            r = await self.order("print_text", "\f".join("123456789abc"))
            self.assertIn("at most 10 pages", r["error"])
            r = await self.order("print_file", {"data": b"%PDF-1.4 x", "name": "a.pdf"})
            self.assertEqual(r["error"], "This printer does not take PDF files. It takes pictures, so a page saved as a JPEG works.")
            self.assertEqual(len(e.docs), 3)
            with mock.patch.object(p, "ALL", 0.5):                                           # no time left: said, and nothing half done in secret
                self.assertIn("smaller parts", (await self.order("print_test"))["error"])
            self.assertEqual(len(e.docs), 3)

    async def test_raster_only(self):
        a = office(document_format_supported=(M, ["image/pwg-raster"]), pwg_raster_document_resolution_supported=(Z, [(600, 600, 3), (150, 150, 3)]), pwg_raster_document_type_supported=(K, ["sgray_8", "srgb_8"]), pwg_raster_document_sheet_back=(K, ["rotated"]))
        async with self.printer(attrs=a) as e:
            e.script = list(DONE)
            r = await self.order("print_text", {"text": "front\fback", "sides": "two-sided-long-edge", "color": "monochrome"})
            self.assertEqual((r["ok"], len(e.docs), e.docs[0][0]), (True, 1, "image/pwg-raster"))
            (h1, front), (h2, back) = e.docs[0][3]
            self.assertEqual((struct.unpack(">ii", h1[456:464]), struct.unpack(">ii", h2[456:464]), h1[275], h1[371], h1[455], front.size), ((1, 1), (-1, -1), 1, 0, 2, (1240, 1754)))
            ink = lambda im: im.point(lambda x: 255 * (x < 128)).getbbox()      # noqa: E731
            self.assertLess(ink(front)[1], 300)
            self.assertGreater(ink(back)[1], 1400)                                           # this printer wants the back turned
            self.assertTrue((await self.order("print_test"))["ok"])
            self.assertEqual(e.docs[1][3][0][1].mode, "RGB")


class Files(Base):
    PDF = b"%PDF-1.4\n% bucs-made-elsewhere\n1 0 obj<</Type/Pages/Count 2>>endobj 2 0 obj<</Type /Page>>endobj 3 0 obj<</Type/Page>>endobj"

    @staticmethod
    def picture(kind="PNG", size=(60, 30), mode="RGB", **kw):
        b = io.BytesIO()
        Image.new(mode, size, {"RGB": (200, 30, 30), "RGBA": (0, 0, 0, 0), "CMYK": (0, 200, 0, 0)}[mode]).save(b, kind, **kw)
        return b.getvalue()

    async def test_pdf_goes_as_it_is(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "Offer \u00e9.pdf"
            f.write_bytes(self.PDF)
            async with self.printer() as e:
                e.script = list(DONE)
                await self.status()
                self.assertEqual(p.question(self.d, "print_file", {"path": str(f), "copies": 2}), "This prints 2 pages, 2 copies, and uses paper.")
                for v in ({"path": str(f)}, {"data": "data:application/pdf;base64," + base64.b64encode(self.PDF).decode(), "mime": "application/pdf", "name": "Offer \u00e9.pdf"}):
                    r = await self.order("print_file", v)
                    self.assertEqual((r["ok"], r["pages"]), (True, 2))
                    self.assertEqual((e.docs[-1][1], e.docs[-1][2], e.jobs[e.last]["job-name"][1]), (self.PDF, {}, ["BUCS: Offer \u00e9.pdf"]))
                self.assertIn("does not find", (await self.order("print_file", {"path": str(Path(t) / "no.pdf")}))["error"])

    async def test_pictures(self):
        async with self.printer() as e:
            e.script = list(DONE)
            simple = self.picture("JPEG")
            for data, same in ((simple, True), (self.picture("JPEG", progressive=True), False), (self.picture("JPEG", mode="CMYK"), False), (self.picture(), False), (self.picture(mode="RGBA"), False), (self.picture("GIF"), False)):
                r = await self.order("print_file", {"data": data, "name": "x"})
                self.assertTrue(r["ok"], r)
                fmt, doc, job, _ = e.docs[-1]
                im = Image.open(io.BytesIO(doc))
                self.assertEqual((fmt, doc == data, im.mode, bool(im.info.get("progressive")), job["print-scaling"]), ("image/jpeg", same, "RGB", False, "fit"))
            self.assertEqual(Image.open(io.BytesIO(e.docs[4][1])).getpixel((5, 5)), (255, 255, 255))      # see-through becomes white paper, not black
        p._known.clear()
        async with self.printer(attrs=office(document_format_supported=(M, ["application/pdf"]))) as e:
            e.script = list(DONE)
            b = io.BytesIO()
            Image.new("L", (90, 40)).save(b, "TIFF", save_all=True, append_images=[Image.new("L", (90, 40))])
            self.assertEqual((await self.order("print_file", {"data": b.getvalue(), "name": "fax.tif"}))["pages"], 2)
            self.assertEqual((e.docs[0][0], e.docs[0][3]), ("application/pdf", 2))
        p._known.clear()
        async with self.printer(attrs=office(document_format_supported=(M, ["application/pdf", "image/tiff"]))) as e:      # it takes TIFF itself: the number of pages is still told
            e.script = list(DONE)
            r = await self.order("print_file", {"data": b.getvalue(), "name": "fax.tif"})
            self.assertEqual((e.docs[0][0], e.docs[0][1], r["pages"]), ("image/tiff", b.getvalue(), 2))

    async def test_text_file(self):
        async with self.printer() as e:
            e.script = list(DONE)
            r = await self.order("print_file", {"data": "\ufeffHello caf\u00e9".encode(), "name": "note.txt"})
            self.assertTrue(r["ok"])
            self.assertIn("(Hello caf\u00e9)".encode("cp1252"), e.docs[0][1])

    async def test_what_can_not_be_printed(self):
        async with self.printer() as e:
            for v, text in (({"data": b"PK\3\4\0\0", "name": "a.docx"}, "Save this file as a PDF"), ({"data": b"KEY=1", "name": ".env"}, "Save this file as a PDF"), ({"data": b"\x7fELF", "name": "a.txt\0"}, "PDF"), (None, "Choose a file"), ({}, "Choose a file"),
                            ({"data": "@@@", "name": "a.pdf"}, "not arrive complete"), ({"data": b"\x89PNG\r\n\x1a\nbroken", "name": "a.png"}, "can't read this picture"), ({"data": b"%!PS-Adobe", "name": "a.ps"}, "does not take PostScript")):
                r = await self.order("print_file", v)
                self.assertFalse(r["ok"])
                self.assertIn(text, r["error"])
            with mock.patch.object(p, "MAX_FILE", 10):
                self.assertIn("too large", (await self.order("print_file", {"data": self.PDF}))["error"])
            e.attrs["pdf-k-octets-supported"] = (R, [(0, 1)])
            self.assertIn("too large for this printer", (await self.order("print_file", {"data": self.PDF + b" " * 2000}))["error"])
            for n in (0, 21, "x", True, 1.5):
                self.assertIn("1 to 20", (await self.order("print_test", {"copies": n}))["error"])
            self.assertNotIn(2, e.ops)


class Jobs(Base):
    async def test_stops_only_its_own(self):
        self.port("LOOK", 0.05)
        async with self.printer() as e:
            other = e.job("Report", "ravi")
            e.script = [(5, ["job-printing"], 4, ["none"])]
            await self.order("print_text", "hello")
            e.script, own = [], e.last
            c = (await self.status())[1]
            self.assertEqual((c["cancel"]["type"], c["cancel"]["value"], c["cancel"]["label"]), ("button", own, "Stop BUCS's job: text"))
            r = await self.order("cancel", other)
            self.assertIn("not from BUCS", r["error"])
            self.assertEqual(await self.order("cancel", c["cancel"]["value"]), {"ok": True, "say": "Stopped."})
            self.assertEqual((e.jobs[own]["job-state"][1], e.jobs[other]["job-state"][1]), ([7], [5]))
            self.assertNotIn("cancel", (await self.status())[1])
            self.assertIn("no print job", (await self.order("cancel"))["error"])

    async def test_after_a_restart_and_with_reused_numbers(self):
        async with self.printer() as e:
            e.job("BUCS: test page", "BUCS")
            e.job("BUCS: test page", "ravi")
            e.job("BUCS: text", "BUCS", 3)
            c = (await self.status())[1]
            self.assertEqual(c["cancel"]["options"], [[41, "test page"], [43, "text"], ["all", "All of them"]])
            p._mem(self.d)["jobs"][42] = "BUCS: old thing"
            self.assertTrue((await self.order("cancel", "all"))["ok"])
            self.assertEqual([j["job-state"][1][0] for j in e.jobs.values()], [7, 5, 7])

    async def test_printer_that_hides_names_or_does_not_stop(self):
        self.port("LOOK", 0.05)
        async with self.printer() as e:
            e.reveal, e.script = False, [(5, ["job-printing"], 4, ["none"])]
            e.job("Report", "ravi")
            await self.order("print_test")
            self.assertEqual([j["id"] for j in (await self.status())[0]["state"]["own_jobs"]], [42])
            e.script = [(5, ["processing-to-stop-point"], 4, ["none"])]
            self.assertEqual((await self.order("cancel"))["sure"], False)
            e.jobs[42]["job-state"], e.script = (E, [5]), [(9, ["none"], 3, ["none"])]
            self.assertIn("finished before", (await self.order("cancel"))["error"])
            e.jobs[42]["job-state"], e.how[8] = (E, [5]), 0x0404
            self.assertIn("already finished", (await self.order("cancel"))["error"])

    async def test_many_jobs_are_all_stopped_before_bucs_starts_to_wait(self):
        self.port("LOOK", 0.4)
        async with self.printer() as e:
            for _ in range(8):
                e.job("BUCS: text", "BUCS")
            e.script = [(5, ["processing-to-stop-point"], 4, ["none"])]
            t = time.monotonic()
            r = await self.order("cancel", "all")
            self.assertEqual((r["ok"], r["sure"], e.ops.count(8)), (True, False, 8))
            self.assertLess(time.monotonic() - t, 2.0)                                       # one wait for all, not one for each: devdrive.py gives up after 45 seconds

    async def test_identify(self):
        async with self.printer() as e:
            self.assertEqual((await self.order("identify"))["say"], "The printer took the order. Look for the one that blinks and beeps.")
            self.assertEqual(e.got, [["flash", "sound"]])
            e.how[0x3C] = 0x0507
            self.assertIn("busy", (await self.order("identify"))["error"])


class SignIn(Base):
    async def test_words_without_and_with_a_wrong_password(self):
        async with self.printer(auth="basic") as e:
            s = await p.status(self.d, self.net)
            self.assertEqual((s["online"], s["auth"], s["detail"], s["controls"]), (True, False, "The printer wants a sign-in. Add a user name and password under EDIT.", []))
            self.assertEqual((await p.find("127.0.0.1", self.net))["sure"], 2)
            self.d.update(user="asha", password="wrong-word")
            r = await self.order("print_test")
            self.assertEqual(r["error"], "The printer did not accept this user name or password. Correct it under EDIT.")
            self.assertEqual(e.docs, [])

    async def test_basic_and_digest(self):
        for way in ("basic", "digest"):
            async with self.printer(auth=way) as e:
                e.script = list(DONE)
                self.d.update(user="asha", password="s3cret-word")
                s, c = await self.status()
                self.assertIn("print_test", c)
                r = await self.order("print_test")
                self.assertTrue(r["ok"], r)
                self.assertEqual(len(e.docs), 1)
                self.assertNotIn("s3cret-word", json.dumps([s, r]) + repr(p._known))
                self.assertTrue(e.anonymous)
            p._known.clear()

    async def test_two_ways_to_sign_in_named_in_one_line(self):
        async with self.printer(auth="both in one line") as e:
            e.script = list(DONE)
            self.d.update(user="asha", password="s3cret-word")
            self.assertTrue((await self.order("print_test"))["ok"])

    async def test_sign_in_asked_by_ipp_itself(self):
        async with self.printer() as e:
            e.how[2] = 0x0402
            self.assertIn("wants a sign-in", (await self.order("print_test"))["error"])


class Way(Base):
    async def test_other_paths(self):
        async with self.printer(paths=("/ipp",)) as e:
            f = await p.find("127.0.0.1", self.net)
            self.assertEqual(f, {"kind": "printer", "name": "Office printer", "model": "NORTHWIND multi C300", "port": e.port, "path": "/ipp", "sure": 3})
            self.d.update(port=e.port, path="/ipp")
            self.assertTrue((await self.status())[0]["online"])
        p._known.clear()
        self.d = {"kind": "printer", "host": "127.0.0.1"}
        async with self.printer(paths=("/queues/1",), anywhere=True) as e:                    # answers everywhere, prints only at the address it names
            e.script = list(DONE)
            self.assertTrue((await self.order("print_test"))["ok"])

    async def test_old_version_and_new_address(self):
        async with self.printer(versions=((1, 1),)) as e:
            e.script = list(DONE)
            self.assertTrue((await self.order("print_test"))["ok"])
        async with self.printer(versions=((1, 1),), old=0x0400) as e:                        # CUPS backend/ipp.c: some old printers say "bad request" to version 2.0
            e.script = list(DONE)
            self.assertTrue((await self.order("print_test"))["ok"])
            self.assertEqual(len(e.docs), 1)
        async with self.printer(fresh=False) as e:                                           # the remembered way is gone: BUCS looks again
            self.assertTrue((await self.status())[0]["online"])

    async def test_a_forbidden_path_is_not_the_whole_printer(self):
        async with self.printer(paths=("/ipp",), closed_paths=("/ipp/print",)) as e:
            e.script = list(DONE)
            self.assertTrue((await self.order("print_test"))["ok"])
        async with self.printer(paths=(), closed_paths=p.PATHS):
            s, _ = await self.status()
            self.assertIn("does not allow this PC", s["detail"])

    async def test_tls_with_its_own_certificate(self):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        key, who = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "printer")])
        now = datetime.datetime(2026, 1, 1)
        cert = x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key()).serial_number(1).not_valid_before(now).not_valid_after(now + datetime.timedelta(9999)).sign(key, hashes.SHA256())
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "c.pem"
            f.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(f)
        self.d.update(user="asha", password="s3cret-word")
        async with self.printer(tls=ctx, auth="basic") as e:
            e.script = list(DONE)
            s, _ = await self.status()
            self.assertTrue(s["state"]["secure"])
            self.assertTrue((await self.order("print_test"))["ok"])

    async def test_a_web_page_is_no_printer(self):
        async with self.printer(at="WEB", paths=()):                                         # like many office printers: HTTP 301 for every visitor
            self.assertIsNone(await p.find("127.0.0.1", self.net))
            s, c = await self.status()
            self.assertEqual((s["online"], list(c), c["page"]["href"]), (True, ["page"], "http://127.0.0.1/"))
            self.assertIn("switch on IPP", s["detail"])
            self.assertEqual((await self.order("page"))["href"], "http://127.0.0.1/")
            self.assertFalse((await self.order("print_test"))["ok"])

    async def test_port_9100_is_never_written_to(self):
        got = []
        async def raw(r, w):
            got.append(await r.read())
            w.close()
        srv = await asyncio.start_server(raw, "127.0.0.1", 0)
        self.port("RAW", srv.sockets[0].getsockname()[1])
        try:
            f, (s, c) = await p.find("127.0.0.1", self.net), await self.status()
            self.assertEqual((f["sure"], f["note"], s["detail"], c), (0, "This looks like a printer, but it does not offer IPP: switch on IPP in its network settings", p.NO_IPP + ".", {}))
            await asyncio.sleep(0.05)
            self.assertEqual(set(got), {b""})
        finally:
            srv.close()

    async def test_page_only_at_the_printer(self):
        for uri, href in (("http://127.0.0.1:8080/web/", "http://127.0.0.1:8080/web/"), ("http://evil.example/", "http://127.0.0.1/"), ("javascript:alert(1)", None), ("http://127.0.0.1@evil.example/", "http://127.0.0.1/")):
            async with self.printer(attrs=office(printer_more_info=(U, [uri]))):
                c = (await self.status())[1]
                self.assertEqual(c.get("page", {}).get("href"), href)

    async def test_off_silent_and_nonsense(self):
        s = await p.status(self.d, self.net)
        self.assertEqual((s["online"], s["controls"]), (False, []))
        self.assertIsNone(await p.find("127.0.0.1", self.net))
        for how in (SILENT, CUT, GARBAGE, OTHER_ID, HTTP500, 0x0500):
            async with self.printer() as e:
                e.how[0x0B] = how
                with mock.patch.object(p, "ASK", 0.3 if how == SILENT else 3.0):
                    s, r = await devdrive.status(self.d, self.net), await self.order("print_test")
                self.assertFalse(r["ok"])
                self.assertNotIn("print_test", [c["key"] for c in s["controls"]])
                self.assertNotRegex(s["detail"] + r["error"], r"Error|Traceback|\(s\)|\u2014")
        async with self.printer() as e:                                                      # jobs can't be listed: the rest still works
            e.how[0x0A] = GARBAGE
            s, c = await self.status()
            self.assertIn("print_test", c)

    async def test_address_outside_the_own_network(self):
        self.d["host"] = "8.8.8.8"
        self.assertFalse((await self.order("print_test"))["ok"])
        self.assertEqual((await devdrive.status(self.d, self.net))["controls"], [])


if __name__ == "__main__":
    unittest.main()
