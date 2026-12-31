"""v11 · TRACK STORE: what is kept of the positions BUCS has fetched anyway, for how long, and what is not kept."""
import asyncio
import json
import pathlib
import sqlite3
import sys
import tempfile
import unittest
import unittest.mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tracks  # noqa: E402

T0 = 1_798_600_000.0


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def ac(hx="ae0001", **k):
    return {"hex": hx, "flight": "TST1 ", "t": "A320", "lat": 18.5, "lon": 73.8, "alt_baro": 9000, "gs": 300.4, "track": 90.2, "seen_pos": 2, "category": "A3", **k}


def fix(k, ts, lat=18.5, lon=73.8, **o):
    return {"k": k, "label": k, "type": "", "light": False, "ts": ts, "lat": lat, "lon": lon, "alt": 9000, "gs": 300, "trk": 90, **o}


class FromFeed(unittest.TestCase):
    def test_what_is_kept_and_what_not(self):
        p = {"ac": [ac(), ac("ae0002", alt_baro="ground"), ac("ae0003", seen_pos=61), ac("ae0004", seen_pos=None), ac("~ae0005"), ac("ae0006", dbFlags=4), ac("ae0007", dbFlags=8), ac("ae0008", lat=None)]}
        r = tracks.from_adsb(p, T0)
        self.assertEqual([x["k"] for x in r], ["ae0001"])             # on the ground, too old, no time, no address, asked to be hidden, no place
        self.assertEqual((r[0]["ts"], r[0]["label"], r[0]["light"], r[0]["gs"]), (T0 - 2, "TST1", False, 300.4))

    def test_light_aircraft_and_unknown_ones_are_marked(self):
        r = tracks.from_adsb({"ac": [ac("a1", category="A1"), ac("a2", category=None), ac("a3", category="A5"), ac("a4", category="A1", dbFlags=1)]}, T0)
        self.assertEqual([x["light"] for x in r], [True, True, False, False])
        self.assertEqual([x["label"] for x in r], ["", "", "TST1", "TST1"])                                  # a private person's name is not kept

    def test_a_light_aircraft_has_no_address_that_leads_to_its_owner(self):
        r = tracks.from_adsb({"ac": [ac("a1b2c3", category="A1"), ac("a1b2c3", category="A1"), ac("d4e5f6", category="A1")]}, T0)
        self.assertNotIn("a1b2c3", json.dumps(r))                     # the 24-bit address stands for one registration
        self.assertEqual(r[0]["k"], r[1]["k"])                        # still one track
        self.assertNotEqual(r[0]["k"], r[2]["k"])

    def test_garbage(self):
        for p in (None, {}, {"ac": None}, {"ac": [{}]}):
            self.assertEqual(tracks.from_adsb(p, T0), [])


