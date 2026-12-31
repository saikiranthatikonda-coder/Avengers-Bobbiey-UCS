"""EVERYDAY THINGS: the cards, chores, meters, sentences and routes, with an own small app. Nothing here leaves 127.0.0.1."""

import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx
from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import devdrive  # noqa: E402
import devices  # noqa: E402
import drv_ir  # noqa: E402
import dumbthings as du  # noqa: E402
import ircodes  # noqa: E402
import labels  # noqa: E402
import powersense  # noqa: E402
from devdrive import Trouble  # noqa: E402
from tests.test_drv_ir import FakeBroadlink  # noqa: E402

T0 = time.mktime((2026, 12, 7, 10, 0, 0, 0, 0, -1))
DAY = 86400


class Hub:
    def __init__(self):
        self.sent = []

    async def broadcast(self, m):
        self.sent.append(m)


class Case(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        p = Path(self.dir.name)
        self.t, now = T0, lambda: self.t
        self.hub = Hub()
        drv_ir._book, drv_ir._boxes = drv_ir.Book(p / "ir.json", now=now), {}
        du._things = None
        with mock.patch.object(du, "STORE", p / "things.json"), mock.patch.object(powersense, "STORE", p / "power.json"):
            self.th = du.get({"hub": self.hub})
        self.th.now = self.th.power.now = now
        self.addCleanup(setattr, du, "_things", None)
        self.addCleanup(setattr, drv_ir, "_book", None)

    def thing(self, name="Bedroom AC", load="ac", **k):
        return self.th.put({"name": name, "load": load, **k})


class Cards(Case):
    def test_a_thing_is_kept_changed_and_removed_with_all_it_had(self):
        t = self.thing(place="Bedroom", manual="https://example.com/m.pdf", warranty="2027-05-01", notes="Filter behind the flap")
        self.th.put({"place": "Hall"}, t["id"])
        again = du.Things({}, self.th.store)
        self.assertEqual((again.all[t["id"]]["place"], again.all[t["id"]]["notes"]), ("Hall", "Filter behind the flap"))
        r = drv_ir.book().add("box1", "Bedroom AC", "ac")
        self.th.all[t["id"]]["remote"] = r["id"]
        self.th.power.watch(t["id"], "Bedroom AC", "ac", "plug", "0")
        self.th.put({"name": "Hall AC"}, t["id"])
        self.assertEqual((r["name"], self.th.power.things[t["id"]]["name"]), ("Hall AC", "Hall AC"))
        self.th.remove(t["id"])
        self.assertEqual((self.th.all, drv_ir.book().remotes, self.th.power.things), ({}, {}, {}))

    def test_what_is_refused(self):
        t = self.thing()
        for b in ({"name": "  "}, {"name": "bedroom ac"}, {"name": "X", "load": "rocket"}, {"name": "Y", "manual": "javascript:alert(1)"}, {"name": "Y", "manual": 'https://a.b/"onx'}, {"name": "Z", "warranty": "soon"}):
            with self.assertRaises(Trouble, msg=str(b)):
                self.th.put(b)
        self.assertEqual(len(self.th.all), 1)
        t["remote"] = "r1"
        with self.assertRaises(Trouble):
            self.th.put({"load": "medical"}, t["id"])

    def test_chores(self):
        t = self.thing()
        j = self.th.job(t["id"], "Clean the filter", 30, last="2026-11-01")
        self.assertEqual([x["says"] for x in self.th.waiting()], ["due since 6 days"])
        self.th.done(t["id"], j["id"])
        self.th.done(t["id"], j["id"])
        self.assertEqual((self.th.waiting(), len(t["log"]), t["log"][0]["what"]), ([], 1, "Clean the filter"))
        with self.assertRaises(Trouble):
            self.th.job(t["id"], "Later", 30, last="2027-01-01")
        self.assertEqual([i["what"] for i in self.th.public(t, True)["ideas"]], ["Have it serviced"])

    async def test_a_reminder_comes_once_in_daytime_and_again_next_time(self):
        t = self.thing(warranty="2026-12-20")
        j = self.th.job(t["id"], "Clean the filter", 30, last="2026-11-07")
        self.t = T0 - 5 * 3600
        self.assertEqual(await self.th.remind(), 0, "never at five in the morning")
        self.t = T0
        self.assertEqual((await self.th.remind(), await self.th.remind()), (2, 0))
        self.assertEqual([n["text"] for n in self.th.news][-1], "Bedroom AC: clean the filter is due today.")
        self.th.done(t["id"], j["id"])
        self.t += 30 * DAY
        self.assertEqual(await self.th.remind(), 1)
        self.assertEqual(self.hub.sent[0], {"type": "things", "news": True}, "guests hear this line, so no name is in it")

    async def test_it_speaks_and_sends_only_when_that_was_switched_on(self):
        said, sent = [], []

        class Tts:
            enabled = True

            async def say(self, t):
                said.append(t)

        async def alert(state, title, text, url=""):
            sent.append(text)
        import links
        self.th.state.update(tts=Tts(), links=object())
        with mock.patch.object(links, "alert", alert):
            await self.th.say("x", "Washing machine", "done", "Washing machine has finished.")
            self.assertEqual((said, sent), ([], []))
            self.th.tell = {"voice": True, "alerts": True}
            await self.th.say("x", "Washing machine", "done", "Washing machine has finished.")
        self.assertEqual((len(said), len(sent)), (1, 1))


class Meters(Case):
    def meter(self):
        t = self.thing("Electricity meter", "other")
        self.th.meter(t["id"], "electricity", price=8)
        return t

    def test_readings_become_a_use_per_day(self):
        t = self.meter()
        for v in (4500, 4550.5, 4600):
            self.assertTrue(self.th.reading(t["id"], v)["ok"])
            self.t += 7 * DAY
        m = self.th.meter_public(t["meter"])
        self.assertAlmostEqual(m["per_day"], 49.5 / 7, places=2)
        self.assertAlmostEqual(m["cost"], 49.5 / 7 * 30.4 * 8, delta=0.1)

    def test_a_meter_never_runs_back_without_a_yes(self):
        t = self.meter()
        self.th.reading(t["id"], "4500")
        self.t += DAY
        r = self.th.reading(t["id"], "450")
        self.assertTrue(r["ask"])
        self.assertEqual(len(t["meter"]["readings"]), 1)
        self.th.reading(t["id"], "12", yes=True)
        self.t += DAY
        self.th.reading(t["id"], "20")
        self.assertEqual(self.th.rates(t["meter"]), [8.0], "the step to the new meter is not a use")

    def test_one_digit_too_many_is_asked(self):
        t = self.meter()
        for v in (4500, 4507, 4514):
            self.th.reading(t["id"], v)
            self.t += DAY
        self.assertIn("Is every digit right", self.th.reading(t["id"], 4921)["why"])
        self.assertTrue(self.th.reading(t["id"], "4521,5")["ok"])
        for bad in ("", "abc", "-5", "1e9", "12.3456", None):
            with self.assertRaises(Trouble, msg=str(bad)):
                self.th.reading(t["id"], bad)

    def test_a_correction_right_after_is_not_a_second_reading(self):
        t = self.meter()
        self.th.reading(t["id"], 4500)
        self.t += 60
        self.th.reading(t["id"], 4510)
        self.assertEqual([r["v"] for r in t["meter"]["readings"]], [4510.0])
        self.th.undo(t["id"])
        self.assertEqual(t["meter"]["readings"], [])

    def test_a_wrong_digit_put_right_at_once_is_no_new_meter(self):
        t = self.meter()
        for v in (4500, 4512, 4524):
            self.th.reading(t["id"], v)
            self.t += DAY
        self.th.reading(t["id"], 4539)
        self.t += 20
        r = self.th.reading(t["id"], 4536)
        self.assertTrue(r["ok"], r)
        self.assertEqual([x["v"] for x in t["meter"]["readings"]], [4500, 4512, 4524, 4536])
        self.assertFalse(any(x.get("new") for x in t["meter"]["readings"]))
        self.assertAlmostEqual(r["meter"]["per_day"], 12, places=1)
        self.t += 20
        self.assertTrue(self.th.reading(t["id"], 4400)["ask"], "below the reading of yesterday it is still asked")

    def test_the_last_reading_of_the_old_meter_stays(self):
        t = self.meter()
        for v in (4500, 4512):
            self.th.reading(t["id"], v)
            self.t += DAY
        self.th.reading(t["id"], 4524)
        self.t += 120
        r = self.th.reading(t["id"], 3)
        self.assertTrue(r["ask"])
        self.assertIn("4524", r["why"])
        self.th.reading(t["id"], 3, yes=True)
        self.assertEqual([(x["v"], bool(x.get("new"))) for x in t["meter"]["readings"]], [(4500, False), (4512, False), (4524, False), (3, True)])
        self.t += 60
        self.th.reading(t["id"], 5, yes=True)                                    # a wrong digit on the new meter
        self.assertEqual([(x["v"], bool(x.get("new"))) for x in t["meter"]["readings"]][2:], [(4524, False), (5, True)])

    def test_a_comma_that_groups_thousands(self):
        t = self.meter()
        r = self.th.reading(t["id"], "4,512")
        self.assertTrue(r["ask"], "4.512 or 4512: only the owner knows")
        self.assertIn("4512", r["why"])
        self.assertTrue(self.th.reading(t["id"], "4512,3")["ok"])
        self.assertEqual(du.understand("the electricity meter is at 4,512", self.th)["value"], "4512")
        self.assertEqual(du.understand("the electricity meter is at 1,23,456.7", self.th)["value"], "123456.7")

    def test_a_photo_gives_choices_and_the_one_that_fits_comes_first(self):
        t = self.meter()
        for v in (4500, 4507):
            self.th.reading(t["id"], v)
            self.t += DAY
        g = self.th.guesses(t["meter"], [("No. 88123456", 0.99), ("4 5 1 4.2 kWh", 0.9), ("230 V", 0.99)])
        self.assertEqual((g[0]["value"], g[0]["fits"]), (4514.2, True))
        self.assertEqual(self.th.guesses(t["meter"], [("kWh", 0.9), ("5A", 0.9)]), [])


class Sentences(Case):
    def setUp(self):
        super().setUp()
        self.ac = self.thing(place="Bedroom")
        self.j = self.th.job(self.ac["id"], "Clean the filter", 30, last="2026-12-01")
        self.w = self.thing("Washing machine", "washer")
        self.th.power.watch(self.w["id"], "Washing machine", "washer", "plug", "0")
        self.m = self.thing("Electricity meter", "other")
        self.th.meter(self.m["id"], "electricity")
        self.tv = self.thing("Hall TV", "tv")
        for t, k in ((self.ac, {"family": "daikin"}), (self.tv, {"table": "samsung"})):
            t["remote"] = drv_ir.book().add("box1", t["name"], t["load"], **k)["id"]

    def test_what_is_understood(self):
        f = lambda s: du.understand(s, self.th)      # noqa: E731
        for s, do, tid in (("Is the washing machine finished?", "run", self.w), ("is the washing machine still running", "run", self.w), ("How long will the washing machine take?", "run", self.w), ("how much power is the washing machine using", "use", self.w),
                           ("When did I last clean the AC filter?", "last", self.ac), ("I cleaned the AC filter", "done", self.ac), ("I've just cleaned the filter of the bedroom AC", "done", self.ac),
                           ("The electricity meter is at 4512.3", "reading", self.m), ("Set the bedroom AC to 23 degrees", "press", self.ac), ("turn off the bedroom AC", "press", self.ac), ("turn the hall TV on", "press", self.tv),
                           ("mute on the hall TV", "press", self.tv), ("Is the bedroom AC still under warranty?", "warranty", self.ac)):
            q = f(s)
            self.assertIsNotNone(q, s)
            self.assertEqual((q["do"], q["id"]), (do, tid["id"]), s)
        self.assertEqual(f("what is due at home?")["do"], "due")
        self.assertEqual(f("set the AC to 23")["value"], 23)

    def test_what_is_not_about_a_thing_goes_on_to_the_agents(self):
        for s in ("is the market open", "is the report done", "turn off the lights", "I cleaned the kitchen", "when did I last call Asha", "set the volume to 40", "set the bedroom AC to 45", "how much power does a fridge use", "bitcoin is at 90000",
                  "write a poem about the washing machine", "is the washing machine a good invention of the last century", "I changed my mind", "mute", "news on the hall TV", "clean the AC filter", "remind me to clean the AC filter", ""):
            self.assertIsNone(du.understand(s, self.th), s)

    async def test_reading_a_sentence_changes_nothing_until_it_runs(self):
        r = await du.intent({}, "I cleaned the AC filter", "")
        self.assertEqual(self.j["last"], "2026-12-01")
        self.assertIn("done today", await r["run"]())
        self.assertEqual(self.j["last"], "2026-12-07")
        self.assertEqual([(await du.intent({}, s, "")).get("private") for s in ("is the washing machine finished?", "how much power is the washing machine using", "what is due at home?")], ["own", "own", ""], "what runs says who is at home")
        a = await du.intent({}, "when did I last clean the AC filter?", "")
        self.assertIn("last done today", a["say"])

    async def test_a_doubtful_reading_is_not_kept_by_voice(self):
        self.th.reading(self.m["id"], 4500)
        self.t += DAY
        r = await du.intent({}, "the electricity meter is at 45", "")
        self.assertIn("never runs backwards", await r["run"]())
        self.assertEqual(len(self.m["meter"]["readings"]), 1)

    async def test_a_connected_television_is_not_mistaken_for_the_old_one(self):
        self.assertEqual(du.understand("mute on the TV", self.th)["id"], self.tv["id"])
        with mock.patch.dict(devices._devices, {"x": {"id": "x", "kind": "shelly", "name": "Bedroom TV", "load": "tv"}}, clear=True):
            self.assertIsNone(du.understand("mute on the TV", self.th))
            self.assertEqual(du.understand("mute on the hall TV", self.th)["id"], self.tv["id"])

    async def test_two_things_with_one_word_are_not_mixed_up(self):
        t = self.thing("Hall AC", "ac")
        self.assertEqual(du.understand("set the AC to 23", self.th)["id"], self.ac["id"], "only one of them has a remote")
        t["remote"] = drv_ir.book().add("box1", "Hall AC", "ac", family="lg")["id"]
        self.assertIsNone(du.understand("set the AC to 23", self.th))
        two = [t for t in self.th.all.values() if "AC" in t["name"]]
        self.assertIsNone(du.named("AC", two))
        self.assertEqual(du.named("hall AC", two)["name"], "Hall AC")


class Routes(Case):
    async def asyncSetUp(self):
        self.box = await FakeBroadlink().start()
        self.addCleanup(self.box.tr.close)
        self.host, self.chief, self.audit = True, True, []
        self.eyes = None

        async def audit(a, d):
            self.audit.append((a, d))

        async def links():
            return [{"url": "https://pc.example.ts.net/m", "secure": True}]
        app = FastAPI()
        ctx = {"state": self.th.state, "audit": audit, "commander": lambda: self.chief, "host_only": lambda r: self.host, "hands": lambda r: self.host, "links": links}
        app.include_router(du.build_router(ctx))
        self.c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.c.aclose)
        devs = {"box1": {"id": "box1", "kind": "irbox", "name": "Hall box", "host": "127.0.0.1", "port": self.box.port, "enabled": True}, "plug": {"id": "plug", "kind": "shelly", "name": "Iron plug", "host": "127.0.0.9", "enabled": True}}
        self.on, self.w, self.switched = True, 1000.0, []

        def plug(q: httpx.Request):
            if q.url.path == "/shelly":
                return httpx.Response(200, json={"gen": 2, "id": "made-up"})
            if "Switch.Set" in q.url.path or "Switch.Set" in q.content.decode():
                self.switched.append(str(q.url))
                self.on, self.w = False, 0.0
                return httpx.Response(200, json={"was_on": True})
            return httpx.Response(200, json={"switch:0": {"output": self.on, "apower": self.w, "aenergy": {"total": 5}}})
        for p in (mock.patch.dict(devices._devices, devs, clear=True), mock.patch.object(devices, "_TRANSPORT", httpx.MockTransport(plug)), mock.patch.dict(devdrive.DRIVERS, {"irbox": drv_ir})):
            p.start()
            self.addCleanup(p.stop)

    async def post(self, path, **b):
        r = await self.c.post("/api/things" + path, json=b)
        return r.status_code, r.json()

    async def test_a_guest_sees_no_notes_and_no_readings(self):
        t = self.thing("Side door", "door", notes="spare key under the pot 4711")
        m = self.thing("Electricity meter", "other")
        self.th.meter(m["id"], "electricity")
        self.th.reading(m["id"], 4500)
        for who, sees in ((True, True), (False, False)):
            self.host = who
            page, card = (await self.c.get("/api/things")).json(), (await self.c.get(f"/api/things/label/{t['label']}")).json()["card"]
            note = await self.c.post(f"/api/things/label/{t['label']}/done", json={"job": self.th.job(t["id"], f"Oil it {who}", 90)["id"]})
            self.assertEqual(["4711" in json.dumps(x) for x in (page, card, note.json())], [sees] * 3)
            self.assertEqual("4500" in json.dumps(page), sees)
            self.assertEqual(card["veiled"], not sees)

    async def test_nothing_that_matters_is_pressed_or_switched_without_a_yes(self):
        _, d = await self.post("/ir/remote", box="box1", name="Gate", load="door")
        b = drv_ir.book().button(drv_ir.book().get(d["remote"]["id"]), "OPEN", {"p": "nec", "a": 4, "c": 8})
        _, r = await self.post(f"/{d['id']}/press", key=b["id"])
        self.assertTrue(r["ask"])
        self.assertEqual(self.box.sent, [])
        _, r = await self.post(f"/{d['id']}/press", key=b["id"], yes=True)
        self.assertEqual((r["ok"], len(self.box.sent)), (True, 1))
        t = self.thing("Fridge", "fridge")
        await self.post(f"/{t['id']}/plug", dev="plug", ch="0")
        _, r = await self.post(f"/{t['id']}/off")
        self.assertTrue(r["ask"])
        self.assertEqual(self.switched, [])

    async def test_a_heater_takes_no_pasted_button_that_is_not_marked_as_off(self):
        _, d = await self.post("/ir/remote", box="box1", name="Heater", load="heater")
        rid, code = d["remote"]["id"], ircodes.to_broadlink(ircodes.button("nec", 4, 8)[1])
        import base64
        text = base64.b64encode(code).decode()
        c, r = await self.post("/ir/paste", remote=rid, label="POWER", text=text)
        self.assertEqual((c, drv_ir.book().get(rid)["buttons"]), (400, []), r)
        self.assertEqual((await self.post("/ir/paste", remote=rid, label="OFF", text=text, off=True))[0], 200)

    async def test_a_guest_does_not_learn_when_the_air_conditioner_was_used(self):
        _, d = await self.post("/ir/remote", box="box1", name="Bedroom AC", load="ac", family="lg")
        await self.post(f"/{d['id']}/press", key="on")
        self.assertGreater((await self.c.get("/api/things")).json()["remotes"][0]["ac"]["sent"], 0)
        self.host = False
        r = (await self.c.get("/api/things")).json()["remotes"][0]
        self.assertEqual((r["name"], r["ac"]), ("Bedroom AC", None))

    async def test_what_was_refused_leaves_nothing_behind(self):
        for b in ({"jobs": [{"what": ""}]}, {"jobs": "abc"}, {"jobs": [{"what": "Oil it"}], "meter": "bogus"}):
            code, _ = await self.post("", name="Fan", **b)
            self.assertEqual((code, self.th.all), (400, {}), b)
        self.assertEqual((await self.post("", name="Fan", jobs=[{"what": "Oil it", "every": 90}]))[0], 200)

    async def test_a_whole_life_of_a_remote(self):
        code, d = await self.post("/ir/remote", box="box1", name="Hall TV", load="tv")
        self.assertEqual(code, 200, d)
        rid, tid = d["remote"]["id"], d["id"]
        self.box.heard = ircodes.to_broadlink(ircodes.button("samsung", 7, 2)[1])
        code, d = await self.post("/ir/learn", remote=rid, label="power")
        self.assertEqual((code, d["button"]["label"]), (200, "POWER"), d)
        code, d = await self.post(f"/{tid}/press", key=d["button"]["id"])
        self.assertTrue(d["ok"])
        self.assertIn("no answer", d["say"])
        self.assertEqual(ircodes.read(ircodes.from_broadlink(self.box.sent[0]))["c"], 2)
        code, d = await self.post(f"/{tid}/press", key="nonsense")
        self.assertFalse(d["ok"])
        self.assertEqual([a for a, _ in self.audit], ["things.remote", "things.learn", "things.press", "things.press"])
        self.assertEqual((await self.c.get("/api/things")).json()["things"][0]["remote"], rid)

    async def test_an_air_conditioner_asks_or_sends_by_the_rule_of_devicesafe(self):
        _, d = await self.post("/ir/remote", box="box1", name="Bedroom AC", load="ac", family="lg")
        import devicesafe
        want = devicesafe.LOADS["ac"][1] == "ask"
        _, r = await self.post(f"/{d['id']}/press", key="on")
        self.assertEqual(bool(r.get("ask")), want)
        _, r = await self.post(f"/{d['id']}/press", key="on", yes=True)
        self.assertTrue(r["ok"])
        self.assertTrue(r["remote"]["ac"]["state"]["on"])

    async def test_a_heater_learns_only_off_and_gas_gets_no_remote(self):
        _, d = await self.post("/ir/remote", box="box1", name="Hall heater", load="heater")
        code, x = await self.post("/ir/learn", remote=d["remote"]["id"], label="POWER")
        self.assertEqual(code, 400)
        self.assertIn("switches off and nothing else", x["error"])
        code, x = await self.post("/ir/remote", box="box1", name="Gas valve", load="gas")
        self.assertEqual((code, "Gas valve" in [t["name"] for t in self.th.all.values()]), (400, False))

    async def test_only_the_commander_with_hands_may_change_and_only_he_sees_power(self):
        t = self.thing("Iron", "iron")
        self.th.power.watch(t["id"], "Iron", "iron", "plug", "0")
        await self.th.power.tick()
        await self.th.say(t["id"], "Iron", "long", "Iron has been in use for 20 minutes.")
        self.assertEqual(len((await self.c.get("/api/things")).json()["news"]), 1)
        self.host = False
        d = (await self.c.get("/api/things")).json()
        self.assertEqual((d["things"][0]["power"], d["news"], d["boxes"], d["plugs"]), (None, [], [], None))
        for path in ("", "/ir/remote", "/ir/learn", f"/{t['id']}", f"/{t['id']}/remove", f"/{t['id']}/off", f"/{t['id']}/press", "/forget", f"/{t['id']}/newlabel", "/tell"):
            self.assertEqual((await self.post(path, name="X"))[0], 403, path)
        for path in ("/plugs", "/labels", f"/{t['id']}/label"):
            self.assertEqual((await self.c.get("/api/things" + path)).status_code, 403, path)

    async def test_the_plug_of_a_forgotten_iron_goes_off_and_never_on(self):
        t = self.thing("Iron", "iron")
        _, d = await self.post(f"/{t['id']}/plug", dev="plug", ch="0")
        self.assertTrue(d["ok"], d)
        self.assertEqual(self.th.power.public(t["id"])["w"], 1000.0)
        _, d = await self.post(f"/{t['id']}/off")
        self.assertEqual((d["ok"], d["say"], len(self.switched)), (True, "Iron is off.", 1), d)
        self.assertIn("on=false", self.switched[0].lower())
        self.assertIn((await self.post(f"/{t['id']}/on"))[0], (404, 405))

    async def test_a_label_opens_a_card_and_changes_nothing(self):
        t = self.thing("Iron", "iron", notes="<b>hot</b>")
        self.th.job(t["id"], "Clean the plate", 30)
        before = json.dumps(self.th.all)
        for _ in range(3):
            d = (await self.c.get(f"/api/things/label/{t['label']}")).json()
        self.assertEqual((d["card"]["name"], d["card"]["keys"], self.audit, self.box.sent, self.switched), ("Iron", [], [], [], []))
        self.assertIn("never switches", d["card"]["safe"])
        self.assertEqual(json.dumps(self.th.all), before)
        self.assertEqual((await self.c.get("/api/things/label/AAAAAAAAAA")).status_code, 404)
        self.host = False                                    # the phone of the commander without FULL CONTROL
        code, d = await self.post(f"/label/{t['label']}/done", job=t["jobs"][0]["id"])
        self.assertEqual((code, d["card"]["jobs"][0]["done"]), (200, "today"))
        self.chief = False
        self.assertEqual((await self.post(f"/label/{t['label']}/done", job=t["jobs"][0]["id"]))[0], 403)

    async def test_a_new_label_makes_the_old_sticker_worthless(self):
        t = self.thing()
        old = t["label"]
        d = (await self.c.get(f"/api/things/{t['id']}/label")).json()
        self.assertEqual(d["label"]["url"], "https://pc.example.ts.net/label#" + old)
        await self.post(f"/{t['id']}/newlabel")
        self.assertEqual((await self.c.get(f"/api/things/label/{old}")).status_code, 404)
        self.assertEqual(len((await self.c.get("/api/things/labels")).json()["labels"]), 1)

    async def test_a_photo_without_the_add_on_says_so_and_is_kept_nowhere(self):
        t = self.thing("Water meter", "other")
        self.th.meter(t["id"], "water")
        r = await self.c.post(f"/api/things/{t['id']}/photo", content=b"picture")
        self.assertEqual((r.status_code, "Type the number" in r.json()["error"]), (409, True))

        async def read(state, data):
            return [("00123.4", 0.9)]
        with mock.patch.object(du, "read_photo", read):
            d = (await self.c.post(f"/api/things/{t['id']}/photo", content=b"picture")).json()
        self.assertEqual((d["guesses"][0]["value"], t["meter"]["readings"]), (123.4, []), "a person confirms it")
        self.assertEqual([p.name for p in Path(self.dir.name).iterdir() if p.suffix not in (".json",)], [])

    async def test_no_look_around_where_that_is_switched_off(self):
        async def around(*a, **k):
            raise AssertionError("it looked around")
        with mock.patch.dict("os.environ", {"BUCS_NO_SCAN": "1"}), mock.patch.object(drv_ir, "around", around):
            code, d = await self.post("/ir/find")
        self.assertEqual((code, d["found"]), (200, []))

    async def test_forget_deletes_the_readings_from_the_disk(self):
        t = self.thing("Iron", "iron")
        await self.post(f"/{t['id']}/plug", dev="plug", ch="0")
        self.assertIn('"dev"', self.th.power.store.read_text())
        _, d = await self.post("/forget")
        self.assertEqual(d["forgot"], 1)
        self.assertNotIn('"dev"', self.th.power.store.read_text())

    async def test_odd_orders_get_a_sentence_and_never_a_python_fault(self):
        t = self.thing()
        for path, b in (("/ir/remote", {"box": 5}), ("/ir/learn", {}), ("/ir/paste", {"remote": "x"}), (f"/{t['id']}/job", {"what": "x", "every": "soon"}), (f"/{t['id']}/job/none/done", {}), (f"/{t['id']}/reading", {"value": 5}), ("/nobody", {"name": "x"}),
                        (f"/{t['id']}/plug", {"dev": "box1"}), (f"/{t['id']}/record", {}), ("/ir/try", {"box": "box1", "family": "../x"}), ("/price", {"price": "much"})):
            code, d = await self.post(path, **b)
            self.assertEqual((code, d["ok"]), (400, False), path)
            for word in ("Error", "Traceback", "NoneType", "KeyError", "'"):
                self.assertNotIn(word, d["error"].replace("can't", "").replace("hand's", ""), path)

    async def test_the_summary_for_the_agents_has_no_history(self):
        t = self.thing("Iron", "iron")
        await self.post(f"/{t['id']}/plug", dev="plug", ch="0")
        s = json.dumps(du.summary(self.th))
        self.assertIn("Iron", s)
        for word in ("line", "days", "runs", t["label"]):
            self.assertNotIn(word, s)
        self.assertNotIn("power_now_w", json.dumps(du.summary(self.th, full=False)))


if __name__ == "__main__":
    unittest.main()
