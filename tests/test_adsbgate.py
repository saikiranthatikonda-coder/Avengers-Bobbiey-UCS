"""v11 · ADSB GATE: one daily allowance for every part of BUCS that asks adsb.lol. No request leaves this PC: every answer is made up here."""
import asyncio
import json
import pathlib
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import adsbgate as ag  # noqa: E402
import correlate  # noqa: E402
import osint  # noqa: E402
import radar  # noqa: E402
import trips  # noqa: E402

run = asyncio.run
MIDNIGHT = 20_000 * 86400.0
URL = "https://api.adsb.lol/v2/mil"


class Clock:
    def __init__(self, t=MIDNIGHT):
        self.t = t

    def __call__(self):
        return self.t


async def ok(_head):
    return 200, {"ac": []}, {}


class Budget(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="gate-"))
        self.clock = Clock()

    def gate(self):
        return ag.AdsbGate(self.dir / "g.json", self.dir / "k.json", self.clock)

    def test_the_first_look_is_due_on_a_clock_that_never_stands_still(self):
        """On a Mac and on Linux two reads of the clock are never the same: there the radar once waited for ever."""
        g = ag.AdsbGate(None, None, lambda: setattr(self.clock, "t", self.clock.t + 1e-4) or self.clock.t)
        for who in ("radar", "mil", "trips"):
            self.assertTrue(g.due(who), who)
            self.assertEqual(g.why(who), "ready")
            self.assertEqual(run(g.ask(who, URL, ok))[0], 200)

    def test_a_radar_left_open_all_day_never_goes_over_and_leaves_the_others_theirs(self):
        g, n = self.gate(), {"radar": 0, "mil": 0}

        async def day():
            while self.clock.t < MIDNIGHT + 86400 - 1:
                for who in n:
                    if g.due(who):
                        await g.ask(who, URL, ok)
                        n[who] += 1
                self.clock.t += 8
        g._write = lambda: None
        run(day())
        self.assertLessEqual(sum(n.values()), 500)
        self.assertGreater(n["mil"], 130)                             # every ten minutes until the end of the day
        self.assertGreater(n["radar"], 300)                           # and the radar got the rest

    def test_first_fast_then_slower(self):
        g = self.gate()
        self.assertEqual(g.interval("radar"), 8)
        g.by["radar"] = 200
        slow = g.interval("radar")
        self.assertGreaterEqual(slow, 30)
        g.by["radar"] = 340
        self.assertGreater(g.interval("radar"), slow)

    def test_late_in_the_day_what_is_left_may_be_used(self):
        g = self.gate()
        g.by["radar"] = 200
        self.clock.t = MIDNIGHT + 86400 - 1800
        self.assertLess(g.interval("radar"), 30)

    def test_the_count_survives_a_restart_and_ends_with_the_epoch_day(self):
        g = self.gate()
        run(g.ask("mil", URL, ok))
        g2 = self.gate()
        self.assertEqual((g2.used(), g2.left()), (1, 499))
        self.assertFalse(g2.due("mil"))                               # it knows when it asked last
        self.assertEqual(g2.resets_at(), MIDNIGHT + 86400)
        self.clock.t += 86400
        self.assertEqual(g2.used(), 0)

    def test_empty_means_wait_until_the_next_day(self):
        g = self.gate()
        g.by["radar"] = 500
        with self.assertRaises(ag.Wait) as e:
            run(g.ask("mil", URL, ok))
        self.assertEqual(e.exception.until, MIDNIGHT + 86400)
        self.assertIn("500 requests", str(e.exception))

    def test_429_stops_everybody_for_as_long_as_it_says(self):
        g = self.gate()

        async def full(_h):
            return 429, "", {"Retry-After": "1200"}
        with self.assertRaises(ag.Wait):
            run(g.ask("radar", URL, full))
        for who in ("radar", "mil", "trips"):
            self.assertFalse(g.due(who), who)
        self.assertFalse(self.gate().due("mil"))                      # also after a restart
        self.clock.t += 1201
        self.assertTrue(g.due("mil"))
        self.assertEqual(g.snapshot()["refused"], 1)

    def test_429_without_a_time_backs_off_longer_each_time(self):
        g, waits = self.gate(), []

        async def full(_h):
            return 429, ""
        for _ in range(3):
            with self.assertRaises(ag.Wait) as e:
                run(g.ask("trips", URL, full))
            waits.append(e.exception.until - self.clock.t)
            self.clock.t = e.exception.until + 1
        self.assertEqual(waits, [60, 120, 240])

    def test_retry_after_as_a_date(self):
        self.assertEqual(ag.retry_after("Wed, 21 Oct 2015 07:28:00 GMT", 1445412480 - 90), 90)
        self.assertIsNone(ag.retry_after("soon", 0))
        self.assertEqual(ag.retry_after("9999999", 0), 86400)         # a day is the longest bucket there is

    def test_a_lost_answer_is_tried_again_in_a_minute(self):
        g = self.gate()

        async def broken(_h):
            raise OSError("no route")
        with self.assertRaises(OSError):
            run(g.ask("mil", URL, broken))
        self.assertEqual(g.used(), 1)                                 # it was sent
        self.assertFalse(g.due("mil"))
        self.clock.t += 61
        self.assertTrue(g.due("mil"))

    def test_a_silent_adsb_lol_does_not_eat_the_allowance(self):
        g, tries = self.gate(), []

        async def broken(_h):
            tries.append(self.clock.t)
            return 503, None, {}

        async def morning():
            while self.clock.t < MIDNIGHT + 6 * 3600:
                if g.due("mil"):
                    await g.ask("mil", URL, broken)
                self.clock.t += 10
        g._write = lambda: None
        run(morning())
        self.assertLessEqual(len(tries), 6 * 6 + 5)                   # hardly more than one every ten minutes, as if it had answered
        self.assertLessEqual(tries[1] - tries[0], 70)                 # the first second try comes soon all the same
        run(g.ask("mil", URL, ok)) if g.due("mil") else None
        self.clock.t += 700
        run(g.ask("mil", URL, ok))
        self.clock.t += 700
        run(g.ask("mil", URL, broken))
        self.clock.t += 61
        self.assertTrue(g.due("mil"))                                 # after an answer the counting begins anew

    def test_the_key_goes_out_as_a_header_and_never_comes_back(self):
        g, seen = self.gate(), []
        g.set_key("abcd-secret-1234", "adhoc")

        async def go(head):
            seen.append(head)
            return 200, {}
        run(g.ask("mil", URL, go))
        self.assertEqual(seen, [{"x-api-key": "abcd-secret-1234"}])
        self.assertEqual(g.limit, 1000)
        self.assertNotIn("secret", json.dumps(g.snapshot()) + (self.dir / "g.json").read_text())
        self.assertEqual(self.gate().limit, 1000)
        g.set_key("")
        self.assertEqual((self.gate().limit, self.gate().has_key), (500, False))
        self.assertNotIn("secret", (self.dir / "k.json").read_text())

    def test_a_refused_key_is_said_and_no_longer_sent(self):
        g, seen = self.gate(), []
        g.set_key("abcd-wrong-1234", "feeder")

        async def go(head):
            seen.append(bool(head))
            return (403, "") if head else (200, {})
        run(g.ask("mil", URL, go))
        self.assertTrue(g.snapshot()["key_refused"])
        self.assertEqual(g.limit, 500)
        self.clock.t += 601
        run(g.ask("mil", URL, go))
        self.assertEqual(seen, [True, False])

    def test_only_adsb_lol(self):
        for u in ("https://api.adsb.lol.evil.example/x", "http://api.adsb.lol/v2/mil"):
            with self.assertRaises(ValueError):
                run(self.gate().ask("mil", u, ok))

    def test_broken_files_do_not_stop_it(self):
        (self.dir / "g.json").write_text('{"day": "x", "by": 3, "wait_until": 9e99}')
        (self.dir / "k.json").write_text("[1]")
        self.assertTrue(self.gate().due("radar"))


