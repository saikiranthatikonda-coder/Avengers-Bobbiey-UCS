"""LG televisions against an emulator that keeps to the documented order of messages: hello first, then only the model question, then the sign-in; every order needs its right
in the list BUCS sent. It proves that BUCS speaks SSAP as LG's Connect SDK and aiowebostv describe it, not that a certain television obeys."""

import asyncio
import contextlib
import datetime
import ipaddress
import json
import logging
import re
import socket
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import devdrive  # noqa: E402
import drv_webos as lg  # noqa: E402
import websockets  # noqa: E402

KEY, MAC = "0123456789abcdef-secret-key", "AA:BB:CC:00:00:01"
SILENT = logging.getLogger("test.webos.emulator")
SILENT.propagate, SILENT.disabled = False, True
BUTTONS = set("LEFT RIGHT UP DOWN RED GREEN YELLOW BLUE BACK EXIT ENTER HOME INFO QMENU GUIDE LIST CC 0 1 2 3 4 5 6 7 8 9".split())
# which right an address needs: the names are LG's, who needs what is our reading of them
NEEDS = {"audio/": "CONTROL_AUDIO", "tv/getExternalInputList": "READ_INPUT_DEVICE_LIST", "tv/switchInput": "CONTROL_INPUT_TV", "tv/channel": "CONTROL_INPUT_TV", "tv/getCurrentChannel": "READ_CURRENT_CHANNEL",
         "system/turnOff": "CONTROL_POWER", "system.launcher/": "LAUNCH", "system.notifications/": "WRITE_NOTIFICATION_TOAST", "media.controls/": "CONTROL_INPUT_MEDIA_PLAYBACK",
         "com.webos.applicationManager/listLaunchPoints": "READ_INSTALLED_APPS", "com.webos.applicationManager/getForegroundAppInfo": "READ_RUNNING_APPS", "com.webos.media/": "READ_RUNNING_APPS",
         "com.webos.service.tvpower/power/getPowerState": "READ_POWER_STATE", "com.webos.service.tvpower/power/turn": "CONTROL_TV_SCREEN", "com.webos.service.connectionmanager/": "READ_NETWORK_STATE",
         "com.webos.service.networkinput/": "CONTROL_MOUSE_AND_KEYBOARD"}


def own_cert(folder: str, name: str) -> tuple[str, str]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    k, n, now = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)]), datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
         .not_valid_after(now + datetime.timedelta(days=30)).add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False).sign(k, hashes.SHA256()))
    cf, kf = Path(folder, name + ".crt"), Path(folder, name + ".key")
    cf.write_bytes(c.public_bytes(serialization.Encoding.PEM))
    kf.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(cf), str(kf)


