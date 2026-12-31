"""v11 · MOVEMENT PATTERNS: the rules on tracks made by hand, the errors of the straight line, the owner's own data, and who may see what.
The storm is a real one from NASA EONET (Tropical Cyclone 08P, December 2026), everything else is made up. Nothing here asks the internet."""
import asyncio
import json
import math
import pathlib
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import adsbgate  # noqa: E402
import movement as mv  # noqa: E402
import tracks  # noqa: E402

run = asyncio.run
T0 = 1_798_600_000.0
PUNE = (18.52, 73.86)


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def fly(plan, step=12, t=T0, at=PUNE, alt=9000):
    """plan: [(seconds, knots, degrees a second)], first heading 90 → positions as the feed gives them."""
    la, lo, d, out = *at, 90.0, []
    for secs, kt, rate in plan:
        for _ in range(int(secs / step)):
            out.append((int(t), la, lo, alt, kt, d % 360))
            for _ in range(4):                                       # fine steps, so that a turn is a curve
                d += rate * step / 4
                la, lo = mv.onward(la, lo, d, kt * 1.852 * step / 4 / 3600)
            t += step
    return out


RACETRACK = [(60, 220, 0), (60, 220, 3)] * 5                          # one-minute legs and turns of 3 degrees a second: a standard hold


class Cleaning(unittest.TestCase):
    def test_an_impossible_jump_goes_and_a_hole_cuts(self):
        p = fly([(240, 300, 0)])
        bad = [*p[:8], (p[8][0], 25.0, 80.0, 9000, 300, 90), *p[9:]]
        self.assertEqual([len(s) for s in mv.clean(bad, 180)], [19])
        self.assertEqual([len(s) for s in mv.clean(p[:5] + p[-5:], 60)], [5, 5])
        self.assertEqual(mv.clean([], 60), [])
        self.assertEqual(len(mv.clean([p[0], p[0], p[1]], 60)[0]), 2)

    def test_a_wrong_first_position_does_not_cost_the_track(self):
        p = fly([(240, 300, 0)])
        self.assertGreaterEqual(max(len(s) for s in mv.clean([(p[0][0], 25.0, 80.0, 9000, 300, 90), *p[1:]], 180)), 18)


