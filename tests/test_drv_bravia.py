"""Sony BRAVIA against an emulator written from Sony's REST and IRCC-IP papers: levels of access, form of every request, error numbers, one request at a time.
It proves that BUCS keeps to those papers, not that a certain television obeys."""

import asyncio
import contextlib
import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import devdrive  # noqa: E402
import drv_bravia as sony  # noqa: E402

PSK, MAC = "my-Secret-4711", "04:5D:4B:AD:6D:E1"
CODES = {"PowerOff": "AAAAAQAAAAEAAAAvAw==", "Hdmi1": "AAAAAgAAABoAAABaAw==", "Input": "AAAAAQAAAAEAAAAlAw==", "Up": "AAAAAQAAAAEAAAB0Aw==", "Down": "AAAAAQAAAAEAAAB1Aw==", "Right": "AAAAAQAAAAEAAAAzAw==",
         "Left": "AAAAAQAAAAEAAAA0Aw==", "Confirm": "AAAAAQAAAAEAAABlAw==", "Return": "AAAAAgAAAJcAAAAjAw==", "Home": "AAAAAQAAAAEAAABgAw==", "Num1": "AAAAAQAAAAEAAAAAAw==", "Red": "AAAAAgAAAJcAAAAlAw==",
         "Play": "AAAAAgAAAJcAAAAaAw==", "Pause": "AAAAAgAAAJcAAAAZAw==", "ChannelUp": "AAAAAQAAAAEAAAAQAw=="}
LEVEL = {"getSupportedApiInfo": 0, "getApplicationList": 2, "setActiveApp": 1, "getWebAppStatus": 2, "getVolumeInformation": 0, "setAudioVolume": 1, "setAudioMute": 1, "getCurrentExternalInputsStatus": 0,
         "getPlayingContentInfo": 2, "setPlayContent": 1, "getInterfaceInformation": 0, "getPowerStatus": 0, "setPowerStatus": 1, "getPowerSavingMode": 0, "setPowerSavingMode": 1,
         "getRemoteControllerInfo": 0, "getSystemInformation": 2, "getWolMode": 1}      # Sony's "Authentication Level": 0 none, 1 generic, 2 private
HOME = {"appControl": ["getApplicationList", "setActiveApp", "getWebAppStatus"], "audio": ["getVolumeInformation", "setAudioVolume", "setAudioMute"],
        "avContent": ["getCurrentExternalInputsStatus", "getPlayingContentInfo", "setPlayContent"], "guide": ["getSupportedApiInfo"],
        "system": ["getInterfaceInformation", "getPowerStatus", "setPowerStatus", "getPowerSavingMode", "setPowerSavingMode", "getRemoteControllerInfo", "getSystemInformation", "getWolMode"]}
RUN = {f.lower(): f for f in LEVEL}


class No(Exception):
    pass


