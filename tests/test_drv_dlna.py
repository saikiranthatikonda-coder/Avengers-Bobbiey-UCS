"""drv_dlna.py against a renderer written from the UPnP documents (Device Architecture 1.1, AVTransport:1, RenderingControl:1), on 127.0.0.1 with free ports.

The emulator is strict on purpose: it refuses a wrong Content-Type, SOAPACTION, namespace, argument order or instance, drops a search without MAN or MX (as libupnp does), keeps the state machine of
AVTransport:1 (error 701), and really fetches what it is told to show. It proves how we read the documents, not how a real television behaves."""

import asyncio
import contextlib
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import devdrive  # noqa: E402
import drv_dlna  # noqa: E402

ME = "127.0.0.1"
A, R, C = (f"urn:schemas-upnp-org:service:{x}:1" for x in ("AVTransport", "RenderingControl", "ConnectionManager"))
SOAP = "{http://schemas.xmlsoap.org/soap/envelope/}"
DIDL, DC, UP = "{urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/}", "{http://purl.org/dc/elements/1.1/}", "{urn:schemas-upnp-org:metadata-1-0/upnp/}"
IN = {"InstanceID": "ui4"}
ACTIONS = {
    "a": {"SetAVTransportURI": ["InstanceID", "CurrentURI", "CurrentURIMetaData"], "GetMediaInfo": ["InstanceID"], "GetTransportInfo": ["InstanceID"], "GetPositionInfo": ["InstanceID"], "GetTransportSettings": ["InstanceID"],
          "Stop": ["InstanceID"], "Play": ["InstanceID", "Speed"], "Pause": ["InstanceID"], "Seek": ["InstanceID", "Unit", "Target"], "Next": ["InstanceID"], "Previous": ["InstanceID"],
          "SetPlayMode": ["InstanceID", "NewPlayMode"], "GetCurrentTransportActions": ["InstanceID"]},
    "r": {"GetVolume": ["InstanceID", "Channel"], "SetVolume": ["InstanceID", "Channel", "DesiredVolume"], "GetMute": ["InstanceID", "Channel"], "SetMute": ["InstanceID", "Channel", "DesiredMute"],
          "GetBrightness": ["InstanceID"], "SetBrightness": ["InstanceID", "DesiredBrightness"]},
    "c": {"GetProtocolInfo": []}}
TYPES = {"a": A, "r": R, "c": C}


class No(Exception):
    pass


