"""v11 · the last look before the release: what the texts promise and what the code does are the same. Made-up homes, days and files in temporary folders;
nothing asks the internet and nothing acts."""

import asyncio
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import devices  # noqa: E402
import devicesafe  # noqa: E402
import drv_ir  # noqa: E402
import dumbthings as du  # noqa: E402
import finder  # noqa: E402
import homelink  # noqa: E402
import horizon  # noqa: E402
import intelligence as xi  # noqa: E402
import intents  # noqa: E402
import memory  # noqa: E402
import movement  # noqa: E402
import normal  # noqa: E402
import odds  # noqa: E402
import powersense  # noqa: E402
import premortem  # noqa: E402
import proof  # noqa: E402
import rights  # noqa: E402
import smartgear  # noqa: E402
import tactical as T  # noqa: E402
import tracks  # noqa: E402
import tripwires as W  # noqa: E402
from tests import test_v101_sentences as old  # noqa: E402
from tests.test_tactical import Clock, engine, quake, world  # noqa: E402


async def silent(*a, **k):
    raise OSError("no internet in a test")


class Home(unittest.IsolatedAsyncioTestCase):
    """A heater is a heater, also when it comes through Home Assistant."""

    def setUp(self):
        self.h = homelink.Home({"id": "h1", "kind": "homeassistant", "name": "Home", "url": "http://127.0.0.1:1", "token": "t"})
        self.h.connected, self.h.sent = True, []
        names = {"switch.iron": "Iron", "switch.oven": "Oven", "climate.room": "Room heater", "switch.plug_3": "Plug 3", "switch.gas": "Gas heater", "switch.cpap": "CPAP", "switch.geyser": "Geyser", "light.oven": "Oven light",
                 "climate.hall": "Hallway", "switch.water": "Water heater", "scene.grill": "Grill party", "switch.poster": "Iron Man lamp"}
        self.h.states = {k: {"s": "off", "a": {"friendly_name": n}, "t": 0} for k, n in names.items()}

        async def ask(kind, wait=10, **kw):
            self.h.sent.append((kw["target"]["entity_id"], kw["service"]))
            self.h.states[kw["target"]["entity_id"]]["s"] = "on" if kw["service"] == "turn_on" else "off"
            self.h.changes += 1
        self.h.ask = ask
        homelink.HOMES["h1"] = (self.h, None)
        self.addCleanup(homelink.HOMES.clear)

    async def say(self, t):
        return (await homelink.intent({"rbac": {"role": "commander"}}, t, t))["say"]

    async def test_on_from_afar_is_refused_and_off_is_not(self):
        for t in ("turn on the iron", "turn on the oven", "turn on the room heater", "set the room heater to 25 degrees"):
            self.assertIn("on only by hand", await self.say(t), t)
        self.assertEqual(self.h.sent, [])
        for e in ("switch.iron", "climate.room"):
            self.h.states[e]["s"] = "on"
        await self.say("turn off the iron")
        await self.say("turn off the room heater")
        self.assertEqual(self.h.sent, [("switch.iron", "turn_off"), ("climate.room", "turn_off")])

    async def test_gas_and_medical_are_only_read(self):
        for t in ("turn off the gas heater", "turn on the cpap", "turn off the cpap"):
            self.assertIn("never switches it", await self.say(t), t)
        self.assertEqual(self.h.sent, [])

    async def test_a_geyser_asks_and_the_rest_goes_on_as_before(self):
        self.assertIn("Shall I", await self.say("turn on the geyser"))
        self.assertIn("Shall I", await self.say("turn on the water heater"))
        self.assertEqual(self.h.sent, [])
        for t in ("turn on plug 3", "turn on the oven light", "turn on the iron man lamp", "set the hallway to 21 degrees"):
            await self.say(t)
        self.assertEqual([e for e, _ in self.h.sent], ["switch.plug_3", "light.oven", "switch.poster", "climate.hall"])
        self.assertTrue(homelink.risky("scene.grill", "turn_on", {"friendly_name": "Grill party"}))

    async def test_no_other_way_leads_around_it(self):
        for svc, data in (("turn_on", {}), ("toggle", {}), ("set_hvac_mode", {"hvac_mode": "heat"}), ("set_temperature", {"temperature": 30})):
            with self.assertRaisesRegex(ValueError, "by hand"):                       # the page, an agent, a yes: all end here
                await self.h.call("climate.room", svc, data)
            with self.assertRaisesRegex(ValueError, "by hand"):                       # DEVICES sends over the other interface of Home Assistant
                await devices.control(self.h.dev, "read", {"entity_id": "climate.room", "service": svc, "data": data})
        self.assertIsNone(homelink.refused("climate.room", "set_hvac_mode", {"friendly_name": "Room heater"}, {"hvac_mode": "off"}))
        self.assertEqual(self.h.sent, [])

    async def test_the_switch_on_the_page_switches_a_heater_off(self):
        """The page sends "toggle" for everything."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        async def audit(*a):
            pass
        app = FastAPI()
        app.include_router(homelink.build_router({"commander": lambda: True, "audit": audit}))
        c = TestClient(app)
        r = c.post("/api/home/control", json={"entity_id": "switch.iron", "service": "toggle", "sure": True})
        self.assertEqual((r.status_code, r.json()["ok"]), (409, False))
        self.assertIn("by hand", r.json()["error"])
        self.h.states["switch.iron"]["s"] = "on"
        self.assertTrue(c.post("/api/home/control", json={"entity_id": "switch.iron", "service": "toggle"}).json()["ok"])
        self.assertEqual(self.h.sent, [("switch.iron", "turn_off")])

    async def test_a_gate_of_iron_is_no_iron(self):
        for e, n, s in (("cover.iron_gate", "Iron gate", "close_cover"), ("lock.gas_room", "Gas room", "lock"), ("vacuum.iron", "Iron", "start")):
            self.assertIsNone(homelink.refused(e, s, {"friendly_name": n}), n)
        self.assertIn("entity ID", homelink.refused("switch.iron", "turn_on", {"friendly_name": "Poster"}))        # a new name alone does not help, so the answer says both

    async def test_without_the_open_connection_its_name_is_asked_for(self):
        """DEVICES also works when the live connection to Home Assistant does not: "Plug 3" can be a heater there."""
        homelink.HOMES.clear()
        sent = []

        async def http(d, method, path, **kw):
            sent.append((method, path))
            return NS(status_code=200, json=lambda: {"attributes": {"friendly_name": "Room heater" if path.endswith("plug_3") else "Fan"}})
        with mock.patch.object(devices, "_http", http), mock.patch.object(devices, "_said", lambda d, r: {"ok": True}):
            with self.assertRaisesRegex(ValueError, "by hand"):
                await devices.control(self.h.dev, "turn_on", {"entity_id": "switch.plug_3"})
            self.assertEqual(sent, [("GET", "/api/states/switch.plug_3")])
            self.assertTrue((await devices.control(self.h.dev, "turn_off", {"entity_id": "switch.plug_3"}))["ok"])
            self.assertTrue((await devices.control(self.h.dev, "turn_on", {"entity_id": "switch.plug_4"}))["ok"])

    def test_what_a_name_says(self):
        for n, k in {"Heater1": "heater", "RoomHeater": "heater", "heater_2": "heater", "Heat lamp": "heater", "Electric blanket": "heater", "Bed lamp": "", "Iron gate": "", "kitchen_kettle": "cooker", "Hair dryer": "iron", "LPG valve": "gas", "Oxygen concentrator": "medical", "Water heater": "geyser", "Stove hood": "", "Living room": "", "Environment": "", "Las Vegas sign": "", "Fan": ""}.items():
            self.assertEqual(devicesafe.load_by_name(n), k, n)


class Private(unittest.TestCase):
    def test_a_list_of_passwords_is_known_by_its_name(self):
        for n in ("MyPasswords.txt", "mypassword.txt", "logins.txt", "PINs.docx", "pwd.txt", "netbanking.txt", "ssh keys.txt", "AuthKey_AB12.p8", "Kennwörter.txt", "login details.xlsx", "login.txt", "Bank login.docx", "wifipasswords.txt", "passwordlist.xlsx", "user id.txt", "mpin.txt", "internet banking.txt"):
            self.assertTrue(finder.private(n), n)
        for n in ("pinterest.txt", "opinion.docx", "spinning.md", "shopping.txt", "login page.html", "login.html", "spin.txt", "TopInsights.docx", "invoice PW12.pdf"):
            self.assertFalse(finder.private(n), n)

    def test_please_does_not_open_a_prediction_to_everybody(self):
        m = memory.OperatorMemory.__new__(memory.OperatorMemory)
        m.data, m.save = {"patterns": {"voice_commands": {}}}, lambda: None
        for end in ("with 60% please", "with 60%, please.", "with 60%", "with 60 percent please"):
            t = "I predict that Banana wins by Saturday " + end
            self.assertTrue(rights.words(t), t)
            m.record_command(t)
        self.assertEqual(m.data["patterns"]["voice_commands"], {})
        self.assertFalse(rights.words("what is the weather please"))

    def test_no_marked_aircraft_is_kept_not_even_a_military_one(self):
        a = {"hex": "ae0001", "lat": 18.5, "lon": 73.9, "seen_pos": 1, "flight": "RCH1", "alt_baro": 30000}
        self.assertEqual([len(tracks.from_adsb({"ac": [{**a, "dbFlags": f}]}, time.time())) for f in (0, 1, 4, 8, 5, 9)], [1, 1, 0, 0, 0, 0])


class Picture(unittest.IsolatedAsyncioTestCase):
    """TACTICAL ANALYSIS: options that fit, one thing once, and something for the AI when there is something."""

    def setUp(self):
        self.clock = Clock()
        self.now = self.clock.t

    def opts(self, src, kind, title, sev=2):
        return T.options(T.sig(src, "x", kind, title, sev, self.now), {})

    def test_memory_is_no_security_hole(self):
        for t, want in (("Memory critical — 97%", "takes the most memory"), ("CPU saturation — 99%", "processor"), ("Disk nearly full — 96%", "Make room")):
            o = self.opts("threats", "load", t, 3)
            self.assertIn(want, o[0]["title"])
            self.assertNotIn("gap", " ".join(x["title"] + x["unknown"] for x in o))
        self.assertIn("close the gap", self.opts("threats", "threat", "Open port 3389")[0]["title"])

    def test_a_new_appointment_does_not_collide_and_news_is_not_watched(self):
        o = self.opts("agenda", "agenda", "New: Breakfast today 08:30", 0)
        self.assertNotRegex(" ".join(x["title"] + x["cost"] + x["unknown"] for x in o), "Settle|one side|matters more")
        self.assertFalse(any("wire" in x["do"] for x in o))
        self.assertIn("wire", self.opts("agenda", "agenda", "Moved: Breakfast", 1)[-1]["do"])
        self.assertIn("Settle", self.opts("agenda", "clash", "A and B overlap", 1)[0]["title"])

    async def test_one_overlap_stands_there_once(self):
        st, tmp = world(self.clock)
        a = datetime.now() + timedelta(minutes=70)
        st["agenda"].set_events([{"title": "Site visit", "start": a, "duration_min": 60, "attendees": []}, {"title": "Budget review", "start": a + timedelta(minutes=30), "duration_min": 60, "attendees": []}])
        ev = {"category": "operations", "severity": "medium", "title": 'Schedule conflict: "Site visit" overlaps "Budget review"', "ts": self.now, "source": "agenda"}
        mem = {"category": "system", "severity": "high", "title": "Memory critical — 97%", "ts": self.now, "source": "this PC"}
        st["threats"] = NS(events=[ev, mem], _stage=lambda e: "active")
        v = engine(st, tmp, self.clock).view(await st["tactical"].fresh())
        hit = [i for i in v["items"] if "Budget review" in i["title"] and "overlap" in i["title"]]
        self.assertEqual([(i["src"], i["also"]) for i in hit], [("agenda", ["THREAT MONITOR"])])
        self.assertEqual({s["key"]: s["n"] for s in v["sources"]}["threats"], 2)                    # what it found, not what was left after joining
        self.assertEqual(next(i for i in v["items"] if i["src"] == "threats")["kind"], "load")

    def test_the_ai_gets_the_world_when_your_own_day_fills_the_top(self):
        row = {"title": "x", "sev_label": "LOW", "score": 50, "km": None, "dir": "", "detail": "", "change": "", "conf": "", "via": "", "src": "agenda", "own": True, "private": True}
        far = {**row, "id": "q", "title": "M 6.4 quake off Chile", "own": False, "private": False, "km": 16000}
        view = {"items": [{**row, "id": str(i)} for i in range(12)] + [far], "dark": [], "place": None}
        facts, left = T.Tactical.facts(view, False)
        self.assertEqual(([f["sig"] for f in facts], left), (["q"], 12))
        self.assertEqual(len(T.Tactical.facts(view, True)[0]), 12)

    async def test_nothing_to_send_says_what_to_do(self):
        st, tmp = world(self.clock)
        st["agenda"].set_events([{"title": "Site visit", "start": datetime.now() + timedelta(minutes=40), "duration_min": 60, "attendees": []}])
        e = engine(st, tmp, self.clock)
        with mock.patch.object(e, "_ai_ready", lambda: {"on": True, "here": False, "name": "Cloud"}):
            r = await e.explain()
        self.assertFalse(r["ai"])
        self.assertIn("Tick the box", r["note"])


class Plans(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = Clock(datetime(2027, 1, 13, 10, 0).timestamp())
        self.st, tmp = world(self.clock)

        async def nowhere(*a):
            return None
        self.t = self.st["tripwires"] = W.Tripwires(self.st, store=tmp / "t.json", now=self.clock, find=nowhere)

    async def test_an_unknown_place_is_said_also_aloud(self):
        r = await self.t.propose("picnic in Lalbagh tomorrow from 10 to 2")
        self.assertIn("no place called “Lalbagh”", r["note"])
        r = await W.intent(self.st, "set a tripwire for the picnic in Lalbagh tomorrow from 10 to 2", "")
        self.assertIn("Lalbagh", await r["run"]())

    async def test_what_nobody_measures_is_listed_without_an_if(self):
        o = lambda s: W.draft(s, self.st, self.clock.t)["open"]                       # noqa: E731
        self.assertEqual(o("picnic tomorrow from 3 to 6 pm, the client is in a good mood"), ["the client is in a good mood"])
        self.assertEqual(o("picnic tomorrow from 3 to 6 pm, with the kids"), [])
        self.assertEqual(o("Video call with the client tomorrow at 4 pm if the line holds"), [])      # two wires watch exactly that

    async def test_two_broken_ones_are_two(self):
        src = (ROOT / "static" / "tactical.js").read_text(encoding="utf-8")
        self.assertNotIn("does not hold already now", src + (ROOT / "tripwires.py").read_text(encoding="utf-8"))
        self.assertIn("r.broken.join", src)


class Powers(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    async def test_with_odds_off_every_question_about_rain_gets_the_forecast(self):
        st = old.world()
        st["odds"] = odds.Odds(st, store=self.dir / "o.json", fetch=silent)

        async def place(state, name):
            return {"lat": 18.5, "lon": 73.9, "name": name or "Pune"}
        with mock.patch.object(xi, "place_of", place):
            for q in ("what are the odds of rain tomorrow", "what are the odds it stays dry tomorrow", "how likely is it that it rains tomorrow", "what is the chance of rain tomorrow afternoon"):
                say = await (await xi.intent(st, q, q))["run"]()
                self.assertIn("%", say, q)
                self.assertIn("whole day", say, q)
                self.assertIn("under ODDS", say, q)
            say = await (await xi.intent(st, "what are the odds of wind over 40 km/h tomorrow", ""))["run"]()
        self.assertNotIn("forecast for the whole day", say)                            # the forecast does not know that

    def test_fifteen_percent_is_not_likely(self):
        h = lambda p, mm: horizon.flags_for([{"rain_prob": p, "rain_mm": mm, "t": 0}])[0]["text"]      # noqa: E731
        self.assertIn("Some rain possible: up to 15%", h(15, 1.1))
        self.assertIn("Rain likely: up to 60%", h(60, 0.2))

    async def test_the_tile_says_what_the_card_says(self):
        now = datetime.now().replace(hour=0, minute=1).timestamp()
        evs = [{"id": str(i), "title": f"Visit {i}", "start": now + i * 3600, "end": now + i * 3600 + 1800, "place": f"Street {i}", "online": False, "flight": "", "source": "x"} for i in range(1, 4)]

        async def wet(e):
            return {x["id"]: ["Rain likely: up to 80% chance, 9.0 mm"] for x in evs}
        p = premortem.Premortem({}, store=self.dir / "p.json", battery=lambda: None, forecast=wet)
        p.events = lambda day: evs
        st = {"premortem": p}
        self.assertEqual(xi.day(st)["top"]["name"], "The way there")
        d = await p.look()
        self.assertEqual((d["top"]["name"], xi.day(st)["top"]["name"]), ("The weather", "The weather"))
        evs = evs[:2]
        self.assertEqual(xi.day(st)["n"], 2)                                           # another day: the old look does not count
        self.assertIn("Only one appointment.", premortem.build(evs[:1], weather={"1": ["Heat: feels like 41°C"]})["say"])

    def test_a_tenth_of_the_usual_is_a_range_not_the_same(self):
        j = {"known": True, "odd": False, "median": 43.0, "low": -10.0, "high": 95.0, "against": "your usual Thursday night"}
        self.assertEqual(normal.sentence("Sending", " KB/s", 4.4, j, True), "Within the range of your usual Thursday night: 0 KB/s to 95 KB/s.")
        self.assertIn("around 43", normal.sentence("Sending", " KB/s", 40, j, True))

    def test_an_appointment_reads_like_one(self):
        e = {"ok": True, "title": "Agenda", "connected": True, "events_added_in_bucs": 0, "events": [{"title": "Breakfast with the architect", "minutes_until": 183.5, "duration_min": 45, "location": "Koregaon Park", "attendee_count": 0, "start": "2026-12-31T08:30"}]}
        self.assertEqual([f["text"] for f in proof.facts_of([e])], ["events: Thu 31 Dec 2026, 08:30 Breakfast with the architect, 45 min, Koregaon Park"])

    def test_a_wrong_figure_in_a_pasted_text_is_named(self):
        r = proof.check("The deposit was 90,000 rupees.", [{"text": "The deposit was 75,000 rupees.", "source": "contract"}])
        self.assertEqual(r["sentences"][0]["verdict"], "struck")
        self.assertRegex(r["sentences"][0]["why"][0], "no source has “90,000")


class Things(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        d = Path(d.name)
        drv_ir._book, du._things = drv_ir.Book(d / "ir.json"), None
        for p in (mock.patch.object(du, "STORE", d / "things.json"), mock.patch.object(powersense, "STORE", d / "power.json")):
            p.start()
            self.addCleanup(p.stop)
        self.th = du.get({})
        self.addCleanup(lambda: (setattr(drv_ir, "_book", None), setattr(du, "_things", None)))

    async def test_a_machine_without_a_plug_says_what_is_missing(self):
        self.th.put({"name": "Washing machine", "load": "washer", "place": "Utility room"})
        for q in ("is the washing machine done", "how much power does the washing machine use"):
            self.assertIn("no plug that measures it", await du.answer(du.understand(q, self.th), self.th), q)
        self.assertIsNone(du.understand("is the parcel done", self.th))

    async def test_the_price_of_a_kwh_counts_for_the_meter_too(self):
        t = self.th.put({"name": "Meter", "load": "other", "place": "Entrance"})["id"]
        self.th.meter(t, "electricity")
        now = time.time()
        for i, v in ((14, "100"), (7, "170"), (0, "240")):
            with mock.patch.object(self.th, "now", lambda i=i: now - i * 86400):
                self.th.reading(t, v, True)
        m = self.th.all[t]["meter"]
        self.assertNotIn("cost", self.th.meter_public(m))
        if self.th.power is None:
            self.th.power = NS(price=None)
        with mock.patch.object(self.th.power, "price", 8.0):
            self.assertAlmostEqual(self.th.meter_public(m)["cost"], 10 * 30.4 * 8, delta=1)

    def test_the_way_for_an_iphone_is_told_too(self):
        s = smartgear.way_said(next(g for g in smartgear.CATALOG if g["key"] == "oura"))
        self.assertIn("Health Connect", s)
        self.assertIn("On an iPhone", s)
        self.assertNotIn("WORKS NOW", str(smartgear.WAYS) + (ROOT / "static" / "smartgear.js").read_text(encoding="utf-8"))      # nobody tried the real device


class Ships(unittest.TestCase):
    def test_a_tug_with_eighty_knots_has_no_speed(self):
        now = time.time()
        f = lambda m, sog: {"mmsi": m, "geometry": {"coordinates": [25, 60]}, "properties": {"timestampExternal": now * 1000, "sog": sog, "cog": 90}}      # noqa: E731
        rows, _ = movement.parse_ships({"features": [f(1, 80.7), f(2, 38.0), f(3, 102.3)]}, [{"mmsi": i, "shipType": 52, "name": f"S{i}"} for i in (1, 2, 3)], now)
        self.assertEqual([(r["gs"], r["odd"]) for r in rows], [(None, True), (38.0, False), (None, False)])


class Pages(unittest.TestCase):
    def test_the_fields_of_the_main_buttons_ask_for_something(self):
        """A main button with an empty field was silent, which looks like a dead button."""
        x, t = ((ROOT / "static" / n).read_text(encoding="utf-8") for n in ("intelligence.js", "tactical.js"))
        for i in ("xi-q", "xi-text", "xi-pt", "xi-fq", "xi-rq"):
            self.assertRegex(x, rf'id="{i}" required')
        self.assertRegex(t, 'id="tw-text" required')
        self.assertEqual(len(re.findall(r'data-add="\w+"><input type="text" required', x)), 2)
        self.assertIn("Paste a key first.", (ROOT / "static" / "movement.js").read_text(encoding="utf-8"))

    def test_europe_and_asia_are_on_the_map_of_a_phone(self):
        """Their outline starts at 180 degrees. Unrolled from there it lay beside the map, and a narrow screen left it out: aircraft over an empty sea."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not here")
        js = next(x for x in (ROOT / "static" / "movement.js").read_text(encoding="utf-8").splitlines() if x.strip().startswith("function pathOf("))
        run = ("const X = []; globalThis.Path2D = class { moveTo(x) { X.push(x); } lineTo(x) { X.push(x); } };" + js.split("//")[0]
               + "\npathOf([[[[-180, 69], [178, 69], [100, 10], [40, 20], [-10, 40], [30, 70], [170, 70], [-180, 69]]]]); console.log(Math.min(...X), Math.max(...X));")
        out = subprocess.run([node, "-e", run], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL).stdout.split()
        self.assertEqual(out, ["-10", "180"])

    def test_the_browsers_own_parts_are_dark(self):
        self.assertRegex((ROOT / "static" / "style.css").read_text(encoding="utf-8"), r":root \{\s*color-scheme: dark;")


if __name__ == "__main__":
    unittest.main()
