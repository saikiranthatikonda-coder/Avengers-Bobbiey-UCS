"""v11 · ODDS: counting made-up ensemble runs, the windows of the hours, the free share, the key, and the sentences. No question leaves this PC."""
import asyncio
import pathlib
import sys
import tempfile
import unittest
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import odds  # noqa: E402

run = asyncio.run
T0 = 1_798_600_800.0 // 3600 * 3600                                       # a full hour


class Clock:
    t = T0

    def __call__(self):
        return self.t


def hourly(names, runs, hours=6, at=T0):
    """runs: {quantity: [[value per hour] per run]}"""
    h = {"time": [int(at + 3600 * i) for i in range(hours)]}
    for q in names:
        for i, row in enumerate(runs[q]):
            h[q + (f"_member{i:02d}" if i else "")] = row
    return h


class Count(unittest.TestCase):
    def test_rain_of_the_hour_before_and_temperature_of_the_moment(self):
        t = [int(T0 + 3600 * i) for i in range(6)]
        rain = [9, 9, 1, 2, 9, 9]                                            # stands for the hour that ends then
        self.assertEqual(odds.value(t, rain, T0 + 3600, T0 + 3 * 3600, "sum", True), 3)
        self.assertEqual(odds.value(t, rain, T0 + 3600, T0 + 3 * 3600, "max", False), 9)

    def test_a_run_with_a_hole_is_not_counted(self):
        h = hourly(["precipitation"], {"precipitation": [[0] * 6, [0, None, 0, 0, 0, 0], [5] * 6]})
        c = odds.count(h, T0, T0 + 3 * 3600, [{"kind": "dry", "limit": .2}])
        self.assertEqual((c["n"], c["hit"], c["pct"]), (2, 1, 50))

    def test_all_conditions_in_the_same_run(self):
        h = hourly(["precipitation", "wind_gusts_10m"], {"precipitation": [[0] * 6, [0] * 6, [3] * 6, [3] * 6], "wind_gusts_10m": [[20] * 6, [60] * 6, [20] * 6, [60] * 6]})
        c = odds.count(h, T0, T0 + 7200, [{"kind": "dry", "limit": .2}, {"kind": "calm", "limit": 40}])
        self.assertEqual((c["each"], c["hit"], c["pct"]), ([2, 2], 1, 25))       # 25%, not 50%: each run is one possible evening

    def test_word_and_range_go_together(self):
        for p, w in [(2, "almost no chance (1 to 5%)"), (50, "roughly even (45 to 55%)"), (79, "likely (55 to 80%)"), (100, "almost certain (95 to 99%)")]:
            self.assertEqual(odds.word(p), w)

    def test_limits_that_make_no_sense(self):
        self.assertIsInstance(odds.clean([{"kind": "warmer", "limit": 400}]), str)
        self.assertIsInstance(odds.clean([{"kind": "snowfall"}]), str)
        self.assertIsInstance(odds.clean([]), str)
        self.assertEqual(odds.clean([{"kind": "dry", "limit": 77}]), [{"kind": "dry", "limit": .2}])


