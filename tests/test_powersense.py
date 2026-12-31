"""What a plug's watts say. Whole days are played in a moment: time and readings are injected, plugs answer from an injected transport or an emulator's text."""

import asyncio
import json
import math
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import devices  # noqa: E402
import powersense as ps  # noqa: E402
from devdrive import Trouble  # noqa: E402

T0 = time.mktime((2026, 12, 7, 9, 0, 0, 0, 0, -1))


def wash(s):
    """A made-up machine: fills, heats, tumbles with pauses, soaks 5 minutes, spins; 0.8 W when it is only plugged in. Length 3600 s."""
    if s < 0 or s >= 3600:
        return 0.8
    if 600 < s < 1500:
        return 2050.0
    if 2000 <= s < 2300:
        return 2.4                                           # it soaks: nearly nothing, but it is not finished
    if s > 3000:
        return 420.0
    return 190.0 if s % 60 < 40 else 6.0


class Case(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.store, self.t = Path(self.dir.name) / "p.json", T0
        self.sense = ps.Sense({}, self.store, now=lambda: self.t)

    def play(self, tid, fn, seconds, step=12, wh=None):
        """Feeds seconds of fn(second) → everything it said, with its time."""
        out, end, t0 = [], self.t + seconds, self.t
        while self.t < end:
            w = fn(self.t - t0)
            if w is not None:
                out += [(self.t, e) for e in self.sense.feed(tid, self.t, {"w": w, "wh": None if wh is None else wh(self.t), "on": True})]
            self.t += step
        return out

    def learned(self):
        """A washing machine that was recorded once."""
        self.sense.watch("w", "Washing machine", "washer", "plug", "0")
        self.sense.record("w")
        out = self.play("w", lambda s: wash(s - 120), 120 + 3600 + 30)
        self.sense.done("w")
        out += self.play("w", lambda s: 0.8, 150)
        self.assertEqual([e["kind"] for _, e in out], ["learned"], out)


class Wash(Case):
    def test_before_it_was_learned_it_says_nothing(self):
        self.sense.watch("w", "Washing machine", "washer", "plug", "0")
        self.assertEqual(self.play("w", lambda s: wash(s - 100), 5400), [])
        self.assertIn("RECORD A RUN", self.sense.public("w")["says"])

    def test_it_says_finished_once_and_not_in_the_soaking_pause(self):
        self.learned()
        self.play("w", lambda s: 0.8, 3600)
        start = self.t
        out = self.play("w", lambda s: wash(s - 60), 7200)
        self.assertEqual([e["kind"] for _, e in out], ["done"], out)
        t, e = out[0]
        self.assertGreater(t - start - 60, 3600)
        self.assertLess(t - start - 60, 3600 + 700, "it should not take ages until it is said")
        self.assertRegex(e["text"], r"^Washing machine has finished\. It ran 1 hour\.$|^Washing machine has finished\. It ran (59|60) minutes\.$")

    def test_a_run_that_begins_before_the_dashboard_and_its_length(self):
        self.learned()
        self.play("w", lambda s: 0.8, 600)
        self.play("w", lambda s: wash(s), 1000)
        p = self.sense.public("w")
        self.assertEqual((p["phase"], "left" in p), ("run", False), "one run is not enough for a guess")
        self.play("w", lambda s: wash(s + 1000), 5000)
        self.play("w", lambda s: wash(s), 1200)
        left = self.sense.public("w")["left"]
        self.assertTrue(2200 < left < 2600, left)

    def test_an_unknown_time_is_said_as_a_span(self):
        self.learned()
        self.play("w", lambda s: 0.8, 600)
        self.play("w", wash, 1200)
        self.t += 3600                                       # the plug was silent for an hour
        out = self.play("w", lambda s: 0.8, 1200)
        self.assertEqual(len(out), 1)
        self.assertIn("some time between", out[0][1]["text"])

    def test_a_much_shorter_run_is_said_as_stopped(self):
        self.learned()
        self.play("w", lambda s: 0.8, 600)
        out = self.play("w", lambda s: wash(s) if s < 700 else 0.8, 3000)
        self.assertIn("much shorter than usual", out[0][1]["text"])

    def test_a_new_long_pause_is_taken_back_and_learned(self):
        self.learned()
        self.play("w", lambda s: 0.8, 1200)
        quiet = self.sense.things["w"]["learn"]["quiet"]
        long = lambda s: 0.8 if 1500 <= s < 1500 + quiet + 120 else wash(s if s < 1500 else s - quiet - 120)      # noqa: E731
        out = [e["kind"] for _, e in self.play("w", long, 7200)]
        self.assertEqual(out, ["done", "still", "done"])
        self.assertGreater(self.sense.things["w"]["learn"]["quiet"], quiet)
        self.play("w", lambda s: 0.8, 3600)
        self.assertEqual([e["kind"] for _, e in self.play("w", long, 7200)], ["done"], "it should know that pause now")

    def test_one_spike_is_no_run(self):
        self.learned()
        self.play("w", lambda s: 0.8, 600)
        self.assertEqual(self.play("w", lambda s: 40.0 if 60 <= s < 70 else 0.8, 3000), [])

    def test_the_energy_of_a_run_is_the_plugs_own_counter(self):
        self.learned()
        self.play("w", lambda s: 0.8, 600, wh=lambda t: 5000.0)
        s0 = self.t
        out = self.play("w", wash, 5400, wh=lambda t: 5000 + min(1, (t - s0) / 3600) * 800)
        self.assertIn("0.80 kWh", out[0][1]["text"])

    def test_what_cannot_be_learned_says_why(self):
        self.sense.watch("w", "Washing machine", "washer", "plug", "0")
        self.sense.record("w")
        self.play("w", lambda s: 1.0, 900)
        self.sense.done("w")
        out = self.play("w", lambda s: 1.0, 150)
        self.assertIn("hardly changed", out[0][1]["text"])
        with self.assertRaises(Trouble):
            self.sense.done("w")


class Fridge(Case):
    @staticmethod
    def cold(s):
        return 95.0 if s % 2700 < 900 else 1.5               # 15 minutes on, 30 minutes off

    def test_a_day_as_usual_is_quiet_and_an_open_door_is_noticed(self):
        self.sense.watch("f", "Fridge", "fridge", "plug", "0")
        self.assertEqual(self.play("f", self.cold, 86400 * 2, 30), [])
        self.assertRegex(self.sense.public("f")["says"], r"^(Cooling|Resting) since")
        out = self.play("f", lambda s: 95.0, 4 * 3600, 30)
        self.assertEqual(len(out), 1)
        self.assertIn("Is its door shut", out[0][1]["text"])

    def test_a_silent_compressor_and_a_plug_that_is_off(self):
        self.sense.watch("f", "Fridge", "fridge", "plug", "0")
        self.play("f", self.cold, 86400, 30)
        out = self.play("f", lambda s: 1.5, 5 * 3600, 30)
        self.assertEqual(len(out), 1)
        self.assertIn("still cold inside", out[0][1]["text"])
        e = [self.sense.feed("f", self.t + i * 30, {"w": 0.0, "wh": None, "on": False}) for i in range(5)]
        self.assertEqual([len(x) for x in e], [1, 0, 0, 0, 0])

    def test_a_gap_is_not_a_long_run(self):
        self.sense.watch("f", "Fridge", "fridge", "plug", "0")
        self.play("f", self.cold, 86400, 30)
        self.t += 6 * 3600
        self.assertEqual(self.play("f", self.cold, 7200, 30), [])


class Iron(Case):
    def test_the_thermostat_does_not_hide_a_forgotten_iron(self):
        self.sense.watch("i", "Iron", "iron", "plug", "0")
        out = self.play("i", lambda s: 1000.0 if s % 240 < 30 else 0.0, 3 * 3600, 30)
        self.assertEqual([round((t - T0) / 60) for t, _ in out], [20, 40, 60], "three reminders, then it is quiet")
        self.assertIn("20 minutes", out[0][1]["text"])

    def test_ironing_that_ends_in_time_says_nothing_and_the_limit_is_the_owners(self):
        self.sense.watch("i", "Iron", "iron", "plug", "0")
        self.assertEqual(self.play("i", lambda s: 1000.0 if s < 900 and s % 240 < 60 else 0.0, 7200, 30), [])
        self.sense.watch("i", "Iron", "iron", "plug", "0", limit=5)
        self.assertEqual(len(self.play("i", lambda s: 1000.0, 400, 30)), 1)


class Numbers(Case):
    def test_standby_is_an_idle_level_and_not_a_guess(self):
        tv = [(i * 60, 9.0 if i < 1100 else 110.0, 1) for i in range(1440)]
        s = ps.standby(tv)
        self.assertEqual(s["w"], 9.0)
        self.assertAlmostEqual(s["kwh_year"], 9 * 1100 / 1440 * 8.766, delta=0.5)
        self.assertIsNone(ps.standby(tv[:300]), "five hours are not enough")
        self.assertIsNone(ps.standby([(i * 60, 40.0, 1) for i in range(1440)]), "always the same: nobody knows whether that is idle")

    def test_today_from_the_watts_and_from_the_counter(self):
        self.sense.watch("x", "Lamp", "light", "plug", "0")
        self.play("x", lambda s: 60.0, 3600, 30)
        p = self.sense.public("x")
        self.assertAlmostEqual(p["today"], 0.06, delta=0.002)
        self.assertIs(p["counted"], False)
        self.sense.watch("y", "Heater", "heater", "plug", "1")
        t0 = self.t
        self.play("y", lambda s: 500.0, 3600, 30, wh=lambda t: 100 + (t - t0) / 3600 * 500 if t - t0 < 1800 else (t - t0 - 1800) / 3600 * 500)      # the counter starts again in the middle
        self.assertAlmostEqual(self.sense.public("y")["today"], 0.5, delta=0.02)

    def test_a_silent_plug_is_no_reading_and_not_zero(self):
        self.sense.watch("x", "Lamp", "light", "plug", "0")
        self.play("x", lambda s: 60.0, 120, 30)
        self.sense.silent("x", self.t, "The plug does not answer.")
        p = self.sense.public("x")
        self.assertEqual((p["w"], p["says"]), (None, "The plug does not answer."))
        line = [v for _, v in self.sense.line("x")]
        self.assertEqual((len(line), sum(v is not None for v in line)), (96, 1))

    def test_everything_is_kept_and_everything_can_be_forgotten(self):
        self.learned()
        self.sense.save()
        again = ps.Sense({}, self.store, now=lambda: self.t)
        self.assertEqual(again.things["w"]["learn"], self.sense.things["w"]["learn"])
        self.assertTrue(again.mins["w"])
        self.assertEqual(again.forget(), 1)
        left = json.loads(self.store.read_text())
        self.assertEqual((left["things"], left["mins"]), ([], {}))
        self.store.write_text("{broken")
        self.assertEqual(ps.Sense({}, self.store).things, {})

    def test_one_plug_belongs_to_one_thing(self):
        self.sense.watch("a", "A", "tv", "plug", "0")
        with self.assertRaises(Trouble):
            self.sense.watch("b", "B", "tv", "plug", "0")
        self.assertEqual(self.sense.things["a"]["kind"], "standby")


class Plugs(Case):
    def test_the_four_ways_of_telling_power(self):
        self.assertEqual(ps.shelly2({"switch:0": {"id": 0, "output": True, "apower": 8.9, "voltage": 237.5, "aenergy": {"total": 6.532, "by_minute": [45.199]}}, "sys": {"mac": "x"}}), {"0": {"w": 8.9, "wh": 6.532, "on": True}})
        self.assertEqual(ps.shelly1({"relays": [{"ison": False}], "meters": [{"power": 12.5, "is_valid": True, "total": 600}]}), {"0": {"w": 12.5, "wh": 10.0, "on": False}})
        self.assertEqual(ps.shelly1({"meters": [{"power": 0, "is_valid": False}]}), {})
        self.assertEqual(ps.tasmota({"StatusSNS": {"ENERGY": {"Total": 1.5, "Today": 0.1, "Power": 17}}})["1"], {"w": 17.0, "wh": 1500.0, "on": None})
        self.assertEqual({k: v["w"] for k, v in ps.tasmota({"StatusSNS": {"ENERGY": {"Total": [1, 2], "Power": [5, 6]}}}).items()}, {"1": 5.0, "2": 6.0})
        self.assertEqual((ps.ha_watts("1.2", "kW"), ps.ha_watts("unavailable", "W"), ps.ha_watts("5", "kWh")), (1200.0, None, None))
        self.assertEqual(ps.tasmota({"StatusSNS": {"Time": "x"}}), {})

    async def test_a_plug_is_asked_once_for_all_its_things_and_only_when_it_is_time(self):
        asked = []

        def answer(q: httpx.Request):
            asked.append(q.url.path)
            if q.url.path == "/shelly":
                return httpx.Response(200, json={"gen": 2, "id": "made-up"})
            return httpx.Response(200, json={"switch:0": {"output": True, "apower": 60.0, "aenergy": {"total": 5}}, "switch:1": {"output": False, "apower": 0.0}})
        d = {"id": "plug", "kind": "shelly", "name": "Strip", "host": "127.0.0.9", "enabled": True}
        with mock.patch.dict(devices._devices, {"plug": d}, clear=True), mock.patch.object(devices, "_TRANSPORT", httpx.MockTransport(answer)):
            self.sense.watch("a", "Lamp", "light", "plug", "0")
            self.sense.watch("b", "Fan", "fan", "plug", "1")
            self.sense.watch("c", "Gone", "fan", "plug", "7")
            await self.sense.tick()
            n = asked.count("/rpc/Shelly.GetStatus")
            self.t += 5
            await self.sense.tick()
            self.assertEqual((n, asked.count("/rpc/Shelly.GetStatus")), (1, 1))
            self.assertEqual((self.sense.public("a")["w"], self.sense.public("b")["w"], self.sense.public("c")["w"]), (60.0, 0.0, None))
            self.assertIn("no power reading", self.sense.public("c")["says"])
            rows = await ps.sources()
            self.assertEqual([(r["ch"], r["w"]) for r in rows], [("0", 60.0), ("1", 0.0)])

    async def test_a_plug_that_does_not_answer_stops_nobody(self):
        async def read(d):
            if d["id"] == "dead":
                raise httpx.ConnectTimeout("x")
            return {"0": {"w": 4.0, "wh": None, "on": True}}
        self.sense.read = read
        devs = {i: {"id": i, "kind": "shelly", "name": i, "host": "127.0.0.9"} for i in ("dead", "good")}
        with mock.patch.dict(devices._devices, devs, clear=True):
            self.sense.watch("a", "A", "tv", "dead", "0")
            self.sense.watch("b", "B", "tv", "good", "0")
            self.sense.watch("c", "C", "tv", "removed", "0")
            await self.sense.tick()
        self.assertEqual(self.sense.public("b")["w"], 4.0)
        self.assertTrue(self.sense.public("a")["error"])
        self.assertNotIn("Timeout", self.sense.public("a")["error"])
        self.assertIn("not under DEVICES", self.sense.public("c")["error"])

    async def test_news_reach_the_owner_and_are_saved(self):
        got = []

        async def told(a, e):
            got.append((a["name"], e["kind"]))

        async def read(d):
            return {"0": {"w": 1500.0, "wh": None, "on": True}}
        self.sense.read, self.sense.told = read, told
        with mock.patch.dict(devices._devices, {"p": {"id": "p", "kind": "shelly", "name": "Plug", "host": "127.0.0.9"}}, clear=True):
            self.sense.watch("i", "Iron", "iron", "p", "0", limit=1)
            for _ in range(8):
                await self.sense.tick()
                self.t += 12
        self.assertEqual(got, [("Iron", "long")])
        self.assertEqual(json.loads(self.store.read_text())["things"][0]["state"]["told"], 1)


class WholeDay(Case):
    def test_a_day_is_whole_only_when_somebody_looked_from_midnight_on(self):
        """The PC is off at night: what the plug counted meanwhile belongs to no single day, so today's figure is not called today's."""
        self.sense.watch("f", "Fan", "fan", "plug", "0")
        count = lambda t: (t - T0) / 36                       # 100 W
        self.play("f", lambda s: 100, 14 * 3600, 60, count)
        self.assertFalse(self.sense.public("f")["whole_day"], "added at nine")
        self.t = T0 + 24 * 3600
        self.play("f", lambda s: 100, 3600, 60, count)
        p = self.sense.public("f")
        self.assertLess(p["today"], 0.2)
        self.assertFalse(p["whole_day"])
        self.play("f", lambda s: 100, 20 * 3600, 60, count)
        p = self.sense.public("f")
        self.assertTrue(p["whole_day"], "BUCS looked through midnight")
        self.assertAlmostEqual(p["today"], 0.6, delta=0.01)

    def test_a_gap_without_a_counter_is_said_too(self):
        self.sense.watch("f", "Fan", "fan", "plug", "0")
        self.play("f", lambda s: 100, 16 * 3600, 60)
        self.assertTrue(self.sense.public("f")["whole_day"])
        self.t += 7200
        self.play("f", lambda s: 100, 600, 60)
        self.assertFalse(self.sense.public("f")["whole_day"], "two hours are missing in the sum")
        self.assertAlmostEqual(self.sense.public("f")["today"], 0.115, delta=0.006, msg="nothing is invented for the two hours nobody looked")


if __name__ == "__main__":
    unittest.main()
