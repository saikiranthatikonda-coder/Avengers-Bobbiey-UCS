"""v10.9: buttons that really control the connected device. What an order does decides whether BUCS asks; a device that does not obey says why; nothing is offered that does not work."""
import asyncio
import json
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BUCS_NO_SCAN", "1")      # never looks around in a real network, never touches the sound and the screen of this computer

import devdrive  # noqa: E402
import hearsout  # noqa: E402
import devices  # noqa: E402
import devices_net  # noqa: E402
import devicesafe  # noqa: E402

run = asyncio.run


class Safety(unittest.TestCase):
    def test_the_effect_decides_not_the_word(self):
        lock = {"kind": "esphome", "name": "Front door", "entities": "lock/front"}
        self.assertIsNone(devicesafe.asks(lock, "on", {"entity": "lock/front"}))
        for a in ("off", "toggle"):
            self.assertIn("unlocks", devicesafe.asks(lock, a, {"entity": "lock/front"}))
            self.assertIn("unlocks", devicesafe.asks(lock, a, {}), "without an entity the first one is meant")
        gate = {"kind": "esphome", "name": "Gate", "entities": "cover/gate"}
        self.assertIn("opens", devicesafe.asks(gate, "on", {"entity": "cover/gate"}))
        self.assertIsNone(devicesafe.asks(gate, "off", {"entity": "cover/gate"}))
        self.assertEqual(devicesafe.effect(lock, "off", {"entity": "lock/front"}), "unlock Front door (lock/front)")
        ha = {"kind": "homeassistant", "name": "Home"}
        for svc in ("unlock", "toggle"):
            self.assertTrue(devicesafe.asks(ha, svc, {"entity_id": "lock.front", "service": svc}))
        self.assertIsNone(devicesafe.asks(ha, "toggle", {"entity_id": "light.desk", "service": "toggle"}))

    def test_an_agent_is_asked_for_the_same_reason(self):
        import agentos_tools
        src = (ROOT / "agentos_tools.py").read_text(encoding="utf-8")
        self.assertIn("devicesafe.asks(d, act, p)", src)
        with mock.patch.dict(devices._devices, {"a1": {"id": "a1", "kind": "esphome", "name": "Door", "entities": "lock/front", "host": "192.168.1.9"},
                                                "b2": {"id": "b2", "kind": "shelly", "name": "Lamp", "host": "192.168.1.8"}}, clear=True):
            tools = {t.name: t for t in agentos_tools.build_tools({})} if hasattr(agentos_tools, "build_tools") else None
            tier = tools["device_control"].tier_fn if tools else tier_of(src)
            self.assertEqual(tier({"device_id": "a1", "action": "off", "params": {"entity": "lock/front"}}), "destructive")
            self.assertEqual(tier({"device_id": "a1", "action": "toggle"}), "destructive")
            self.assertEqual(tier({"device_id": "a1", "action": "on", "params": {"entity": "lock/front"}}), "action")
            self.assertEqual(tier({"device_id": "b2", "action": "off"}), "action")

    def test_the_words_read_and_state_open_no_door(self):
        ha = {"kind": "homeassistant", "name": "Home"}
        for a in ("read", "state", "status"):
            self.assertTrue(devicesafe.asks(ha, a, {"entity_id": "lock.front", "service": "unlock"}), a)
            self.assertIsNotNone(devicesafe.blocked({**ha, "load": "gas"}, a), a)
            with self.assertRaises(ValueError):
                devices.esphome_cmd("button/gate_open", a)
        self.assertIsNone(devicesafe.asks({"kind": "mqtt", "name": "M"}, "read"))

    def test_before_a_device_was_read_an_agent_is_asked(self):
        tier = tier_of((ROOT / "agentos_tools.py").read_text(encoding="utf-8"))
        with mock.patch.dict(devices._devices, {"c1": {"id": "c1", "kind": "cast", "name": "TV", "host": "192.168.1.9"}}, clear=True), mock.patch.dict(devices._status, {}, clear=True):
            self.assertEqual(tier({"device_id": "c1", "action": "quit"}), "destructive")
            self.assertEqual(tier({"device_id": "pc-screen-9", "action": "power"}), "destructive")
            devices._status["c1"] = {"online": True, "controls": [devdrive.control("volume", "slider", "VOLUME", 5)]}
            self.assertEqual(tier({"device_id": "c1", "action": "volume", "params": {"value": 9}}), "action")

    def test_no_agent_answers_the_question_on_the_page(self):
        js, hands = ((ROOT / "static" / f).read_text(encoding="utf-8") for f in ("devcontrols.js", "dashhands.js"))
        self.assertRegex(js, r'"dc-sure"; s\.setAttribute\("role", "alertdialog"\); s\.setAttribute\("data-own", ""\);')
        self.assertIn('e.closest("[data-own], [role=alertdialog]")', hands)
        self.assertIn("for (let x = [key, value, file]; x;", js, "what waits behind a file is not the file again")
        import dashhands
        for n in ("UNLOCK front door", "Print a test page", "disarm"):
            self.assertTrue(dashhands.WEIGHTY.search(n), n)

    def test_every_tool_of_every_agent_passes_one_door(self):
        """AI CORE's chat, an agent of one's own, a routine: whoever asks from a device that may only see and ask gets reading tools only."""
        import agentos_tools
        import rights
        reg, ran = agentos_tools.ToolRegistry(), []
        for name, tier in (("device_control", "action"), ("weather", "read"), ("look_at_screen", "read"), ("dashboard_controls", "read"), ("memory_remember", "action")):
            reg.register(agentos_tools.Tool(name, name, {"type": "object", "properties": {}}, tier, lambda a, c, n=name: ran.append(n) or "ok"))
        run = lambda n: asyncio.run(reg.run(n, {}, agentos_tools.ToolContext(commander=True, requester="t")))["ok"]
        token = rights.ORIGIN.set(("ph1", "Guest phone", False))
        try:
            self.assertEqual([n for n in reg.tools if run(n)], ["weather", "memory_remember"])
        finally:
            rights.ORIGIN.reset(token)
        self.assertEqual(ran, ["weather", "memory_remember"])
        self.assertTrue(all(run(n) for n in reg.tools))

    def test_the_question_says_what_will_happen(self):
        import talk
        C = devdrive.control
        with mock.patch.dict(devices._devices, {"c1": {"id": "c1", "kind": "cast", "name": "Lounge TV", "host": "192.168.1.9"}}, clear=True), \
                mock.patch.dict(devices._status, {"c1": {"online": True, "controls": [C("power", "toggle", "POWER", True), C("input", "choice", "Input", "a", options=[["a", "HDMI 1"], ["b", "HDMI 2"]])]}}, clear=True):
            self.assertEqual(talk.describe("device_control", {"device_id": "c1", "action": "power", "params": {"value": False}}), "switch off Lounge TV")
            self.assertIn("HDMI 2", talk.describe("device_control", {"device_id": "c1", "action": "input", "params": {"value": "b"}}))
            tier = tier_of((ROOT / "agentos_tools.py").read_text(encoding="utf-8"))
            self.assertEqual(tier({"device_id": "c1", "action": "power", "params": {"value": False}}), "destructive")
            self.assertEqual(tier({"device_id": "c1", "action": "power", "params": {"value": True}}), "action")

    def test_names_that_a_television_tells_are_text_from_outside(self):
        import talk
        self.assertTrue(talk._told_by_devices({"devices": [{"kind": "webostv"}]}))
        self.assertFalse(talk._told_by_devices({"devices": [{"kind": "shelly"}, {"kind": "pc"}]}))

    def test_a_phone_that_may_only_ask_gives_the_agent_no_hands(self):
        src = (ROOT / "agentos.py").read_text(encoding="utf-8")
        self.assertIn('for t in c.tools.list() if rights.tool_ok(t.name, t.tier)}', src)
        self.assertIn("allowed=only", src)

    def test_what_hangs_on_a_plug_decides_too(self):
        plug = {"kind": "shelly", "name": "Plug"}
        self.assertIsNone(devicesafe.asks(plug, "on"))
        self.assertIsNone(devicesafe.blocked(plug, "on"))
        self.assertTrue(devicesafe.asks({**plug, "load": "geyser"}, "on"))
        self.assertIsNone(devicesafe.asks({**plug, "load": "geyser"}, "off"))
        self.assertIsNone(devicesafe.blocked({**plug, "load": "heater"}, "off"))
        for a in ("on", "toggle"):
            self.assertIn("by hand", devicesafe.blocked({**plug, "load": "heater"}, a))
        for a in ("on", "off", "toggle"):
            self.assertIn("never switches it", devicesafe.blocked({**plug, "load": "medical"}, a))
        self.assertIsNone(devicesafe.blocked({**plug, "load": "gas"}, "read"))
        self.assertEqual(devicesafe.load_of({"load": "rocket"}), "", "an unknown word is no permission and no lock")

    def test_every_answer_that_is_no_yes_says_why(self):
        for code in (301, 302, 400, 401, 403, 404, 405, 418, 500, 503):
            t = devicesafe.reason(code, "The printer")
            self.assertTrue(t.startswith("The printer") and len(t) > 30, t)
            self.assertNotIn("—", t)
        self.assertIn("no such switch", devicesafe.reason(301))