class Screen:
    """One renderer. Its quirks are attributes, set by a test."""
    quiet = False

    def __init__(self, **quirks):
        self.actions = {k: dict(v) for k, v in ACTIONS.items()}
        self.vol, self.mute, self.bright, self.range, self.mode, self.modes = 20, False, 50, (0, 100, 1), "NORMAL", ["NORMAL", "REPEAT_ALL"]
        self.state, self.uri, self.meta, self.pos, self.track, self.dur = "NO_MEDIA_PRESENT", "", "", 0, 1, 190
        self.sink = "http-get:*:image/jpeg:DLNA.ORG_PN=JPEG_LRG,http-get:*:image/png:*,http-get:*:video/mp4:*,http-get:*:audio/mpeg:*"
        self.list_actions, self.seek_modes, self.path, self.base, self.ctl = True, ["TRACK_NR", "REL_TIME"], "/dmr", "", "/upnp/control/"
        self.name, self.kind, self.raw, self.fault, self.faults, self.say, self.odd = "Lobby &amp; Hall", "MediaRenderer", {}, {}, [], {}, set()
        self.log, self.faulty, self.got, self.fetched, self.searches, self.scpd_ok, self.status = [], [], None, [], [], True, "OK"
        self.fetch, self.mute_ssdp, self.location, self.load, self.port, self.sport, self.tasks = True, False, None, 0, 0, 0, set()
        self.__dict__.update(quirks)

    async def __aenter__(self):
        self.srv = await asyncio.start_server(self.http, ME, 0)
        self.port = self.srv.sockets[0].getsockname()[1]
        me = self

        class Search(asyncio.DatagramProtocol):
            def connection_made(self, t):
                self.t = t

            def datagram_received(self, data, who):
                me.search(self.t, data, who)
        Screen.quiet = self.mute_ssdp or isinstance(self.location, list) or self.kind != "MediaRenderer"
        self.udp, _ = await asyncio.get_running_loop().create_datagram_endpoint(Search, local_addr=(ME, 0))
        self.sport = self.udp.get_extra_info("sockname")[1]
        return self

    async def __aexit__(self, *_):
        self.udp.close()
        self.srv.close()
        for t in list(self.tasks):
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    # ── discovery (UDA 1.3) ──
    def search(self, t, data, who):
        first, *lines = data.decode().split("\r\n")
        h = {k.strip().upper(): v.strip() for k, _, v in (x.partition(":") for x in lines if x)}
        ok = first == "M-SEARCH * HTTP/1.1" and data.endswith(b"\r\n\r\n") and h.get("HOST") == f"{ME}:{self.sport}" and h.get("MAN") == '"ssdp:discover"' and h.get("MX", "").isdigit()
        self.searches.append(ok)
        st = h.get("ST", "")
        if not ok or self.mute_ssdp or st not in ("ssdp:all", "upnp:rootdevice", f"urn:schemas-upnp-org:device:{self.kind}:1"):
            return
        for loc in [self.location] if isinstance(self.location, str) else self.location or [f"http://{ME}:{self.port}{self.path}"]:
            t.sendto(f"HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=1800\r\nEXT:\r\nLOCATION: {loc}\r\nSERVER: x/1 UPnP/1.0 y/1\r\nST: {st}\r\nUSN: uuid:1::{st}\r\n\r\n".encode(), who)

    # ── description (UDA 2) ──
    def description(self):
        svc = "".join(f"<service><serviceType>{TYPES[k]}</serviceType><serviceId>urn:upnp-org:serviceId:{k}</serviceId><controlURL>{self.ctl}{k}</controlURL><eventSubURL>/e/{k}</eventSubURL><SCPDURL>/scpd/{k}.xml</SCPDURL></service>" for k in self.actions)
        dev = f"<device><deviceType>urn:schemas-upnp-org:device:{self.kind}:1</deviceType><friendlyName>{self.name}</friendlyName><manufacturer>Acme</manufacturer><modelName>LFD 55</modelName><UDN>uuid:1</UDN><serviceList>{svc}</serviceList></device>"
        if "embedded" in self.odd:
            dev = f"<device><deviceType>urn:schemas-upnp-org:device:Basic:1</deviceType><friendlyName>Box</friendlyName><deviceList>{dev}</deviceList></device>"
        return f'<?xml version="1.0"?><root xmlns="urn:schemas-upnp-org:device-1-0"><specVersion><major>1</major><minor>0</minor></specVersion>{self.base}{dev}</root>'

    def scpd(self, k):
        acts = "".join(f"<action><name>{n}</name><argumentList>{''.join(f'<argument><name>{a}</name><direction>in</direction><relatedStateVariable>x</relatedStateVariable></argument>' for a in args)}<argument><name>Out</name><direction>out</direction></argument></argumentList></action>"
                       for n, args in self.actions[k].items())
        rng = "<allowedValueRange><minimum>{}</minimum><maximum>{}</maximum><step>{}</step></allowedValueRange>".format(*self.range) if self.range else ""
        lists = {"A_ARG_TYPE_SeekMode": self.seek_modes, "CurrentPlayMode": self.modes}
        var = f"<stateVariable><name>Volume</name><dataType>ui2</dataType>{rng}</stateVariable>" if k == "r" else "".join(
            f"<stateVariable><name>{n}</name><allowedValueList>{''.join(f'<allowedValue>{x}</allowedValue>' for x in v)}</allowedValueList></stateVariable>" for n, v in lists.items() if v is not None)
        return f'<scpd xmlns="urn:schemas-upnp-org:service-1-0"><actionList>{acts}</actionList><serviceStateTable>{var}</serviceStateTable></scpd>'

    # ── one HTTP exchange ──
    async def http(self, r, w):
        t = asyncio.current_task()
        self.tasks.add(t)
        try:
            head = (await r.readuntil(b"\r\n\r\n")).decode("latin-1")
            first, *lines = head.split("\r\n")
            method, path, version = first.split(" ")
            h = {k.strip().lower(): v.strip() for k, _, v in (x.partition(":") for x in lines if x)}
            assert version == "HTTP/1.1" and h["host"] == f"{ME}:{self.port}", head
            body = await r.readexactly(int(h.get("content-length", 0)))
            code, out = 400, ""                          # a real screen said 400 to every path it does not know
            if method == "GET" and path in self.raw:
                out, code = self.raw[path], 200
            elif method == "GET" and path == self.path:
                code, out = 200, self.description()
            elif method == "GET" and (m := re.fullmatch(r"/scpd/(\w)\.xml", path)) and self.scpd_ok:
                code, out = 200, self.scpd(m[1])
            elif method == "POST" and path.startswith("/upnp/control/"):
                code, out = await self.control(path[14:], h, body)
            if out is None:                              # cut the line
                w.transport.abort()
                return
            out = out.encode() if isinstance(out, str) else out
            w.write(f'HTTP/1.1 {code} X\r\nContent-Type: text/xml; charset="utf-8"\r\nContent-Length: {len(out)}\r\nConnection: close\r\n\r\n'.encode() + out)
            await w.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        except AssertionError as e:
            self.faulty.append(str(e))
        finally:
            self.tasks.discard(t)
            with contextlib.suppress(Exception):
                w.close()

    # ── control (UDA 3.2.1) ──
    async def control(self, k, h, body):
        if h.get("content-type") != 'text/xml; charset="utf-8"':
            return 415, ""
        name = "?"
        try:
            x = ET.fromstring(body)
            m = re.fullmatch(r'"(urn:[^#"]+)#(\w+)"', h.get("soapaction", ""))
            assert "accept-language" not in h, "ACCEPT-LANGUAGE"
            assert m and m[1] == TYPES[k], f"SOAPACTION {h.get('soapaction')}"
            assert x.tag == SOAP + "Envelope" and x.get(SOAP + "encodingStyle") == "http://schemas.xmlsoap.org/soap/encoding/", "envelope"
            assert len(x) == 1 and x[0].tag == SOAP + "Body" and len(x[0]) == 1 and x[0][0].tag == "{%s}%s" % (m[1], m[2]), "body"
            name, args = m[2], x[0][0]
            self.log.append(name)
            if name not in self.actions[k]:
                self.faulty.append(f"asked for {name}, which is not in the list")
                raise No(401)
            if [e.tag for e in args] != self.actions[k][name]:
                raise No(402)
            args = {e.tag: e.text or "" for e in args}
            if args.get("InstanceID", "0") != "0":
                raise No(718 if k == "a" else 702)
            assert args.get("Channel", "Master") == "Master"
            if name in self.fault:
                f = self.fault[name]
                f = f.pop(0) if isinstance(f, list) else f
                if f:
                    raise No(f)
            say = self.say.get(name)
            if say == "hang":
                await asyncio.sleep(30)
            if say == "cut":
                return 200, None
            if say is not None:
                return say if isinstance(say, tuple) else (200, say)
            out = await getattr(self, name)(args) or {}
        except No as e:
            return 500, ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><s:Fault><faultcode>s:Client</faultcode><faultstring>UPnPError</faultstring><detail>'
                         f'<UPnPError xmlns="urn:schemas-upnp-org:control-1-0"><errorCode>{e}</errorCode><errorDescription>no</errorDescription></UPnPError></detail></s:Fault></s:Body></s:Envelope>')
        except (AssertionError, ET.ParseError) as e:
            self.faulty.append(f"{name}: {e}")
            return 400, ""
        inner = "".join(f"<{n}>{drv_dlna.escape(str(v))}</{n}>" for n, v in out.items())
        return 200, f'<?xml version="1.0"?><SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/"><SOAP-ENV:Body><m:{name}Response xmlns:m="{TYPES[k]}">{inner}</m:{name}Response></SOAP-ENV:Body></SOAP-ENV:Envelope>\n\0'

    # ── AVTransport:1 ──
    def may(self):
        return {"NO_MEDIA_PRESENT": "", "STOPPED": "Play,Seek,Next,Previous", "PLAYING": "Pause,Stop,Seek,Next,Previous,X_DLNA_SeekTime", "PAUSED_PLAYBACK": "Play,Stop", "TRANSITIONING": "Stop"}[self.state]

    def need(self, a):
        if a not in self.may().split(","):
            raise No(701)

    async def SetAVTransportURI(self, a):
        if self.state == "PLAYING" and "stop first" in self.odd:
            raise No(705)
        if a["CurrentURIMetaData"]:
            if "no metadata" in self.odd:
                raise No(402)
            i = ET.fromstring(a["CurrentURIMetaData"])
            assert i.tag == DIDL + "DIDL-Lite" and len(i) == 1 and i[0].tag == DIDL + "item", "DIDL"
            i = i[0]
            assert (i.get("id"), i.get("parentID"), i.get("restricted")) == ("0", "-1", "false") and i.findtext(DC + "title"), "item"
            res = i.find(DIDL + "res")
            proto = res.get("protocolInfo").split(":")
            assert res.text == a["CurrentURI"] and proto[:2] == ["http-get", "*"] and len(proto) == 4, "res"
            assert i.findtext(UP + "class").startswith(f"object.item.{proto[2].split('/')[0]}Item"), "class"
            self.got = {"mime": proto[2], "title": i.findtext(DC + "title"), "size": res.get("size"), "features": proto[3]}
        else:
            self.got = {}
        if "ignores" in self.odd:
            return
        self.uri, self.meta, self.pos = a["CurrentURI"], a["CurrentURIMetaData"], 0
        if self.state == "PLAYING" or "starts itself" in self.odd:      # AVT 2.4.1.3: it goes on with the new one, maybe over TRANSITIONING
            self.go()
        elif self.state == "NO_MEDIA_PRESENT":
            self.state = "STOPPED"

    async def Play(self, a):
        assert a["Speed"] == "1", "Speed"
        self.need("Play")
        self.go()

    def go(self):
        self.state = "TRANSITIONING"
        t = asyncio.ensure_future(self.run())
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def run(self):
        if self.load:
            await asyncio.sleep(self.load)
        if self.uri.startswith(f"http://{ME}") and self.fetch:
            async with httpx.AsyncClient(trust_env=False, verify=False) as c:
                r = await c.get(self.uri, headers={"Range": "bytes=0-", "getcontentFeatures.dlna.org": "1"})
            self.fetched.append((r.status_code, r.headers.get("content-type"), r.content, r.headers.get("contentfeatures.dlna.org")))
        if self.status != "OK" or not self.fetch or "never plays" in self.odd:
            self.state = "STOPPED"
        elif "loads for ever" not in self.odd:
            self.state = "PLAYING"

    async def Pause(self, a):
        self.need("Pause")
        self.state = "PAUSED_PLAYBACK"

    async def Stop(self, a):
        if self.state == "NO_MEDIA_PRESENT":
            raise No(701)
        if "never stops" not in self.odd:
            self.state = "STOPPED"

    async def Next(self, a):
        self.need("Next")
        self.track += 1

    async def Previous(self, a):
        self.need("Previous")
        if self.track > 1:
            self.track -= 1

    async def Seek(self, a):
        self.need("Seek")
        if a["Unit"] not in self.seek_modes:
            raise No(710)
        m = re.fullmatch(r"(\d\d):([0-5]\d):([0-5]\d)", a["Target"])
        assert m, a["Target"]
        n = int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])
        if n > self.dur:
            raise No(711)
        if "never seeks" not in self.odd:
            self.pos = n

    async def SetPlayMode(self, a):
        if a["NewPlayMode"] not in self.modes:
            raise No(712)
        self.mode = a["NewPlayMode"]

    async def GetTransportInfo(self, a):
        return {"CurrentTransportState": self.state, "CurrentTransportStatus": self.status, "CurrentSpeed": "1"}

    async def GetMediaInfo(self, a):
        return {"NrTracks": 1, "MediaDuration": "NOT_IMPLEMENTED", "CurrentURI": self.uri, "CurrentURIMetaData": self.meta}

    async def GetPositionInfo(self, a):
        def t(n):
            return f"{n // 3600:02d}:{n // 60 % 60:02d}:{n % 60:02d}.000" if n is not None else "NOT_IMPLEMENTED"
        on = self.state != "NO_MEDIA_PRESENT"
        return {"Track": self.track, "TrackDuration": t(self.dur) if on else "00:00:00", "TrackMetaData": self.meta or "NOT_IMPLEMENTED", "TrackURI": self.uri, "RelTime": t(self.pos), "AbsTime": "NOT_IMPLEMENTED", "RelCount": 2147483647, "AbsCount": 2147483647}

    async def GetTransportSettings(self, a):
        return {"PlayMode": self.mode, "RecQualityMode": "NOT_IMPLEMENTED"}

    async def GetCurrentTransportActions(self, a):
        return {"Actions": self.may() if self.list_actions else ""}

    # ── RenderingControl:1 and ConnectionManager:1 ──
    async def GetVolume(self, a):
        return {"CurrentVolume": self.vol}

    async def SetVolume(self, a):
        n = int(a["DesiredVolume"])
        if self.range and not self.range[0] <= n <= self.range[1]:
            raise No(601)
        if "fixed volume" not in self.odd:
            self.vol = n

    async def GetMute(self, a):
        return {"CurrentMute": int(self.mute)}

    async def SetMute(self, a):
        assert a["DesiredMute"] in "01"
        if "fixed volume" not in self.odd:
            self.mute = a["DesiredMute"] == "1"

    async def GetBrightness(self, a):
        return {"CurrentBrightness": self.bright}

    async def SetBrightness(self, a):
        self.bright = int(a["DesiredBrightness"])

    async def GetProtocolInfo(self, a):
        return {"Source": "", "Sink": self.sink}