class Turning(unittest.TestCase):
    def test_a_holding_pattern(self):
        r = mv.circling(fly(RACETRACK))
        self.assertTrue(r["holding"])
        self.assertEqual(r["side"], "right")
        self.assertGreaterEqual(r["turns"], 1.5)

    def test_low_or_climbing_circles_are_no_holding(self):
        self.assertFalse(mv.circling(fly(RACETRACK, alt=1500))["holding"])
        up = [(*p[:3], 5000 + i * 60, *p[4:]) for i, p in enumerate(fly(RACETRACK))]
        self.assertFalse(mv.circling(up)["holding"])
        r = mv.circling(fly([(400, 100, -2)]))                        # a plain circle to the left, no straight legs
        self.assertEqual((r["side"], r["holding"]), ("left", False))

    def test_the_ring_is_drawn_around_the_middle_of_the_circles(self):
        for at in (PUNE, (10.0, 179.99)):
            p = fly([(400, 100, -2)], at=at)
            r, east = mv.circling(p), [mv.turn(at[1], x[2]) for x in p]
            self.assertLess(abs(mv.turn(at[1], r["lon"]) - (min(east) + max(east)) / 2), 0.005, at)
            self.assertLess(abs(r["lat"] - (min(x[1] for x in p) + max(x[1] for x in p)) / 2), 0.005)

    def test_one_full_turn_is_not_circling(self):
        self.assertIsNone(mv.circling(fly([(120, 220, 3), (120, 220, 0)])))      # one turn of 360 degrees: asked for by every tower
        self.assertEqual(mv.circling(fly([(120, 220, 0), (240, 220, 3), (120, 220, 0)]))["turns"], 2.0)

    def test_ordinary_flights_do_not_circle(self):
        for plan in ([(900, 450, 0)], [(300, 200, 0), (60, 200, 3), (300, 200, 0), (30, 200, 3), (200, 160, 0)], [(60, 200, 3), (60, 200, -3)] * 5):
            self.assertIsNone(mv.circling(fly(plan)), plan)

    def test_steps_too_long_to_know_the_side_say_nothing(self):
        self.assertIsNone(mv.circling(fly(RACETRACK)[::5]))           # one position a minute

    def test_turned_back(self):
        r = mv.turned_back(fly([(900, 400, 0), (60, 400, 3), (420, 400, 0)]))
        self.assertEqual((r["before"], r["now"]), (90, 270))
        self.assertLess(r["left_km"], r["far_km"])
        for plan in ([(900, 400, 0), (30, 400, 3), (420, 400, 0)], [(900, 400, 0)], RACETRACK, [(900, 400, 0), (60, 400, 3), (60, 400, 0)]):
            self.assertIsNone(mv.turned_back(fly(plan)), plan)

    def test_staying_in_one_area(self):
        orbit = fly([(600, 400, 0), (120, 400, 1.5)] * 6, step=300 // 5, alt=28000)[::5]      # a long racetrack seen every five minutes
        r = mv.staying(orbit, 150, 2700)
        self.assertLess(r["r_km"], 150)
        self.assertGreater(r["km"], 3 * r["r_km"])
        self.assertIsNone(mv.staying(fly([(4000, 400, 0)], step=300), 150, 2700))              # passing through
        self.assertIsNone(mv.staying(fly([(4000, 3, 0)], step=300), 150, 2700))                # hardly moving is not orbiting

    def test_the_date_line(self):
        r = mv.staying(fly([(600, 400, 0), (120, 400, 1.5)] * 6, step=60, at=(10.0, 179.9))[::5], 150, 2700)
        self.assertGreater(abs(r["lon"]), 178)

    def test_slow_ship(self):
        self.assertEqual(mv.slow_ship(fly([(9000, 1, 0)], step=600))["kt"], 1.0)
        self.assertIsNone(mv.slow_ship(fly([(9000, 11, 0)], step=600)))
        self.assertIsNone(mv.slow_ship(fly([(3600, 1, 0)], step=600)))


class Errors(unittest.TestCase):
    def test_a_straight_flight_is_predicted_and_a_turn_is_not(self):
        straight = mv.errors("air", [{"pts": fly([(1500, 450, 0)], step=30, alt=35000)}])
        self.assertLess(max(straight["high", 60]), 0.3)
        turning = mv.errors("air", [{"pts": fly([(1500, 250, 1)], step=30, alt=5000)}])
        self.assertGreater(min(turning["low", 120]), 3)
        self.assertGreater(mv.pctl(turning["low", 300], .5), mv.pctl(turning["low", 60], .5))

    def test_compared_with_what_really_happened(self):
        p = [(0, 0.0, 0.0, 30000, 360, 90.0), (60, 0.1, 0.1, 30000, 360, 90.0)]                 # 360 kt east for 60 s = 11.1 km; it was 11.1 km north as well
        self.assertAlmostEqual(mv.errors("air", [{"pts": p}])["high", 60][0], 11.1, delta=0.2)

    def test_no_comparison_over_a_hole(self):
        p = fly([(1200, 450, 0)], step=30)
        self.assertNotIn(("low", 300), mv.errors("air", [{"pts": p[:3] + p[14:17]}]))

    def test_too_few_are_shown_as_the_first_figures_or_not_at_all(self):
        g = {(e["band"], e["s"]): e for e in mv.graded("air", {("high", 60): [1.0] * 30, ("low", 60): [1.0] * 29})}
        self.assertEqual((g["high", 60]["own"], g["high", 60]["p50"]), (True, 1.0))
        self.assertEqual((g["low", 60]["own"], g["low", 60]["p50"], g["low", 60]["n"]), (False, 0.5, 29))
        self.assertIsNone(g["mid", 60]["p50"])                        # nobody measured that yet
        self.assertTrue(all(e["p50"] is None for e in mv.graded("mil", {})))

    def test_percentile(self):
        self.assertEqual((mv.pctl([3, 1, 2], .5), mv.pctl([0, 10], .9), mv.pctl([7], .9)), (2, 9, 7))


class Usual(unittest.TestCase):
    def counts(self, now_n, days, n=100):
        return [(T0 - d * 86400 - m * 600, n + d) for d in range(1, days + 1) for m in range(6)] + [(T0 - m * 600, now_n) for m in range(6)]

    def test_three_days_are_needed(self):
        u = mv.usual(self.counts(900, 2), T0)
        self.assertEqual((u["learning"], u["odd"], u["days"]), (True, False, 2))

    def test_odd_and_normal(self):
        self.assertFalse(mv.usual(self.counts(110, 5), T0)["odd"])
        self.assertTrue(mv.usual(self.counts(160, 5), T0)["odd"])
        self.assertLess(mv.usual(self.counts(40, 5), T0)["z"], -3.5)
        self.assertIsNone(mv.usual([], T0)["now"])                    # nobody asked in this hour: unknown, not zero

    def test_equal_days_do_not_make_one_more_odd(self):
        self.assertFalse(mv.odd_one(101, [100, 100, 100, 100])["odd"])

    def test_by_hour(self):
        h = mv.by_hour(self.counts(120, 4), T0)
        self.assertEqual((len(h), h[-1]["n"], h[-1]["days"]), (24, 120, 4))
        self.assertIsNone(h[0]["n"])


STORM = {"events": [{"id": "EONET_27376", "title": "Tropical Cyclone 08P", "closed": None, "link": "https://eonet.gsfc.nasa.gov/api/v3/events/EONET_27376",
                     "sources": [{"id": "JTWC", "url": "https://www.metoc.navy.mil/jtwc/products/sh0827.tcw"}],
                     "geometry": [{"magnitudeValue": m, "magnitudeUnit": "kts", "date": d, "type": "Point", "coordinates": c} for m, d, c in (
                         (35, "2026-12-22T06:00:00Z", [-147.0, -10.3]), (45, "2026-12-22T12:00:00Z", [-147.3, -10.8]), (55, "2026-12-22T18:00:00Z", [-148, -11.6]),
                         (60, "2026-12-23T00:00:00Z", [-148.2, -12]), (65, "2026-12-23T06:00:00Z", [-148.6, -12.5]))]}]}


class Storms(unittest.TestCase):
    def setUp(self):
        self.s = mv.parse_storms(STORM)[0]
        self.end = self.s["pts"][-1][0]

    def test_a_real_path(self):
        f = mv.storm_facts(self.s, self.end + 3600, mv.storm_errors([self.s]))
        self.assertEqual((f["active"], f["kt"], f["to"], len(f["pts"]), f["by"]), (True, 65, "SW", 5, "JTWC"))
        self.assertEqual(f["kmh"], 12)                                # 70 km in six hours
        self.assertEqual([p["kind"] for p in f["found"]], ["stronger"])
        self.assertIn("30 knots of wind in 24 hours", f["found"][0]["text"])
        self.assertEqual([a["h"] for a in f["ahead"]], [6, 12, 24])
        self.assertLess(f["ahead"][0]["lat"], -12.5)

    def test_no_line_onward_for_an_old_or_closed_storm(self):
        for s, t in ((self.s, self.end + 40 * 3600), ({**self.s, "closed": self.end}, self.end + 60)):
            f = mv.storm_facts(s, t, [])
            self.assertEqual((f["active"], f["ahead"]), (False, []))

    def test_a_turn_and_a_change_of_speed(self):
        p = [(T0, 10.0, 80.0, 50), (T0 + 21600, 10.0, 81.0, 50), (T0 + 43200, 12.5, 81.0, 50)]
        k = [x["kind"] for x in mv.storm_facts({**self.s, "pts": p}, T0 + 43200, [])["found"]]
        self.assertEqual(k, ["turned", "faster"])

    def test_the_line_is_measured_against_later_positions(self):
        p = [(T0 + i * 21600, 10.0, 80.0 + i, 50) for i in range(9)] + [(T0 + (9 + i) * 21600, 14.0 - 4 * (i % 2), 88.0 + i, 50) for i in range(4)]
        e = {x["h"]: x for x in mv.storm_errors([{"pts": p}])}
        self.assertEqual(e[6]["n"], 11)
        self.assertLess(e[6]["p50"], 5)
        self.assertGreater(e[6]["p90"], e[6]["p50"])
        self.assertIsNone(mv.storm_errors([self.s])[0]["p50"])         # three comparisons are no measurement

    def test_texts_from_outside(self):
        bad = json.loads(json.dumps(STORM))
        bad["events"][0]["sources"][0]["url"] = "javascript:alert(1)"
        bad["events"].append({"id": "x", "title": None, "geometry": [{"type": "Point", "coordinates": ["a", 1], "date": "z"}, {"type": "Polygon", "coordinates": [[]]}]})
        s = mv.parse_storms(bad)
        self.assertEqual((len(s), s[0]["url"]), (1, "https://eonet.gsfc.nasa.gov/api/v3/events/EONET_27376"))
        self.assertEqual(mv.parse_storms({}), [])


    def test_one_odd_entry_does_not_cost_all_storms(self):
        s = json.loads(json.dumps(STORM))
        g = s["events"][0]["geometry"]
        g.append({k: v for k, v in g[-1].items() if not k.startswith("magnitude")})      # the same place and time once more, without a wind
        s["events"] += ["text", None, {"id": "y", "geometry": ["text", {"type": "Point", "coordinates": [1, 2], "date": None}]}]
        r = mv.parse_storms(s)
        self.assertEqual((len(r), len(r[0]["pts"]), r[0]["pts"][-1][3]), (1, 5, 65))


def ship(mmsi, typ, **q):
    return ({"mmsi": mmsi, "geometry": {"coordinates": [24.9, 60.1]}, "properties": {"sog": 3.2, "cog": 90, "navStat": 0, "timestampExternal": (T0 - 60) * 1000, **q}}, {"mmsi": mmsi, "name": f"SHIP  {mmsi}", "shipType": typ, "destination": "HELSINKI<b>"})


class Ships(unittest.TestCase):
    def test_working_ships_only(self):
        f, w = zip(ship(1, 70), ship(2, 37), ship(3, 36), ship(4, 0), ship(5, 60, sog=102.3, cog=360, navStat=5), ship(6, 80, timestampExternal=(T0 - 7200) * 1000))
        rows, left = mv.parse_ships({"features": list(f)}, list(w), T0)
        self.assertEqual([(r["label"], r["type"], r["gs"], r["trk"], r["nav"]) for r in rows], [("SHIP 1", "cargo ship", 3.2, 90, "under way"), ("SHIP 5", "passenger ship", None, None, "moored")])
        self.assertEqual((left, rows[0]["to"]), (3, "HELSINKIb>"))      # the page escapes it all the same

    def test_where_it_covers(self):
        self.assertEqual([mv.covered(p) for p in ({"lat": 60.2, "lon": 24.9}, {"lat": PUNE[0], "lon": PUNE[1]}, None)], [True, False, None])


class Own(unittest.TestCase):
    def day(self, a, r=60):
        return {"a": a, "r": [r] * 24}

    def test_rhythm_needs_three_days(self):
        d = {f"2026-12-{i}": self.day([0] * 9 + [30] * 8 + [0] * 7) for i in (10, 11)}
        self.assertTrue(mv.rhythm(d, "2026-12-12", 12)["learning"])
        self.assertEqual(mv.rhythm({}, "2026-12-12", 12)["today_min"], 0)

    def test_rhythm(self):
        d = {f"2026-12-{10 + i}": self.day([0] * 9 + [30 + i] * 8 + [0] * 7) for i in range(7)}
        d["2026-12-17"] = self.day([0] * 9 + [10] * 3 + [0] * 12)
        r = mv.rhythm(d, "2026-12-17", 12)
        self.assertEqual((r["days"], r["first"], r["last"], r["usual_by_now"], r["today_by_now"], r["usual_min"]), (7, 9, 16, 99, 30, 264))
        self.assertEqual((r["error_n"], r["error_min"]), (4, 22))      # each day against the median of the days before it: 16, 20, 24 and 28 minutes off

    def test_camera(self):
        d = {f"2026-12-{10 + i}": {"14": {"z": [0, 0, 0, 0, 60, 0, 0, 0, 20], "s": 600}, "9": {"z": [6] + [0] * 8, "s": 600}} for i in range(4)}
        c = mv.camera(d, "2026-12-20")
        self.assertEqual((c["top_hour"], c["top_sector"], c["top_part"], c["hours"][14]["z"][4]), (14, "CENTRE", 75, 6.0))
        d["2026-12-20"] = {"14": {"z": [0, 0, 0, 0, 900, 0, 0, 0, 0], "s": 600}}
        self.assertEqual([(x["h"], x["more"]) for x in mv.camera(d, "2026-12-20")["found"]], [(14, True)])
        self.assertTrue(mv.camera({}, "2026-12-20")["learning"])


class Engine(unittest.TestCase):
    def setUp(self):
        self.dir, self.clock, self.asked, self.answer = pathlib.Path(tempfile.mkdtemp(prefix="mv-")), Clock(), [], {}
        self.st = {"adsb": adsbgate.AdsbGate(None, None, self.clock), "tracks": tracks.Tracks(self.dir / "t.db", self.clock)}
        self.used = True
        self.m = self.new()

    def tearDown(self):
        self.st["tracks"].close()

    def new(self):
        async def fetch(url):
            self.asked.append(url)
            a = self.answer.get(url, (503, None))
            return a() if callable(a) else a
        m = self.st["movement"] = mv.Movement(self.st, self.dir / "p.json", self.dir / "s.json", self.clock, fetch, lambda: self.used)
        return m

    def keep(self, src, k, pts, light=False):
        self.st["tracks"].add(src, [{"k": k, "label": k.upper(), "type": "K35R", "light": light, "ts": p[0], "lat": p[1], "lon": p[2], "alt": p[3], "gs": p[4], "trk": p[5]} for p in pts])

    def test_patterns_from_the_store_and_the_sky_around_you_only_for_you(self):
        self.keep("mil", "tank1", fly([(600, 400, 0), (120, 400, 1.5)] * 6, step=60, t=T0 - 4300)[::5])
        self.keep("air", "aabb11", fly(RACETRACK, t=T0 - 620), light=True)
        a, b = run(self.m.snapshot(True)), run(self.m.snapshot(False))
        self.assertEqual([(p["kind"], p["sure"]) for p in a["patterns"]], [("holding", "possible"), ("orbit", "possible")])
        self.assertEqual([p["kind"] for p in b["patterns"]], ["orbit"])
        self.assertNotIn("AABB11", json.dumps(a))                     # a light aircraft has no name here
        self.assertNotIn("air", json.dumps([b["sources"], b["store"], b["errors"]]))
        self.assertIsNone(b["place"])
        self.assertIsNone(b["on"])
        for p in a["patterns"]:
            self.assertTrue(p["numbers"] and p["text"].endswith("."))

    def test_the_common_ways_around_you_are_only_for_you(self):
        for d in range(3):
            for i in range(8):
                self.keep("air", f"w{d}{i}", [(int(T0 - d * 86400 - 300 + j * 20), 18.52, 73.86 + j * .001, 9000, 300, 90) for j in range(4)])
        a, b = run(self.m.snapshot(True)), run(self.m.snapshot(False))
        self.assertTrue(a["ways"]["air"])
        self.assertEqual(b["ways"]["air"], [])

    def test_old_tracks_are_no_pattern_now(self):
        self.keep("air", "x", fly(RACETRACK, t=T0 - 3000))
        self.assertEqual(run(self.m.snapshot(True))["patterns"], [])

    def test_more_than_usual(self):
        for d in range(5):
            for i in range(6):
                self.st["tracks"].count("mil", {"": 400 if d == 0 else 200, "Europe": 50}, T0 - d * 86400 - i * 600)
        p = run(self.m.snapshot(False))["patterns"]
        self.assertEqual([x["title"] for x in p], ["MORE THAN USUAL"])
        self.assertIn("counts transmitters", p[0]["text"])
        self.assertEqual(len(run(self.m.snapshot(False))["hours"]), 24)

    def test_storms_are_asked_once_an_hour_and_kept(self):
        self.assertFalse(run(self.m.storms())["known"])                # silent: unknown, not "no storm"
        self.assertIn("no answer about storms", run(self.m.summary()))
        self.clock.t += 700
        self.answer[mv.EONET] = (200, STORM)
        self.assertEqual(len(run(self.m.storms())["storms"]), 1)
        self.clock.t += 700
        run(self.m.storms())
        self.assertEqual(len(self.asked), 2)
        self.answer.clear()
        self.assertEqual(run(self.new().storms())["storms"][0]["name"], "Tropical Cyclone 08P")      # after a restart, too

    def test_ships(self):
        f, w = zip(ship(1, 70), ship(2, 37))
        self.answer.update({mv.SHIP_POS: (200, {"features": list(f)}), mv.SHIP_WHO: (200, list(w))})

        async def go():
            s = await self.m.ships()
            await self.st["tracks"].settled()
            return s
        s = run(go())
        self.assertEqual((s["known"], len(s["rows"]), s["left_out"]), (True, 1, 1))
        self.assertEqual(len(self.st["tracks"].read("ship", 0, T0)), 1)
        self.answer.clear()
        self.clock.t += 4000
        s = run(self.m.ships())
        self.assertEqual((s["known"], s["rows"], bool(s["error"])), (False, [], True))

    def test_a_ship_that_is_not_heard_now_is_not_called_drifting(self):
        self.keep("ship", "s1", fly([(9000, 1, 0)], step=600, t=T0 - 9000))
        self.assertEqual(run(self.m.snapshot(False))["patterns"], [])      # right after a start: what it reports (moored, at anchor) is not known
        for nav, n in (("moored", 0), ("under way", 1)):
            self.m._kept.clear()
            self.m.ship_raw["rows"] = [{"k": "s1", "nav": nav}]
            self.assertEqual(len(run(self.m.snapshot(False))["patterns"]), n, nav)

    def test_a_silent_nasa_does_not_hold_up_the_section(self):
        async def slow(url):
            await asyncio.sleep(6)
            return 503, None
        self.m._fetch = slow

        async def go(what):
            t = asyncio.get_running_loop().time()
            r = await what()
            return r, asyncio.get_running_loop().time() - t
        for what in (lambda: self.m.snapshot(True), self.m.summary):
            self.m._kept.clear()
            r, took = run(go(what))
            self.assertLess(took, 4)
            self.assertIn("no answer about storms" if isinstance(r, str) else "still being asked", json.dumps(r))

    def test_the_kept_list_is_handed_out_with_its_time_while_nasa_is_asked(self):
        self.answer[mv.EONET] = (200, STORM)
        run(self.m.storms())
        t = self.clock.t
        self.clock.t += 8 * 3600

        async def slow(url):
            await asyncio.sleep(6)
            return 503, None
        self.m._fetch = slow
        for what in (self.m.known_storms, lambda: self.m._storms_soon(.1)):
            self.m._kept.clear()
            self.m.storm_raw["tried"] = 0.0
            r = run(what())
            self.assertEqual((r["known"], r["fetched_at"], len(r["storms"]), r["error"]), (True, t, 1, "NASA EONET is still being asked"))
        self.m._kept.clear()
        self.m.storm_raw["tried"] = 0.0
        self.assertIn(time.strftime("%H:%M", time.localtime(t)), run(self.m.summary()))      # an old list is told with its time

    def test_a_private_file_of_another_shape_does_not_stop_the_section(self):
        for bad in ({"on": [1]}, {"on": {"rhythm": True}, "since": 5}, {"rhythm": {"2026-12-30": 5}}, {"camera": {"2026-12-30": [1]}}):
            (self.dir / "p.json").write_text(json.dumps(bad))
            self.assertFalse(self.new().mine["on"]["camera"], bad)

    def test_the_replay_never_joins_two_stretches(self):
        p = fly([(1200, 400, 0)], t=T0 - 3000)
        self.keep("air", "x", p[:20] + p[60:])
        o = run(self.m.tracks("air", 1))["objs"][0]
        self.assertEqual(len(o["p"]), 2)
        self.assertEqual(o["p"][0][0][0], int(T0 - 3000))

    def test_camera_and_rhythm_are_off_until_somebody_wants_them(self):
        run(self.m.minute())
        self.assertIsNotNone(run(self.m.saw([1] * 9, 60)))
        self.assertEqual((self.m.mine["rhythm"], self.m.mine["camera"], (self.dir / "p.json").exists()), ({}, {}, False))

    def test_rhythm_counts_minutes_and_can_be_deleted(self):
        run(self.m.switch({"rhythm": True, "camera": "yes"}))
        for i in range(10):
            self.used = i < 4
            run(self.m.minute())
            self.clock.t += 60
        d = next(iter(self.m.mine["rhythm"].values()))
        self.assertEqual((sum(d["a"]), sum(d["r"])), (4, 10))
        self.assertFalse(self.m.mine["on"]["camera"])                  # only a real yes switches it on
        run(self.m.save())
        self.assertEqual(self.new().own()["rhythm"]["today_min"], 4)
        run(self.m.forget("rhythm"))
        self.assertNotIn('"a"', (self.dir / "p.json").read_text())

    def test_a_system_that_does_not_say_whether_it_is_used(self):
        run(self.m.switch({"rhythm": True}))
        self.used = None
        run(self.m.minute())
        self.assertEqual((self.m.mine["rhythm"], self.m.own()["no_idle"]), ({}, True))      # unknown is not "not used"
        self.st["insights"] = SimpleNamespace(presence={"state": "active"})
        run(self.m.minute())
        self.assertEqual(sum(next(iter(self.m.mine["rhythm"].values()))["a"]), 1)

    def test_thirty_days_and_no_more(self):
        self.m.mine["rhythm"] = {f"2025-{m:02}-{d:02}": {"a": [1] * 24, "r": [2] * 24} for m in (1, 2) for d in range(1, 29)}
        run(self.m.switch({"rhythm": True}))
        run(self.m.minute())
        self.assertEqual(len(self.m.mine["rhythm"]), 30)

    def test_camera_numbers(self):
        run(self.m.switch({"camera": True}))
        for z, s in (([1] * 8, 60), ([1] * 8 + [float("nan")], 60), ([1] * 8 + ["1"], 60), ([-1] * 9, 60), ([1] * 9, 9999), (None, 60)):
            self.assertIn("cannot be used", run(self.m.saw(z, s)))
        self.assertIsNone(run(self.m.saw([1.5] * 9, 60)))
        self.assertIn("Another page", run(self.m.saw([1.5] * 9, 60)))   # two open pages do not count twice

    def test_what_an_agent_gets(self):
        self.st["insights"] = SimpleNamespace(presence={})
        run(self.m.switch({"rhythm": True}))
        run(self.m.minute())
        self.assertNotIn("my_rhythm", run(self.m.facts("any patterns?", True)))
        self.assertNotIn("my_rhythm", run(self.m.facts("how is my work rhythm?", False)))
        self.assertIn("today_min", run(self.m.facts("how is my work rhythm?", True))["my_rhythm"])
        self.assertNotIn("lat", json.dumps(run(self.m.facts("where am I", True))))

    def test_time_machine_gets_the_rare_things_only(self):
        seen = []
        self.st["timemachine"] = SimpleNamespace(record=lambda *a, **k: seen.append(a[:2]))
        s = [mv.storm_facts(mv.parse_storms(STORM)[0], mv.parse_storms(STORM)[0]["pts"][-1][0], [])]
        self.m._note([{"kind": "circling", "id": "a", "text": "x"}, {"kind": "more", "id": "b", "text": "y"}], s)
        self.assertEqual(seen, [("movement", "more"), ("movement", "stronger")])

    def test_one_computation_for_all_who_ask(self):
        n = []

        async def make():
            n.append(1)
            await asyncio.sleep(0.01)
            return len(n)

        async def go():
            return await asyncio.gather(*(self.m.cached("k", 10, make) for _ in range(5)))
        self.assertEqual(run(go()), [1] * 5)

    def test_quick_enough_with_a_full_sky(self):
        import time
        for i in range(250):
            self.keep("air", f"a{i}", fly([(1700, 300, 0.05 * (i % 7))], t=T0 - 3400, at=(10 + i * .1, 70)))
        t = time.perf_counter()
        self.m._find()
        self.m._slow()
        self.assertLess(time.perf_counter() - t, 12)                  # in a thread; a guard against something quadratic, not a race


class Routes(unittest.TestCase):
    def client(self, commander=True, host=True):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        d = pathlib.Path(tempfile.mkdtemp(prefix="mv-"))
        self.st = {"adsb": adsbgate.AdsbGate(None, None), "tracks": tracks.Tracks(d / "t.db")}
        self.addCleanup(self.st["tracks"].close)

        async def fetch(url):
            return 503, None

        async def audit(*a):
            pass
        self.st["movement"] = mv.Movement(self.st, d / "p.json", d / "s.json", fetch=fetch, idle=lambda: True)
        app = FastAPI()
        app.include_router(mv.build_router({"state": self.st, "commander": lambda: commander, "host_only": lambda r: host, "audit": audit}))
        return TestClient(app)

    def test_everything_answers(self):
        c = self.client()
        for p in ("", "/tracks?src=mil", "/tracks?src=air&hours=1", "/track?src=mil&k=ae0001", "/storms", "/ships", "/private"):
            self.assertEqual(c.get("/api/movement" + p).status_code, 200, p)
        self.assertEqual(c.post("/api/movement/settings", json={"camera": True}).json()["on"], {"camera": True, "rhythm": False})
        self.assertEqual(c.post("/api/movement/camera", json={"z": [1] * 9, "s": 60}).status_code, 200)
        self.assertEqual(c.post("/api/movement/forget", json={"what": "camera"}).status_code, 200)
        self.assertEqual(c.post("/api/movement/forget", json={"what": "../x"}).status_code, 400)
        self.assertEqual(c.get("/api/movement/track?src=mil&k=a'--").status_code, 404)

    def test_the_private_part_stays_with_the_commander_at_this_pc(self):
        for who in ((False, True), (True, False)):
            c = self.client(*who)
            self.assertIsNone(c.get("/api/movement").json()["place"])
            self.assertEqual([c.get("/api/movement" + p).status_code for p in ("/private", "/tracks?src=air", "/track?src=air&k=a1")], [403, 403, 404])
            for p, b in (("settings", {"rhythm": True}), ("camera", {"z": [1] * 9, "s": 60}), ("forget", {"what": "tracks"})):
                self.assertEqual(c.post("/api/movement/" + p, json=b).status_code, 403, p)


class Geometry(unittest.TestCase):
    def test_onward_and_turn(self):
        self.assertEqual([mv.turn(350, 10), mv.turn(10, 350), mv.turn(90, 271)], [20, -20, -179])
        la, lo = mv.onward(0, 179.9, 90, 111.19)
        self.assertAlmostEqual(lo, -179.1, places=2)
        self.assertTrue(math.isclose(mv.mean_dir([350, 10]) % 360, 0, abs_tol=1e-6) or math.isclose(mv.mean_dir([350, 10]), 360, abs_tol=1e-6))


if __name__ == "__main__":
    unittest.main()
