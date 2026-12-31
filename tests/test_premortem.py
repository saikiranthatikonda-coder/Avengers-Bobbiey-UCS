"""v11 · DAY PREMORTEM: made-up days, what falls with what, the way that is asked for and never guessed."""
import asyncio
import pathlib
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import premortem as pm  # noqa: E402

run = asyncio.run
D = datetime(2026, 12, 30)
at = lambda h, m=0: (D + timedelta(hours=h, minutes=m)).timestamp()                     # noqa: E731


def ev(i, start, minutes, place="", online=False, flight="", title=None):
    return {"id": i, "title": title or f"Item {i}", "start": start, "end": start + minutes * 60, "place": place, "online": online, "flight": flight}


class Build(unittest.TestCase):
    def test_the_connection_breaks_most(self):
        d = pm.build([ev("a", at(9), 30, online=True), ev("b", at(11), 30, online=True), ev("c", at(14), 60, "Cafe Marigold, Pune"), ev("d", at(16), 30, online=True)])
        self.assertEqual((d["top"]["key"], d["top"]["n"], d["n"]), ("net", 3, 4))
        self.assertEqual({f["id"] for f in d["top"]["falls"]}, {"a", "b", "d"})
        self.assertTrue(d["do"])
        self.assertIn("3 of 4", d["say"])

    def test_an_overrun_runs_on_until_there_is_air(self):
        e = [ev("a", at(9), 60, online=True), ev("b", at(10), 60, online=True), ev("c", at(11), 30, online=True), ev("d", at(15), 30, online=True)]
        rows = pm.late(e, 0, 15, {})
        self.assertEqual([r["id"] for r in rows], ["b", "c"])                         # d has hours of air
        e[1] = ev("b", at(10, 30), 60, online=True)
        self.assertEqual(pm.late(e, 0, 15, {}), [])
        self.assertTrue(pm.late(e, 0, 60, {}))

    def test_a_way_is_asked_for_not_guessed(self):
        e = [ev("a", at(9), 60, "Cafe Marigold, Pune"), ev("b", at(10, 20), 60, "Plot 14, Hinjawadi, Pune")]
        d = pm.build(e)
        self.assertEqual((len(d["ask"]), d["ask"][0]["gap"], d["clash"]), (1, 20, []))
        d = pm.build(e, {d["ask"][0]["pair"]: 45})
        self.assertEqual(d["ask"], [])
        self.assertIn("45 min", d["clash"][0])

    def test_overlap_and_blank(self):
        d = pm.build([ev("a", at(9), 60, title="Review"), ev("b", at(9, 30), 60, online=True, title="Call")])
        self.assertIn("30 minutes", d["clash"][0])
        self.assertEqual(d["blank"], ["Review"])

    def test_a_long_one_overlaps_with_all_it_covers(self):
        d = pm.build([ev("a", at(9), 180, title="Workshop"), ev("b", at(9, 30), 30, title="Call"), ev("c", at(11), 30, title="Dentist")])
        self.assertEqual(len(d["clash"]), 2)
        self.assertTrue(any("Workshop" in c and "Dentist" in c for c in d["clash"]))

    def test_a_house_number_alone_is_no_place(self):
        e = [ev("a", at(9), 60, "12, MG Road, Pune"), ev("b", at(11), 60, "12, Park Street, Pune")]
        d = pm.build(e)
        self.assertEqual((len(d["ask"]), [p for p in d["points"] if p["key"].startswith("at:")]), (1, []))
        d = pm.build([ev("a", at(9), 60, "Room 4, Baner Hub, Pune"), ev("b", at(11), 60, "Room 4, Baner Hub, Pune")])
        self.assertEqual([p["name"] for p in d["points"] if p["key"].startswith("at:")], ["Getting into Room 4, Baner Hub"])
        self.assertEqual(pm.spot("Cafe Marigold, Pune"), pm.spot("Cafe Marigold"))

    def test_a_flight_takes_what_comes_after(self):
        d = pm.build([ev("a", at(8), 120, flight="AI 855"), ev("b", at(13), 60, "Hotel Sea View, Goa"), ev("c", at(16), 30, online=True)])
        f = next(p for p in d["points"] if p["key"] == "fl:a")
        self.assertEqual({x["id"] for x in f["falls"]}, {"a", "b"})

    def test_a_weak_battery_is_named(self):
        e = [ev("a", at(9), 30, online=True), ev("b", at(11), 30, online=True)]
        weak = {p["key"]: p["weak"] for p in pm.build(e, battery={"percent": 21, "plugged": False})["points"]}
        self.assertIn("21%", weak["pc"])
        self.assertEqual({p["key"]: p["weak"] for p in pm.build(e, battery={"percent": 21, "plugged": True})["points"]}["pc"], "")

    def test_an_empty_day_claims_nothing(self):
        d = pm.build([])
        self.assertEqual((d["n"], d["top"], d["do"], d["points"]), (0, None, "", []))


class Store(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        E = lambda t, h, mi=30, loc="", link="", resp="accepted", day=0: SimpleNamespace(title=t, start=D + timedelta(days=day, hours=h), duration_min=mi, location=loc, meet_link=link, response=resp, calendar="Work")    # noqa: E731
        self.st = {"agenda": SimpleNamespace(source="google", events=[E("Done", 7), E("Call", 11, link="https://meet.example/x"), E("Lunch", 13, 60, "Cafe Marigold, Pune"), E("Visit", 15, 60, "Plot 14, Hinjawadi, Pune"), E("No", 16, resp="declined"), E("Next day", 9, day=1), E("Holiday", 0, 1440)])}
        self.path = pathlib.Path(self.t.name) / "m.json"
        self.p = pm.Premortem(self.st, self.path, now=lambda: at(10), battery=lambda: None, forecast=self.fc)

    async def fc(self, evs):
        return {}

    def test_only_what_is_still_to_come_and_accepted(self):
        self.assertEqual([e["title"] for e in self.p.events("today")], ["Call", "Lunch", "Visit"])
        self.assertEqual([e["title"] for e in self.p.events("tomorrow")], ["Next day"])

    def test_a_silent_forecast_is_left_out_and_said(self):
        async def broken(evs):
            raise RuntimeError("x")
        self.p._forecast = broken
        d = run(self.p.look())
        self.assertTrue(d["ok"])
        self.assertIn("forecast", d["silent"][0])
        self.assertNotIn("weather", [p["key"] for p in d["points"]])

    def test_the_way_and_the_own_need_are_remembered(self):
        pair = run(self.p.look())["ask"][0]["pair"]
        self.assertTrue(self.p.way(pair, 35)["ok"])
        self.assertFalse(self.p.way(pair, 5000)["ok"])
        e = [x["id"] for x in self.p.events("today")]
        self.assertTrue(self.p.need("The slides", e[:2])["ok"])
        self.assertFalse(self.p.need("The slides", [])["ok"])
        again = pm.Premortem(self.st, self.path, now=lambda: at(10), battery=lambda: None, forecast=self.fc)
        d = run(again.look())
        self.assertEqual(d["ask"], [])
        own = next(p for p in d["points"] if p["key"].startswith("own:"))
        self.assertEqual((own["name"], own["n"]), ("The slides", 2))
        self.assertTrue(again.drop(own["own"])["ok"])
        self.assertFalse(any(p["key"].startswith("own:") for p in run(again.look())["points"]))

    def test_without_a_calendar(self):
        d = run(pm.Premortem({}, self.path, now=lambda: at(10), battery=lambda: None).look())
        self.assertEqual((d["n"], d["linked"]), (0, False))


if __name__ == "__main__":
    unittest.main()