class Users(unittest.TestCase):
    """The three parts that ask, all through one gate."""
    def test_all_three_share_one_count(self):
        clock, asked = Clock(MIDNIGHT + 43200), []

        async def fetch(url, params=None):
            asked.append(url)
            return 200, {"ac": [{"hex": "ae0001", "flight": "TST1", "lat": 18.6, "lon": 73.9, "alt_baro": 9000, "gs": 300, "track": 90, "seen_pos": 1}]}
        st = {"weather": SimpleNamespace(lat=18.52, lon=73.86, city="Pune")}
        r, o = radar.Radar(st, fetch=fetch, now=clock), osint.Osint(st, fetch=fetch, now=clock)
        ev = SimpleNamespace(title="Flight to Delhi (6E 2134)", location="", start=datetime.fromtimestamp(clock.t) + timedelta(hours=3), calendar="c")
        t = trips.Trips({**st, "adsb": ag.of(st, True, clock), "agenda": SimpleNamespace(events=[], emails=[])}, fetch=fetch, now=clock)
        del ev

        async def go():
            await r.snapshot(100)
            await o.refresh_mil()
            await t._lookup("IGO2134")
        run(go())
        self.assertEqual(len(asked), 3)
        self.assertEqual([x["n"] for x in st["adsb"].snapshot()["by"]], [1, 1, 1])

    def test_a_test_never_touches_the_kept_picture(self):
        async def fetch(url, params=None):
            return 200, {"ac": []}
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "osint_state.json"
            with mock.patch.object(osint, "STATE_CACHE", f):
                run(osint.Osint({}, fetch=fetch, now=Clock()).refresh_mil())
                self.assertFalse(f.exists())                          # with a made-up feed nothing is written into the real .update/
                f.write_text(json.dumps({"mil": {"status": "ok", "airborne": 7, "fetched_at": MIDNIGHT}}))
                self.assertNotIn("airborne", osint.Osint({}, fetch=fetch, now=Clock()).mil)      # nor read from it

    def test_correlation_no_longer_forces_the_fast_rate(self):
        clock = Clock(MIDNIGHT + 1000)

        async def fetch(url, params=None):
            return 200, {"ac": []}
        st = {}
        o = st["osint"] = osint.Osint(st, fetch=fetch, now=clock)
        o._save_state = lambda: None
        n = 0
        c = correlate.Correlator(st, now=clock)
        clock.t += 80
        for _ in range(6 * 60):                                       # one hour, nobody looks at the page
            if clock.t % 120 < 10:
                c.run()
            self.assertTrue(o.wanted())                               # the feeds still run
            if o.gate.due("mil", o.looked()):
                run(o.refresh_mil())
                n += 1
            clock.t += 10
        self.assertLessEqual(n, 7)
        o.touch()
        self.assertEqual(o.gate.interval("mil", o.looked()), 300)

    def test_radar_keeps_the_picture_while_it_saves_and_then_says_why_there_is_none(self):
        clock, n = Clock(MIDNIGHT + 1000), []

        async def fetch(url):
            n.append(url)
            return 200, {"ac": [{"hex": "ae0001", "lat": 18.6, "lon": 73.9, "alt_baro": 9000, "gs": 300, "track": 90, "seen_pos": 1}]}
        st = {"weather": SimpleNamespace(lat=18.52, lon=73.86, city="Pune")}
        r = radar.Radar(st, fetch=fetch, now=clock)
        first = run(r.snapshot(150))["aircraft"]
        self.assertEqual((first["status"], len(first["rows"]), first["rows"][0]["stale"]), ("ok", 1, False))
        run(r.snapshot(50))
        self.assertEqual(len(n), 1)                                   # a smaller range is inside the answer that is there
        st["adsb"].wait_until = clock.t + 3600
        clock.t += 100
        a = run(r.snapshot(150))["aircraft"]
        self.assertEqual((a["status"], len(a["rows"]), a["rows"][0]["stale"]), ("ok", 1, True))
        clock.t += 100
        a = run(r.snapshot(150))["aircraft"]
        self.assertEqual((a["status"], a["rows"], len(n)), ("error", [], 1))
        self.assertIn("asks to wait until", a["error"])

    def test_one_lost_answer_does_not_empty_the_sky(self):
        clock, bad = Clock(MIDNIGHT + 1000), []

        async def fetch(url):
            return (502, "") if bad else (200, {"ac": [{"hex": "ae0001", "lat": 18.6, "lon": 73.9, "seen_pos": 1}]})
        r = radar.Radar({"weather": SimpleNamespace(lat=18.52, lon=73.86, city="Pune")}, fetch=fetch, now=clock)
        run(r.snapshot(150))
        bad.append(1)
        clock.t += 70
        a = run(r.snapshot(150))["aircraft"]
        self.assertEqual((a["status"], len(a["rows"])), ("ok", 1))
        self.assertIn("502", a["error"])
        for _ in range(3):
            clock.t += 70
            a = run(r.snapshot(150))["aircraft"]
        self.assertEqual((a["status"], a["rows"]), ("error", []))      # but after three minutes nobody knows any more

    def test_how_often_a_flight_is_looked_up(self):
        t = 1_000_000.0
        self.assertEqual([trips.every(t + h * 3600, t) for h in (20, 3, 0, -5, -20)], [10800, 1800, 900, 900, 10800])
        self.assertEqual(trips.every(None, t), 10800)
        self.assertEqual(trips.every(t, t, 500 / 7200), 120)          # with a feeder's key every two minutes, as before

    def test_trips_stop_at_their_share_and_keep_the_last_answer(self):
        clock, n = Clock(datetime.now().timestamp()), []

        async def fetch(url):
            n.append(url)
            return 200, {"ac": []}
        ev = SimpleNamespace(title="Flight to Delhi (6E 2134)", location="", start=datetime.now() + timedelta(minutes=30), calendar="c")
        t = trips.Trips({"agenda": SimpleNamespace(events=[ev], emails=[])}, fetch=fetch, now=clock)
        run(t.poll())
        run(t.poll())
        self.assertEqual(len(n), 1)                                   # not again within 15 minutes
        t.gate.by["trips"] = t.gate.trips_share()
        clock.t += 901
        run(t.poll())
        self.assertEqual((len(n), t.live["IGO2134"]["status"]), (1, "not visible"))


