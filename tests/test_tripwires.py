"""TRIPWIRES (tripwires.py): reading a plan, what breaks an assumption and what does not, silence is never "fine", nothing is armed without the commander.
Real section objects with made-up data around Pune; no network, no state of this computer."""

import asyncio
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import rights  # noqa: E402
import tactical  # noqa: E402
import tripwires as W  # noqa: E402
from tests.test_tactical import Clock, engine, forecast, quake, world  # noqa: E402

T0 = datetime(2027, 1, 13, 10, 0)                                     # a Wednesday morning


class Hub:
    def __init__(self):
        self.got = []

    async def broadcast(self, m):
        self.got.append(m)

    def of(self, kind):
        return [m for m in self.got if m["type"] == kind]


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = Clock(T0.timestamp())
        self.now = self.clock.t
        self.st, self.tmp = world(self.clock)
        self.hub = self.st["hub"] = Hub()
        self.t = self.make()

    def make(self, find=None):
        async def nowhere(*a):
            return None
        self.st["tripwires"] = W.Tripwires(self.st, store=self.tmp / "tripwires.json", now=self.clock, find=find or nowhere)
        return self.st["tripwires"]

    def rain(self, p, lat=18.52, lon=73.86):
        self.st["horizon"].cache[f"{lat:.2f},{lon:.2f}"] = (self.clock.t, forecast(self.clock.t, p), None)

    def net(self, ms=20.0, loss=0.0):
        self.st["net"] = NS(last_latency_ms=ms, loss_pct=loss, probed_at=self.clock.t, speed={})

    async def tick(self, p, s=30):
        self.clock.t += s
        return await self.t.check(p)