class FakeLG:
    """One television. `mode` makes it behave badly."""

    def __init__(self, tls=None, port: int = 0):
        self.tls, self.port, self.mode = tls, port, ""
        self.on, self.dark, self.volume, self.mute, self.out = True, False, 12, False, "tv_speaker"
        self.app, self.play, self.channel = "com.webos.app.hdmi1", "playing", 3
        self.inputs = [{"id": "HDMI_1", "label": "Set-top box", "appId": "com.webos.app.hdmi1", "connected": True}, {"id": "HDMI_2", "label": "HDMI 2", "appId": "com.webos.app.hdmi2", "connected": False}]
        self.apps = [{"id": "netflix", "title": "Netflix"}, {"id": "com.webos.app.livetv", "title": "Live TV"}, {"id": "com.webos.app.hdmi2", "title": "HDMI 2"}, {"id": "com.webos.app.browser", "title": "Web Browser"}]
        self.services = ["api", "audio", "media.controls", "system", "system.launcher", "system.notifications", "tv"]
        self.version, self.missing, self.stuck = "9.2.1", set(), set()
        self.prompts, self.faults, self.buttons, self.toasts, self.calls, self.links, self.hello = 0, [], [], [], [], 0, None
        self.answer, self.accept_after, self.on_hangup = "accept", 0.0, None

    async def start(self) -> "FakeLG":
        self.server = await websockets.serve(self.handler, "127.0.0.1", self.port, ssl=self.tls, logger=SILENT, close_timeout=0.2)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def stop(self) -> None:
        self.server.close()
        await self.server.wait_closed()

    async def handler(self, ws) -> None:
        path = ws.request.path if hasattr(ws, "request") else ws.path
        if path.startswith("/pointer/s3cr3t"):
            async for m in ws:
                got = re.fullmatch(r"type:button\nname:([A-Z0-9_]+)\n\n", m) if isinstance(m, str) else None
                (self.buttons if got and got[1] in BUTTONS else self.faults).append(got[1] if got else m)
            return
        self.links += 1
        try:
            await self.talk(ws)
        except websockets.ConnectionClosed:
            pass

    async def talk(self, ws) -> None:
        step, rights = "new", set()
        async for raw in ws:
            m = json.loads(raw)
            i, t, p = m.get("id"), m.get("type"), m.get("payload")
            async def say(type_="response", payload=None, i=i, **more):
                await ws.send(json.dumps({"type": type_, "id": i, "payload": {} if payload is None else payload, **more}))
            if self.mode == "silent":
                continue
            if self.mode == "garbage":
                await ws.send("\x00<html>no json")
                continue
            if self.mode == "slow":
                await asyncio.sleep(0.03)
            if not isinstance(p, dict) or i is None:
                self.faults.append(m)
                await say("error", error="400 bad message")
            elif t == "hello" and self.mode == "just switched on":
                await say("error", error="500 not ready")
            elif t == "hello" and step == "new":
                step, self.hello = "hello", p
                await say("hello", {"deviceOS": "webOS", "deviceOSReleaseVersion": self.version, "pairingTypes": ["PIN", "PROMPT"]})
            elif step == "new":
                self.faults.append("no hello")
                await say("error", error="400 hello expected")
            elif t == "register":
                man = p.get("manifest") or {}
                if step != "asked model" or man.get("manifestVersion") != 1 or not isinstance(man.get("permissions"), list) or "signatures" in man:
                    self.faults.append(m)
                    await say("error", error="403 Pairing rejected")
                elif self.mode == "booting":
                    await say("error", error="400 prevent registering your device with TV")
                elif p.get("client-key") == KEY:
                    step, rights = "in", set(man["permissions"])
                    await say("registered", {"client-key": KEY})
                else:
                    self.prompts += 1
                    await say("response", {"pairingType": "PROMPT", "returnValue": True})
                    if self.answer == "nobody":
                        continue
                    await asyncio.sleep(self.accept_after)
                    if self.answer == "accept":
                        step, rights = "in", set(man["permissions"])
                        await say("registered", {"client-key": KEY})
                    else:
                        await say("error", error="403 User denied access")
            elif t == "request" and str(m.get("uri")).startswith("ssap://"):
                uri = m["uri"][7:]
                if uri == "system/getSystemInfo":
                    step = "asked model" if step == "hello" else step
                    await say(payload={"modelName": "OLED55C1", "returnValue": True})
                elif step != "in":
                    self.faults.append(uri)
                    await say("error", error="401 insufficient permissions (not registered)")
                elif (need := next((r for u, r in NEEDS.items() if uri.startswith(u)), None)) and need not in rights:
                    self.faults.append(f"{uri} without {need}")
                    await say("error", error="401 insufficient permissions")
                elif uri in self.missing or (hit := self.do(uri, p)) is None:
                    await say("error", error="404 no such service or method")
                elif hit == "cut":
                    ws.transport.abort()
                    return
                elif isinstance(hit, str):
                    await say("error", {"returnValue": False, "errorCode": "-1", "errorText": "x"}, error=hit)
                else:
                    if self.mode == "noise":
                        await ws.send("not json")
                        await say(i=99999, payload={"returnValue": True, "volume": 77})
                    if uri not in self.stuck or uri.endswith("turnOff"):
                        await say(payload={"returnValue": True, **hit})
            else:
                self.faults.append(m)

    def do(self, uri: str, p: dict):
        """An answer, a refusal in words, or None: not here."""
        if uri not in ("audio/getVolume",):
            self.calls.append((uri, p))
        frozen = uri in self.stuck
        if uri == "api/getServiceList":
            return {"services": [{"name": s, "version": 1} for s in self.services]}
        if uri == "com.webos.service.tvpower/power/getPowerState":
            return {"state": "Screen Off" if self.dark else "Active"} if self.on else {"state": "Active Standby"}
        if uri == "com.webos.service.connectionmanager/getinfo":
            return {"wiredInfo": {"macAddress": MAC}, "wifiInfo": {"macAddress": "00:00:00:00:00:00"}, "p2pInfo": {"macAddress": "AA:BB:CC:00:00:03"}}
        if not self.on:
            return "500 Application error"
        if uri == "audio/getVolume":
            return {"volumeStatus": {"volume": self.volume, "maxVolume": 100, "muteStatus": self.mute, "soundOutput": self.out, **({"volumeSyncable": False} if self.out == "external_arc" else {})}}
        if uri == "audio/getStatus":
            return {"mute": self.mute}
        if uri == "audio/setVolume":
            if type(p.get("volume")) is not int or not 0 <= p["volume"] <= 100:
                return "500 Application error"
            self.volume = self.volume if frozen else p["volume"]
            return {}
        if uri in ("audio/volumeUp", "audio/volumeDown"):
            self.volume = max(0, min(100, self.volume + (0 if frozen else 1 if uri.endswith("Up") else -1)))
            return {}
        if uri == "audio/setMute":
            if type(p.get("mute")) is not bool:
                return "500 Application error"
            self.mute = self.mute if frozen else p["mute"]
            return {}
        if uri == "tv/getExternalInputList":
            return {"devices": self.inputs}
        if uri == "tv/switchInput":
            to = next((x for x in self.inputs if x["id"] == p.get("inputId")), None)
            if not to:
                return "500 Application error"
            self.app = self.app if frozen else to["appId"]
            return {}
        if uri == "com.webos.applicationManager/listLaunchPoints":
            return {"launchPoints": self.apps}
        if uri == "com.webos.applicationManager/getForegroundAppInfo":
            return {"appId": self.app}
        if uri == "system.launcher/launch":
            if p.get("id") not in [a["id"] for a in self.apps]:
                return "500 Application error"
            self.app = self.app if frozen else p["id"]
            return {"id": p["id"], "sessionId": "x"}
        if uri == "system.launcher/open":
            self.app = "com.webos.app.browser"
            return {"id": self.app, "sessionId": "x"} if p.get("target") else "500 Application error"
        if uri == "system.notifications/createToast":
            self.toasts.append(p.get("message"))
            return {"toastId": "t1"} if set(p) == {"message", "iconData", "iconExtension"} else "500 Application error"
        if uri in ("com.webos.service.tvpower/power/turnOffScreen", "com.webos.service.tvpower/power/turnOnScreen"):
            if self.dark == uri.endswith("OffScreen"):
                return "500 Application error"
            self.dark = not self.dark
            return {"state": "x"}
        if uri == "com.webos.media/getForegroundAppInfo":
            return {"foregroundAppInfo": [{"appId": self.app, "playState": self.play}] if self.play else []}
        if uri.startswith("media.controls/"):
            self.play = self.play and not frozen and {"play": "playing", "pause": "paused"}.get(uri.split("/")[1], self.play) or self.play
            return {}
        if uri == "tv/getCurrentChannel":
            return {"channelId": f"c{self.channel}"} if self.app == lg.LIVE_TV else "500 Application error"
        if uri in ("tv/channelUp", "tv/channelDown"):
            self.channel += 0 if frozen else 1 if uri.endswith("Up") else -1
            return {}
        if uri == "com.webos.service.networkinput/getPointerInputSocket":
            return {"socketPath": f"{'wss' if self.tls else 'ws'}://192.0.2.7:{self.port}/pointer/s3cr3t"}      # another address on purpose: BUCS has to stay at the checked one
        if uri == "system/turnOff":
            if self.mode == "stays on":
                return {}
            self.on = False
            if self.mode == "hangs up":
                self.server.close()
                self.on_hangup()
                return "cut"
            return {}
        return None