class FakeSony:
    def __init__(self, port: int = 0):
        self.port, self.mode, self.busy = port, "", False
        self.on, self.remote, self.saving, self.wol = True, True, "low", True
        self.vol, self.mute, self.playing, self.web = 25, False, {"source": "extInput:hdmi", "title": "HDMI 1", "uri": "extInput:hdmi?port=1"}, {"active": False, "url": ""}
        self.missing, self.lazy, self.ircc = set(), set(), "ircc"
        self.asked, self.pressed, self.faults, self.app = [], [], [], None

    async def start(self) -> "FakeSony":
        self.server = await asyncio.start_server(self.serve, "127.0.0.1", self.port)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def stop(self) -> None:
        self.server.close()
        await self.server.wait_closed()

    async def serve(self, r, w) -> None:
        try:
            head = (await r.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
            method, path, _v = head[0].split(" ")
            h = {k.lower(): v.strip() for k, _, v in (x.partition(":") for x in head[1:] if x)}
            body = await r.readexactly(int(h.get("content-length", 0)))
            if self.mode == "silent":
                await r.read()
                return
            if self.mode == "cut":
                return
            if self.busy:
                self.faults.append("two at once")
            self.busy = True
            if self.mode == "slow":
                await asyncio.sleep(0.02)
            code, kind, out = self.answer(method, path, h, body)
            self.busy = False
            w.write(f"HTTP/1.1 {code} X\r\nContent-Type: {kind}\r\nContent-Length: {len(out)}\r\nConnection: close\r\n\r\n".encode() + out)
            await w.drain()
        except (asyncio.IncompleteReadError, ConnectionError, ValueError):
            pass
        finally:
            w.close()
            with contextlib.suppress(OSError):
                await w.wait_closed()

    def answer(self, method: str, path: str, h: dict, body: bytes):
        if self.mode == "html":
            return 200, "text/html", b"<html>I am a printer</html>"
        if method != "POST" or not path.startswith("/sony/"):
            return 404, "text/plain", b"no"
        service, level = path[6:], 2 if h.get("x-auth-psk") == PSK else 0
        if service == self.ircc:
            return self.soap(h, body, level)
        try:
            m = json.loads(body)
        except ValueError:
            m = None
        i = m.get("id") if isinstance(m, dict) else 0
        def no(code, text, http=200):
            return http, "application/json", json.dumps({"error": [code, text], "id": i}).encode()
        if service not in HOME:
            return 404, "text/plain", b"no"
        if not isinstance(m, dict) or not h.get("content-type", "").startswith("application/json") or type(i) is not int or not 1 <= i <= 2147483647 or not isinstance(m.get("params"), list) or set(m) != {"method", "id", "params", "version"}:
            self.faults.append(m)
            return no(5, "Illegal Request")
        name = m["method"]
        self.asked.append(name)
        if name not in HOME[service] or name in self.missing:
            return no(12, "No Such Method")
        if m["version"] != "1.0":
            return no(14, "Unsupported Version")
        if LEVEL[name] > level:
            return no(403, "Forbidden", 403)
        if not self.on and name not in ("getPowerStatus", "setPowerStatus", "getInterfaceInformation", "getSystemInformation"):
            return no(40005, "Display Is Turned off")
        try:
            res = getattr(self, RUN[name.lower()])(*m["params"])
        except No as e:
            return no(*e.args)
        except TypeError:
            self.faults.append(m)
            return no(3, "Illegal Argument")
        return 200, "application/json", json.dumps({"result": res, "id": i}).encode()

    def soap(self, h, body, level):
        if level < 1:
            return 403, "text/plain", b""
        try:
            root = ET.fromstring(body)
            code = root.find("{http://schemas.xmlsoap.org/soap/envelope/}Body/{urn:schemas-sony-com:service:IRCC:1}X_SendIRCC/IRCCCode").text or ""
            good = h.get("soapaction") == '"urn:schemas-sony-com:service:IRCC:1#X_SendIRCC"' and h.get("content-type", "").lower() == "text/xml; charset=utf-8"
        except (ET.ParseError, AttributeError):
            good, code = False, ""
        if not good or not self.remote or (code and code not in CODES.values()) or not code:
            if code or not good:
                self.faults.append(body)
            return 500, "text/xml", b""
        self.pressed.append(next(n for n, c in CODES.items() if c == code))
        return 200, "text/xml", b"<x/>"

    # the functions, each with the arguments and the result Sony describes
    def getSupportedApiInfo(self, p):
        return [[{"service": s, "protocols": ["xhrpost:jsonizer"], "apis": [{"name": n, "versions": [{"version": "1.0"}]} for n in HOME[s] if n not in self.missing]} for s in p["services"]]]

    def getInterfaceInformation(self):
        return [{"productCategory": "tv", "productName": "BRAVIA", "modelName": "KD-55XF8596", "serverName": "", "interfaceVersion": "5.0.1"}]

    def getSystemInformation(self):
        return [{"product": "TV", "language": "eng", "model": "KD-55XF8596", "serial": "1000001", "macAddr": MAC, "name": "BRAVIA", "generation": "5.4.0"}]

    def getPowerStatus(self):
        return [{"status": "active" if self.on else "standby"}]

    def setPowerStatus(self, p):
        if type(p["status"]) is not bool:
            raise TypeError
        if p["status"] and not self.remote:
            raise No(7, "Illegal State")
        if "setPowerStatus" not in self.lazy:
            self.on = p["status"]
        return []

    def getWolMode(self):
        return [{"enabled": self.wol}]

    def getPowerSavingMode(self):
        return [{"mode": self.saving}]

    def setPowerSavingMode(self, p):
        if p["mode"] not in ("off", "low", "high", "pictureOff"):
            raise No(3, "Illegal Argument")
        self.saving = p["mode"]
        return []

    def getRemoteControllerInfo(self):
        return [{"bundled": True, "type": "IR_REMOTE_BUNDLE_TYPE_AEP"}, [{"name": n, "value": c} for n, c in CODES.items()]]

    def getVolumeInformation(self):
        return [[{"target": "headphone", "volume": 10, "mute": False, "maxVolume": 100, "minVolume": 0}, {"target": "speaker", "volume": self.vol, "mute": self.mute, "maxVolume": 100, "minVolume": 0}]]

    def setAudioVolume(self, p):
        if set(p) != {"target", "volume"} or not isinstance(p["volume"], str) or not re.fullmatch(r"[+-]?\d+", p["volume"]):
            raise TypeError
        if p["target"] != "speaker":
            raise No(40800, "Target Not Supported")
        n = int(p["volume"]) + (self.vol if p["volume"][0] in "+-" else 0)
        if not 0 <= n <= 100:
            raise No(40801, "Volume Out of Range")
        if "setAudioVolume" not in self.lazy:
            self.vol = n
        return [0]

    def setAudioMute(self, p):
        if type(p["status"]) is not bool:
            raise TypeError
        self.mute = p["status"] if "setAudioMute" not in self.lazy else self.mute
        return [0]

    def getCurrentExternalInputsStatus(self):
        return [[{"uri": "extInput:hdmi?port=1", "title": "HDMI 1", "connection": True, "label": "Game", "icon": "meta:hdmi"}, {"uri": "extInput:hdmi?port=2", "title": "HDMI 2", "connection": False, "label": "", "icon": "meta:hdmi"}]]

    def getPlayingContentInfo(self):
        if not self.playing:
            raise No(7, "Illegal State")
        return [self.playing]

    def setPlayContent(self, p):
        if not re.fullmatch(r"extInput:hdmi\?port=[12]", p["uri"]):
            raise No(41001, "Content does not exist")
        if "setPlayContent" not in self.lazy:
            self.playing = {"source": "extInput:hdmi", "title": "HDMI " + p["uri"][-1], "uri": p["uri"]}
        return []

    def getApplicationList(self):
        return [[{"title": "YouTube", "uri": "com.sony.dtv.youtube.Activity", "icon": ""}, {"title": "Netflix", "uri": "com.sony.dtv.netflix.Activity"}]]

    def setActiveApp(self, p):
        if self.app == "blocked":
            raise No(41401, "Failed to Launch")
        if self.app == "unsure":
            raise No(41402, "Request In Progress")
        self.app, self.playing = p["uri"], None
        if p["uri"].startswith("localapp://webappruntime?url="):
            self.web = {"active": True, "url": unquote(p["uri"].split("=", 1)[1])}
        return []

    def getWebAppStatus(self):
        return [self.web]


class Net(devdrive.Net):
    def __init__(self):
        super().__init__()
        self.woken, self.on_wake = [], None

    async def wake(self, mac):
        self.woken.append(mac)
        if self.on_wake:
            await self.on_wake()


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)
        self.net, self.tv = Net(), await FakeSony().start()
        self.addAsyncCleanup(self.stop)
        for memory in (sony._known, sony._asleep, sony._ircc, sony._saving):
            memory.clear()
        for k, v in {"PORT": self.tv.port, "ANSWER": 5.0, "STEP": 0.01, "SETTLE": 0.15, "OFF_WAIT": 0.2, "WAKE_WAIT": 0.3}.items():
            p = mock.patch.object(sony, k, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(devdrive.DRIVERS, {"bravia": sony})
        p.start()
        self.addCleanup(p.stop)
        self.d = {"kind": "bravia", "name": "Bedroom", "host": "127.0.0.1", "psk": PSK}

    def gone(self):
        """From here on nobody answers. Windows takes two seconds to say so, hence the short limit."""
        sony.ANSWER = 0.1                                # the patch of asyncSetUp puts it back

    async def stop(self):
        with contextlib.suppress(Exception):
            await self.tv.stop()
        await self.net.shelf.close()

    async def look(self):
        return await devdrive.status(self.d, self.net)

    async def do(self, key, value=None):
        r = await devdrive.order(self.d, key, value, self.net)
        self.assertNotIn(PSK, json.dumps(r))
        return r


def keys(st) -> dict:
    return {c["key"]: c for c in st["controls"]}


class Look(Base):
    async def test_everything_the_tv_named(self):
        st = await self.look()
        k = keys(st)
        self.assertEqual((st["online"], st["detail"]), (True, "KD-55XF8596 is on, HDMI 1 (Game), volume 25."))
        self.assertEqual(st["learned"], {"model": "KD-55XF8596", "mac": MAC})
        self.assertEqual(st["state"], {"power": True, "screen": True, "volume": 25, "muted": False, "input": "extInput:hdmi?port=1"})
        self.assertEqual(k["input"]["options"], [["extInput:hdmi?port=1", "HDMI 1 (Game)"], ["extInput:hdmi?port=2", "HDMI 2, nothing connected"]])
        self.assertEqual([o[1] for o in k["app"]["options"]], ["Netflix", "YouTube"])
        self.assertEqual({x for x, c in k.items() if c.get("ask")}, {"power_off", "input", "screen_off"})
        self.assertEqual(k["more_keys"]["options"], [["Red", "Red"], ["Num1", "1"]])          # and neither PowerOff nor Hdmi1 nor Input
        self.assertEqual(set(k), {"power_off", "volume", "volume_down", "volume_up", "mute", "screen_off", "input", "app", "open_url", "play", "pause", "up", "down", "left", "right", "ok", "back", "home", "channel_up", "more_keys"})
        self.assertNotIn(PSK, json.dumps(st))
        self.assertEqual(self.tv.faults, [])
        n = len(self.tv.asked)
        await self.look()
        self.assertEqual(len(self.tv.asked) - n, 5)      # what does not change is not asked again

    async def test_only_what_it_can_do(self):
        self.tv.missing = {"setAudioVolume", "setPowerSavingMode", "getWebAppStatus", "getApplicationList", "getRemoteControllerInfo", "setPlayContent"}
        self.assertEqual(set(keys(await self.look())), {"power_off", "mute"})

    async def test_old_set_without_the_list(self):
        self.tv.missing = {"getSupportedApiInfo", "getVolumeInformation"}
        k = keys(await self.look())
        self.assertIn("input", k)
        self.assertNotIn("volume", k)
        self.assertNotIn("open_url", k)

    async def test_app_in_front(self):
        self.tv.playing = None
        st = await self.look()
        self.assertEqual((st["detail"], keys(st)["input"]["value"]), ("KD-55XF8596 is on, volume 25.", None))

    async def test_lets_it_sleep(self):
        self.tv.on = False
        for _ in range(5):
            st = await self.look()
            self.assertEqual((st["online"], st["state"], list(keys(st))), (True, {"power": False}, ["power_on"]))
        self.assertEqual(self.tv.asked, ["getPowerStatus"])
        self.tv.on = True                                # somebody took the remote: seen after the pause
        with mock.patch.object(sony, "QUIET", 0):
            self.assertTrue((await self.look())["state"]["power"])

    async def test_wrong_key(self):
        self.d["psk"] = "wrong"
        st = await self.look()
        self.assertEqual((st["online"], st["auth"], st["controls"], st["detail"]), (True, False, [], sony.BAD_KEY))
        self.assertEqual((await self.do("volume", 5))["error"], sony.BAD_KEY)
        self.assertEqual((await self.do("power_off"))["error"], sony.BAD_KEY)
        self.d["psk"] = PSK                              # a corrected key counts at once
        self.assertTrue((await self.look())["controls"])
        self.d["psk"] = "a\r\nX-Evil: 1"
        self.assertIn("Type it again", (await self.look())["detail"])

    async def test_bad_answers(self):
        self.tv.mode = "html"
        self.assertEqual((await self.look())["detail"], sony.ODD)
        self.tv.mode = "cut"
        self.assertIs((await self.look())["online"], False)
        self.tv.mode = "silent"
        self.gone()
        self.assertEqual((await self.look())["controls"], [])
        self.d["mac"] = MAC
        self.assertEqual(list(keys(await self.look())), ["power_on"])
        self.assertIn("in time", (await self.do("mute"))["error"])
        sony.ANSWER, self.tv.mode, self.tv.busy = 5.0, "slow", False
        self.assertEqual((await self.look())["state"]["volume"], 25)
        self.assertEqual(self.tv.faults, [])             # also when it is slow: one question at a time

    async def test_find(self):
        self.assertEqual(await sony.find("127.0.0.1", self.net), {"kind": "bravia", "host": "127.0.0.1", "name": "Sony KD-55XF8596", "model": "KD-55XF8596", "sure": 3})
        self.tv.mode = "html"
        self.assertIsNone(await sony.find("127.0.0.1", self.net))
        self.assertIsNone(await sony.find("8.8.8.8", self.net))
        await self.tv.stop()
        self.gone()
        self.assertIsNone(await sony.find("127.0.0.1", self.net))


class Orders(Base):
    async def test_sound(self):
        self.assertEqual(await self.do("volume", 30), {"ok": True, "say": "Volume 30."})
        self.assertEqual(await self.do("volume_up"), {"ok": True, "say": "Volume 31."})
        self.assertEqual(await self.do("volume_down"), {"ok": True, "say": "Volume 30."})
        self.assertEqual(await self.do("mute", True), {"ok": True})
        self.assertEqual(await self.do("mute"), {"ok": True})
        self.assertEqual((self.tv.vol, self.tv.mute), (30, False))
        for bad in (101, -1, "loud", None):
            self.assertEqual((await self.do("volume", bad))["error"], "Choose a volume from 0 to 100.")
        self.tv.vol = 0
        self.assertIn("already", (await self.do("volume_down"))["say"])
        self.tv.lazy = {"setAudioVolume", "setAudioMute"}
        for key, value in (("volume", 9), ("volume_up", None), ("mute", True)):
            self.assertFalse((await self.do(key, value))["ok"])
        self.tv.missing = {"getVolumeInformation"}
        self.assertIn("Use that device", (await self.do("volume", 9))["error"])
        self.assertEqual(self.tv.faults, [])

    async def test_input(self):
        self.assertEqual(await self.do("input", "extInput:hdmi?port=2"), {"ok": True, "say": "The TV shows HDMI 2, nothing connected."})
        self.assertFalse((await self.do("input", "extInput:hdmi?port=7"))["ok"])
        self.assertEqual(self.tv.asked.count("setPlayContent"), 1)
        self.tv.lazy = {"setPlayContent"}
        self.assertIn("does not show", (await self.do("input", "extInput:hdmi?port=1"))["error"])

    async def test_app_and_page(self):
        self.assertTrue((await self.do("app", "com.sony.dtv.netflix.Activity"))["ok"])
        self.assertEqual(self.tv.app, "com.sony.dtv.netflix.Activity")
        url = "https://example.org/a?b=1&c=2"
        self.assertEqual(await self.do("open_url", url), {"ok": True, "say": "The TV shows the page."})
        self.assertEqual(self.tv.app, "localapp://webappruntime?url=https%3A%2F%2Fexample.org%2Fa%3Fb%3D1%26c%3D2")
        for key, value in (("app", "com.evil"), ("open_url", "file:///x"), ("open_url", "example.org")):
            self.assertFalse((await self.do(key, value))["ok"])
        self.assertEqual(self.tv.asked.count("setActiveApp"), 2)
        self.tv.app = "blocked"
        self.assertIn("could not open", (await self.do("app", "com.sony.dtv.netflix.Activity"))["error"])
        self.tv.app = "unsure"
        self.assertEqual(await self.do("app", "com.sony.dtv.netflix.Activity"), sony.UNSURE)

    async def test_picture(self):
        self.assertEqual(await self.do("screen_off"), {"ok": True})
        self.assertEqual(self.tv.saving, "pictureOff")
        st = await self.look()
        self.assertIn("picture off", st["detail"])
        self.assertIn("screen_on", keys(st))
        self.assertEqual(await self.do("screen_on"), {"ok": True})
        self.assertEqual(self.tv.saving, "low")          # the owner's own saving mode is back

    async def test_remote_keys(self):
        for k in ("up", "ok", "back", "play"):
            self.assertEqual(await self.do(k), sony.UNSURE)
        self.assertEqual(await self.do("more_keys", "Num1"), sony.UNSURE)
        self.assertEqual(self.tv.pressed, ["Up", "Confirm", "Return", "Play", "Num1"])
        for key, value in (("exit", None), ("more_keys", "PowerOff"), ("more_keys", "Hdmi1"), ("more_keys", "Blue"), ("nothing", None), ("more_keys", ["x"])):
            self.assertEqual((await self.do(key, value))["error"], "This TV has no such button.")
        self.assertEqual((len(self.tv.pressed), self.tv.faults), (5, []))
        self.tv.remote = False
        self.assertIn("Control remotely", (await self.do("up"))["error"])

    async def test_remote_in_capital_letters(self):
        self.tv.ircc = "IRCC"
        self.assertEqual(await self.do("up"), sony.UNSURE)
        self.assertEqual(self.tv.pressed, ["Up"])

    async def test_in_standby(self):
        self.tv.on = False
        self.assertEqual((await self.do("volume", 5))["error"], "The TV is in standby. Switch it on first.")


class Power(Base):
    async def test_off_and_on(self):
        self.assertEqual(await self.do("power_off"), {"ok": True, "say": "The TV is off."})
        self.assertEqual(await self.do("power_off"), {"ok": True, "say": "The TV is already off."})
        self.assertEqual(await self.do("power_on"), {"ok": True, "say": "The TV is on."})
        self.assertEqual(await self.do("power_on"), {"ok": True, "say": "The TV is already on."})
        self.assertTrue((await self.look())["state"]["power"])      # an order ends the pause
        self.assertEqual(self.net.woken, [])

    async def test_stays_as_it_is(self):
        self.tv.lazy = {"setPowerStatus"}
        self.assertIn("still on", (await self.do("power_off"))["error"])
        self.tv.on, self.tv.remote = False, False
        self.assertIn("Control remotely", (await self.do("power_on"))["error"])

    async def test_deep_sleep(self):
        port = self.tv.port
        await self.tv.stop()
        self.gone()
        self.assertIn("MAC", (await self.do("power_on"))["error"])
        self.d["mac"] = MAC
        self.assertIn("did not come on", (await self.do("power_on"))["error"])
        self.assertEqual(set(self.net.woken), {MAC})
        async def up():                                  # the call brings the REST server back, the screen stays dark until BUCS orders it
            if not self.net.on_wake:
                return
            self.net.on_wake = None
            self.tv = FakeSony(port)
            self.tv.on = False
            await self.tv.start()
            sony.ANSWER = 5.0
        self.net.on_wake, sony.WAKE_WAIT = up, 5.0
        self.assertEqual(await self.do("power_on"), {"ok": True, "say": "The TV is on."})
        self.assertTrue(self.tv.on)

    async def test_gone_after_off(self):
        real = self.tv.setPowerStatus
        def off(p):
            self.tv.mode = "cut"
            return real(p)
        self.tv.setPowerStatus = off
        self.assertEqual(await self.do("power_off"), {"ok": True, "say": "The TV is off."})


if __name__ == "__main__":
    unittest.main()