class Store(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.t = tracks.Tracks(pathlib.Path(tempfile.mkdtemp(prefix="trk-")) / "t.db", self.clock)

    def tearDown(self):
        self.t.close()

    def test_real_times_come_back_and_close_positions_are_thinned(self):
        self.t.add("air", [fix("a", T0 - 100), fix("b", T0 - 100, lat=-33.12345, lon=-179.98765, alt=None, gs=None, trk=None)])
        self.t.add("air", [fix("a", T0 - 95)])                        # 5 s later: left out
        self.t.add("air", [fix("a", T0 - 80, lat=18.6)])
        a, b = self.t.read("air", T0 - 200, T0)
        self.assertEqual([p[0] for p in a["pts"]], [T0 - 100, T0 - 80])
        self.assertEqual(b["pts"], [(T0 - 100, -33.12345, -179.98765, None, None, None)])

    def test_a_restart_does_not_keep_the_same_position_twice(self):
        self.t.add("mil", [fix("a", T0 - 100)])
        t2 = tracks.Tracks(self.t.db, self.clock)
        self.assertEqual(t2.add("mil", [fix("a", T0 - 100), fix("a", T0 - 30)]), 1)
        t2.close()

    def test_nonsense_is_not_kept(self):
        self.assertEqual(self.t.add("air", [fix("a", T0, lat=95), fix("b", T0 + 5000), fix("c", T0 - 30 * 86400)]), 0)

    def test_a_week_and_a_day(self):
        self.t.add("air", [fix("old", T0 - 6 * 86400), fix("light", T0 - 86000, light=True), fix("new", T0)])
        self.clock.t += 2 * 86400
        self.t.prune()
        self.assertEqual({o["k"] for o in self.t.read("air", 0, self.clock.t)}, {"new"})
        self.assertEqual(self.t.stats()["positions"], 1)

    def test_a_light_aircraft_that_still_flies_loses_its_older_way(self):
        self.t.add("air", [fix("light", T0 - 90000, light=True), fix("light", T0 - 50, light=True), fix("big", T0 - 90000), fix("big", T0 - 50)])
        self.t.prune()
        self.assertEqual({o["k"]: len(o["pts"]) for o in self.t.read("air", 0, T0)}, {"light": 1, "big": 2})

    def test_the_cap_takes_the_oldest(self):
        self.t.add("mil", [fix(f"k{i}", T0 - 1000 + i * 100) for i in range(8)])
        most, tracks.MAX_ROWS = tracks.MAX_ROWS, 5
        try:
            self.t.prune()
        finally:
            tracks.MAX_ROWS = most
        self.assertEqual({o["k"] for o in self.t.read("mil", 0, T0)}, {f"k{i}" for i in range(3, 8)})

    def test_sources_are_apart_and_can_be_deleted_apart(self):
        self.t.add("air", [fix("a", T0)])
        self.t.add("mil", [fix("a", T0)])
        self.t.count("mil", {"": 5, "Europe": 2}, T0)
        self.t.forget("air")
        self.assertEqual((self.t.read("air", 0, T0), len(self.t.read("mil", 0, T0)), self.t.counts("mil", "Europe")), ([], 1, [(int(T0), 2)]))
        self.assertEqual(self.t.areas("mil"), ["Europe"])
        self.assertEqual(self.t.add("air", [fix("a", T0)]), 1)        # and it can start again
        self.t.forget()
        self.assertEqual(self.t.stats()["positions"], 0)

    def test_an_airliner_whose_first_message_had_no_category_gets_its_name(self):
        for i, c in enumerate((None, "A5", "A5")):
            self.t.add("air", tracks.from_adsb({"ac": [ac("ae0009", category=c)]}, T0 - 60 + i * 20))
        named = [o for o in self.t.read("air", 0, T0) if not o["light"]]
        self.assertEqual([(o["label"], len(o["pts"])) for o in named], [("TST1", 2)])

    def test_deleted_is_gone_from_the_disk_too(self):
        self.t.add("mil", [fix(f"zq{i:04d}", T0 - 100 + i % 50, label=f"SECRET{i}") for i in range(900)])
        self.assertTrue(any(b"SECRET" in f.read_bytes() for f in self.t.db.parent.iterdir() if not f.name.endswith("-shm")))
        self.t.forget()
        for f in self.t.db.parent.iterdir():
            if not f.name.endswith("-shm"):
                self.assertFalse(b"SECRET" in f.read_bytes(), f.name)

    def test_a_file_that_was_put_aside_is_deleted_too(self):
        d = pathlib.Path(tempfile.mkdtemp(prefix="trk-"))
        t = tracks.Tracks(d / "t.db", self.clock)
        t.add("mil", [fix("a", T0 - 5, label="SECRET77")])
        t.close()
        (d / "t.db").write_bytes(b"broken header" + (d / "t.db").read_bytes()[13:])
        t = tracks.Tracks(d / "t.db", self.clock)
        self.addCleanup(t.close)
        held = lambda: [f.name for f in d.iterdir() if not f.name.endswith("-shm") and b"SECRET77" in f.read_bytes()]      # noqa: E731
        self.assertTrue(held())
        t.forget()
        self.assertEqual((held(), t.stats()["aside"]), ([], None))

    def test_a_damaged_file_is_put_aside(self):
        d = pathlib.Path(tempfile.mkdtemp(prefix="trk-"))
        (d / "t.db").write_bytes(b"this is no database at all, only some text that is long enough" * 40)
        t = tracks.Tracks(d / "t.db", self.clock)
        self.addCleanup(t.close)
        t.add("air", [fix("a", T0 - 5)])
        self.assertEqual(len(t.read("air", 0, T0)), 1)
        self.assertTrue([f for f in d.iterdir() if ".broken" in f.name])      # not thrown away
        self.assertEqual(t.stats()["aside"], T0)                              # and the page can say so
        self.assertTrue(issubclass(sqlite3.OperationalError, sqlite3.DatabaseError))      # a locked file is an OperationalError: it must not be put aside
        with unittest.mock.patch.object(tracks.sqlite3, "connect", side_effect=sqlite3.OperationalError("database is locked")):
            with self.assertRaises(sqlite3.OperationalError):
                tracks.Tracks(d / "t.db", self.clock)

    def test_a_common_way_needs_many_aircraft_on_several_days(self):
        for day in range(3):
            self.t.add("air", [fix(f"d{day}n{i}", T0 - day * 86400 - i * 60, trk=88 + i) for i in range(3)])      # nine aircraft, east, three days
        self.t.add("air", [fix("same", T0 - i * 60, lat=20.1) for i in range(20)])                            # one aircraft, twenty times
        self.t.add("air", [fix(f"one{i}", T0 - i, lat=22.1) for i in range(9)])                              # nine on a single day
        w = self.t.ways("air")
        self.assertEqual([(x["n"], x["days"], x["dir"]) for x in w], [(9, 3, 90)])
        self.assertAlmostEqual(w[0]["lat"], 18.5, delta=0.25)

    def test_north_is_one_direction(self):
        for day in range(2):
            self.t.add("air", [fix(f"d{day}n{i}", T0 - day * 86400 - i, trk=(350 + 5 * i) % 360) for i in range(4)])
        self.assertEqual([(x["n"], x["dir"]) for x in self.t.ways("air")], [(8, 0)])

    def test_push_from_the_loop(self):
        async def go():
            st = {"tracks": self.t}
            tracks.keep_adsb(st, "mil", {"ac": [ac(category=None)]}, T0, {"": 1})
            tracks.keep_adsb({}, "mil", {"ac": [ac()]}, T0)           # without a store nothing happens
            await self.t.settled()
        asyncio.run(go())
        o = self.t.read("mil", 0, T0)[0]
        self.assertEqual((o["label"], o["light"], len(o["pts"])), ("TST1", False, 1))
        self.assertEqual(self.t.counts("mil"), [(int(T0), 1)])


if __name__ == "__main__":
    unittest.main()
