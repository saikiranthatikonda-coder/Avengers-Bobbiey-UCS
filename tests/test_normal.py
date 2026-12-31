"""v11 · PERSONAL NORMAL: median and MAD by hand, silence until enough days, off until switched on, and gone when deleted."""
import pathlib
import sys
import tempfile
import time
import unittest
from datetime import datetime
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import normal  # noqa: E402

T0 = datetime(2026, 12, 30, 20, 30).timestamp()                                 # a Wednesday evening


class Clock:
    t = T0

    def __call__(self):
        return self.t


class Judge(unittest.TestCase):
    def test_the_middle_and_the_spread_by_hand(self):
        r = normal.robust(20, [10, 11, 12, 13, 14])
        self.assertEqual((r["median"], r["mad"]), (12, 1))
        self.assertAlmostEqual(r["m"], .6745 * 8)
        self.assertAlmostEqual(r["high"], 12 + 3.5 / .6745)

    def test_one_wild_day_does_not_move_it(self):
        self.assertEqual(normal.robust(12, [10, 11, 12, 13, 9000])["median"], 12)

    def test_a_flat_line_does_not_cry_at_a_breath(self):
        self.assertLess(abs(normal.robust(50.5, [50] * 20)["m"]), 3.5)

    def test_a_deleted_figure_is_gone_from_the_disk_too(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            n = normal.Normal({}, pathlib.Path(t) / "n.db")
            n.switch(True)
            n.add("resting_pulse", 71.5, "Resting pulse", " bpm", health=True)
            n.add("steps", 4000, "Steps")
            n.forget("resting_pulse")
            left = [p.name for p in pathlib.Path(t).glob("n.db*") if not p.name.endswith("-shm") and b"esting pulse" in p.read_bytes()]
            self.assertEqual((left, "steps" in n.kinds), ([], True))
            n.forget()

    def test_a_little_more_is_not_unusual(self):
        rows = [(T0 - d * 86400, 100 + d % 5 * 5) for d in range(1, 30)]                  # 100 to 120, the middle 110, the spread 5
        self.assertEqual([normal.judge(v, rows, T0, per="day")["odd"] for v in (122, 130, 140, 90, 80)], [False, False, True, False, True])

    def test_silent_until_enough_days(self):
        few = [(T0 - d * 86400, 10) for d in range(1, 4)]
        j = normal.judge(99, few, T0)
        self.assertFalse(j["known"])
        self.assertGreater(j["needs"], 0)
        self.assertNotIn("odd", j)

    def test_like_is_compared_with_like(self):
        rows = [(T0 - d * 86400, 50 + d % 3) for d in range(1, 40)] + [(T0 - d * 86400 - 12 * 3600, 5) for d in range(1, 40)]
        j = normal.judge(51, rows, T0)
        self.assertTrue(j["known"])
        self.assertFalse(j["odd"])                                                # the mornings are at 5: they are not asked
        self.assertIn("Wednesday evening", j["against"])
        self.assertTrue(normal.judge(5, rows, T0)["odd"])

    def test_today_does_not_prove_itself(self):
        rows = [(T0 - d * 86400, 10) for d in range(1, 40)] + [(T0 - 60 * i, 90) for i in range(1, 200)]
        self.assertTrue(normal.judge(90, rows, T0)["odd"])


class Keep(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.t.cleanup)
        self.db, self.now, self.m = pathlib.Path(self.t.name) / "n.db", Clock(), {"cpu": 20.0}
        self.now.t = T0
        self.n = normal.Normal({}, self.db, self.now, lambda: dict(self.m))
        self.addCleanup(self.n.forget)

    def test_off_until_switched_on(self):
        self.n.tick()
        self.assertFalse(self.n.add("steps", 4000, "Steps"))
        self.assertFalse(self.db.exists())
        self.assertFalse(self.n.look()["on"])

    def test_an_hour_becomes_one_figure(self):
        self.n.switch(True)
        for i in range(70):
            self.m["cpu"] = 90.0 if i == 7 else 20.0
            self.n.tick()
            self.now.t += 60
        got = self.n.conn.execute("SELECT k, ts, x FROM v").fetchall()
        self.assertEqual(got, [("cpu", int(T0 // 3600) * 3600, 20.0)])                # the middle one, the spike is gone

    def test_a_few_minutes_are_no_hour(self):
        self.n.switch(True)
        self.n.tick()
        self.now.t += 3600
        self.n.tick()
        self.assertEqual(self.n.conn.execute("SELECT COUNT(*) FROM v").fetchone()[0], 0)

    def test_unusual_is_said_with_its_usual(self):
        self.n.switch(True)
        for d in range(1, 40):
            self.n.put("net_down", 70 + d % 5, T0 - d * 86400)
        self.m = {"net_down": 700.0}
        self.n.tick()
        r = self.n.look()
        self.assertEqual((r["odd"], r["rows"][0]["odd"]), (1, True))
        self.assertIn("times your usual Wednesday evening", r["say"])

    def test_old_figures_go(self):
        self.n.switch(True)
        self.n.put("cpu", 5, T0 - 130 * 86400)
        self.n.tick()
        self.assertEqual(self.n.conn.execute("SELECT COUNT(*) FROM v").fetchone()[0], 0)

    def test_deleting_deletes_the_file(self):
        self.n.switch(True)
        self.n.put("cpu", 5)
        self.assertEqual(self.n.forget()["gone"], 1)
        self.assertEqual(list(self.db.parent.glob("n.db*")), [])
        self.assertFalse(self.n.on)

    def test_a_health_figure_of_another_part_says_what_it_is_not(self):
        self.n.switch(True)
        st = {"normal": self.n}
        for d in range(20, 0, -1):
            self.assertTrue(normal.note(st, "resting_pulse", 58 + d % 3, "Resting pulse", " bpm", health=True, ts=T0 - d * 86400))
        self.assertTrue(normal.note(st, "resting_pulse", 80, "Resting pulse", " bpm", health=True, ts=T0))
        r = next(x for x in self.n.look()["rows"] if x["key"] == "resting_pulse")
        self.assertTrue(r["odd"] and r["health"])
        self.assertIn(normal.HEALTH, r["text"])
        self.assertFalse(normal.note(st, "Bad Key", 1))
        self.assertFalse(normal.note(st, "resting_pulse", float("nan")))

    def test_the_real_reader_leaves_silence_out(self):
        n = normal.Normal({"sysmon": SimpleNamespace(latest={"cpu": 5.0, "mem": None}), "net": SimpleNamespace(last_latency_ms=None)}, self.db)
        self.assertEqual(n.read(), {"cpu": 5.0})


if __name__ == "__main__":
    unittest.main()