def tier_of(src):
    """device_tier as it stands in agentos_tools.py, without starting the whole registry."""
    m = re.search(r"    def device_tier\(a\):.*?(?=\n\n    def )", src, re.S).group(0)
    ns = {"re": re}
    exec("\n".join(x[4:] for x in m.split("\n")), ns)      # noqa: S102 - our own source
    return ns["device_tier"]


class Fake:
    """A driver with a television behind it, for the wiring. The real drivers have their own tests with real protocols."""
    KINDS = {"faketv": {"label": "Fake TV", "control": True, "note": "", "fields": [devices.F_HOST], "pair": "code"}}

    def __init__(self):
        self.tv = {"power": True, "volume": 20, "input": "hdmi1"}
        self.calls, self.refuse = [], None

    async def status(self, d, net):
        if not d.get("token"):
            return {"online": True, "detail": "wants to be connected once", "auth": False, "controls": []}
        C = devdrive.control
        return {"online": True, "detail": "on", "learned": {"mac": "aa:bb:cc:dd:ee:ff"}, "controls": [
            C("power_off", "button", "POWER OFF", group="power", ask="the screen goes dark"), C("volume", "slider", "VOLUME", self.tv["volume"], min=0, max=50, group="sound"),
            C("mute", "toggle", "MUTE", False, group="sound"), C("input", "choice", "INPUT", self.tv["input"], options=[["hdmi1", "HDMI 1"], ["hdmi2", "HDMI 2"]], group="input", ask="the picture may go dark"),
            C("show", "media", "SHOW A PICTURE", group="play"), C("say", "text", "MESSAGE", group="play")]}

    async def order(self, d, key, value, net):
        self.calls.append((key, value))
        if self.refuse:
            raise self.refuse
        if key in self.tv:
            self.tv[key] = value
        return {"ok": True, "say": "Done."}

    async def pair_start(self, d, net):
        return {"ok": True, "wait": "Type the code that the TV shows."}

    async def pair_finish(self, d, code, net):
        return {"ok": True, "secrets": {"token": "tok-SECRET-123456789012", "evil": "x"}} if code == "A1B2C3" else {"ok": False, "error": "That code was not right."}