FAST = {"SEARCH_S": 1.0, "PROBE_S": 2, "FETCH_S": 2, "READ_S": 2, "SEND_S": 3, "SETTLE_S": 0.15, "READY_S": 0.5, "START_S": 0.3, "POLL_S": 0.02, "KNOWN": ()}
JPG = b"\xff\xd8\xff\xe0" + b"picture" * 3000


class Case(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)      # unittest switches it on, and it makes every step slow
        drv_dlna._seen.clear()
        drv_dlna._missed.clear()
        self.net = devdrive.Net()
        p = mock.patch.multiple(drv_dlna, SSDP_PORT=9, **FAST)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(drv_dlna, "_search", self.no_real_port(drv_dlna._search))
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def no_real_port(real):
        def search(ip):
            if drv_dlna.SSDP_PORT == 9:
                return []
            with mock.patch.object(drv_dlna, "SEARCH_S", 0.05 if Screen.quiet else drv_dlna.SEARCH_S):      # nobody will answer: don't wait long
                return real(ip)
        return search

    async def asyncTearDown(self):
        await self.net.shelf.close()
        for _ in range(50):                              # a closed listener needs a moment to go
            left = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            if not left:
                break
            await asyncio.sleep(0.01)
        self.assertEqual(left, [], "a task was left behind")

    @contextlib.asynccontextmanager
    async def screen(self, clean=True, **quirks):
        async with Screen(**quirks) as s:
            with mock.patch.object(drv_dlna, "SSDP_PORT", s.sport):
                yield s
        if clean:
            self.assertEqual(s.faulty, [], "the emulator found our messages wrong")
            self.assertTrue(all(s.searches))

    def d(self, s, **more):
        return {"kind": "dlna", "name": "Lobby", "host": ME, "location": f"http://{ME}:{s.port}{s.path}", **more}

    def keys(self, st):
        return {c["key"]: c for c in st["controls"]}

    async def no(self, coro, bit):
        with self.assertRaises(devdrive.Trouble) as c:
            await coro
        self.assertIn(bit, str(c.exception))
        self.assertNotRegex(str(c.exception), r"—|\(s\)|Error|Exception|http://127")


