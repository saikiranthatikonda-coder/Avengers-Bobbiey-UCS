"""v10 HOME LINK: Home Assistant over its WebSocket. The server here speaks the documented protocol
(developers.home-assistant.io/docs/api/websocket); the same module is run against a real Home Assistant in
.github/workflows/integrations.yml."""

import asyncio
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import devices  # noqa: E402
import homelink  # noqa: E402
import websockets  # noqa: E402

STATES = {
    "light.kitchen_ceiling": ("off", {"friendly_name": "Kitchen ceiling"}), "light.kitchen_counter": ("on", {"friendly_name": "Kitchen counter", "brightness": 128}),
    "light.desk": ("off", {"friendly_name": "Desk lamp"}), "switch.freezer": ("on", {"friendly_name": "Freezer"}), "fan.bed": ("on", {"friendly_name": "Bed fan"}),
    "lock.back": ("locked", {"friendly_name": "Back door"}), "cover.garage": ("closed", {"friendly_name": "Garage", "device_class": "garage"}),
    "cover.blind": ("closed", {"friendly_name": "Office blind", "device_class": "blind"}), "climate.hall": ("heat", {"friendly_name": "Hallway", "temperature": 20, "current_temperature": 19.5}),
    "sensor.bed_t": ("21.5", {"friendly_name": "Bedroom climate", "device_class": "temperature", "unit_of_measurement": "°C"}),
    "script.party": ("off", {"friendly_name": "Party"}), "scene.movie": ("unknown", {"friendly_name": "Movie time"}), "person.owner": ("home", {"friendly_name": "Owner"}),
    "device_tracker.phone": ("not_home", {"friendly_name": "Phone"})}
AREAS = {"kitchen": "Kitchen", "bedroom": "Bedroom"}


class FakeHA:
    def __init__(self):
        self.calls, self.sock, self.token = [], None, "good"

    async def handler(self, ws):
        await ws.send(json.dumps({"type": "auth_required", "ha_version": "2026.12.1"}))
        a = json.loads(await ws.recv())
        if a["access_token"] != self.token:
            await ws.send(json.dumps({"type": "auth_invalid", "message": "Invalid access token"}))
            return
        await ws.send(json.dumps({"type": "auth_ok", "ha_version": "2026.12.1"}))
        self.sock = ws
        async for raw in ws:
            m = json.loads(raw)
            t, res = m["type"], None
            if t == "ping":                                   # the real server answers a ping with its own word (found with a real Home Assistant)
                await ws.send(json.dumps({"id": m["id"], "type": "pong"}))
                continue
            if t == "config/area_registry/list":
                res = [{"area_id": k, "name": v} for k, v in AREAS.items()]
            elif t == "config/device_registry/list":
                res = [{"id": "d1", "area_id": "bedroom"}]
            elif t == "config/entity_registry/list_for_display":
                res = {"entity_categories": {"0": "config"}, "entities": [{"ei": "light.kitchen_ceiling", "ai": "kitchen"}, {"ei": "light.kitchen_counter", "ai": "kitchen"},
                                                                          {"ei": "sensor.bed_t", "di": "d1"}, {"ei": "fan.bed", "di": "d1"}]}
            await ws.send(json.dumps({"id": m["id"], "type": "result", "success": True, "result": res}))
            if t == "subscribe_entities":
                self.sub = m["id"]
                await ws.send(json.dumps({"id": m["id"], "type": "event", "event": {"a": {k: {"s": s, "a": a, "c": "x", "lc": 1} for k, (s, a) in STATES.items()}}}))
            elif t == "call_service":
                self.calls.append((m["domain"], m["service"], m["service_data"], m["target"]["entity_id"]))
                new = {"turn_on": "on", "turn_off": "off", "unlock": "unlocked", "lock": "locked", "open_cover": "open"}.get(m["service"])
                plus = {"s": new} if new else {}
                if m["service_data"].get("brightness_pct"):
                    plus["a"] = {"brightness": round(m["service_data"]["brightness_pct"] * 2.55)}
                if m["service_data"].get("temperature"):
                    plus["a"] = {"temperature": m["service_data"]["temperature"]}
                await ws.send(json.dumps([{"id": self.sub, "type": "event", "event": {"c": {m["target"]["entity_id"]: {"+": plus}}}}]))