class Buttons(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tv, self.audits, self.role, self.requests = Fake(), [], {"commander": True, "host": True}, []

        async def audit(a, detail=""):
            self.audits.append((a, detail))

        def web(req):
            self.requests.append(req)
            if req.url.path == "/shelly":
                return httpx.Response(200, json={"type": "SHSW-1"})
            if req.url.path == "/status":
                return httpx.Response(200, json={"relays": [{"ison": False}]})
            return httpx.Response(301, headers={"location": "/wcd/index.html"})
        pcs = types.ModuleType("pcscreens")
        self.pcs = [{"id": "pc-screen-1", "name": "Built-in screen", "detail": "1920 × 1080", "controls": [devdrive.control("brightness", "slider", "BRIGHTNESS", 60, min=0, max=100, group="picture")]}]
        pcs.devices = lambda: self.pcs
        pcs.order = lambda i, k, v: self.audits.append(("pc", i, k, v)) or {"ok": True, "say": f"Brightness {v}."}
        for p in (mock.patch.object(devices, "STORE", Path(self.tmp.name) / ".update" / "devices.json"), mock.patch.object(devices, "_TRANSPORT", httpx.MockTransport(web)),
                  mock.patch.object(devices_net, "resolve", return_value=["192.168.1.40"]), mock.patch.dict(devdrive.DRIVERS, {"faketv": self.tv}), mock.patch.dict(devdrive.KINDS, Fake.KINDS),
                  mock.patch.dict(devices.ADAPTERS, Fake.KINDS), mock.patch.dict(devices._devices, {}, clear=True), mock.patch.dict(devices._status, {}, clear=True),
                  mock.patch.dict(devices._pc, {"items": [], "at": 0.0, "live": True}), mock.patch.dict(sys.modules, {"pcscreens": pcs})):
            p.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(mock.patch.stopall)
        app = FastAPI()
        app.include_router(devices.build_router({"state": {}, "audit": audit, "commander": lambda: self.role["commander"], "host_only": lambda r: self.role["host"]}))
        self.c = TestClient(app)

    def add(self, **b):
        r = self.c.post("/api/devices", json=b)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["device"]

    def tv_on(self):
        d = self.add(kind="faketv", host="192.168.1.40", name="Living room TV")
        return self.c.post(f"/api/devices/{d['id']}/pair", json={"code": "A1B2C3"}).json()["device"]

    def press(self, d, key, value=None, **more):
        return self.c.post(f"/api/devices/{d['id']}/press", json={"key": key, "value": value, **more}).json()

    def test_the_owners_printer_case_has_no_dead_button_and_a_reason(self):
        d = self.add(kind="http", url="http://192.168.1.40", name="Printer")
        self.assertEqual(d["controls"], [])
        d = self.add(kind="http", url="http://192.168.1.40", name="Box", on_path="/on")
        self.assertEqual([c["key"] for c in d["controls"]], ["on"])
        r = self.press(d, "on")
        self.assertFalse(r["ok"])
        self.assertIn("another page", r["error"])

    def test_a_text_is_never_a_file_of_this_pc(self):
        d = self.tv_on()
        f = Path(self.tmp.name) / "private.png"
        f.write_bytes(b"x")
        for v in (str(f), "\\\\host\\share\\a.png", "file:///C:/a.png"):
            self.assertIn("Choose a file", self.press(d, "show", v)["error"], v)
            r = self.c.post(f"/api/devices/{d['id']}/control", json={"action": "show", "params": {"value": v}})
            self.assertFalse(r.json().get("ok"), v)
        self.assertEqual(self.tv.calls, [])
        self.assertTrue(self.press(d, "show", "https://example.com/a.png")["ok"])

    def test_control_asks_too_when_nothing_was_read_yet(self):
        d = self.tv_on()
        devices._status.clear()
        r = self.c.post(f"/api/devices/{d['id']}/control", json={"action": "power_off"}).json()
        self.assertEqual((r["ok"], r["ask"], self.tv.calls), (False, True, []))
        r = self.c.post(f"/api/devices/{d['id']}/control", json={"action": "nonsense"}).json()
        self.assertIn("does not offer", r["error"])

    def test_an_edit_while_bucs_looks_or_the_tv_asks_is_kept(self):
        d = self.add(kind="faketv", host="192.168.1.40", name="TV")
        did = d["id"]

        async def finish(old, code, net):
            self.assertTrue((self.c2.post(f"/api/devices/{did}", json={"name": "Lounge TV", "room": "Lounge"})).json()["ok"])
            return {"ok": True, "secrets": {"token": "tok-NEW-1234567890123456"}, "learned": {"mac": "aa:bb:cc:00:11:22"}}
        self.c2 = TestClient(self.c.app)
        with mock.patch.object(self.tv, "pair_finish", finish):
            r = self.c.post(f"/api/devices/{did}/pair", json={"code": "x"}).json()
        now = devices._devices[did]
        self.assertEqual((r["ok"], now["name"], now["room"], now["token"], now["mac"]), (True, "Lounge TV", "Lounge", "tok-NEW-1234567890123456", "aa:bb:cc:00:11:22"))
        self.assertIn("tok-NEW", devices.STORE.read_text(encoding="utf-8"))

        async def look(old):
            devices._devices[did] = {**old, "name": "Mine", "load": "medical"}
            return {"id": did, "kind": "faketv", "name": "Lounge TV", "host": old["host"]}
        with mock.patch.object(devices, "better", look):
            asyncio.run(devices.refresh(did))
        self.assertEqual((devices._devices[did]["name"], devices._devices[did]["load"]), ("Mine", "medical"))

    def test_a_missing_driver_costs_no_device_and_no_key(self):
        self.tv_on()
        with mock.patch.dict(devices.ADAPTERS):
            del devices.ADAPTERS["faketv"]
            devices.load()
            self.assertEqual(devices._devices, {})
            devices.save()
        devices.load()
        self.assertEqual([x["token"] for x in devices._devices.values()], ["tok-SECRET-123456789012"])

    def test_words_for_a_switch_and_what_the_remote_did(self):
        C, d = devdrive.control, self.tv_on()
        dev = devices._devices[d["id"]]
        st = lambda on: {"online": True, "controls": [C("power", "toggle", "POWER", on, ask="the TV goes off" if on else None)]}
        now = {"on": False}

        async def status(dv, net):
            return st(now["on"])
        with mock.patch.object(self.tv, "status", status):
            devices._status[d["id"]] = st(False)
            self.assertTrue(asyncio.run(devices.press(dev, "power", "off"))["ok"])
            self.assertEqual(self.tv.calls[-1], ("power", False), "the word off is no yes")
            self.assertIn("on or off", asyncio.run(devices.press(dev, "power", "perhaps"))["error"])
            now["on"] = True                                        # switched on with the remote since the last look
            self.assertTrue(asyncio.run(devices.press(dev, "power", False))["ask"])
        with self.assertRaises(ValueError):
            asyncio.run(devices.control({"id": "h", "kind": "homeassistant", "name": "H", "load": "heater", "host": "192.168.1.2"}, "off", {"entity_id": "switch.x", "service": "turn_on"}))

    def test_an_edit_keeps_the_key_that_came_meanwhile(self):
        d = self.add(kind="faketv", host="192.168.1.40", name="TV")
        did, real = d["id"], devices.target

        async def target(x):
            devices._devices[did]["token"] = "tok-MEANWHILE-123456789"
            return await real(x)
        with mock.patch.object(devices, "target", target):
            self.assertTrue(self.c.post(f"/api/devices/{did}", json={"name": "Lounge"}).json()["ok"])
        self.assertEqual((devices._devices[did]["name"], devices._devices[did]["token"]), ("Lounge", "tok-MEANWHILE-123456789"))

        async def gone(x):
            devices._devices.pop(did)
        with mock.patch.object(devices, "target", gone):
            self.assertEqual(self.c.post(f"/api/devices/{did}", json={"name": "Back"}).status_code, 404)
        self.assertNotIn(did, devices._devices)

    def test_small_things_of_the_wiring(self):
        self.assertEqual(devices.words_of("off:switch", None), ("off", {}))
        self.assertEqual(devices.words_of("off:channel:0", None), ("off", {"channel": 0}))
        for own in ({"on_path": "/on"}, {"status_path": "/health"}, {"token": "abc"}):      # a page that is watched stays one
            with mock.patch.object(devdrive, "identify", side_effect=AssertionError("asked")):
                self.assertIsNone(asyncio.run(devices.better({"id": "n", "kind": "http", "url": "http://127.0.0.53/nas", **own})))
        C = devdrive.control
        d = self.tv_on()
        devices._status[d["id"]] = {"online": True, "controls": [C("power", "toggle", "POWER", True, ask="the TV goes off")]}
        self.assertTrue(asyncio.run(devices.press(devices._devices[d["id"]], "power", True))["ok"], "on while it is on needs no question about going off")
        devices._status[d["id"]] = {"online": True, "controls": [C("power", "toggle", "POWER", True, ask="the TV goes off")]}
        self.assertTrue(asyncio.run(devices.press(devices._devices[d["id"]], "power", False))["ask"])
        self.assertIn("timeout=30)", (ROOT / "devices.py").read_text(encoding="utf-8"), "longer than looking (6 s) and a driver (12 s), or an old status stays")

    def test_pairing_then_buttons_and_the_key_stays_here(self):
        d = self.add(kind="faketv", host="192.168.1.40", name="TV")
        self.assertEqual((d["controls"], d["pair"], d["status"]["auth"]), ([], "code", False))
        self.assertIn("code", self.c.post(f"/api/devices/{d['id']}/pair", json={}).json()["wait"])
        self.assertIn("not right", self.c.post(f"/api/devices/{d['id']}/pair", json={"code": "XXXXXX"}).json()["error"])
        r = self.c.post(f"/api/devices/{d['id']}/pair", json={"code": "A1B2C3"})
        self.assertEqual(len(r.json()["device"]["controls"]), 6)
        for t in (r.text, self.c.get("/api/devices").text, json.dumps(self.audits)):
            self.assertNotIn("SECRET", t)
        kept = json.loads(devices.STORE.read_text(encoding="utf-8"))["devices"][0]
        self.assertEqual((kept["token"], kept["mac"], "evil" in kept), ("tok-SECRET-123456789012", "aa:bb:cc:dd:ee:ff", False))
        r = self.c.post(f"/api/devices/{d['id']}", json={"name": "Big TV"}).json()["device"]
        self.assertEqual((r["name"], len(r["controls"])), ("Big TV", 6), "a new name does not cost the connection")
        self.role["host"] = False
        self.assertEqual(self.c.post(f"/api/devices/{d['id']}/pair", json={}).status_code, 403)

    def test_what_matters_asks_first_and_the_rest_does_not(self):
        d = self.tv_on()
        self.assertTrue(self.press(d, "volume", 35)["ok"])
        r = self.press(d, "power_off")
        self.assertEqual((r["ok"], r["ask"], r["why"]), (False, True, "the screen goes dark"))
        self.assertIn("Living room TV", r["what"])
        self.assertEqual(self.tv.calls, [("volume", 35)])
        self.assertTrue(self.press(d, "power_off", yes=True)["ok"])
        self.assertIn("HDMI 2", self.press(d, "input", "hdmi2")["what"])

    def test_values_stay_inside_what_the_device_said(self):
        d = self.tv_on()
        self.press(d, "volume", 900)
        self.assertEqual(self.tv.calls[-1], ("volume", 50))
        for k, v in (("volume", "loud"), ("input", "hdmi9"), ("say", "  "), ("self_destruct", 1)):
            n = len(self.tv.calls)
            r = self.press(d, k, v, yes=True)
            self.assertFalse(r["ok"])
            self.assertTrue(r["error"])
            self.assertEqual(len(self.tv.calls), n, k)

    def test_a_file_reaches_the_device_and_a_path_from_outside_never_does(self):
        d = self.tv_on()
        r = self.c.post(f"/api/devices/{d['id']}/file?key=show", content=b"JPEGDATA", headers={"x-name": "my%20photo.jpg"}).json()
        self.assertTrue(r["ok"], r)
        k, v = self.tv.calls[-1]
        self.assertEqual((k, v["name"], Path(v["path"]).read_bytes()), ("show", "my photo.jpg", b"JPEGDATA"))
        for bad in ({"path": "C:/Windows/win.ini"}, {"url": "file:///etc/passwd"}, {"data": "x"}):
            n = len(self.tv.calls)
            self.assertFalse(self.press(d, "show", bad)["ok"])
            self.assertEqual(len(self.tv.calls), n)
            r = self.c.post(f"/api/devices/{d['id']}/control", json={"action": "show", "params": {"value": bad}, "yes": True})
            self.assertEqual((r.status_code, len(self.tv.calls)), (400, n), "the older way neither")
            with self.assertRaises(ValueError):
                devices.outside(bad)
        self.assertIn("devices.outside(", (ROOT / "agentos_tools.py").read_text(encoding="utf-8"), "and an agent neither")
        self.press(d, "show", {"url": "https://example.com/a.jpg", "path": "C:/secret"})
        self.assertEqual(self.tv.calls[-1], ("show", {"url": "https://example.com/a.jpg"}))
        with mock.patch.object(devices, "MAX_FILE", 4):
            self.assertEqual(self.c.post(f"/api/devices/{d['id']}/file?key=show", content=b"12345").status_code, 413)
        self.assertEqual(len(list((devices.STORE.parent / "devfiles").iterdir())), 1, "what was refused leaves nothing behind")

    def test_faults_are_sentences(self):
        d = self.tv_on()
        for e, w in ((devdrive.Trouble("The cover is open. Close it."), "cover is open"), (ConnectionRefusedError(10061, "x"), "can't be reached"), (asyncio.TimeoutError(), "did not answer"), (KeyError("volume"), "can't read")):
            self.tv.refuse = e
            r = self.press(d, "volume", 10)
            self.assertFalse(r["ok"])
            self.assertIn(w, r["error"])
            self.assertNotRegex(r["error"], r"Error|Exception|10061|Traceback")

    def test_the_screens_of_this_pc_are_there_without_adding_them(self):
        j = self.c.get("/api/devices").json()
        self.assertEqual([p["name"] for p in j["pc"]], ["Built-in screen"])
        self.assertNotIn("pc-screen-1", [d["id"] for d in j["devices"]])
        self.assertTrue(self.press({"id": "pc-screen-1"}, "brightness", 140)["ok"])
        self.assertIn(("pc", "pc-screen-1", "brightness", 100), self.audits)

    def test_only_the_commander(self):
        d = self.tv_on()
        self.role["commander"] = False
        for u in ("press", "file?key=show", "pair"):
            self.assertEqual(self.c.post(f"/api/devices/{d['id']}/{u}", json={"key": "volume", "value": 1}).status_code, 403)

    def test_a_plug_with_a_heater_offers_off_only_and_a_medical_one_nothing(self):
        d = self.add(kind="shelly", host="192.168.1.40", name="Plug")
        self.assertEqual([(c["key"], c["type"]) for c in d["controls"]], [("channel:0", "toggle")])
        d = self.c.post(f"/api/devices/{d['id']}", json={"load": "heater"}).json()["device"]
        self.assertEqual([(c["key"], c["label"]) for c in d["controls"]], [("off:channel:0", "SWITCH OFF")])
        self.press(d, "off:channel:0")
        self.assertEqual(dict(self.requests[-2].url.params) if self.requests[-1].url.path == "/status" else dict(self.requests[-1].url.params), {"turn": "off"})
        self.assertEqual(self.c.post(f"/api/devices/{d['id']}/control", json={"action": "on"}).status_code, 400)
        d = self.c.post(f"/api/devices/{d['id']}", json={"load": "medical"}).json()["device"]
        self.assertEqual(d["controls"], [])

    def test_a_wrongly_named_device_becomes_what_it_is(self):
        d = self.add(kind="http", url="http://192.168.1.40", name="Printer in the hall")

        async def who(ip, net=None):
            self.assertEqual(ip, "192.168.1.40")
            return {"kind": "faketv", "model": "X1", "sure": 3}
        with mock.patch.dict(os.environ), mock.patch.object(devdrive, "identify", who):
            os.environ.pop("BUCS_NO_SCAN", None)
            devices._asked.clear()
            run(devices.refresh(d["id"]))
        n = devices._devices[d["id"]]
        self.assertEqual((n["kind"], n["name"], n["host"], n["model"]), ("faketv", "Printer in the hall", "192.168.1.40", "X1"))


class Spoken(unittest.TestCase):
    C = staticmethod(devdrive.control)

    def setUp(self):
        C = self.C
        self.devs = [
            {"id": "t1", "name": "Living room TV", "kind": "samsungtv", "room": "Living room", "controls": [C("power_off", "button", "POWER OFF", group="power"), C("volume", "slider", "VOLUME", 20, min=0, max=50),
             C("mute", "toggle", "MUTE", False), C("input", "choice", "INPUT", "h1", options=[["h1", "HDMI 1"], ["h2", "HDMI 2"]]), C("app", "choice", "APP", None, options=[["yt", "YouTube"], ["nf", "Netflix"]]), C("pause", "button", "PAUSE"),
             C("show", "media", "SHOW"), C("key_home", "button", "HOME")]},
            {"id": "t2", "name": "Bedroom TV", "kind": "webostv", "controls": [C("volume", "slider", "VOLUME", 10, min=0, max=100), C("mute", "toggle", "MUTE", False)]},
            {"id": "p1", "name": "NORTHWIND-multi-C300", "kind": "printer", "controls": [C("print_test", "button", "TEST PAGE"), C("print_text", "text", "PRINT A TEXT")]},
            {"id": "pc-screen-1", "name": "Built-in screen", "kind": "pc", "controls": [C("brightness", "slider", "BRIGHTNESS", 60, min=0, max=100)]},
            {"id": "pc-sound", "name": "Sound of this PC", "kind": "pc", "controls": [C("volume", "slider", "VOLUME", 30, min=0, max=100), C("mute", "toggle", "MUTE", False)]},
            {"id": "l1", "name": "Desk lamp", "kind": "shelly", "controls": [C("channel:0", "toggle", "SWITCH", False, group="power")]}]

    def test_an_order_with_a_name(self):
        import devspeak
        for text, want in {
            "mute the living room tv": ("t1", "mute", True), "Unmute the bedroom TV, please.": None, "unmute the bedroom TV please": ("t2", "mute", False),
            "turn off the living room TV": ("t1", "power_off", None), "switch the desk lamp on": ("l1", "channel:0", True), "turn on the desk lamp": ("l1", "channel:0", True),
            "set the volume of the bedroom TV to 30": ("t2", "volume", 30), "living room tv volume 50%": ("t1", "volume", 25), "turn up the bedroom tv": ("t2", "volume", 20),
            "volume down on the living room tv": ("t1", "volume", 15), "brightness 40": ("pc-screen-1", "brightness", 40), "set the brightness to 70 percent": ("pc-screen-1", "brightness", 70),
            "dim the screen": ("pc-screen-1", "brightness", 50), "print a test page": ("p1", "print_test", None), 'print "Hello World"': ("p1", "print_text", "Hello World"), "Print this: Milk and Bread": ("p1", "print_text", "Milk and Bread"),
            "switch the living room tv to hdmi 2": ("t1", "input", "h2"), "open youtube on the living room tv": ("t1", "app", "yt"), "pause the living room tv": ("t1", "pause", None),
            "show https://example.com/Cat.jpg on the living room tv": ("t1", "show", {"url": "https://example.com/Cat.jpg"}), "home on the living room tv": ("t1", "key_home", None)}.items():
            if want is None:
                continue
            u = devspeak.understand(text, self.devs)
            self.assertIsNotNone(u, text)
            self.assertNotIn("say", u, text)
            self.assertEqual((u["d"]["id"], u["key"], u["value"]), want, text)

    def test_a_test_never_gets_a_hand_on_this_computer(self):
        with mock.patch.dict(devices._pc, {"items": [], "at": 0.0, "live": False}):
            self.assertEqual(asyncio.run(devices.pc(force=True)), [])
        with mock.patch.dict(os.environ, {"BUCS_NO_SCAN": "1"}), mock.patch.dict(devices._pc, {"live": False}), mock.patch.object(devices.asyncio, "sleep", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(devices.start({}))
            self.assertFalse(devices._pc["live"])

    def test_the_phone_gets_sentences_that_are_understood(self):
        import devspeak
        C = self.C
        sign = {"dev": "s1", "name": "[Signage] Samsung Lobby", "kind": "smart", "controls": [C("power", "toggle", "POWER", True, group="power"), C("picture", "toggle", "PICTURE", True, group="power"), C("mute", "toggle", "MUTE", False)]}
        got = devspeak.sentences(sign)
        self.assertEqual([g["label"] for g in got], ["SWITCH IT OFF", "MUTE IT"])
        d = [{"id": "s1", "name": sign["name"], "kind": "samsungmdc", "controls": sign["controls"]}, *self.devs]
        self.assertEqual([(u["key"], u["value"]) for u in (devspeak.understand(g["say"], d) for g in got)], [("power", False), ("mute", True)])
        self.assertEqual([g["label"] for g in devspeak.sentences({"dev": "p1", "name": "NORTHWIND-multi-C300-0A-1B-2C", "kind": "smart", "controls": self.devs[2]["controls"]})], ["TEST PAGE"])
        self.assertEqual(devspeak.sentences({"dev": "x", "name": "Box", "kind": "smart", "controls": []}), [])

    def test_the_tv_is_the_tv_and_not_the_speaker(self):
        import devspeak
        C, vol = self.C, lambda v=20: self.C("volume", "slider", "VOLUME", v, min=0, max=100)
        lg = {"id": "lg", "name": "LG OLED55", "kind": "webostv", "label": "LG television (webOS)", "controls": [vol(), C("mute", "toggle", "MUTE", False)]}
        nest = {"id": "nest", "name": "Kitchen speaker", "kind": "cast", "label": "Chromecast, Google TV or Nest", "status": {"state": {"screen": False}}, "controls": [vol(), C("mute", "toggle", "MUTE", False)]}
        sonos = {"id": "so", "name": "Sonos One", "kind": "dlna", "label": "DLNA / UPnP screen or speaker", "controls": [vol()]}
        pc = {"id": "pc-1", "name": "Dell monitor", "kind": "pc", "label": "This PC", "controls": [C("brightness", "slider", "BRIGHTNESS", 60, min=0, max=100)]}
        for t in ("mute the tv", "set the tv volume to 60", "turn up the tv"):
            self.assertEqual(devspeak.understand(t, [lg, nest])["d"]["id"], "lg", t)
        self.assertIsNone(devspeak.understand("mute the tv", [nest]), "a speaker without a picture is no television")
        for t in ("brightness 40", "brightness up", "dim the screen"):
            self.assertEqual(devspeak.understand(t, [pc, sonos])["d"]["id"], "pc-1", t)
        self.assertEqual(devspeak.understand("mute the kitchen speaker", [lg, nest])["d"]["id"], "nest")

    def test_the_display_the_speaker_and_a_silent_tv(self):
        import devspeak
        C = self.C
        both = [C("volume", "slider", "VOLUME", 20, min=0, max=100), C("mute", "toggle", "MUTE", False), C("power", "toggle", "POWER", True, group="power")]
        sign = {"id": "s", "name": "Meeting room screen", "room": "Office", "kind": "samsungmdc", "label": "Samsung signage display", "controls": both}
        sonos = {"id": "so", "name": "Sonos One", "kind": "dlna", "label": "DLNA / UPnP screen or speaker", "controls": both[:2]}
        stick = {"id": "c", "name": "Chromecast", "kind": "cast", "label": "Chromecast, Google TV or Nest", "status": {"state": {"screen": True}}, "controls": both[:2]}
        lg = {"id": "lg", "name": "LG OLED55", "room": "Living room", "kind": "webostv", "label": "LG television (webOS)", "status": {"online": False, "detail": "does not answer now"}, "controls": []}
        inner = {"id": "p1", "name": "Built-in screen", "kind": "pc", "controls": [C("brightness", "slider", "BRIGHTNESS", 50, min=0, max=100)]}
        dell = {**inner, "id": "p2", "name": "DELL U2720Q"}
        for t in ("turn off the display", "turn off the signage", "turn off the office screen", "mute the display", "volume of the signage to 20", "turn up the display"):
            self.assertEqual(devspeak.understand(t, [sign, sonos, inner])["d"]["id"], "s", t)
        for t in ("mute the speaker", "turn up the speaker"):
            self.assertEqual(devspeak.understand(t, [stick, sonos])["d"]["id"], "so", t)
        for t in ("turn off the living room tv", "mute the lg tv", "mute the tv"):
            self.assertEqual(devspeak.understand(t, [lg, sonos, stick])["say"], "LG OLED55: does not answer now.", t)
        for t in ("brightness 40", "dim the screen"):
            self.assertEqual(devspeak.understand(t, [inner, dell])["d"]["id"], "p1", t)

    def test_it_and_me_are_no_app(self):
        import devspeak
        C = self.C
        tv = [{"id": "t", "name": "Living room TV", "kind": "samsungtv", "controls": [C("app", "choice", "APP", None, options=[["pv", "Prime Video"], ["tw", "Twitch"], ["yt", "YouTube"]])]},
              {"id": "pc-1", "name": "Screen", "kind": "pc", "controls": [C("input", "choice", "INPUT", "h1", options=[["h1", "HDMI 1"], ["dtv", "Digital TV"]])]}]
        for t in ("show me on the tv", "play it on the living room tv", "open this on the living room tv", "show this on the screen", "show it on the screen", "play something on the tv"):
            self.assertIsNone(devspeak.understand(t, tv), t)
        self.assertEqual(devspeak.understand("open prime video on the tv", tv)["value"], "pv")
        self.assertEqual(devspeak.understand("open prime on the tv", tv)["value"], "pv")

    def test_louder_starts_from_the_volume_of_now(self):
        import devspeak
        C, real = self.C, {"v": 40}
        d = {"id": "t", "kind": "webostv", "name": "Living room TV", "host": "192.168.1.9"}
        st = lambda v: {"online": True, "controls": [C("volume", "slider", "VOLUME", v, min=0, max=50)]}
        sent = []

        async def refresh(did):
            devices._status[did] = st(real["v"])

        async def press(dev, key, value=None, yes=False):
            sent.append((key, value))
            return {"ok": True}
        with mock.patch.dict(devices._devices, {"t": d}, clear=True), mock.patch.dict(devices._status, {"t": st(20)}, clear=True), mock.patch.object(devices, "refresh", refresh), mock.patch.object(devices, "press", press):
            asyncio.run(devspeak.intent({"rbac": {"role": "commander"}}, "turn up the living room tv"))
        self.assertEqual(sent, [("volume", 45)])

    def test_open_notepad_does_not_wait_for_the_monitors(self):
        import devspeak
        with mock.patch.object(devices, "pc", side_effect=AssertionError("the monitors were read")):
            for t in ("ok thanks", "open notepad", "show me the news", "start my day"):
                self.assertIsNone(asyncio.run(devspeak.intent({}, t)), t)

    def test_already_off_and_two_with_one_name(self):
        import devspeak
        C = self.C
        tv = lambda i, room, key: {"id": i, "name": "TV", "room": room, "kind": "webostv", "status": {"online": True}, "controls": [C(key, "button", key.upper(), group="power"), C("mute", "toggle", "MUTE", False)]}
        self.assertEqual(devspeak.understand("turn off the tv", [tv("a", "Bedroom", "power_on")])["say"], "TV is already off.")
        two = [tv("a", "Bedroom", "power_off"), tv("b", "Kitchen", "power_off")]
        self.assertEqual(devspeak.understand("mute the tv", two)["say"], "Which one: TV in Bedroom or TV in Kitchen?")
        for i, room in (("a", "bedroom"), ("b", "kitchen")):
            said = devspeak.sentences({"dev": i, "name": "TV", "kind": "smart", "controls": two[0]["controls"]}, two)
            self.assertEqual([s["say"] for s in said], [f"turn off {room} tv", f"mute {room} tv"])
            self.assertEqual({devspeak.understand(s["say"], two)["d"]["id"] for s in said}, {i})

    def test_two_televisions_are_a_question_and_talk_stays_talk(self):
        import devspeak
        self.assertIn("Which one", devspeak.understand("mute the tv", self.devs)["say"])
        for t in ("turn off the alarm", "what is on tv tonight?", "mute", "volume up", "pause the music", "turn it down", "how do I print from my phone?", "print money", "turn on the news", "open youtube", "is the living room tv good?", "turn up", "play some jazz",
                  "switch to claude", "stop computer use", "stop the task", "show the radar on the tv", "put alerts on all screens", "turn off the lights", "print the agenda for tomorrow", "set the brightness of the sun as an example"):
            self.assertIsNone(devspeak.understand(t, self.devs), t)

    def test_all_the_known_sentences_keep_their_meaning(self):
        import devspeak
        for line in (ROOT / "tests" / "fixtures" / "sentences.txt").read_text(encoding="utf-8").splitlines():
            rule, _, s = line.partition("|")
            if s and not line.startswith("#") and "devices" not in rule:
                self.assertIsNone(devspeak.understand(s, self.devs), s)


class HeardOut(unittest.TestCase):
    """A refusal that came before the request was read got lost on Windows now and then (11 of 1500)."""
    def run_it(self, messages, size, early=True):
        log = []

        async def app(scope, receive, send):
            if not early:
                while (await receive()).get("more_body"):
                    pass
            await send({"type": "http.response.start", "status": 403, "headers": []})
            await send({"type": "http.response.body", "body": b"no"})

        async def receive():
            log.append("read")
            if not messages:
                await asyncio.sleep(60)
            return messages.pop(0)

        async def send(m):
            log.append(m["type"].split(".")[-1])

        asyncio.run(hearsout.HearsOut(app)({"type": "http", "headers": [(b"content-length", str(size).encode())]}, receive, send))
        return log

    def test_the_request_is_read_before_the_answer(self):
        part = lambda more: {"type": "http.request", "body": b"x", "more_body": more}
        self.assertEqual(self.run_it([part(True), part(False)], 2), ["read", "read", "start", "body"])
        self.assertEqual(self.run_it([part(True), part(False)], 2, early=False), ["read", "read", "start", "body"])
        self.assertEqual(self.run_it([{"type": "http.disconnect"}], 2), ["read", "start", "body"])
        self.assertEqual(self.run_it([part(False)], 5_000_000), ["start", "body"])      # too much to wait for
        self.assertEqual(self.run_it([part(False)], 0), ["start", "body"])

    def test_somebody_who_never_sends_the_rest_does_not_hold_the_answer(self):
        with mock.patch.object(hearsout.HearsOut, "WAIT", 0.05):
            self.assertEqual(self.run_it([], 9), ["read", "start", "body"])


class SecondComputer(unittest.TestCase):
    """A computer that joined with the access code used to report without its key, and said "OK" while it was refused."""

    def test_it_reports_with_the_key_it_got_and_reads_the_answer(self):
        import http.server
        import threading

        import node_agent
        got = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["content-length"]))
                got.append(self.headers.get("x-fleet-token"))
                b = json.dumps({"ok": got[-1] == "right", **({} if got[-1] == "right" else {"error": "invalid fleet token"})}).encode()
                self.send_response(200)
                self.send_header("content-length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def log_message(self, *a):
                pass
        s = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        u = f"http://127.0.0.1:{s.server_port}/api/fleet/report"
        node_agent.report(u, "right", {"node_id": "n"})
        with self.assertRaises(node_agent.Refused):
            node_agent.report(u, "", {"node_id": "n"})
        self.assertEqual(got, ["right", ""])
        with tempfile.TemporaryDirectory() as td:
            cache = Path(td) / "token"
            cache.write_text("old", encoding="utf-8")
            probe = mock.Mock(sample=lambda: {"node_id": "n"}, platform="x", node_id="n")
            with mock.patch.object(node_agent, "TOKEN_CACHE", str(cache)), mock.patch.object(node_agent, "NodeProbe", return_value=probe), \
                    mock.patch.object(sys, "argv", ["node_agent.py", "--server", f"http://127.0.0.1:{s.server_port}"]), mock.patch.dict(os.environ):
                os.environ.pop("JARVIS_FLEET_TOKEN", None)
                self.assertEqual(node_agent.main(), 1, "it says that it has to join again, and does not go on pretending")
            self.assertEqual(got[-1], "old", "the kept key is the one that is sent")
            self.assertFalse(cache.exists())


class Bridges(unittest.TestCase):
    def test_a_new_hue_bridge_over_https_and_an_old_one_over_http(self):
        for new in (True, False):
            seen = []

            def h(req):
                seen.append(req.url.scheme)
                if (req.url.scheme == "https") != new:
                    raise httpx.ConnectError("no")
                return httpx.Response(200, json={"1": {"name": "Lamp", "state": {"on": True}}})
            d = {"id": "h", "kind": "hue", "name": "Hue", "host": "192.168.1.5", "token": "k" * 20}
            with mock.patch.object(devices, "_TRANSPORT", httpx.MockTransport(h)), mock.patch.object(devices_net, "resolve", return_value=["192.168.1.5"]):
                self.assertTrue(run(devices.check(d))["online"], new)
                self.assertTrue(run(devices.check(d))["online"])
            self.assertEqual(seen, ["https", "https"] if new else ["https", "http", "http"])

    def test_television_orders_through_home_assistant(self):
        _, p, b = devices.ha_service_call("media_player.tv", "select_source", {"source": "HDMI 2"})
        self.assertEqual((p, b["source"]), ("/api/services/media_player/select_source", "HDMI 2"))
        self.assertNotIn("source", devices.ha_service_call("media_player.tv", "select_source", {"source": {"x": 1}})[2])


class Page(unittest.TestCase):
    JS = (ROOT / "static" / "devcontrols.js").read_text(encoding="utf-8")

    def test_no_empty_refusal_any_more(self):
        a = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("refused this without a reason", a)
        self.assertIn("d.say", a[a.index("async function refusal"):][:500])

    def test_the_page_waits_for_the_device(self):
        self.assertNotIn("Math.random", self.JS)
        self.assertIn('say(box, "One moment…")', self.JS)
        i = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertLess(i.index("devcontrols.js"), i.index("/static/devices.js"))


if __name__ == "__main__":
    unittest.main()