class Finding(Case):
    async def test_search(self):
        async with self.screen() as s:
            for d in ({"host": ME}, {"host": ME, "port": s.port}, {"host": ME, "port": s.port, "location": "http://192.168.1.250:9197/dmr"}, {"host": ME, "location": f"http://{ME}:{s.port}/old"}):
                drv_dlna._seen.clear()
                st = await drv_dlna.status(d, self.net)
                self.assertTrue(st["online"], d)
                self.assertEqual((st["state"]["location"], st["state"]["name"], st["state"]["model"]), (f"http://{ME}:{s.port}/dmr", "Lobby & Hall", "Acme LFD 55"))
            self.assertTrue(s.searches)

    async def test_owner_case_only_a_port_that_says_400(self):
        """Samsung signage: the port is known, its root says 400, the search stays silent."""
        async with self.screen(mute_ssdp=True) as s:
            st = await drv_dlna.status({"host": ME, "port": s.port}, self.net)
            self.assertTrue(st["online"])
            self.assertIn("volume", self.keys(st))

    async def test_known_ports(self):
        async with self.screen(mute_ssdp=True, path="/smp_11_") as s:
            with mock.patch.object(drv_dlna, "KNOWN", tuple((s.port, x) for x in drv_dlna.SMP)):
                f = await drv_dlna.find(ME, self.net)
            self.assertEqual(f, {"kind": "dlna", "name": "Lobby & Hall", "model": "Acme LFD 55", "host": ME, "port": s.port, "location": f"http://{ME}:{s.port}/smp_11_", "sure": 0.5})
            self.assertEqual(s.log, [])                  # a look gives no orders

    async def test_answers_but_no_description(self):
        async with self.screen(mute_ssdp=True, path="/hidden") as s:
            d = {"host": ME, "port": s.port}
            st = await drv_dlna.status(d, self.net)
            self.assertEqual((st["online"], st["controls"]), (True, []))
            self.assertIn("media sharing", st["detail"])
            self.assertIsNone(await drv_dlna.find(ME, self.net))
            s.path = "/dmr"                              # switched on now: a press looks again at once, the list a little later
            self.assertEqual((await drv_dlna.status(d, self.net))["controls"], [])
            self.assertTrue((await drv_dlna.order(d, "volume", 5, self.net))["ok"])
            self.assertTrue((await drv_dlna.status(d, self.net))["controls"])

    async def test_nobody_there(self):
        with mock.patch.multiple(drv_dlna, PROBE_S=0.2, FETCH_S=0.2):
            async with Screen() as s:
                d = {"host": ME, "port": s.port, "kind": "dlna", "name": "Lobby"}
            st = await drv_dlna.status(d, self.net)
            self.assertEqual((st["online"], st["controls"]), (False, []))
            self.assertEqual(await drv_dlna.media_controls(d, self.net), [])
            await self.no(drv_dlna.order(d, "volume", 5, self.net), "does not answer")

    async def test_other_things_are_not_renderers(self):
        async with self.screen(kind="MediaServer", actions={"c": {"GetProtocolInfo": []}}) as s:
            self.assertIsNone(await drv_dlna.find(ME, self.net))
            self.assertEqual((await drv_dlna.status(self.d(s), self.net))["controls"], [])

    async def test_embedded_and_urlbase_and_bad_names(self):
        for q in ({"odd": {"embedded"}}, {"base": "<URLBase>http://127.0.0.1:{}/upnp/</URLBase>", "ctl": "control/"}, {"name": "Tom & Jerry's <!-- x -->TV"}, {"ctl": "http://127.0.0.1:{}/upnp/control/"}):
            drv_dlna._seen.clear()
            async with self.screen(**q) as s:
                s.base, s.ctl = s.base.format(s.port), s.ctl.format(s.port)
                self.assertIn("volume", self.keys(await drv_dlna.status(self.d(s), self.net)), q)

    async def test_never_led_to_another_machine(self):
        seen = []
        real = self.net.http
        async def spy(method, url, **k):
            seen.append(url)
            return await real(method, url, **k)
        self.net.http = spy
        for q in ({"ctl": "http://192.168.1.77/upnp/control/"}, {"ctl": "http://8.8.8.8/upnp/control/"}, {"base": "<URLBase>http://10.0.0.1/</URLBase>"}, {"location": ["http://192.168.1.77:80/dmr", "http://8.8.8.8/dmr", "https://127.0.0.1/dmr", "file:///etc/passwd", "http://127.0.0.1:99999/x", "http://[::1", ""]}):
            drv_dlna._seen.clear()
            drv_dlna._missed.clear()
            async with self.screen(**q) as s:
                await drv_dlna.status(self.d(s) if "location" not in q else {"host": ME}, self.net)
        self.assertTrue(seen)
        self.assertEqual([u for u in seen if not re.match(r"http://127\.0\.0\.1:\d+/", u)], [])
        await self.no(drv_dlna.order({"host": "8.8.8.8"}, "play", None, self.net), "own network")

    async def test_garbage_descriptions(self):
        bomb = '<!DOCTYPE x [<!ENTITY a "aaaa">]><root xmlns="urn:schemas-upnp-org:device-1-0"><device><serviceList/>&a;</device></root>'
        for raw in ("", "hello", "<root", bomb, "\0\1\2", "<html><serviceList></html>", "<a>" * 5000, '<?xml version="1.0" encoding="utf-99"?><root><serviceList/></root>', "<root><device><serviceList><service/></serviceList></device></root>"):
            drv_dlna._seen.clear()
            drv_dlna._missed.clear()
            async with self.screen(mute_ssdp=True, raw={"/dmr": raw}) as s:
                st = await drv_dlna.status(self.d(s), self.net)
                self.assertEqual((st["online"], st["controls"]), (True, []), raw[:30])

    async def test_description_is_remembered(self):
        async with self.screen() as s:
            d = self.d(s)
            await drv_dlna.status(d, self.net)
            s.path, s.scpd_ok = "/moved", False
            self.assertIn("volume", self.keys(await drv_dlna.status(d, self.net)))
            self.assertEqual(s.log.count("GetProtocolInfo"), 1)

    async def test_moved_to_another_port(self):
        """LG and others take a new port at every start. The old address is dead, the search finds the new one."""
        async with self.screen() as old:
            d = self.d(old)
            await drv_dlna.status(d, self.net)
        with mock.patch.multiple(drv_dlna, FETCH_S=0.3, READ_S=0.5):
            async with self.screen() as s:
                self.assertIs((await devdrive_status(d, self.net))["online"], False)
                s.log.clear()
            async with self.screen() as s:
                self.assertTrue((await drv_dlna.order(d, "volume", 7, self.net))["ok"])
                self.assertEqual(s.vol, 7)


