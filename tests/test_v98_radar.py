"""v9.8 · SURROUNDINGS RADAR v2: honest fix ages, track history, CPA, squawk alerts.
Offline: every adsb.lol call is a fake fetch and the clock is a stand-in."""
import asyncio
import math
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import radar  # noqa: E402

CLAT, CLON = 10.0, 20.0                     # a public test point (not anyone's location)
KM_PER_DEG = 6371.0 * math.pi / 180


def run(c):
    return asyncio.run(c)


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class W:
    lat, lon, city = CLAT, CLON, "Testpoint"


def north(km):
    return CLAT + km / KM_PER_DEG


class FixAge(unittest.TestCase):
    def test_fix_time_uses_seen_pos(self):
        p = {"ac": [{"hex": "aa0001", "lat": north(20), "lon": CLON, "alt_baro": 9000, "gs": 300, "track": 0,
                     "seen_pos": 4.5, "seen": 0.3}]}
        r = radar.parse_aircraft(p, CLAT, CLON, 100, fetched_t=5000.0)[0]
        self.assertEqual(r["seen_pos_s"], 4.5)
        self.assertAlmostEqual(r["fix_t"], 4995.5, places=2)
        self.assertFalse(r["stale"])
        self.assertAlmostEqual(r["y_km"], 20.0, delta=0.05)
        self.assertAlmostEqual(r["x_km"], 0.0, delta=0.05)

    def test_missing_seen_pos_falls_back_or_stays_unknown(self):
        p = {"ac": [{"hex": "aa0002", "lat": north(5), "lon": CLON, "seen": 2.0},
                    {"hex": "aa0003", "lat": north(6), "lon": CLON},
                    {"hex": "aa0004", "lat": north(7), "lon": CLON, "seen_pos": 95.0}]}
        rows = {r["id"]: r for r in radar.parse_aircraft(p, CLAT, CLON, 100, fetched_t=100.0)}
        self.assertEqual(rows["aa0002"]["fix_t"], 98.0)
        self.assertIsNone(rows["aa0003"]["fix_t"])          # never invent an age
        self.assertTrue(rows["aa0004"]["stale"])
        # without a fetch time (old callers) the row still parses, fix_t unknown
        self.assertIsNone(radar.parse_aircraft(p, CLAT, CLON, 100)[0]["fix_t"])


class Trails(unittest.TestCase):
    def test_trail_accumulates_across_polls_and_expires(self):
        clock = Clock()
        state = {"lat": north(30)}

        async def fetch(url):
            ac = [{"hex": "bb0001", "flight": "TST1", "lat": state["lat"], "lon": CLON, "alt_baro": 12000,
                   "gs": 300, "track": 180, "seen_pos": 1.0}]
            if state.get("second"):
                ac.append({"hex": "bb0002", "lat": north(-10), "lon": CLON, "alt_baro": 5000, "seen_pos": 0.5})
            return 200, {"ac": ac}

        r = radar.Radar({"weather": W()}, fetch=fetch, now=clock)
        s1 = run(r.snapshot(100))
        a = s1["aircraft"]["rows"][0]
        self.assertEqual(len(a["trail"]), 1)

        clock.t += radar.AIR_TTL - 1                        # inside the cache: no new query, no new point
        state["lat"] = north(28)
        self.assertEqual(len(run(r.snapshot(100))["aircraft"]["rows"][0]["trail"]), 1)

        clock.t += 5                                        # cache expired: new report, new point
        state["second"] = True
        s2 = run(r.snapshot(100))
        rows = {x["id"]: x for x in s2["aircraft"]["rows"]}
        tr = rows["bb0001"]["trail"]
        self.assertEqual(len(tr), 2)
        self.assertLess(tr[0][2], tr[1][2])                 # oldest first, fix times
        self.assertAlmostEqual(tr[0][1], 30.0, delta=0.1)
        self.assertAlmostEqual(tr[1][1], 28.0, delta=0.1)
        self.assertEqual(len(rows["bb0002"]["trail"]), 1)

        # nothing reported for longer than TRAIL_S -> the history is gone
        clock.t += radar.TRAIL_S + 5
        r.prune_tracks()
        self.assertEqual(r.tracks, {})

    def test_old_points_drop_and_memory_is_bounded(self):
        clock = Clock(0.0)
        r = radar.Radar({}, now=clock)
        for i in range(radar.TRAIL_MAX_PTS + 10):
            r._remember({"ac": [{"hex": "cc0001", "lat": 10 + i * 0.01, "lon": 20, "seen_pos": 0}]}, float(i * 5))
        self.assertLessEqual(len(r.tracks["cc0001"]["pts"]), radar.TRAIL_MAX_PTS)
        last = (radar.TRAIL_MAX_PTS + 9) * 5.0
        self.assertTrue(all(last - p[0] <= radar.TRAIL_S for p in r.tracks["cc0001"]["pts"]))
        many = {"ac": [{"hex": f"d{i:05x}", "lat": 10, "lon": 20, "seen_pos": 0} for i in range(radar.TRAIL_MAX_AC + 50)]}
        r._remember(many, 1000.0)
        self.assertLessEqual(len(r.tracks), radar.TRAIL_MAX_AC)