class Ask(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.now, self.asked, self.reply = Clock(), [], None
        self.now.t = T0

        async def fetch(url, p):
            self.asked.append((url, p))
            if self.reply:
                return self.reply
            n = 51 if "ecmwf" in p["models"] else 31
            names = p["hourly"].split(",")
            return 200, {"X-RateLimit-Cost": "5.1"}, {"hourly": hourly(names, {q: [[0 if i < n * 2 // 3 else 4] * 8 for i in range(n)] for q in names}, 8, T0 + 3600)}
        self.o = odds.Odds({}, pathlib.Path(self.t.name) / "o.json", fetch=fetch, now=self.now)
        self.o.settings(free=True)

    def ask(self, **k):
        a = {"lat": 18.5204, "lon": 73.8567, "start": T0 + 7200, "end": T0 + 5 * 3600, "conds": [{"kind": "dry"}], "place": "Pune"} | k
        return run(self.o.ask(**a))

    def test_the_runs_are_counted_and_named(self):
        d = self.ask()
        self.assertTrue(d["ok"], d)
        self.assertEqual([(s["name"], s["n"], s["hit"]) for s in d["systems"]], [("ECMWF", 51, 34), ("NOAA GFS", 31, 20)])
        self.assertEqual((d["pct"], d["licence"]), (67, "CC BY 4.0"))
        self.assertIn("34 of 51", d["text"])
        self.assertEqual({p["latitude"] for _, p in self.asked}, {18.52})          # a rounded place goes out
        self.assertNotIn("lat", odds.shown(d))

    def test_off_until_the_access_is_chosen(self):
        self.o.settings(free=False)
        d = self.ask()
        self.assertEqual((d["ok"], d["off"], self.asked, self.o.public()["ready"]), (False, True, [], False))
        self.now.t = T0 + 5 * 3600
        self.assertFalse(run(self.o.happened({"lat": 18.52, "lon": 73.86, "start": T0, "end": T0 + 7200, "conds": [{"kind": "dry", "limit": .2}]}))["ok"])
        self.assertEqual(self.asked, [])
        self.now.t = T0
        for how in ({"free": True}, {"free": False, "key": "secretkey99"}, {"key": "", "base": "https://weather.example.org/v1/ensemble"}):
            self.o.settings(**how)
            again = odds.Odds({}, self.o.store, fetch=self.o._fetch, now=self.now)                       # the choice is kept
            self.assertTrue(again.ready(), how)
            self.assertTrue(self.ask()["ok"], how)
        self.o.settings(base="")
        self.assertFalse(self.ask()["ok"])

    def test_asked_once_an_hour(self):
        self.ask()
        n = len(self.asked)
        self.ask(conds=[{"kind": "rain", "limit": 2}])                             # another question to the same runs
        self.assertEqual(len(self.asked), n)
        self.now.t += 3700
        self.ask()
        self.assertGreater(len(self.asked), n)

    def test_the_free_share_ends(self):
        self.o.used = [self.o._today(), odds.DAY_BUDGET]
        d = self.ask()
        self.assertFalse(d["ok"])
        self.assertEqual(self.asked, [])
        self.o.settings(key="secretkey99")
        self.assertTrue(self.ask()["ok"])
        self.assertEqual((self.asked[0][0], self.asked[0][1]["apikey"]), (odds.PAID, "secretkey99"))
        self.assertNotIn("secretkey99", str(self.o.public()))

    def test_too_many_questions_is_a_pause_not_a_loop(self):
        self.reply = (429, {"Retry-After": "600"}, {"error": True, "reason": "limit"})
        self.assertFalse(self.ask()["ok"])
        n = len(self.asked)
        self.assertFalse(self.ask()["ok"])
        self.assertEqual(len(self.asked), n)

    def test_a_silent_service_gives_no_number(self):
        self.reply = (500, {}, None)
        d = self.ask()
        self.assertFalse(d["ok"])
        self.assertNotIn("pct", d)
        self.assertNotRegex(d["error"], r"Error|Traceback|http")

    def test_times_that_cannot_be_asked(self):
        self.assertFalse(self.ask(end=T0 + 3600)["ok"])
        self.assertFalse(self.ask(start=T0 - 9e4, end=T0 - 8e4)["ok"])
        self.assertFalse(self.ask(start=T0 + 40 * 86400, end=T0 + 40 * 86400 + 3600)["ok"])
        self.assertEqual(self.asked, [])

    def test_at_most_three_days_at_once(self):
        self.assertFalse(self.ask(end=T0 + 7200 + 4 * 86400)["ok"])

    def test_two_systems_that_disagree_are_called_open(self):
        async def fetch(url, p):
            n, wet = (51, 4) if "ecmwf" in p["models"] else (31, 0)
            names = p["hourly"].split(",")
            return 200, {}, {"hourly": hourly(names, {q: [[wet if i < n // 2 else 0] * 8 for i in range(n)] for q in names}, 8, T0 + 3600)}
        self.o._fetch = fetch
        d = self.ask()
        self.assertTrue(d["apart"])
        self.assertIn("NOAA GFS sees it differently: 100%", d["text"])

    def test_what_really_happened(self):
        spec = {"lat": 18.52, "lon": 73.86, "start": T0, "end": T0 + 7200, "conds": [{"kind": "dry", "limit": .2}]}
        self.assertFalse(run(self.o.happened(spec))["ok"])
        self.now.t = T0 + 5 * 3600
        self.reply = (200, {}, {"hourly": {"time": [int(T0 + 3600 * i) for i in range(3)], "precipitation": [5, 0, 1.5]}})
        d = run(self.o.happened(spec))
        self.assertEqual((d["ok"], d["happened"], d["values"]), (True, False, ["1.5 mm"]))      # the 5 mm fell before


class Sentence(unittest.TestCase):
    NOW = datetime(2026, 12, 30, 9, 0).timestamp()                              # a Wednesday

    def test_understood(self):
        d = odds.understand("What are the odds it stays dry tomorrow from 5 to 8 pm in Pune?", self.NOW)
        self.assertEqual((d["conds"][0]["kind"], d["place"], datetime.fromtimestamp(d["start"]), datetime.fromtimestamp(d["end"])), ("dry", "Pune", datetime(2026, 12, 31, 17), datetime(2026, 12, 31, 20)))
        d = odds.understand("what are the odds it stays dry and gusts below 40 on friday", self.NOW)
        self.assertEqual(([c["kind"] for c in d["conds"]], datetime.fromtimestamp(d["start"]).day), (["dry", "calm"], 1))
        d = odds.understand("how likely is it that it rains tonight", self.NOW)
        self.assertEqual(datetime.fromtimestamp(d["end"]), datetime(2026, 12, 31, 2))

    def test_not_understood_is_none(self):
        for s in ("what are the odds of a price rise tomorrow", "what are the odds it stays dry", "will it rain tomorrow", "odds"):
            self.assertIsNone(odds.understand(s, self.NOW), s)


if __name__ == "__main__":
    unittest.main()