async def devdrive_status(d, net):
    with mock.patch.dict(devdrive.DRIVERS, dlna=drv_dlna):
        return await devdrive.status(d, net)


async def devdrive_order(d, key, value, net):
    with mock.patch.dict(devdrive.DRIVERS, dlna=drv_dlna):
        return await devdrive.order(d, key, value, net)


class Showing(Case):
    """What the page draws: only what this device said."""

    async def test_controls_follow_the_state(self):
        async with self.screen() as s:
            want = {"NO_MEDIA_PRESENT": set(), "STOPPED": {"play", "seek", "next", "previous"}, "PLAYING": {"pause", "stop", "seek", "next", "previous"}, "PAUSED_PLAYBACK": {"play", "stop"}, "TRANSITIONING": {"stop"}}
            for state, keys in want.items():
                s.state = state
                st = await drv_dlna.status(self.d(s), self.net)
                self.assertEqual(set(self.keys(st)), keys | {"show", "volume", "mute", "brightness", "play_mode"}, state)
                for c in st["controls"]:
                    self.assertIn(c["type"], devdrive.TYPES)
                    self.assertNotIn("ask", c)
            c = self.keys(st)
            self.assertEqual({k: c["volume"][k] for k in ("type", "value", "min", "max", "step", "group")}, {"type": "slider", "value": 20, "min": 0, "max": 100, "step": 1, "group": "sound"})
            self.assertEqual((c["mute"]["type"], c["mute"]["value"], c["brightness"]["group"]), ("toggle", False, "picture"))
            self.assertEqual(c["play_mode"]["options"], [["NORMAL", "In order"], ["REPEAT_ALL", "Repeat all"]])
            self.assertEqual(c["show"]["accept"], "image/*,video/*,audio/*")

    async def test_no_list_of_current_actions(self):
        for q in ({"list_actions": False}, {"actions": {**{k: dict(v) for k, v in ACTIONS.items()}, "a": {k: v for k, v in ACTIONS["a"].items() if k not in ("GetCurrentTransportActions", "Next", "Previous", "Pause")}}}):
            drv_dlna._seen.clear()
            async with self.screen(state="PLAYING", **q) as s:
                got = set(self.keys(await drv_dlna.status(self.d(s), self.net)))
                self.assertEqual(got & {"play", "pause", "stop", "next", "previous"}, {"pause", "stop", "next", "previous"} if "list_actions" in q else {"stop"})

    async def test_speaker_with_sound_only(self):
        async with self.screen(actions={"r": {k: v for k, v in ACTIONS["r"].items() if "Vol" in k}}, range=(0, 30, 2), vol=6) as s:
            st = await drv_dlna.status(self.d(s), self.net)
            self.assertEqual(list(self.keys(st)), ["volume"])
            self.assertEqual((st["controls"][0]["max"], st["controls"][0]["step"]), (30, 2))
            self.assertTrue((await drv_dlna.order(self.d(s), "volume", 17, self.net))["ok"])
            self.assertIn(s.vol, (16, 18))
            for k in ("play", "mute", "show", "seek", "next", "play_mode", "brightness", "power", "../x", ""):
                await self.no(drv_dlna.order(self.d(s), k, 1, self.net), "did not say that it can")

    async def test_list_of_actions_missing(self):
        """AVTransport:1 names actions every device must have. For sound there are none, so no volume."""
        async with self.screen(scpd_ok=False, state="PLAYING") as s:
            st = await drv_dlna.status(self.d(s), self.net)
            self.assertEqual(set(self.keys(st)), {"stop", "next", "previous", "show"})
            s.scpd_ok = True
            with mock.patch.object(drv_dlna, "MISS_S", 0):
                self.assertIn("volume", self.keys(await drv_dlna.status(self.d(s), self.net)))

    async def test_no_answer_no_control(self):
        async with self.screen(state="PLAYING", fault={"GetVolume": 501, "GetMute": 401, "GetBrightness": 602, "GetPositionInfo": 501, "GetTransportSettings": 401}) as s:
            self.assertEqual(set(self.keys(await drv_dlna.status(self.d(s), self.net))), {"pause", "stop", "next", "previous", "show"})

    async def test_what_is_playing(self):
        meta = drv_dlna._didl("http://x/a.mp3", "audio/mpeg", "Night & <Day>", "*", 1).replace("<upnp:class>", "<dc:creator>Cole</dc:creator><upnp:artist>Ella</upnp:artist><upnp:class>")
        async with self.screen(state="PLAYING", meta=meta, pos=72, uri=f"http://{ME}/token-secret") as s:
            st = await drv_dlna.status(self.d(s), self.net)
            self.assertEqual(st["detail"], "Playing: Night & <Day> · Ella (1:12 of 3:10)")
            self.assertEqual((st["state"]["title"], st["state"]["position"], st["state"]["duration"]), ("Night & <Day>", 72, 190))
            self.assertNotIn("token-secret", repr(st))
            self.assertEqual((self.keys(st)["seek"]["value"], self.keys(st)["seek"]["max"]), (72, 190))
            s.state, s.meta, s.dur = "PAUSED_PLAYBACK", "<broken", None
            st = await drv_dlna.status(self.d(s), self.net)
            self.assertEqual(st["detail"], "Paused")
            s.state = "NO_MEDIA_PRESENT"
            self.assertIn("Nothing is playing", (await drv_dlna.status(self.d(s), self.net))["detail"])

    async def test_no_length_no_seek(self):
        async with self.screen(state="PLAYING", dur=None) as s:
            self.assertNotIn("seek", self.keys(await drv_dlna.status(self.d(s), self.net)))
        drv_dlna._seen.clear()
        async with self.screen(state="PLAYING", seek_modes=["TRACK_NR"]) as s:
            self.assertNotIn("seek", self.keys(await drv_dlna.status(self.d(s), self.net)))
            await self.no(drv_dlna.order(self.d(s), "seek", 5, self.net), "did not say")

    async def test_silence_garbage_cut(self):
        with mock.patch.object(drv_dlna, "READ_S", 0.3):
            for say, online in (("hang", False), ("cut", None), ("<html>", True), ((404, ""), True), ("", True)):
                drv_dlna._seen.clear()
                async with self.screen(say={"GetTransportInfo": say}) as s:
                    st = await devdrive_status(self.d(s), self.net)
                    self.assertEqual(st["online"], online, say)
                    self.assertNotRegex(st["detail"], r"Error|\(s\)|—")
        drv_dlna._seen.clear()
        with mock.patch.object(drv_dlna, "READ_S", 0.4):     # one slow answer does not hold up the rest
            async with self.screen(state="PLAYING") as s:
                await drv_dlna.status(self.d(s), self.net)
                s.say = {"GetMediaInfo": "hang", "GetMute": "cut", "GetVolume": "\0\1"}
                self.assertEqual(set(self.keys(await drv_dlna.status(self.d(s), self.net))), {"pause", "stop", "seek", "next", "previous", "play_mode", "show", "brightness"})

    async def test_media_controls_for_another_driver(self):
        async with self.screen(state="PLAYING") as s:
            self.assertIn("show", {c["key"] for c in await drv_dlna.media_controls({"kind": "samsung", "host": ME, "location": f"http://{ME}:{s.port}/dmr"}, self.net)})
            self.assertTrue((await drv_dlna.media_order({"kind": "samsung", "host": ME}, "pause", None, self.net))["ok"])
            self.assertEqual(s.state, "PAUSED_PLAYBACK")

    async def test_port_of_another_driver_is_left_alone(self):
        came = []
        async def other(r, w):
            came.append(1)
            w.close()
        srv = await asyncio.start_server(other, ME, 0)
        async with self.screen() as s:
            self.assertTrue(await drv_dlna.media_controls({"kind": "samsungmdc", "host": ME, "port": srv.sockets[0].getsockname()[1]}, self.net))
            self.assertEqual((came, s.searches[0]), ([], True))
        srv.close()