class Routes(unittest.TestCase):
    def client(self, commander=True, host=True):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        d = pathlib.Path(tempfile.mkdtemp(prefix="gate-"))
        self.st = {"adsb": ag.AdsbGate(d / "g.json", d / "k.json")}

        async def audit(*a):
            self.audited = a
        app = FastAPI()
        app.include_router(ag.build_router({"state": self.st, "commander": lambda: commander, "host_only": lambda r: host, "audit": audit}))
        return TestClient(app)

    def test_key_route(self):
        c = self.client()
        r = c.post("/api/adsb/key", json={"key": "abcd1234efgh", "plan": "adhoc"})
        self.assertEqual((r.status_code, r.json()["limit"], r.json()["key"]), (200, 1000, True))
        self.assertNotIn("abcd1234efgh", r.text + c.get("/api/adsb").text + str(self.audited))
        self.assertEqual(c.post("/api/adsb/key", json={"key": "a b<script>"}).status_code, 400)
        self.assertEqual(c.post("/api/adsb/key", content=b"no json").status_code, 400)
        self.assertTrue(c.get("/api/adsb").json()["key"])                                # a broken request takes nothing away
        self.assertFalse(c.post("/api/adsb/key", json={"key": ""}).json()["key"])

    def test_only_the_commander_here(self):
        for who in ((False, True), (True, False)):
            self.assertEqual(self.client(*who).post("/api/adsb/key", json={"key": "abcd1234efgh"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