class Net(devdrive.Net):
    def __init__(self):
        super().__init__()
        self.woken, self.on_wake = [], None

    async def wake(self, mac):
        self.woken.append(mac)
        if self.on_wake:
            await self.on_wake()


def closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)      # ten times slower otherwise
        self.net, self.tv = Net(), FakeLG()
        await self.tv.start()
        self.addAsyncCleanup(self.stop)
        lg._refused.clear()
        # the plain server also stands in for port 3001: the secure greeting fails there at once and BUCS goes on to 3000
        for k, v in {"WS_PORT": self.tv.port, "WSS_PORT": self.tv.port, "CONNECT": 5.0, "ANSWER": 5.0, "STEP": 0.01, "SETTLE": 0.15, "OFF_WAIT": 0.3, "WAKE_WAIT": 0.3, "KEY_REST": 0.0, "PAIR_WAIT": 1.0}.items():
            p = mock.patch.object(lg, k, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(devdrive.DRIVERS, {"webostv": lg})
        p.start()
        self.addCleanup(p.stop)
        self.d = {"kind": "webostv", "name": "Living room", "host": "127.0.0.1", "client_key": KEY}

    def gone(self):
        """From here on nobody answers. Windows takes two seconds to say so, hence the short limit."""
        lg.CONNECT = 0.1                                 # the patch of asyncSetUp puts it back

    async def stop(self):
        with contextlib.suppress(Exception):
            await self.tv.stop()
        await self.net.shelf.close()

    async def look(self):
        return await devdrive.status(self.d, self.net)

    async def do(self, key, value=None):
        r = await devdrive.order(self.d, key, value, self.net)
        self.assertNotIn(KEY, json.dumps(r))
        return r


def keys(st) -> dict:
    return {c["key"]: c for c in st["controls"]}


class Look(Base):
    async def test_everything_the_tv_named(self):
        st = await self.look()
        k = keys(st)
        self.assertEqual((st["online"], st["detail"]), (True, "OLED55C1 is on, Set-top box, volume 12."))
        self.assertEqual(st["learned"], {"mac": MAC, "model": "OLED55C1"})
        self.assertEqual(st["state"], {"power": True, "screen": True, "volume": 12, "muted": False, "input": "HDMI_1", "app": "com.webos.app.hdmi1"})
        self.assertEqual((k["volume"]["value"], k["volume"]["min"], k["volume"]["max"]), (12, 0, 100))
        self.assertEqual((k["input"]["options"], k["input"]["value"]), ([["HDMI_1", "Set-top box"], ["HDMI_2", "HDMI 2"]], "HDMI_1"))
        self.assertEqual([o[0] for o in k["app"]["options"]], ["com.webos.app.livetv", "netflix", "com.webos.app.browser"])      # HDMI 2 is an input, so only there, where BUCS asks first
        self.assertEqual({x for x, c in k.items() if c.get("ask")}, {"power_off", "input", "screen_off"})
        for x in ("mute", "volume_up", "volume_down", "open_url", "message", "play", "pause", "stop", "up", "down", "left", "right", "ok", "back", "home", "more_keys"):
            self.assertIn(x, k)
        self.assertNotIn("channel_up", k)
        self.assertEqual((self.tv.faults, self.tv.prompts, self.tv.links), ([], 0, 1))
        self.assertNotIn(KEY, json.dumps(st))
        self.assertTrue({c["type"] for c in st["controls"]} <= devdrive.TYPES)

    async def test_only_what_it_can_do(self):
        self.tv.services, self.tv.version, self.tv.inputs, self.tv.out = ["api", "audio", "tv"], "4.4.0", [], "external_arc"
        self.tv.missing = {"com.webos.service.tvpower/power/getPowerState", "com.webos.media/getForegroundAppInfo", "com.webos.applicationManager/listLaunchPoints", "com.webos.service.networkinput/getPointerInputSocket"}
        k = keys(await self.look())
        self.assertEqual(set(k), {"volume_down", "volume_up", "mute"})
        self.tv.out = "lineout"
        self.assertEqual(set(keys(await self.look())), {"mute"})
        self.tv.out, self.tv.volume = "external_optical", -1
        self.assertEqual(set(keys(await self.look())), {"mute"})

    async def test_live_tv_and_dark_picture(self):
        self.tv.app, self.tv.dark = lg.LIVE_TV, True
        st = await self.look()
        self.assertEqual(st["detail"], "OLED55C1 is on, Live TV, picture off, volume 12.")
        self.assertIn("channel_up", keys(st))
        self.assertIn("screen_on", keys(st))
        self.assertNotIn("screen_off", keys(st))

    async def test_standby(self):
        self.tv.on = False
        st = await self.look()
        self.assertEqual((st["online"], st["state"], list(keys(st))), (True, {"power": False}, ["power_on"]))
        self.assertEqual((await self.do("volume", 5))["error"], "The TV is in standby. Switch it on first.")
        self.assertEqual(await self.do("power_off"), {"ok": True, "say": "The TV is already off."})
        self.assertNotIn("system/turnOff", [u for u, _ in self.tv.calls])

    async def test_nobody_there(self):
        await self.tv.stop()
        self.gone()
        st = await self.look()
        self.assertEqual((st["online"], st["controls"]), (False, []))
        self.d["mac"] = MAC
        self.assertEqual(list(keys(await self.look())), ["power_on"])
        self.assertIn("can't be reached", (await self.do("mute"))["error"])

    async def test_bad_answers(self):
        self.tv.mode = "garbage"
        self.assertEqual(await self.look(), {"online": None, "detail": lg.ODD, "controls": []})
        self.tv.mode = "silent"
        with mock.patch.object(lg, "ANSWER", 0.05):
            self.assertIs((await self.look())["online"], False)
            self.assertIn("did not answer in time", (await self.do("mute"))["error"])
        for mode in ("noise", "slow"):
            self.tv.mode = mode
            self.assertEqual((await self.look())["state"]["volume"], 12, mode)

    async def test_one_question_without_an_answer(self):
        self.tv.stuck = {"tv/getExternalInputList"}
        with mock.patch.object(lg, "ANSWER", 0.3):
            st = await self.look()
        self.assertNotIn("input", keys(st))
        self.assertIn("volume", keys(st))

    async def test_address_outside(self):
        self.d["host"] = "8.8.8.8"
        self.assertIn("own network", (await self.look())["detail"])


class Pairing(Base):
    async def test_accept(self):
        self.d.pop("client_key")
        st = await self.look()
        self.assertEqual((st["online"], st["auth"], st["controls"], self.tv.prompts), (True, False, [], 0))
        r = await lg.pair_start(self.d, self.net)
        self.assertTrue(r["ok"] and "Accept" in r["wait"] and self.tv.prompts == 0)
        self.tv.accept_after = 0.05
        r = await lg.pair_finish(self.d, None, self.net)
        self.assertEqual(r, {"ok": True, "secrets": {"client_key": KEY, "tls_pin": ""}, "learned": {"mac": MAC, "model": "OLED55C1"}})
        self.assertEqual((self.tv.prompts, self.tv.faults), (1, []))
        self.assertEqual(self.tv.hello["appName"], "BUCS")
        self.assertTrue((await lg.pair_finish({**self.d, "client_key": KEY}, None, self.net))["ok"])
        self.assertEqual(self.tv.prompts, 1)             # a good key needs no second question

    async def test_no_and_nobody(self):
        self.d.pop("client_key")
        self.tv.answer = "deny"
        self.assertIn("said no", (await lg.pair_finish(self.d, None, self.net))["error"])
        self.tv.answer = "nobody"
        with mock.patch.object(lg, "PAIR_WAIT", 0.05):
            self.assertIn("in time", (await lg.pair_finish(self.d, None, self.net))["error"])
        await self.tv.stop()
        self.gone()
        for f in (lg.pair_start(self.d, self.net), lg.pair_finish(self.d, None, self.net)):
            self.assertIn("LG Connect Apps", (await f)["error"])

    async def test_old_key_is_asked_once_only(self):
        self.d["client_key"] = "old"
        for _ in range(3):
            st = await self.look()
            self.assertEqual((st["auth"], st["detail"]), (False, lg.NOT_PAIRED))
        self.assertEqual((await self.do("mute"))["error"], lg.NOT_PAIRED)
        self.assertEqual(self.tv.prompts, 1)
        self.assertTrue((await lg.pair_finish(self.d, None, self.net))["ok"])

    async def test_still_starting(self):
        for self.tv.mode in ("booting", "just switched on"):
            st = await self.look()
            self.assertEqual((st["online"], st["controls"]), (True, []))
            self.assertIn("not ready", (await self.do("mute"))["error"])

    async def test_find(self):
        self.assertEqual(await lg.find("127.0.0.1", self.net), {"kind": "webostv", "host": "127.0.0.1", "name": "LG OLED55C1", "model": "OLED55C1", "sure": 3})
        self.assertEqual((self.tv.prompts, self.tv.faults), (0, []))
        self.tv.mode = "garbage"
        self.assertIsNone(await lg.find("127.0.0.1", self.net))
        await self.tv.stop()
        self.gone()
        self.assertIsNone(await lg.find("127.0.0.1", self.net))


class Orders(Base):
    async def test_sound(self):
        self.assertEqual(await self.do("volume", "30"), {"ok": True, "say": "Volume 30."})
        self.assertEqual(await self.do("volume_up"), {"ok": True, "say": "Volume 31."})
        self.assertEqual(await self.do("volume_down"), {"ok": True, "say": "Volume 30."})
        self.assertEqual(await self.do("mute", True), {"ok": True})
        self.assertEqual(await self.do("mute"), {"ok": True})
        self.assertEqual((self.tv.volume, self.tv.mute), (30, False))
        for bad in (101, -1, "loud", None, float("inf")):
            self.assertEqual((await self.do("volume", bad))["error"], "Choose a volume from 0 to 100.")
        self.tv.volume = 100
        self.assertIn("already", (await self.do("volume_up"))["say"])
        self.assertEqual(self.tv.faults, [])

    async def test_no_change_is_no_success(self):
        do = self.tv.do
        def lazy(uri, p):                                # it says yes and does nothing
            return {} if uri in ("audio/setVolume", "audio/volumeUp", "audio/setMute", "tv/switchInput", "system.launcher/launch", "media.controls/pause") else do(uri, p)
        self.tv.do = lazy
        for key, value in (("volume", 40), ("volume_up", None), ("mute", True), ("input", "HDMI_2"), ("app", "netflix"), ("pause", None)):
            r = await self.do(key, value)
            self.assertFalse(r["ok"], key)
            self.assertTrue(r["error"])

    async def test_other_loudspeaker(self):
        self.tv.out = "external_arc"
        self.assertIn("Louder", (await self.do("volume", 5))["error"])
        self.assertTrue((await self.do("volume_up"))["ok"])
        self.tv.out = "lineout"
        self.assertIn("Use that device", (await self.do("volume_up"))["error"])

    async def test_input_app_page_message(self):
        self.assertEqual(await self.do("input", "HDMI_2"), {"ok": True, "say": "The TV shows HDMI 2."})
        self.assertEqual(await self.do("app", "netflix"), {"ok": True, "say": "The TV shows Netflix."})
        self.assertEqual(await self.do("open_url", "https://example.org/a?b=1"), {"ok": True, "say": "The TV shows the page."})
        self.assertEqual([p for u, p in self.tv.calls if u.endswith("/open")], [{"target": "https://example.org/a?b=1"}])
        self.assertTrue((await self.do("message", "Dinner  is\nready"))["ok"])
        self.assertEqual(self.tv.toasts, ["Dinner is ready"])
        n = len(self.tv.calls)
        for key, value in (("input", "HDMI_9"), ("app", "com.webos.app.hdmi2"), ("open_url", "file:///etc"), ("open_url", "http://a:b@c/"), ("open_url", "http://x:99999/"), ("message", " "), ("message", "x" * 201), ("nothing", None), ("more_keys", "POWER")):
            self.assertFalse((await self.do(key, value))["ok"], key)
        self.assertFalse({u for u, _ in self.tv.calls[n:]} & {"tv/switchInput", "system.launcher/launch", "system.launcher/open", "system.notifications/createToast"})
        self.assertEqual((self.tv.buttons, self.tv.faults), ([], []))

    async def test_play_and_channel(self):
        self.assertEqual(await self.do("pause"), {"ok": True})
        self.assertEqual(await self.do("play"), {"ok": True})
        self.assertIs((await self.do("stop"))["sure"], False)
        self.tv.play = ""
        self.assertIs((await self.do("play"))["sure"], False)
        self.tv.app = lg.LIVE_TV
        self.assertEqual(await self.do("channel_up"), {"ok": True})
        self.assertEqual(self.tv.channel, 4)

    async def test_picture(self):
        self.assertEqual(await self.do("screen_off"), {"ok": True})
        self.assertEqual(await self.do("screen_off"), {"ok": True})
        self.assertEqual(await self.do("screen_on"), {"ok": True})
        self.assertFalse(self.tv.dark)
        self.tv.missing = {"com.webos.service.tvpower/power/turnOffScreen"}
        self.assertEqual((await self.do("screen_off"))["error"], "This TV can't do that.")

    async def test_remote_keys(self):
        for k in ("up", "ok", "home"):
            self.assertEqual(await self.do(k), lg.UNSURE)
        self.assertEqual(await self.do("more_keys", "7"), lg.UNSURE)
        async with lg.Link(self.d, self.net) as link:
            await link.sign_in(KEY)
            self.tv.buttons.clear()
            names = [v[0] for v in lg.KEYS.values()] + [n for n, _l in lg.MORE]
            for n in names:
                await link.button(n)
        self.assertEqual(self.tv.buttons, names)
        self.assertEqual(self.tv.faults, [])

    async def test_missing_right(self):
        with mock.patch.object(lg, "RIGHTS", [r for r in lg.RIGHTS if r != "CONTROL_INPUT_TV"]):
            self.assertIn("Press PAIR", (await self.do("input", "HDMI_2"))["error"])
        self.assertEqual(self.tv.app, "com.webos.app.hdmi1")

    async def test_cut_in_the_middle(self):
        do = self.tv.do
        self.tv.do = lambda uri, p: "cut" if uri == "audio/setMute" else do(uri, p)
        self.assertIn("ended the connection", (await self.do("mute", True))["error"])
        self.tv.do = lambda uri, p: "cut"
        self.assertIsNone((await self.look())["online"])


class Power(Base):
    async def test_off(self):
        self.assertEqual(await self.do("power_off"), {"ok": True, "say": "The TV is off."})
        self.assertFalse(self.tv.on)

    async def test_off_by_hanging_up(self):
        self.tv.mode, self.tv.on_hangup = "hangs up", self.gone
        self.assertEqual(await self.do("power_off"), {"ok": True, "say": "The TV is off."})

    async def test_stays_on(self):
        self.tv.mode = "stays on"
        self.assertIn("still on", (await self.do("power_off"))["error"])

    async def test_wake(self):
        self.assertIn("MAC", (await self.do("power_on"))["error"])
        self.d["mac"] = f"{MAC},AA:BB:CC:00:00:02"
        self.assertEqual(await self.do("power_on"), {"ok": True, "say": "The TV is already on."})
        self.assertEqual(self.net.woken, [])
        self.tv.on = False
        async def up():
            self.tv.on = len(self.net.woken) >= 4
        self.net.on_wake = up
        self.assertEqual(await self.do("power_on"), {"ok": True, "say": "The TV is on."})
        self.assertEqual(set(self.net.woken), {MAC, "AA:BB:CC:00:00:02"})
        self.tv.on, self.net.on_wake = False, None
        self.assertIn("did not come on", (await self.do("power_on"))["error"])


class Secure(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ctx = []
        for n in ("one", "two"):
            c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            c.load_cert_chain(*own_cert(tmp.name, n))
            self.ctx.append(c)
        self.safe = await FakeLG(self.ctx[0]).start()
        self.addAsyncCleanup(self.safe.stop)
        p = mock.patch.object(lg, "WSS_PORT", self.safe.port)
        p.start()
        self.addCleanup(p.stop)

    async def test_pin(self):
        r = await lg.pair_finish({**self.d, "client_key": ""}, None, self.net)
        self.assertRegex(r["secrets"]["tls_pin"], r"^[0-9a-f]{64}$")
        self.d.update(r["secrets"])
        self.assertTrue((await self.look())["controls"])
        self.assertEqual(await self.do("up"), lg.UNSURE)
        self.assertEqual((self.safe.buttons, self.tv.links), (["UP"], 0))
        # another television, or somebody in between: the key stays here
        port = self.safe.port
        await self.safe.stop()
        other = await FakeLG(self.ctx[1], port).start()
        self.addAsyncCleanup(other.stop)
        st = await self.look()
        self.assertEqual((st["auth"], st["controls"], other.hello), (False, [], None))
        self.assertIn("another certificate", (await self.do("mute"))["error"])
        # the secure way is gone: no fall back to the open one
        await other.stop()
        self.gone()
        self.assertIs((await self.look())["online"], False)
        self.assertEqual(self.tv.links, 0)

    async def test_nothing_in_the_log(self):
        root, seen = logging.getLogger(), []
        class H(logging.Handler):
            def emit(self, r):
                seen.append(r.getMessage())
        h, was = H(), root.level
        root.addHandler(h)
        root.setLevel(logging.DEBUG)
        try:
            await self.look()
            await self.do("mute")
        finally:
            root.removeHandler(h)
            root.setLevel(was)
        self.assertNotIn(KEY, "\n".join(seen))


if __name__ == "__main__":
    unittest.main()