class CPA(unittest.TestCase):
    def test_straight_at_the_centre(self):
        # 50 km north, flying due south at 300 kt (9.26 km/min): passes overhead in 50 / 9.26 = 5.4 min
        d, t = radar.cpa(0.0, 50.0, 180, 300)
        self.assertAlmostEqual(d, 0.0, delta=0.05)
        self.assertAlmostEqual(t, 5.4, delta=0.05)

    def test_passing_abeam(self):
        # 30 km west and 10 km north, flying due east at 240 kt (7.408 km/min): CPA 10 km in 30 / 7.408 = 4.05 min
        d, t = radar.cpa(-30.0, 10.0, 90, 240)
        self.assertAlmostEqual(d, 10.0, delta=0.05)
        self.assertAlmostEqual(t, 4.0, delta=0.1)

    def test_moving_away_or_unknown_has_no_cpa(self):
        self.assertEqual(radar.cpa(0.0, 50.0, 0, 300), (None, None))       # flying north, already past
        self.assertEqual(radar.cpa(0.0, 50.0, None, 300), (None, None))
        self.assertEqual(radar.cpa(0.0, 50.0, 180, 10), (None, None))      # too slow to predict

    def test_cpa_on_parsed_rows(self):
        p = {"ac": [{"hex": "ee0001", "lat": north(50), "lon": CLON, "alt_baro": 8000, "gs": 300, "track": 180, "baro_rate": -1200},
                    {"hex": "ee0002", "lat": north(20), "lon": CLON, "alt_baro": "ground", "gs": 40, "track": 180}]}
        rows = {r["id"]: r for r in radar.parse_aircraft(p, CLAT, CLON, 150, 0.0)}
        self.assertLess(rows["ee0001"]["cpa_km"], 0.5)
        self.assertAlmostEqual(rows["ee0001"]["cpa_min"], 5.4, delta=0.1)
        self.assertEqual(rows["ee0001"]["vtrend"], "descend")
        self.assertIsNone(rows["ee0002"]["cpa_km"])                          # on the ground


class Squawk(unittest.TestCase):
    def test_emergency_codes(self):
        self.assertIn("HIJACK", radar.squawk_alert("7500"))
        self.assertIn("RADIO FAILURE", radar.squawk_alert("7600"))
        self.assertIn("GENERAL EMERGENCY", radar.squawk_alert("7700"))
        self.assertIn("MINIMUM FUEL", radar.squawk_alert("2000", "minfuel"))
        self.assertIsNone(radar.squawk_alert("2000", "none"))
        self.assertIsNone(radar.squawk_alert(None))

    def test_rows_and_snapshot_alert(self):
        async def fetch(url):
            return 200, {"ac": [{"hex": "ff0001", "flight": "SOS1", "lat": north(12), "lon": CLON, "alt_baro": 6000, "squawk": "7700"},
                                {"hex": "ff0002", "flight": "OK1", "lat": north(14), "lon": CLON, "alt_baro": 6000, "squawk": "1200",
                                 "emergency": "none", "dbFlags": 1}]}
        s = run(radar.Radar({"weather": W()}, fetch=fetch).snapshot(50))
        rows = {r["id"]: r for r in s["aircraft"]["rows"]}
        self.assertTrue(rows["ff0001"]["emergency"])
        self.assertIn("7700", rows["ff0001"]["alert"])
        self.assertFalse(rows["ff0002"]["emergency"])
        self.assertTrue(rows["ff0002"]["military"])
        self.assertEqual(s["summary"]["emergency"], 1)
        self.assertTrue(any("7700" in a for a in s["alerts"]))


class Privacy(unittest.TestCase):
    def test_query_rounded_and_api_shape_kept(self):
        seen = []

        async def fetch(url):
            seen.append(url)
            return 200, {"ac": []}

        class P:
            lat, lon, city = 17.38512, 78.48671, "Somewhere"
        s = run(radar.Radar({"weather": P()}, fetch=fetch).snapshot(150))
        self.assertIn("/17.4/78.5/", seen[0])
        for k in ("aircraft", "on_ground", "inbound", "low_near", "events", "zones", "military", "nearest", "closing"):
            self.assertIn(k, s["summary"])
        self.assertEqual(s["aircraft"]["status"], "ok")

    def test_no_random_in_the_radar_ui(self):
        js = (ROOT / "static" / "radar.js").read_text(encoding="utf-8")
        self.assertNotIn("Math.random", js)
        self.assertIn("https://globe.adsb.lol/?icao=", js)
        self.assertIn("[0-9a-f]{6}", js)                     # the flight link is built only from a valid hex


if __name__ == "__main__":
    unittest.main()