class Pressing(Case):
    async def test_every_button_does_it(self):
        async with self.screen(state="PLAYING", uri="http://192.168.1.5/a.mp4") as s:
            async def press(k, v=None):
                r = await drv_dlna.order(self.d(s), k, v, self.net)
                self.assertEqual(r, {"ok": True}, k)
            await press("volume", 33); self.assertEqual(s.vol, 33)
            await press("volume", "0"); self.assertEqual(s.vol, 0)
            await press("mute", True); self.assertTrue(s.mute)
            await press("mute", "off"); self.assertFalse(s.mute)
            await press("mute"); self.assertTrue(s.mute)
            await press("brightness", 70); self.assertEqual(s.bright, 70)
            await press("seek", 65); self.assertEqual(s.pos, 65)
            await press("seek", "0:02:00"); self.assertEqual(s.pos, 120)
            await press("next"); self.assertEqual(s.track, 2)
            await press("previous"); self.assertEqual(s.track, 1)
            await press("play_mode", "REPEAT_ALL"); self.assertEqual(s.mode, "REPEAT_ALL")
            await press("pause"); self.assertEqual(s.state, "PAUSED_PLAYBACK")
            s.fetch = True
            await press("play"); self.assertEqual(s.state, "PLAYING")
            await press("stop"); self.assertEqual(s.state, "STOPPED")

    async def test_bad_values_never_leave(self):
        async with self.screen(state="PLAYING") as s:
            d = self.d(s)
            await drv_dlna.status(d, self.net)
            for v in (101, -1, None, "loud", True, float("nan"), float("inf"), [], {}):
                await self.no(drv_dlna.order(d, "volume", v, self.net), "0 to 100")
            for v in (191, -5, None, "x", "1:99:99:1", True):
                await self.no(drv_dlna.order(d, "seek", v, self.net), "Choose a place")
            await self.no(drv_dlna.order(d, "mute", "maybe", self.net), "on or off")
            await self.no(drv_dlna.order(d, "play_mode", "BACKWARDS", self.net), "play order")
            self.assertFalse([a for a in s.log if a.startswith("Set") or a == "Seek"])

    async def test_device_does_not_obey(self):
        async with self.screen(state="PLAYING", odd={"fixed volume", "never stops", "never seeks"}) as s:
            for k, v, bit in (("volume", 50, "stays at 20"), ("mute", True, "still loud"), ("stop", None, "did not stop"), ("seek", 100, "is at 0:00")):
                r = await drv_dlna.order(self.d(s), k, v, self.net)
                self.assertFalse(r["ok"], k)
                self.assertIn(bit, r["error"])

    async def test_device_cannot_confirm(self):
        async with self.screen(state="PLAYING") as s:
            await drv_dlna.status(self.d(s), self.net)
            s.fault = {"GetVolume": 501, "GetMute": 501, "GetTransportInfo": 501, "GetPositionInfo": 501, "GetTransportSettings": 501}
            for k, v in (("volume", 50), ("mute", True), ("play_mode", "REPEAT_ALL"), ("seek", 9), ("next", None), ("stop", None)):
                self.assertEqual(await drv_dlna.order(self.d(s), k, v, self.net), {"ok": True, "sure": False, "say": "Sent. This device does not confirm it."}, k)
            self.assertEqual((s.vol, s.mute, s.state, s.pos), (50, True, "STOPPED", 9))

    async def test_refusals_in_words(self):
        async with self.screen(state="NO_MEDIA_PRESENT") as s:
            await self.no(drv_dlna.order(self.d(s), "play", None, self.net), "can't do this right now")
            for code, bit in ((501, "just now"), (705, "locked"), (606, "allow"), (899, "899")):
                s.fault = {"Play": code}
                await self.no(drv_dlna.order(self.d(s), "play", None, self.net), bit)
            s.fault, s.say = {}, {"Play": (401, "")}
            await self.no(drv_dlna.order(self.d(s), "play", None, self.net), "sign-in")
            s.say = {"Play": (503, "<html>busy</html>")}
            await self.no(drv_dlna.order(self.d(s), "play", None, self.net), "503")
            s.say = {"Play": "<ok/>"}
            await self.no(drv_dlna.order(self.d(s), "play", None, self.net), "can't read")
            s.fault = {"SetVolume": 702}                 # 702 means "wrong instance" in RenderingControl, not "nothing to play"
            await self.no(drv_dlna.order(self.d(s), "volume", 1, self.net), "702")

    async def test_silent_or_cut_order(self):
        with mock.patch.object(drv_dlna, "SEND_S", 0.3):
            async with self.screen(state="PLAYING") as s:
                await drv_dlna.status(self.d(s), self.net)
                for say, bit in (("hang", "in time"), ("cut", "Lobby")):
                    s.say = {"Pause": say}
                    s.log.clear()
                    r = await devdrive_order(self.d(s), "pause", None, self.net)
                    self.assertFalse(r["ok"])
                    self.assertIn(bit, r["error"])
                    self.assertEqual(s.log.count("Pause"), 1)      # never sent twice


