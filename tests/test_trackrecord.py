"""v11 · TRACK RECORD: the score by hand, nothing said before 20, a prediction can't be bent afterwards, and weather settles itself."""
import asyncio
import pathlib
import sys
import tempfile
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import proof  # noqa: E402
import trackrecord as tr  # noqa: E402

run = asyncio.run
T0 = datetime(2026, 12, 30, 9, 0).timestamp()


class Clock:
    t = T0

    def __call__(self):
        return self.t


def rows(*ps):
    return [{"p": p, "happened": h} for p, h in ps]


class Score(unittest.TestCase):
    def test_brier_by_hand(self):
        self.assertAlmostEqual(tr.brier(rows((80, True), (80, False), (50, True))), (.04 + .64 + .25) / 3)

    def test_nothing_before_twenty(self):
        s = tr.score(rows(*[(70, True)] * 19))
        self.assertEqual((s["settled"], s["needs"]), (19, 1))
        self.assertNotIn("brier", s)
        s = tr.score(rows(*[(70, True)] * 14, *[(70, False)] * 6))
        self.assertEqual((s["brier"], s["happened_pct"], s["said_pct"], s["lean"]), (.21, 70, 70, "about right on average"))

    def test_a_band_with_few_has_no_percentage(self):
        s = tr.score(rows(*[(70, True)] * 18, (10, False), (10, False)))
        b = {x["word"]: x for x in s["bands"] if x["n"]}
        self.assertEqual([x["pct"] for x in b.values() if x["n"] == 2], [None])
        self.assertEqual([x["pct"] for x in b.values() if x["n"] == 18], [100])

    def test_too_sure_is_said(self):
        self.assertIn("too high by 45", tr.score(rows(*[(95, True)] * 10, *[(95, False)] * 10))["lean"])


class Keep(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.now = Clock()
        self.now.t = T0
        self.path = pathlib.Path(self.t.name) / "p.json"
        self.r = tr.Record({}, self.path, self.now)

    def test_vague_or_certain_or_past_is_refused(self):
        for text, p, due in [("Is it dry?", 50, T0 + 9), ("The parcel arrives", 100, T0 + 9), ("The parcel arrives", 0, T0 + 9), ("The parcel arrives", 50, T0 - 9), ("x", 50, T0 + 9), ("The parcel arrives", "many", T0 + 9)]:
            d = self.r.add(text, p, due)
            self.assertFalse(d["ok"], text)
            self.assertTrue(d["error"])

    def test_no_bending_afterwards(self):
        i = self.r.add("The parcel arrives", 90, T0 + 100)["id"]
        self.assertFalse(self.r.settle(i, False)["ok"])                             # it can still happen
        self.now.t += 200
        self.assertFalse(self.r.take_back(i)["ok"])                                 # its day has come: it counts
        self.assertTrue(self.r.settle(i, False)["ok"])
        self.assertEqual(tr.Record({}, self.path, self.now).rows[0]["happened"], False)

    def test_taken_back_is_counted_as_that(self):
        self.r.take_back(self.r.add("The parcel arrives", 90, T0 + 100)["id"])
        d = self.r.public()
        self.assertEqual((d["who"]["you"]["back"], d["open"]), (1, []))

    def test_both_get_the_same_answer(self):
        a = self.r.add("The parcel arrives", 90, T0 + 100, "you", "d1")["id"]
        self.r.add("The parcel arrives", 30, T0 + 100, "bucs", "d1")
        self.r.settle(a, True)
        self.assertEqual([x["happened"] for x in self.r.rows], [True, True])
        self.assertNotIn("you", self.r.public()["duel"])

    def test_weather_settles_itself_from_the_past_hours(self):
        spec = {"lat": 18.5, "lon": 73.9, "start": T0 + 3600, "end": T0 + 7200, "conds": [{"kind": "dry", "limit": .2}]}
        i = self.r.add("Pune: stays dry", 80, T0 + 7200, "weather", spec=spec)["id"]
        happened = mock.AsyncMock(return_value={"ok": True, "happened": True, "by": "the analysis", "values": ["0 mm"]})
        self.r.state["odds"] = SimpleNamespace(happened=happened)
        self.assertEqual(run(self.r.look()), 0)
        happened.assert_not_awaited()
        self.assertFalse(self.r.settle(i, True)["ok"])                              # nor by hand before the hours are over
        self.now.t = T0 + 7200 + 7300
        self.assertEqual(run(self.r.look()), 1)
        d = self.r.public()["done"][0]
        self.assertEqual((d["happened"], d["by"]), (True, "the analysis: 0 mm"))
        self.assertNotIn("spec", d)

    def test_bucs_is_not_told_your_number(self):
        seen = []

        class Brain:
            async def think(self, p, **k):
                seen.append(p)
                return "CHANCE: 35\nWHY: Parcels are often late."
        self.r.state["brain"] = Brain()
        self.r.add("The parcel arrives", 87, T0 + 9e4)
        with mock.patch.object(proof, "engine", lambda s: {"ready": True, "name": "Test", "here": True}):
            d = run(self.r.number("The parcel arrives", T0 + 9e4))
        self.assertEqual((d["p"], d["why"]), (35, "Parcels are often late."))
        self.assertNotIn("87", seen[0])


class Said(unittest.TestCase):
    def test_sentences(self):
        d = tr.understand("I predict that the parcel arrives with 70 percent by Friday", T0)
        self.assertEqual((d["text"], d["p"], datetime.fromtimestamp(d["due"]).date().isoformat()), ("the parcel arrives", 70, "2027-01-01"))
        d = tr.understand("I bet the invoice is paid by the end of the month with 60%", T0)
        self.assertEqual((d["text"], d["p"], datetime.fromtimestamp(d["due"]).date().isoformat()), ("the invoice is paid", 60, "2026-12-31"))
        for s in ("I predict rain", "I predict a win with 60%", "the parcel arrives by Friday"):
            self.assertIsNone(tr.understand(s, T0), s)

    def test_days(self):
        self.assertEqual(datetime.fromtimestamp(tr.day("31 January", T0)).date().isoformat(), "2027-01-31")
        self.assertEqual(datetime.fromtimestamp(tr.day("wednesday", T0)).date().isoformat(), "2027-01-06")
        self.assertIsNone(tr.day("31 february", T0))


if __name__ == "__main__":
    unittest.main()