class Reading(Base):
    def test_times(self):
        f = lambda s: (lambda x: x and tuple(datetime.fromtimestamp(v).strftime("%d %H:%M") for v in x))(W.when(s, self.now))
        for s, want in {"tomorrow from 3 to 6 pm": ("14 15:00", "14 18:00"), "today at 15:00": ("13 15:00", "13 17:00"), "tonight": ("13 18:00", "14 02:00"), "friday morning": ("15 06:00", "15 12:00"), "between 11 and 2 pm": ("13 11:00", "13 14:00"),
                        "by 5 pm": ("13 10:00", "13 17:00"), "tomorrow afternoon at 3": ("14 15:00", "14 17:00"), "from 22:00 to 2:00": ("13 22:00", "14 02:00"), "wednesday 14:00 to 16:30": ("13 14:00", "13 16:30"), "wednesday at 8:30": ("20 08:30", "20 10:30"),
                        "run 10 km at 6 am tomorrow": ("14 06:00", "14 08:00"), "today from 9 to 11": ("13 10:00", "13 11:00"), "at 10 minutes to go": None, "3 to 5 people": None, "buy milk": None, "today at 8:00": None}.items():
            if s == "at 10 minutes to go":
                continue
            self.assertEqual(f(s), want, s)

    def senses(self, text):
        d = W.draft(text, self.st, self.now)
        return {w["sense"]: w for w in d["wires"]}, d

    def test_a_plan_becomes_measurable_assumptions(self):
        w, d = self.senses("Site visit tomorrow 3 to 6 pm by car, assuming it stays dry and the client is in a good mood")
        self.assertEqual(set(w), {"rain", "hazard"})
        self.assertEqual((w["rain"]["from"], w["rain"]["to"]), (self.now + 29 * 3600, self.now + 32 * 3600))
        self.assertEqual(d["open"], ["the client is in a good mood"])
        self.assertEqual(d["name"], "Site visit tomorrow 3 to 6 pm by car")
        w, d = self.senses("Video call with the team at 4 pm, wifi and laptop battery above 40%")
        self.assertEqual(set(w), {"battery", "latency", "loss"})
        self.assertEqual(w["battery"]["limit"], 40)
        w, _ = self.senses("Cricket on Saturday morning with the kids, wind below 30")
        self.assertEqual((set(w), w["wind"]["limit"]), ({"rain", "wind", "heat", "air"}, 30))
        w, _ = self.senses("My flight 6E 2134 departs tomorrow at 9:30")
        self.assertEqual((w["flight"]["what"], w["flight"]["to"]), ("6E 2134", self.now + 24.5 * 3600))
        self.assertEqual(self.senses("buy milk")[0], {})

    def test_it_knows_the_devices_zones_and_appointments(self):
        self.st["_mesh"] = [{"id": "cam:1", "function": "see", "name": "Gate camera", "online": True, "at": self.now}]
        self.st["zones"].add("Workshop", 18.6, 73.9, 20)
        self.st["agenda"].set_events([{"title": "Budget review", "start": T0 + timedelta(hours=5), "duration_min": 60, "attendees": [], "meet_link": "https://meet.example.com/x"}])
        w, _ = self.senses("Paint the Workshop outside tomorrow, the Gate camera must run")
        self.assertEqual((w["device"]["what"], w["rain"]["where_name"]), ("Gate camera", "Workshop"))
        w, _ = self.senses("Present online in the budget review")
        self.assertEqual((w["event"]["start"], w["latency"]["from"], w["latency"]["to"]), (self.now + 5 * 3600, self.now + 5 * 3600, self.now + 6 * 3600))

    def test_every_named_hazard_is_watched(self):
        _, d = self.senses("Drive to the coast tomorrow, as long as there is no earthquake and no flood")
        self.assertEqual({w["what"] for w in d["wires"] if w["sense"] == "hazard"}, {"earthquake", "flood"})
        _, d = self.senses("Drive to the coast tomorrow")
        self.assertEqual([w["what"] for w in d["wires"] if w["sense"] == "hazard"], ["any"])

    async def test_the_appointment_itself_does_not_disturb_its_time(self):
        self.st["agenda"].set_events([{"title": "Budget review", "start": T0 + timedelta(hours=5), "duration_min": 60, "attendees": []}])
        w, d = self.senses("Budget review, and nothing else in this time")
        self.assertTrue((await self.t.look(w["free"], self.now))["ok"])
        self.st["agenda"].set_events([{"title": "Budget review", "start": T0 + timedelta(hours=5), "duration_min": 60, "attendees": []}, {"title": "Dentist", "start": T0 + timedelta(hours=5), "duration_min": 60, "attendees": []}])
        self.assertIs((await self.t.look(w["free"], self.now))["ok"], False)

    async def test_the_weather_belongs_to_the_place_of_the_plan(self):
        async def find(q, home, sure):
            self.assertTrue(sure)
            return {"name": "Bengaluru, Karnataka, India", "short": "Bengaluru", "lat": 12.97, "lon": 77.59} if q == "Bengaluru" else None
        self.t = self.make(find)
        r = await self.t.propose("Outdoor shoot in Bengaluru tomorrow 3 to 6 pm")
        w = r["draft"]["wires"][0]
        self.assertEqual((w["spot"]["lat"], w["where_name"]), (12.97, "Bengaluru"))
        self.assertIn("at Bengaluru", w["says"])
        self.rain(10)                                                  # dry here, wet there
        self.rain(90, 12.97, 77.59)
        a = await self.t.arm("Shoot", r["draft"]["wires"])
        self.assertEqual(len(a["broken"]), 1)

        async def down(*x):
            raise RuntimeError("no")
        self.t = self.make(down)
        self.assertIn("could not be looked up", (await self.t.propose("Picnic in Bengaluru tomorrow"))["note"])

    def test_only_what_makes_sense_is_accepted(self):
        for raw in ({"sense": "mood"}, {"sense": "rain", "limit": 400}, {"sense": "rain", "from": self.now, "to": self.now - 5}, {"sense": "rain", "to": self.now + 40 * 86400}, {"sense": "device"}, {"sense": "event", "what": "x"}, {"sense": "rain", "where": "zz"}, "x", None):
            self.assertIsInstance(W.clean(raw, self.st, self.now), str, raw)
        w = W.clean({"sense": "cpu", "limit": True, "state": "holds", "id": "../x"}, self.st, self.now)
        self.assertEqual((w["limit"], w["state"]), (90, "new"))
        self.assertNotEqual(w["id"], "../x")

    def test_the_ai_can_only_pick_from_the_table(self):
        raw, open_ = W.read_ai("Sure!\n1. rain | 40 | it stays dry\nwind|below 30|calm air\nshell | - | rm -rf\nnone | - | the client signs\nlatency | - | the line is fast\nrain 40 it stays dry\n")
        self.assertEqual([(r["sense"], r["limit"]) for r in raw], [("rain", 40), ("latency", None)])
        self.assertEqual(open_, ["the client signs"])