class Hub:
    def __init__(self):
        self.sent = []

    async def broadcast(self, m):
        self.sent.append(m)


class Live(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.ha, self.hub = FakeHA(), Hub()
        self.server = await websockets.serve(self.ha.handler, "127.0.0.1", 0)
        port = self.server.sockets[0].getsockname()[1]
        self.dev = {"id": "h1", "kind": "homeassistant", "name": "Home", "url": f"http://127.0.0.1:{port}", "token": "good"}

        async def target(d):
            return f"http://127.0.0.1:{port}", {}, True
        self.patch = mock.patch.object(devices, "target", target)
        self.patch.start()
        self.home = homelink.Home(self.dev, self.hub)
        self.task = asyncio.create_task(self.home.run())
        homelink.HOMES["h1"] = (self.home, self.task)

    async def asyncTearDown(self):
        self.task.cancel()
        homelink.HOMES.clear()
        self.patch.stop()
        self.server.close()

    async def until(self, f):
        for _ in range(150):
            if f():
                return True
            await asyncio.sleep(0.02)
        return False

    async def ready(self):
        self.assertTrue(await self.until(lambda: self.home.where), self.home.error)
        return self.home

    async def test_states_rooms_and_what_is_not_kept(self):
        h = await self.ready()
        self.assertEqual(h.states["light.kitchen_counter"]["s"], "on")
        self.assertEqual((h.room("light.kitchen_ceiling"), h.room("sensor.bed_t"), h.room("light.desk")), ("Kitchen", "Bedroom", ""))
        self.assertFalse([e for e in h.states if e.startswith(("person.", "device_tracker."))])      # where people are is nobody's business

    async def test_a_change_at_home_is_pushed(self):
        h = await self.ready()
        await self.ha.sock.send(json.dumps({"id": self.ha.sub, "type": "event", "event": {"c": {"light.desk": {"+": {"s": "on", "a": {"brightness": 255}}}}}}))
        self.assertTrue(await self.until(lambda: any((m.get("items") or {}).get("light.desk") == "on" for m in self.hub.sent)))
        self.assertEqual(h.say("light.desk"), "Desk lamp is on at 100%")

    async def test_sentences_do_and_report_the_real_state(self):
        await self.ready()
        st = {"rbac": {"role": "commander"}, "hub": self.hub}
        say = lambda t: homelink.intent(st, t, t.lower())  # noqa: E731
        self.assertEqual((await say("turn on the desk lamp"))["say"], "Desk lamp is on.")
        self.assertEqual((await say("Jarvis, dim the desk lamp to 30 percent"))["say"], "Desk lamp is on at 30%.")
        self.assertIn("2 things", (await say("switch off the kitchen lights"))["say"])
        self.assertIn("set to 22", (await say("set the hallway to 22 degrees"))["say"])
        self.assertEqual((await say("is the back door locked?"))["say"], "Back door is locked.")
        self.assertIn("21.5°C", (await say("what's the temperature in the bedroom?"))["say"])
        self.assertEqual({c[3] for c in self.ha.calls if c[1] == "turn_off"}, {"light.kitchen_ceiling", "light.kitchen_counter"})
        self.assertNotIn("talk_pending", st)

    async def test_everything_off_never_reaches_the_freezer(self):
        await self.ready()
        await homelink.intent({"rbac": {"role": "commander"}, "hub": self.hub}, "turn everything off", "")
        self.assertTrue(self.ha.calls)
        self.assertNotIn("switch.freezer", {c[3] for c in self.ha.calls})

    async def test_the_line_can_be_checked(self):
        h = await self.ready()
        await h.ask("ping", wait=2)

    async def test_what_is_already_so_is_said_at_once(self):
        await self.ready()
        st = {"rbac": {"role": "commander"}, "hub": self.hub}
        t0 = time.perf_counter()
        r = await homelink.intent(st, "turn on the kitchen counter", "")
        self.assertEqual(r["say"], "Kitchen counter is already on at 50%.")
        self.assertLess(time.perf_counter() - t0, 1)          # not three seconds of waiting for a change that never comes
        self.home.states["light.desk"]["a"]["friendly_name"] = "Desk lights"
        self.assertEqual((await homelink.intent(st, "turn off the desk lights", ""))["say"], "Desk lights are already off.")

    async def test_a_yes_or_no_is_answered_without_any_ai(self):
        await self.ready()
        import talk
        from agentos_tools import ToolRegistry
        reg = ToolRegistry()
        for t in homelink.tools():
            reg.register(t)
        st = {"rbac": {"role": "commander"}, "hub": self.hub, "agentos": mock.Mock(tools=reg)}
        await homelink.intent(st, "unlock the back door", "")
        r = await talk.on_operator(st, mock.Mock(text="yes", host=False, agent=None))             # v10.7: a device that may only see and ask opens no door
        self.assertEqual((self.home.states["lock.back"]["s"], "FULL CONTROL" in r["say"], "talk_pending" in st), ("locked", True, True))
        for word, host, say, state in (("no", False, "Okay, I won't.", "locked"), ("yes", True, "Back door is unlocked.", "unlocked")):
            await homelink.intent(st, "unlock the back door", "")
            with mock.patch.object(talk, "registry", lambda s: reg):
                r = await talk.on_operator(st, mock.Mock(text=word, host=host, agent=None))
            self.assertEqual((r["say"], self.home.states["lock.back"]["s"]), (say, state))
            self.assertNotIn("note", r)
            self.assertNotIn("talk_pending", st)

    async def test_opening_and_unlocking_ask_first(self):
        h = await self.ready()
        for t, eid in (("unlock the back door", "lock.back"), ("open the garage", "cover.garage"), ("run the party script", "script.party")):
            st = {"rbac": {"role": "commander"}, "hub": self.hub}
            r = await homelink.intent(st, t, t)
            self.assertTrue(r["say"].startswith("Shall I "), r)
            self.assertEqual(st["talk_pending"]["args"]["calls"][0][0], eid)
        self.assertFalse(self.ha.calls)
        self.assertIsNone(homelink.risky("cover.blind", "open_cover", h.states["cover.blind"]["a"]))
        self.assertTrue(homelink.risky("lock.back", "toggle"))

    async def test_yes_runs_it_and_an_agent_cannot_skip_the_question(self):
        await self.ready()
        from agentos_tools import ToolContext, ToolRegistry
        reg = ToolRegistry()
        for t in homelink.tools():
            reg.register(t)
        r = await reg.run("home_control", {"sentence": "unlock the back door"}, ToolContext(commander=True))
        self.assertFalse(r["ok"])
        self.assertFalse(self.ha.calls)
        r = await reg.run("home_control", {"calls": [["lock.back", "unlock", {}]]}, ToolContext(commander=True, approved=True))
        self.assertIn("unlocked", r["result"]["result"])
        self.assertEqual(reg.tools["home_control"].tier_for({"sentence": "turn on the desk lamp"}), "action")

    async def test_observer_and_unrelated_sentences(self):
        await self.ready()
        self.assertIn("commander", (await homelink.intent({"rbac": {"role": "observer"}}, "turn on the desk lamp", ""))["say"])
        for t in ("turn on dark mode", "open notepad", "what is the weather", "play some jazz", "turn off the agents", "is the server on", "open the global map", "run a security scan"):
            self.assertIsNone(await homelink.intent({"rbac": {"role": "commander"}}, t, t), t)
        self.assertFalse(self.ha.calls)

    async def test_wrong_token_is_said_plainly_and_not_hammered(self):
        self.task.cancel()
        bad = homelink.Home({**self.dev, "token": "old"}, self.hub)
        t = asyncio.create_task(bad.run())
        try:
            self.assertTrue(await self.until(lambda: "access token" in bad.error))
            self.assertFalse(bad.connected)
        finally:
            t.cancel()


if __name__ == "__main__":
    unittest.main()