class Media(Case):
    async def show(self, s, value):
        return await drv_dlna.order(self.d(s), "show", value, self.net)

    async def test_address(self):
        async with self.screen() as s:
            r = await self.show(s, {"url": "http://192.168.1.5/holiday films/a&b.mp4?x=1&y=2"})
            self.assertTrue(r["ok"] and "sure" not in r, r)
            self.assertEqual(s.uri, "http://192.168.1.5/holiday%20films/a&b.mp4?x=1&y=2")
            self.assertEqual((s.got["mime"], s.got["title"], s.got["features"], s.state), ("video/mp4", "a&b.mp4", "*", "PLAYING"))
            self.assertEqual(s.log.count("Play"), 1)
            self.assertTrue((await self.show(s, "http://192.168.1.5/stream"))["ok"])       # no ending: the device finds out itself
            self.assertEqual((s.got, s.uri), ({}, "http://192.168.1.5/stream"))
            self.assertEqual(self.net.shelf.items, {})

    async def test_bad_addresses_never_leave(self):
        async with self.screen() as s:
            for v, bit in (("ftp://x/a.mp4", "http://"), ("file:///C:/a.mp4", "http://"), ("javascript:alert(1)", "http://"), ("http://", "http://"), ("a.mp4", "http://"), ("http://x/\r\nX: 1", "http://"), ("http://[::1/a", "http://"),
                           ("http://x/" + "a" * 3000, "http://"), ("http://me:pw@x/a.mp4", "password"), ("http://localhost:8000/a.mp4", "this PC only"), ("http://[::1]/a.mp4", "this PC only"), ({}, "Choose"), (None, "Choose"), ({"url": ""}, "Choose"), (7, "Choose")):
                await self.no(self.show(s, v), bit)
            self.assertNotIn("SetAVTransportURI", s.log)
        with self.assertRaises(devdrive.Trouble):
            drv_dlna._address("http://127.0.0.1/a.mp4", "192.168.1.9")

    async def test_file_reaches_the_screen(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "Our holiday & more.JPG"
            f.write_bytes(JPG)
            async with self.screen() as s:
                for v in ({"path": str(f)}, {"path": f, "name": "Beach"}, {"data": JPG, "mime": "image/jpeg", "name": "x.jpg"}, {"data": bytearray(JPG), "mime": "image/jpeg"}):
                    s.fetched.clear()
                    r = await self.show(s, v)
                    self.assertTrue(r["ok"] and "sure" not in r, r)
                    self.assertEqual(s.fetched[0][:3], (206, "image/jpeg", JPG))
                    self.assertEqual(s.fetched[0][3], s.got["features"])      # what we promise is what the shelf says
                    self.assertEqual((s.got["mime"], s.got["size"]), ("image/jpeg", str(len(JPG))))
                    self.assertNotIn("holiday", s.uri.lower())
                    self.assertRegex(s.uri, rf"^http://{ME}:\d+/[\w-]{{30,}}(\.jpe?g)?$".replace("jpe?g", "[A-Za-z]+"))
                self.assertEqual({i["to"] for i in self.net.shelf.items.values()}, {ME})
                await self.show(s, {"path": f, "name": "Beach"})
                self.assertEqual(s.got["title"], "Beach")

    async def test_only_pictures_films_and_sound(self):
        with tempfile.TemporaryDirectory() as t:
            async with self.screen() as s:
                for name in (".env", "keys.json", "a.pdf", "noending", "page.html", "a.svg"):
                    f = Path(t) / name
                    f.write_bytes(b"secret")
                    await self.no(self.show(s, {"path": str(f), "name": "x.jpg", "mime": "image/jpeg"}), "only pictures")
                (Path(t) / "empty.jpg").write_bytes(b"")
                (Path(t) / "dir.jpg").mkdir()
                await self.no(self.show(s, {"path": str(Path(t) / "empty.jpg")}), "empty")
                for p in (Path(t) / "dir.jpg", Path(t) / "gone.jpg", "\0"):
                    await self.no(self.show(s, {"path": str(p)}), "can't find this file")
                await self.no(self.show(s, {"data": b"x", "mime": "text/html", "name": "a"}), "only pictures")
                await self.no(self.show(s, {"data": b"x"}), "only pictures")
            self.assertEqual(self.net.shelf.items, {})
            self.assertNotIn("SetAVTransportURI", s.log)

    async def test_speaker_does_not_take_pictures(self):
        async with self.screen(sink="http-get:*:audio/mpeg:*,http-get:*:audio/x-ms-wma:DLNA.ORG_PN=A\\,B") as s:
            self.assertEqual(self.keys(await drv_dlna.status(self.d(s), self.net))["show"]["accept"], "audio/*")
            await self.no(self.show(s, {"data": JPG, "mime": "image/jpeg"}), "plays sound")
            self.assertTrue((await self.show(s, {"data": b"ID3", "name": "a.mp3"}))["ok"])

    async def test_quirks_on_the_way(self):
        for q in ({"odd": {"stop first"}, "state": "PLAYING", "uri": "http://192.168.1.5/old.mp4"}, {"odd": {"no metadata"}}, {"odd": {"starts itself"}}, {"fault": {"Play": [701, 701, 0]}}, {"load": 0.15}, {"list_actions": False}, {"sink": ""}):
            drv_dlna._seen.clear()
            async with self.screen(**q) as s:
                r = await self.show(s, {"url": "http://192.168.1.5/new.mp4"})
                self.assertTrue(r["ok"] and "sure" not in r, (q, r))
                self.assertEqual((s.uri, s.state), ("http://192.168.1.5/new.mp4", "PLAYING"), q)

    async def test_paused_before(self):
        """A new address on a paused player leaves it paused: Play must still be sent."""
        async with self.screen(state="PAUSED_PLAYBACK", uri="http://192.168.1.5/old.jpg") as s:
            self.assertTrue((await self.show(s, "http://192.168.1.5/new.jpg"))["ok"])
            self.assertEqual((s.state, s.log.count("Play")), ("PLAYING", 1))

    async def test_old_one_goes_on(self):
        async with self.screen(state="PLAYING", uri="http://192.168.1.5/old.mp4", odd={"ignores"}) as s:
            await self.no(self.show(s, "http://192.168.1.5/new.mp4"), "did not start it")

    async def test_old_one_goes_on_and_the_device_names_no_address(self):
        """It says PLAYING before and after. That is no proof that the new one is on the screen."""
        for name in ("", "NOT_IMPLEMENTED"):
            drv_dlna._seen.clear()
            async with self.screen(state="PLAYING", uri="http://192.168.1.5/old.mp4", odd={"ignores"}) as s:
                async def shy(a):
                    return {"NrTracks": 1, "MediaDuration": "NOT_IMPLEMENTED", "CurrentURI": name, "CurrentURIMetaData": ""}
                s.GetMediaInfo = shy
                r = await self.show(s, "http://192.168.1.5/new.mp4")
                self.assertEqual((r["ok"], r.get("sure")), (True, False), r)
            drv_dlna._seen.clear()
            async with self.screen() as s:                   # it was silent before, so PLAYING does prove it
                s.GetMediaInfo = shy
                self.assertNotIn("sure", await self.show(s, "http://192.168.1.5/new.mp4"))

    async def test_says_playing_but_never_came_for_the_file(self):
        async with self.screen(state="PLAYING", uri="http://192.168.1.5/old.mp4", fetch=False, say={"GetTransportInfo": None}) as s:
            real = s.GetTransportInfo
            async def boast(a):
                return {**await real(a), "CurrentTransportState": "PLAYING"}
            s.GetTransportInfo = boast
            r = await self.show(s, {"data": JPG, "mime": "image/jpeg"})
            self.assertFalse(r["ok"])
            self.assertIn("never fetched", r["error"])

    async def test_it_does_not_work(self):
        film = {"data": b"\0" * 5000, "name": "a.mp4"}
        for q, value, ok, bit in (({"fetch": False}, film, False, "never fetched"), ({"status": "ERROR_OCCURRED"}, "http://192.168.1.5/a.mp4", False, "could not play"), ({"odd": {"never plays"}}, "http://192.168.1.5/a.mp4", False, "did not start"),
                                  ({"odd": {"loads for ever"}}, "http://192.168.1.5/a.mp4", True, "still loading"), ({"odd": {"never plays"}}, film, True, "fetched the whole file"), ({"fault": {"GetTransportInfo": 501}}, "http://192.168.1.5/a.mp4", True, "does not confirm")):
            drv_dlna._seen.clear()
            async with self.screen(**q) as s:
                r = await self.show(s, value)
                self.assertEqual(r["ok"], ok, (q, r))
                self.assertIn(bit, r.get("error") or r["say"])
                self.assertTrue(not ok or r["sure"] is False)
        for code, bit in ((714, "kind of file"), (716, "could not find"), (715, "busy")):
            drv_dlna._seen.clear()
            async with self.screen(fault={"SetAVTransportURI": code}) as s:
                await self.no(self.show(s, "http://192.168.1.5/a.mp4"), bit)
                self.assertNotIn("Play", s.log)


class Small(unittest.TestCase):
    def test_times(self):
        for t, n in (("0:00:05", 5), ("01:02:03.500", 3723), ("00:00:01.F0/1", None), ("0:00:01.1/2", 1), ("NOT_IMPLEMENTED", None), ("", None), (None, None), ("1:2", None)):
            self.assertEqual(drv_dlna._secs(t), n, t)
        self.assertEqual([drv_dlna._clock(n) for n in (0, 65, 3723)], ["0:00", "1:05", "1:02:03"])

    def test_xml_with_its_own_shortcuts_is_not_read(self):
        """A DOCTYPE can blow a few lines up to gigabytes. UPnP has none."""
        self.assertIsNotNone(drv_dlna._xml(b"<a>1</a>"))
        for bad in (b'<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>', b"<!DOCTYPE a><a>1</a>", b"", b"<a>", b"<a>" + b"x" * 2_000_001 + b"</a>"):
            self.assertIsNone(drv_dlna._xml(bad))

    def test_didl_is_escaped(self):
        x = ET.fromstring(drv_dlna._didl("http://x/?a=1&b=<2>", "video/mp4", 'A "quote" & <tag>', "*", None))
        self.assertEqual((x[0].findtext(DC + "title"), x[0].find(DIDL + "res").text), ('A "quote" & <tag>', "http://x/?a=1&b=<2>"))

    def test_kinds(self):
        k = drv_dlna.KINDS["dlna"]
        self.assertEqual((k["control"], k["pair"]), (True, None))
        self.assertEqual([f["key"] for f in k["fields"]], ["host", "port", "location"])


if __name__ == "__main__":
    unittest.main()