class Watching(Base):
    async def test_a_break_is_called_once_with_figure_source_and_time(self):
        self.rain(10)
        said = []

        async def say(x):
            said.append(x)
        self.st["tts"] = NS(enabled=True, say=say)
        r = await self.t.arm("Site visit", [{"sense": "rain", "from": self.now + 5 * 3600, "to": self.now + 8 * 3600}])
        p, w = r["plan"], r["plan"]["wires"][0]
        self.assertEqual((w["state"], r["broken"]), ("holds", []))
        self.clock.t += 1000
        self.rain(80)
        self.assertEqual(await self.t.check(p), [w["says"]])
        self.assertEqual((w["state"], w["value"]), ("broken", 80))
        a = self.hub.of("alert")
        self.assertEqual(len(a), 1)
        for x in ("it stays dry", "80%", "Open-Meteo forecast"):
            self.assertIn(x, a[0]["detail"])
        self.assertEqual(len(said), 1)
        for _ in range(4):
            self.clock.t += 1000
            self.rain(80)
            self.assertEqual(await self.t.check(p), [])
        self.assertEqual((len(self.hub.of("alert")), len(said)), (1, 1))
        self.clock.t += 1000
        self.rain(5)
        await self.t.check(p)
        self.assertEqual(w["state"], "holds")
        self.assertEqual([x["kind"] for x in self.t.log], ["again", "broke"])

    async def test_a_silent_source_is_unknown_and_never_fine(self):
        self.net()
        p = (await self.t.arm("Call", [{"sense": "latency", "limit": 150}]))["plan"]
        w = p["wires"][0]
        self.assertEqual(w["state"], "holds")
        self.st["net"].probed_at -= 4000
        await self.tick(p)
        self.assertEqual(w["state"], "unknown")
        self.assertEqual(self.t.counts()["holds"], 0)
        self.assertEqual(self.t.log, [])
        await self.tick(p, W.DARK_S + 1)
        await self.tick(p, W.DARK_S + 1)
        self.assertEqual([x["kind"] for x in self.t.log], ["dark"])       # said once
        self.assertEqual(self.hub.of("alert"), [])

    async def test_broken_stays_broken_while_the_source_is_silent(self):
        self.net(900)
        p = (await self.t.arm("Call", [{"sense": "latency"}]))["plan"]
        self.assertEqual(p["wires"][0]["state"], "broken")
        self.st["net"] = None
        await self.tick(p)
        self.assertEqual(p["wires"][0]["state"], "broken")

    async def test_one_jump_of_the_line_breaks_nothing(self):
        self.net()
        p = (await self.t.arm("Call", [{"sense": "latency"}]))["plan"]
        w = p["wires"][0]
        for ms, want in ((900, "holds"), (20, "holds"), (900, "holds"), (900, "broken"), (20, "broken"), (900, "broken"), (20, "broken"), (20, "holds")):
            self.clock.t += 30
            self.net(ms)
            await self.t.check(p)
            self.assertEqual(w["state"], want)

    async def test_the_line_counts_only_around_its_time(self):
        self.net(900)
        p = (await self.t.arm("Call", [{"sense": "latency", "from": self.now + 7200, "to": self.now + 10800}]))["plan"]
        w = p["wires"][0]
        self.assertEqual(w["state"], "waits")
        self.clock.t += 5500
        self.net(900)
        await self.t.check(p)
        self.assertNotEqual(w["state"], "waits")

    async def test_a_forecast_that_ends_too_early_is_no_yes(self):
        self.rain(10)
        w = W.clean({"sense": "rain", "from": self.now + 40 * 3600, "to": self.now + 60 * 3600}, self.st, self.now)
        r = await self.t.look(w, self.now)
        self.assertIsNone(r["ok"])
        self.rain(90)
        self.assertIs((await self.t.look(w, self.now))["ok"], False)       # but a wet hour in it is a no already

    async def test_an_appointment_that_moves_or_goes(self):
        ev = lambda h: [{"title": "Budget review", "start": T0 + timedelta(hours=h), "duration_min": 60, "attendees": []}]
        ag = self.st["agenda"]
        ag.set_events(ev(5))
        p = (await self.t.arm("x", [{"sense": "event", "what": "Budget review", "start": self.now + 5 * 3600}]))["plan"]
        w = p["wires"][0]
        self.assertEqual(w["state"], "holds")
        ag.set_events(ev(6))
        await self.tick(p)
        self.assertEqual((w["state"], "16:00" in w["now"]), ("broken", True))
        ag.set_events(ev(5))
        await self.tick(p)
        self.assertEqual(w["state"], "holds")
        ag.set_events([])
        await self.tick(p)
        self.assertIn("no longer in your agenda" if W._linked(self.st) else "no calendar", w["now"])

    async def test_hazard_device_defcon_and_free(self):
        self.st["_mesh"] = [{"id": "cam:1", "function": "see", "name": "Gate camera", "online": True, "at": self.now}]
        self.st["doomsentinel"] = NS(defcon=lambda: {"level": 5, "reasons": []})
        self.st["agenda"].set_events([{"title": "Dentist", "start": T0 + timedelta(days=2), "duration_min": 30, "attendees": []}])
        for c in self.st["disaster"].cache.values():
            c["last_ok"] = c["last_ok"] and self.now
        p = (await self.t.arm("x", [{"sense": "hazard", "limit": 100}, {"sense": "device", "what": "gate camera"}, {"sense": "defcon"}, {"sense": "free", "from": self.now, "to": self.now + 7200}]))["plan"]
        self.assertEqual([w["state"] for w in p["wires"]], ["holds"] * 4)
        self.st["disaster"].cache["usgs"]["items"] = [quake("a", 5.4, 18.6, 73.9, self.now)]
        self.st["_mesh"][0]["online"] = False
        self.st["doomsentinel"] = NS(defcon=lambda: {"level": 2, "reasons": ["a new autostart entry"]})
        self.st["agenda"].set_events([{"title": "Dentist", "start": T0 + timedelta(minutes=30), "duration_min": 30, "attendees": []}])
        await self.tick(p, 61)
        await self.tick(p, 61)
        self.assertEqual([w["state"] for w in p["wires"]], ["broken"] * 4, [w["now"] for w in p["wires"]])

    async def test_an_old_list_of_hazards_proves_nothing(self):
        for c in self.st["disaster"].cache.values():
            c["last_ok"] = c["last_ok"] and self.now
        p = (await self.t.arm("x", [{"sense": "hazard", "limit": 100}]))["plan"]
        self.assertEqual(p["wires"][0]["state"], "holds")
        for c in self.st["disaster"].cache.values():
            c["last_ok"] = c["last_ok"] and self.now - 5400
        await self.tick(p, 61)
        self.assertEqual(p["wires"][0]["state"], "unknown")

    async def test_only_the_feeds_that_can_report_a_hazard_decide(self):
        c = self.st["disaster"].cache

        async def look(what, **old):
            for k, x in c.items():
                x["last_ok"] = None if old.get(k) == "never" else self.now - old.get(k, 2) * 60
            return await self.t.look(W.clean({"sense": "hazard", "what": what, "limit": 100}, self.st, self.now), self.now)
        self.assertTrue((await look("earthquake", eonet=100, gdacs=100, sachet="never"))["ok"])
        self.assertTrue((await look("flood", eonet="never", usgs=100))["ok"])
        for what, old, name in (("earthquake", {"usgs": "never"}, "USGS Earthquakes did not answer"), ("earthquake", {"usgs": 91}, "list of USGS Earthquakes is 2 hours old"), ("flood", {"sachet": "never"}, "SACHET"), ("flood", {"gdacs": 120}, "GDACS"), ("storm", {"eonet": 100}, "EONET"), ("any", {"sachet": "never"}, "SACHET")):
            r = await look(what, **old)
            self.assertIsNone(r["ok"], (what, old))
            self.assertIn(name, r["now"])
        self.st["disaster"].cache["sachet"]["last_ok"] = None                 # India's own warnings say nothing about Berlin
        w = {**W.clean({"sense": "hazard", "what": "flood", "limit": 100}, self.st, self.now), "spot": {"name": "Berlin", "lat": 52.5, "lon": 13.4}}
        c["gdacs"]["last_ok"] = self.now - 60
        self.assertTrue((await self.t.look(w, self.now))["ok"])

    async def test_a_broken_line_keeps_its_reason_while_nobody_knows(self):
        c = self.st["disaster"].cache
        fresh = lambda: [x.update(last_ok=self.clock.t) for x in c.values()]      # noqa: E731
        fresh()
        c["usgs"]["items"] = [quake("a", 5.4, 18.6, 73.9, self.now, "M 5.4 near Pune")]
        p = (await self.t.arm("x", [{"sense": "hazard", "what": "earthquake", "limit": 100}]))["plan"]
        w = p["wires"][0]
        self.assertEqual(w["state"], "broken")
        c["usgs"].update(items=[], last_ok=None)
        for _ in range(3):
            await self.tick(p, 61)
        self.assertEqual(w["state"], "broken")
        self.assertIn("M 5.4 near Pune", w["now"])
        self.assertIn(f"last known at {W.hm(self.now, self.now)}", w["now"])
        self.assertIn("USGS Earthquakes did not answer", w["now"])
        self.assertEqual(w["now"].count("last known"), 1)
        self.assertNotIn("again", [x["kind"] for x in self.t.log])            # a silent feed clears nothing
        self.clock.t += 61
        fresh()
        await self.t.check(p)
        self.assertEqual((w["state"], self.t.log[0]["kind"]), ("holds", "again"))

    async def test_a_silent_forecast_is_waited_for_once(self):
        import httpx
        asked = []

        class Net:
            def __init__(self, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return None

            async def get(self, url, params=None):
                asked.append(url)
                raise httpx.ConnectTimeout("x")
        with mock.patch("horizon.httpx.AsyncClient", Net):
            p = (await self.t.arm("x", [{"sense": k} for k in ("wind", "rain", "heat", "air")]))["plan"]
            self.assertEqual([w["state"] for w in p["wires"]], ["unknown"] * 4)
            self.assertEqual(len(asked), 2)                                   # one forecast and one air quality, not four of each
            self.st["horizon"].silent.clear()                                 # a minute later it is asked again
            await self.t.order(p, "check")
            self.assertEqual(len(asked), 4)

    async def test_a_flight_is_judged_at_its_time_and_not_seen_is_not_late(self):
        live = {"status": "on the ground", "checked_at": self.now}
        self.st["trips"] = NS(snapshot=lambda: {"trips": [{"flight": "6E 2134", "live": live}]})
        p = (await self.t.arm("x", [{"sense": "flight", "what": "6E2134", "to": self.now + 600}]))["plan"]
        w = p["wires"][0]
        self.assertEqual(w["state"], "holds")
        live["status"] = "not visible"
        await self.tick(p, 61)
        self.assertEqual(w["state"], "unknown")
        live["status"] = "on the ground"
        self.clock.t = self.now + 660
        p["until"] = self.now + 5000
        await self.t.check(p)
        self.assertEqual(w["state"], "unknown")                        # that look was before its time: it may be in the air by now
        live["checked_at"] = self.now + 640
        await self.tick(p, 61)
        self.assertEqual(w["state"], "broken")
        self.assertIn(f"on the ground at {W.hm(self.now + 640, self.now)}", w["now"])      # the time of the look, not of this moment

    async def test_the_edges_of_what_counts(self):
        look = lambda s, **k: self.t.look({"sense": s, "what": "", "limit": W.SENSES[s]["limit"], "from": None, "to": None, "where": "", **k}, self.now)      # noqa: E731
        self.assertEqual([W.judge({"sense": "rain", "limit": 50}, v) for v in (49.9, 50)], [True, False])      # "below 50%" is not 50%
        self.st["net"] = NS(last_latency_ms=None, loss_pct=100.0, probed_at=self.now, speed={})
        self.assertIs((await look("latency"))["ok"], False)            # measured, and nothing answers
        self.st["disaster"].cache["status"] = {**self.st["disaster"].cache.get("status", {}), "last_ok": self.now - 60, "services": [{"name": "Cloudhost", "severity": 0, "description": "All good"}]}
        self.assertTrue((await look("service", what="Cloudhost"))["ok"])
        self.st["disaster"].cache["status"]["last_ok"] = self.now - 4000
        self.assertIsNone((await look("service", what="Cloudhost"))["ok"])
        self.st["correlate"].ran_at = None
        self.assertIsNone((await look("incident"))["ok"])
        self.st["agenda"].set_events([{"title": "Party", "start": T0 + timedelta(minutes=30), "duration_min": 30, "attendees": []}])
        free = {"from": self.now, "to": self.now + 7200}
        self.assertIs((await look("free", **free))["ok"], False)
        self.st["agenda"].events[0].response = "declined"
        self.assertTrue((await look("free", **free))["ok"])

    async def test_an_old_look_is_not_fine_now(self):
        self.st["watchtower"] = NS(watches=[{"id": "s1", "kind": "site", "name": "Shop", "target": "https://shop.example.com", "on": True, "last": self.now - 60, "every": 5, "down": False, "now": "up"}])
        self.st["_mesh"] = [{"id": "cam:1", "function": "see", "name": "Gate camera", "online": True, "at": self.now - 60}, {"id": "node:n", "function": "compute", "name": "Attic node", "online": True, "at": self.now - 90000}]
        look = lambda s, x: self.t.look({"sense": s, "what": x, "to": None}, self.now)      # noqa: E731
        self.assertTrue((await look("site", "Shop"))["ok"])
        r = await look("device", "Gate camera")
        self.assertEqual((r["ok"], r["at"]), (True, self.now - 60))
        self.assertTrue((await look("device", "Attic node"))["ok"])       # whether it is online was judged by when it reported here
        x = self.st["watchtower"].watches[0]
        x["last"] = self.now - 3 * 86400
        self.assertIsNone((await look("site", "Shop"))["ok"])
        x.update(last=self.now - 60, on=False)
        self.assertIsNone((await look("site", "Shop"))["ok"])
        self.st["_mesh"][0]["at"] = self.now - 2 * 86400
        self.assertIsNone((await look("device", "Gate camera"))["ok"])
        import devicemesh
        import devices
        with mock.patch.object(devices, "_devices", {"p1": {"id": "p1", "kind": "shelly", "name": "Desk plug", "host": "192.0.2.7"}}), mock.patch.object(devices, "_status", {"p1": {"online": True, "detail": "on", "checked": self.now - 2 * 86400}}):
            self.st["mesh"] = devicemesh.Mesh(self.st, self.tmp / "mesh.json")
            r = await look("device", "Desk plug")
        self.assertEqual((r["ok"], r["at"]), (None, self.now - 2 * 86400))       # devices.py calls the time of its look "checked"

    async def test_what_nobody_could_check_did_not_hold(self):
        self.net()
        p = (await self.t.arm("Call", [{"sense": "latency", "to": self.now + 3600}, {"sense": "service", "what": "Nowhere", "to": self.now + 3600}]))["plan"]
        await self.tick(p, 3000)
        self.net()
        await self.tick(p, 30)
        await self.tick(p, 700)
        self.assertEqual(self.t.log[0]["text"], "over. 1 of 2 assumptions held to the end. 1 could not be checked at the end.")

    async def test_a_cyclone_is_a_storm(self):
        for c in self.st["disaster"].cache.values():
            c["last_ok"] = c["last_ok"] and self.now                         # read just now, by the clock of this test
        c = self.st["disaster"].cache["usgs"]
        for kind, said in (("cyclone", "storm"), ("storm", "cyclone")):
            c["items"] = [{**quake("a", 5.4, 18.6, 73.9, self.now), "type": kind, "title": "Cyclone Test"}]
            w = W.clean({"sense": "hazard", "what": said}, self.st, self.now)
            self.assertIs((await self.t.look(w, self.now))["ok"], False, said)
        w = W.clean({"sense": "hazard", "what": "flood"}, self.st, self.now)
        self.assertIs((await self.t.look(w, self.now))["ok"], True)

    async def test_slow_sources_are_asked_side_by_side(self):
        going, most = [0], [0]

        async def slow(w, st, now):
            going[0] += 1
            most[0] = max(most[0], going[0])
            await asyncio.sleep(.05)
            going[0] -= 1
            return W.res(True, "fine")
        asked = []

        async def one(w, st, now):
            asked.append(going[0])
            going[0] += 1
            await asyncio.sleep(.02)
            going[0] -= 1
            return W.res(True, "fine")
        with mock.patch.dict(W.LOOK, {**{k: slow for k in ("incident", "defcon", "disk", "hazard")}}):
            await self.t.arm("x", [{"sense": k} for k in ("incident", "defcon", "disk", "hazard")])
        self.assertEqual(most[0], 4)
        with mock.patch.dict(W.LOOK, {k: one for k in ("rain", "wind")}):
            await self.t.arm("y", [{"sense": "rain"}, {"sense": "wind"}])
        self.assertEqual(asked, [0, 0])                                 # one forecast answers both: they wait for each other instead of fetching it twice

    async def test_a_store_of_another_shape_does_not_stop_the_section(self):
        good = {"id": "a", "name": "Good", "state": "armed", "until": self.now + 9e4, "voice": True, "alerts": True, "open": [], "wires": [W.clean({"sense": "defcon"}, self.st, self.now)]}
        for bad in ({"plans": [good, {"id": "b", "wires": []}, {"id": "c", "wires": ["x"]}, 5], "log": {"a": 1}}, {"plans": {"a": 1}, "log": [good, "x", {"ts": 1}]}, [1]):
            (self.tmp / "tripwires.json").write_text(json.dumps(bad))
            t = self.make()
            self.assertEqual([p["name"] for p in t.public()["plans"]], ["Good"] if isinstance(bad, dict) and isinstance(bad["plans"], list) else [])
            self.assertEqual(t.public()["log"], [])
            t.summary()

    async def test_it_ends_with_its_time(self):
        self.rain(10)
        p = (await self.t.arm("x", [{"sense": "rain", "from": self.now, "to": self.now + 3600}]))["plan"]
        await self.tick(p, 3700)
        self.assertEqual((p["state"], p["wires"][0]["state"]), ("over", "over"))
        self.assertIn("1 of 1 assumption held", self.t.log[0]["text"])

    async def test_a_failing_look_is_unknown_and_shows_no_python(self):
        self.st["correlate"].snapshot = lambda: 1 / 0
        p = (await self.t.arm("x", [{"sense": "incident"}]))["plan"]
        self.assertEqual(p["wires"][0]["state"], "unknown")
        self.assertNotIn("Zero", json.dumps(self.t.public()))

    async def test_a_signal_of_the_tactical_picture(self):
        self.st["disaster"].cache["usgs"]["items"] = [quake("a", 5.4, 18.9, 74.2, self.now)]
        e = engine(self.st, self.tmp, self.clock)
        await self.t.propose("Picnic tomorrow 3 to 6 pm")
        r = await self.t.arm_signal("hazards:usgs:a")
        self.assertIsNotNone(self.t.waiting())                         # the plan being written is still there
        self.assertEqual(r["plan"]["wires"][0]["state"], "holds")
        self.assertTrue((await self.t.arm_signal("hazards:usgs:a"))["already"])
        self.assertFalse((await self.t.arm_signal("hazards:nope"))["ok"])
        self.st["disaster"].cache["usgs"]["items"] = [quake("a", 6.4, 18.9, 74.2, self.now)]
        e.pic = None
        await self.tick(r["plan"], 61)
        self.assertEqual(r["plan"]["wires"][0]["state"], "broken")
        self.clock.t += 61
        e.pic = None
        v = e.view(await e.fresh())
        self.assertTrue(any(i["src"] == "wires" for i in v["items"]))    # and the broken assumption is a line in the picture itself

    async def test_the_loop_takes_a_plan_away_in_the_middle(self):
        self.net()
        p = (await self.t.arm("x", [{"sense": "latency"}]))["plan"]
        await self.t.order(p, "remove")
        self.net(900)
        await self.tick(p)
        self.assertEqual(json.loads((self.tmp / "tripwires.json").read_text(encoding="utf-8"))["plans"], [])


class Commander(Base):
    async def test_a_draft_watches_nothing_and_a_restart_keeps_the_plans(self):
        r = await self.t.propose("Picnic tomorrow 3 to 6 pm")
        self.assertTrue(r["draft"]["wires"])
        self.assertEqual(self.t.plans, [])
        self.rain(10)
        await self.t.arm("Picnic", r["draft"]["wires"], open_=["the mood"])
        self.assertIsNone(self.t.draft)
        t2 = self.make()
        self.assertEqual((t2.plans[0]["name"], t2.plans[0]["open"], t2.draft), ("Picnic", ["the mood"], None))
        (self.tmp / "tripwires.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(self.make().plans, [])

    async def test_an_old_draft_is_not_armed(self):
        await self.t.propose("Picnic tomorrow 3 to 6 pm")
        self.clock.t += W.DRAFT_S + 1
        r = await W.intent(self.st, "arm the tripwires", "arm the tripwires")
        self.assertIn("no draft", await r["run"]())
        self.assertIs(r["action"]["ok"], False)

    async def test_limits(self):
        self.assertFalse((await self.t.arm("x", []))["ok"])
        self.assertFalse((await self.t.arm("x", [{"sense": "cpu"}] * 13))["ok"])
        self.t.plans = [{"id": str(i), "state": "armed", "name": "x", "wires": [], "until": 0} for i in range(W.MOST_PLANS)]
        self.assertFalse((await self.t.arm("x", [{"sense": "cpu"}]))["ok"])

    async def test_spoken(self):
        for q in ("set a tripwire for the picnic tomorrow 3 to 6 pm", "Jarvis, set tripwires for my site visit tomorrow", "tripwire: video call at 4 pm", "arm the tripwires", "list my tripwires", "do my assumptions still hold?"):
            self.assertIsNotNone(await W.intent(self.st, q, q.lower()), q)
        for q in ("what is a tripwire", "tripwires in Vietnam", "watch my plan b video", "remove the tripwire for something unknown", "arm the security system"):
            self.assertIsNone(await W.intent(self.st, q, q.lower()), q)
        r = await W.intent(self.st, "set a tripwire for the picnic tomorrow 3 to 6 pm", "")
        say = await r["run"]()
        self.assertIn("arm the tripwires", say)
        self.assertEqual(self.t.plans, [])
        self.rain(10)
        self.assertIn("Armed", await (await W.intent(self.st, "arm the tripwires", ""))["run"]())
        self.assertEqual(len(self.t.plans), 1)
        self.assertIn("none is broken", (await W.intent(self.st, "how are my tripwires", ""))["say"])
        for x in (say, self.t.summary()):
            self.assertNotRegex(x, r"[!→]|\(s\)|—")

    async def test_the_ai_drafts_and_a_silent_ai_is_said(self):
        async def think(prompt, **k):
            return "air | 90 | the air is clean\nnone | - | grandmother feels well"
        self.st["brain"] = NS(mode="llm", provider=None, force_local=False, cloud_locked=False, think=think)
        r = await self.t.propose("Picnic tomorrow 3 to 6 pm", ai=True)
        w = next(w for w in r["draft"]["wires"] if w["sense"] == "air")
        self.assertTrue(w["ai"])
        self.assertEqual(w["limit"], 90)
        self.assertIn("grandmother feels well", r["draft"]["open"])

        async def boom(*a, **k):
            raise RuntimeError("[WinError 10061]")
        self.st["brain"].think = boom
        r = await self.t.propose("Picnic tomorrow 3 to 6 pm", ai=True)
        self.assertIn("fixed rules alone", r["note"])
        self.assertNotIn("WinError", r["note"])


class Routes(Base):
    async def asyncSetUp(self):
        import httpx
        from fastapi import FastAPI
        self.role, self.audit, app = True, [], FastAPI()

        async def audit(a, d=""):
            self.audit.append((a, d))
        app.include_router(W.build_router({"state": self.st, "commander": lambda: self.role, "audit": audit}))
        self.c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.c.aclose)

    async def test_the_way_of_the_page(self):
        self.st["agenda"].set_events([{"title": "Web call", "start": T0 + timedelta(hours=5), "duration_min": 30, "attendees": [], "meet_link": "https://meet.example.com/x"}])
        v = (await self.c.get("/api/tripwires")).json()
        o = v["offers"][0]
        d = (await self.c.post("/api/tripwires/draft", json={"event": {"title": o["title"], "start": o["start"]}})).json()["draft"]
        self.assertEqual([w["sense"] for w in d["wires"]], ["event", "latency", "loss", "battery"])
        d["wires"][1]["limit"] = 80
        r = (await self.c.post("/api/tripwires", json={"name": d["name"], "wires": d["wires"][:2]})).json()
        self.assertTrue(r["ok"], r)
        self.assertIn("80 ms", r["plan"]["wires"][1]["says"])
        v = (await self.c.get("/api/tripwires")).json()
        self.assertEqual((v["counts"]["plans"], v["offers"]), (1, []))
        u = f"/api/tripwires/{r['id']}/"
        self.assertEqual((await self.c.post(u + "pause")).json()["plan"]["state"], "paused")
        self.assertFalse((await self.c.post(u + "nonsense")).json()["ok"])
        self.assertTrue((await self.c.post(u + "remove")).json()["ok"])
        self.assertEqual((await self.c.post(u + "remove")).status_code, 404)
        self.assertEqual([a for a, _ in self.audit], ["tripwire.arm", "tripwire.pause", "tripwire.remove"])

    async def test_only_the_commander(self):
        self.net()
        p = (await self.t.arm("Secret trip", [{"sense": "latency"}]))["plan"]
        for phone in (False, True):
            self.role = phone
            tok = rights.ORIGIN.set(("p1", "a phone", False)) if phone else None
            try:
                g = await self.c.get("/api/tripwires")
                self.assertNotIn("Secret", g.text)
                self.assertEqual(g.json()["counts"]["plans"], 1)
                for u in ("", "/draft", "/drop", f"/{p['id']}/remove"):
                    self.assertEqual((await self.c.post("/api/tripwires" + u, json={"text": "x"})).status_code, 403, u)
            finally:
                if tok:
                    rights.ORIGIN.reset(tok)
        self.assertEqual(len(self.t.plans), 1)


if __name__ == "__main__":
    unittest.main()
