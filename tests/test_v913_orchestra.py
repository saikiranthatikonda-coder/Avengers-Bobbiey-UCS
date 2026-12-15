"""v9.13: HORIZON (next 24 h), TRUTH ENGINE (live data accuracy) and MISSION SWARM (AI orchestration).

Pure logic is tested with fixed numbers; one isolated server checks the routes end to end. No
test needs the internet to pass: feeds that can't be reached must be reported as such."""

import asyncio
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import horizon  # noqa: E402
import swarm  # noqa: E402
import truth  # noqa: E402


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def hours(n=24, start=None, **over):
    t0 = int(start or (time.time() // 3600) * 3600)
    out = []
    for i in range(n):
        h = {"t": t0 + i * 3600, "temp": 24.0, "feels": 25.0, "rain_prob": 0.0, "rain_mm": 0.0, "code": 1, "sky": "mainly clear",
             "wind": 8.0, "gust": 15.0, "uv": 3.0, "day": 6 <= (i % 24) <= 17, "cloud": 10.0, "aqi": 40.0}
        for k, v in over.items():
            if callable(v):
                h[k] = v(i, h[k])
            else:
                h[k] = v
        out.append(h)
    return out


class TruthGrading(unittest.TestCase):
    def test_grades_follow_the_budget(self):
        self.assertEqual(truth.grade(10, 60), truth.FRESH)
        self.assertEqual(truth.grade(120, 60), truth.AGING)
        self.assertEqual(truth.grade(181, 60), truth.STALE)
        self.assertEqual(truth.grade(None, 60, "error"), truth.DOWN)
        self.assertEqual(truth.grade(5, 60, "error"), truth.DOWN)
        self.assertEqual(truth.grade(None, 60, "pending"), truth.PENDING)
        self.assertEqual(truth.grade(None, 60, truth.OFF), truth.OFF)

    def test_score_is_plain_arithmetic_and_skips_unset_feeds(self):
        rows = [{"grade": g} for g in (truth.FRESH, truth.FRESH, truth.AGING, truth.DOWN, truth.OFF, truth.PENDING)]
        s = truth.truth_score(rows)
        self.assertEqual(s["counted"], 4)                 # OFF and PENDING left out
        self.assertEqual(s["score"], round(100 * 2.5 / 4))
        self.assertIn("2 fresh", s["formula"])
        self.assertIsNone(truth.truth_score([{"grade": truth.OFF}])["score"])

    def test_readers_use_real_field_names(self):
        now = time.time()
        rows = truth.r_disaster({"sources": [{"key": "usgs", "label": "USGS Earthquakes", "status": "ok", "last_ok": now - 30, "count": 4}]}, now)
        self.assertEqual(rows[0]["name"], "Disasters · USGS Earthquakes")
        self.assertEqual(rows[0]["grade"], truth.FRESH)
        rows = truth.r_connectors({"connectors": [{"key": "google", "name": "Google", "connected": False}]}, now)
        self.assertEqual(rows[0]["grade"], truth.OFF)
        rows = truth.r_weather({"error": "weather service unreachable"}, now)
        self.assertEqual(rows[0]["grade"], truth.DOWN)
        rows = truth.r_openintel({"sources": {"iss": {"label": "ISS", "ttl": 60, "status": "pending"}}}, now)
        self.assertEqual(rows[0]["grade"], truth.PENDING)

    def test_milliseconds_are_understood(self):
        r = truth._row("x", "x", "G", "s", ts=(time.time() - 5) * 1000, budget=60)
        self.assertLess(r["age_s"], 30)


class HorizonLogic(unittest.TestCase):
    def test_rain_and_air_flags_name_their_numbers(self):
        h = hours(3, rain_prob=70.0, rain_mm=lambda i, v: 2.0, aqi=160.0)
        kinds = {f["kind"]: f for f in horizon.flags_for(h)}
        self.assertIn("rain", kinds)
        self.assertIn("70%", kinds["rain"]["text"])
        self.assertEqual(kinds["air"]["level"], "high")
        self.assertIn("160", kinds["air"]["text"])

    def test_calm_hours_have_no_flags(self):
        self.assertEqual(horizon.flags_for(hours(6)), [])

    def test_clear_windows_and_wet_spells(self):
        h = hours(24, rain_prob=lambda i, v: 80.0 if 12 <= i <= 14 else 0.0)
        wet = horizon.spans(h, horizon.wet)
        self.assertEqual(len(wet), 1)
        self.assertEqual(wet[0]["hours"], 3)
        clear = horizon.spans(h, horizon.comfortable)
        self.assertTrue(all(s["hours"] >= 1 for s in clear))
        self.assertFalse(any(s["from"] <= h[13]["t"] < s["to"] for s in clear))

    def test_events_get_the_weather_of_their_hours(self):
        now = time.time()
        h = hours(24, start=(now // 3600) * 3600, rain_prob=lambda i, v: 90.0 if i == 3 else 0.0)
        ev = [{"title": "Site visit", "start_ts": h[3]["t"] + 600, "duration_min": 30},
              {"title": "Call", "start_ts": h[6]["t"], "duration_min": 30, "meet_link": "x"},
              {"title": "Long ago", "start_ts": now - 86400, "duration_min": 30}]
        res = horizon.analyse(h, ev, now)
        titles = [e["title"] for e in res["events"]]
        self.assertEqual(titles, ["Site visit", "Call"])
        self.assertEqual(res["events"][0]["flags"][0]["kind"], "rain")
        self.assertTrue(res["events"][1]["online"])
        self.assertTrue(any("Site visit" in line for line in res["summary"]))

    def test_build_hours_joins_air_quality_by_time(self):
        now = time.time()
        t0 = int(now // 3600) * 3600
        fc = {"hourly": {"time": [t0, t0 + 3600], "temperature_2m": [20, 21], "is_day": [1, 1], "weather_code": [0, 3]}}
        aq = {"hourly": {"time": [t0 + 3600], "us_aqi": [77]}}
        h = horizon.build_hours(fc, aq, now)
        self.assertIsNone(h[0]["aqi"])
        self.assertEqual(h[1]["aqi"], 77.0)
        self.assertEqual(h[1]["sky"], "overcast")


class SwarmPlan(unittest.TestCase):
    def test_keywords_pick_specialists(self):
        p = [x["agent"] for x in swarm.plan("Am I exposed to any security threat?")]
        self.assertEqual(p[0], "doom")
        self.assertGreaterEqual(len(p), 3)
        p = [x["agent"] for x in swarm.plan("is my pc slow")]
        self.assertIn("hawkeye", p)

    def test_every_pick_says_why(self):
        for x in swarm.plan("hello there team"):
            self.assertIn(x["why"], ("matches your words", "standing member of every sweep"))

    def test_without_ai_the_answer_is_the_facts(self):
        class St(dict):
            pass

        async def go():
            st = St(brain=None, team={}, hub=None)
            s = swarm.Swarm(st)

            async def fake_facts(agent, c, st):
                return [{"text": f"{agent} fact", "source": "test"}]
            orig = swarm.gather_facts
            swarm.gather_facts = fake_facts
            try:
                from fastapi import FastAPI
                r = s.start("plan my day", FastAPI())
                self.assertTrue(r["ok"])
                self.assertFalse(s.start("plan again", FastAPI())["ok"])    # one at a time
                for _ in range(100):
                    if not s.busy:
                        break
                    await asyncio.sleep(0.02)
            finally:
                swarm.gather_facts = orig
            run = s.runs[0]
            self.assertEqual(run["status"], "done")
            self.assertFalse(run["synth_ai"])
            self.assertIn("No AI is connected", run["answer"])
            self.assertIn("[S1]", run["answer"])
            self.assertEqual(len(run["facts"]), len(run["plan"]))
        asyncio.run(go())


class Wiring(unittest.TestCase):
    def test_modules_registered_and_mounted(self):
        main = read("main.py")
        for m in ("truth", "horizon", "swarm"):
            self.assertIn(f'"{m}"', main)
        html = read("static/index.html")
        for m in ("swarm-mount", "horizon-mount", "truth-mount", "/static/orchestra.js", "/static/orchestra.css"):
            self.assertIn(m, html)

    def test_third_party_positions_are_rounded(self):
        src = read("horizon.py")
        self.assertIn('round(lat, 2)', src)
        self.assertNotIn('"latitude": lat,', src)

    def test_swarm_run_is_commander_only(self):
        self.assertIn('ctx["commander"]()', read("swarm.py"))


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from harness import IsolatedServer
        cls.srv = IsolatedServer().start(timeout=180)

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def test_truth_reports_every_feed(self):
        d = self.srv.get("/api/truth?force=1", timeout=90)
        self.assertTrue(d["ok"])
        names = {r["name"] for r in d["feeds"]}
        self.assertIn("Weather · current", names)
        self.assertTrue(any(r["group"] == "BUCS CORE" for r in d["feeds"]))
        self.assertFalse(any(r["status"] == "error" and "403" in (r.get("error") or "") for r in d["feeds"]))
        for r in d["feeds"]:
            self.assertIn(r["grade"], ("fresh", "aging", "stale", "down", "pending", "not set up"))
        self.assertIn("clock", d)

    def test_horizon_answers_honestly(self):
        d = self.srv.get("/api/horizon", timeout=60)
        if d.get("ok"):
            self.assertTrue(d["hours"])
            self.assertIn("summary", d)
        else:
            self.assertTrue(d.get("error"))

    def test_swarm_runs_and_streams(self):
        msgs = self.srv.ws_during(lambda: self.srv.post("/api/swarm/run", {"goal": "is my pc healthy"}), "swarm", timeout=60)
        self.assertTrue(any(m.get("phase") == "plan" for m in msgs))
        for _ in range(120):
            st = self.srv.get("/api/swarm")
            if not st["busy"]:
                break
            time.sleep(0.5)
        run = st["runs"][0]
        self.assertEqual(run["status"], "done")
        self.assertTrue(run["facts"])
        self.assertIn("hawkeye", run["agents"])


if __name__ == "__main__":
    unittest.main()
