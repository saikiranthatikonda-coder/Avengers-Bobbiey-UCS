"""v9.3: correlation engine, watch zones, time machine, camera motion, situation brief, my trips,
and the removed pointer tilt. Offline: every provider is faked."""
import asyncio
import io
import re
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import correlate  # noqa: E402
import timemachine  # noqa: E402
import trips  # noqa: E402
import zones  # noqa: E402

run = asyncio.run


def tmp():
    return Path(tempfile.mkdtemp(prefix="v93-"))


QUAKE = {"id": "usgs:1", "category": "physical", "type": "earthquake", "mag": 6.8, "severity": 3, "sev_label": "HIGH",
         "title": "M 6.8 - 40 km E of Hualien City, Taiwan", "lat": 24.0, "lon": 122.0, "source": "USGS", "time": 1000}
OUTAGE = {"id": "ioda:TW", "category": "digital", "type": "outage", "severity": 3, "title": "Internet outage signal · Taiwan", "detail": "bgp signal", "source": "IODA"}


class Correlation(unittest.TestCase):
    def test_cable_risk_with_outage_is_high(self):
        snap = {"cables": {"at_risk": [{"event": QUAKE["title"], "lat": 24.0, "lon": 122.0, "n_cables": 3, "source": "USGS", "severity": "HIGH",
                                        "cables": [{"name": "TPE", "km": 40}, {"name": "APCN-2", "km": 80}]}]}}
        inc = {i["rule"]: i for i in correlate.correlate([QUAKE, OUTAGE], snap, 2000)}
        self.assertEqual((inc["cable-risk"]["confidence"], inc["cable-risk"]["severity"]), ("MEDIUM", 3))   # proximity + same-country outage
        self.assertIn("internet outage", inc["cable-risk"]["title"])
        self.assertEqual(inc["disaster-outage"]["confidence"], "LOW")                                        # country match alone is weak
        self.assertEqual(inc["disaster-outage"]["countries"], ["Taiwan"])
        self.assertEqual(len(inc["disaster-outage"]["evidence"]), 2)

    def test_crisis_needs_two_headlines_plus_a_hard_signal(self):
        heads = [{"topic": "conflict", "mentions": ["Sudan"], "title": f"Clashes in Sudan {n}", "domain": "x", "url": "https://x/a"} for n in range(3)]
        self.assertEqual([i for i in correlate.correlate([], {"headlines": heads}, 0) if i["rule"] == "developing-crisis"], [])   # news alone ≠ incident
        out = dict(OUTAGE, id="ioda:SD", title="Internet outage signal · Sudan")
        inc = [i for i in correlate.correlate([out], {"headlines": heads}, 0) if i["rule"] == "developing-crisis"]
        self.assertEqual((len(inc), inc[0]["confidence"]), (1, "MEDIUM"))

    def test_lifecycle_open_close_and_stable_ids(self):
        state = {"disaster": SimpleNamespace(items=lambda loc: [QUAKE, OUTAGE])}
        c = correlate.Correlator(state, now=lambda: 5000.0)
        c.run()
        first = set(c.incidents)
        c.run()
        self.assertEqual(set(c.incidents), first)                                 # same evidence → same incident ids
        state["disaster"] = SimpleNamespace(items=lambda loc: [])
        c.run()
        self.assertEqual(c.incidents, {})
        self.assertEqual(set(c.closed), first)


class Zones(unittest.TestCase):
    def test_hazard_inside_fires_once_and_outside_never(self):
        z = zones.Zones({"disaster": SimpleNamespace(items=lambda loc: [QUAKE, dict(QUAKE, id="usgs:far", lat=-30.0, lon=20.0)])},
                        store=tmp() / "zones.json", fetch=None)
        self.assertTrue(z.add("Hualien", 23.98, 121.6, 100, ["hazards"])["ok"])
        self.assertFalse(z.add("bad", 95, 0, 10)["ok"])
        run(z.check())
        run(z.check())
        self.assertEqual([a["channel"] for a in z.alerts], ["hazard"])
        self.assertIn("km from the centre", z.alerts[0]["text"])

    def test_weather_thresholds(self):
        self.assertEqual([k for k, _ in zones.weather_alerts({"precipitation": 12, "temperature_2m": 41, "wind_gusts_10m": 70, "weather_code": 95})],
                         ["rain", "heat", "wind", "storm"])
        self.assertEqual(zones.weather_alerts({"precipitation": 1, "temperature_2m": 25, "wind_speed_10m": 10, "weather_code": 2}), [])

    def test_weather_batched_for_all_zones(self):
        calls = []

        async def fake(url, params):
            calls.append(params)
            return [{"current": {"temperature_2m": 44, "precipitation": 0, "weather_code": 1, "wind_speed_10m": 5}},
                    {"current": {"temperature_2m": 20, "precipitation": 0, "weather_code": 1, "wind_speed_10m": 5}}]
        z = zones.Zones({}, store=tmp() / "zones.json", fetch=fake)
        z.add("Hot", 17.4, 78.5, 20, ["weather"])
        z.add("Mild", 12.9, 77.6, 20, ["weather"])
        run(z.check())
        self.assertEqual(len(calls), 1)
        self.assertEqual([(a["zone"], a["channel"]) for a in z.alerts], [("Hot", "weather")])


class TimeMachineT(unittest.TestCase):
    def test_record_is_idempotent_and_buckets(self):
        now = [100_000.0]
        tm = timemachine.TimeMachine({}, db=tmp() / "tm.db", now=lambda: now[0])
        self.assertTrue(tm.record("hazard", "earthquake", "M6", 3, ref="ev:1"))
        self.assertFalse(tm.record("hazard", "earthquake", "M6", 3, ref="ev:1"))
        tm.record("mesh", "offline", "Porch light is OFFLINE", 2, ref="m1")
        tm.metric("defcon", 4)
        b = tm.buckets(6)
        self.assertEqual((b["total"], sum(b["counts"]["hazard"]), b["series"]["defcon"][0][1]), (2, 1, 4.0))
        self.assertIn("Hazards: 1", tm.summary(6))
        now[0] += 8 * 86400
        tm.prune()
        self.assertEqual(tm.events(0, now[0]), [])

    def test_sample_copies_live_engines(self):
        st = {"disaster": SimpleNamespace(items=lambda loc: [QUAKE, OUTAGE]),
              "doomsentinel": SimpleNamespace(defcon=lambda: {"level": 4, "name": "WATCH", "reasons": ["x"]})}
        tm = timemachine.TimeMachine(st, db=tmp() / "tm.db")
        tm.sample()
        tm.sample()
        ev = tm.events(0, time.time() + 1)
        self.assertEqual(sorted(e["channel"] for e in ev), ["hazard", "outage"])


class TripsT(unittest.TestCase):
    def test_parse_and_callsign(self):
        self.assertEqual(trips.find_flights("Your flight 6E 2134 departs at 07:45 · PNR X1Y2"), [("6E", "2134")])
        self.assertEqual(trips.find_flights("AI 2025 summit keynote"), [])
        self.assertEqual(trips.find_flights("E-ticket: EK0525 / EK 524 return"), [("EK", "525"), ("EK", "524")])
        self.assertEqual(trips.callsign("6E", "2134"), "IGO2134")

    def test_candidates_and_live_lookup(self):
        ev = SimpleNamespace(title="Flight to Delhi (6E 2134)", location="HYD T1", start=datetime.now() + timedelta(hours=3), calendar="Google Calendar")
        mail = SimpleNamespace(subject="Booking confirmed - AI 101 e-ticket", snippet="", received=datetime.now(), source="Gmail")
        ag = SimpleNamespace(events=[ev], emails=[mail])

        async def fake(url):
            return 200, {"ac": [{"lat": 20.1, "lon": 78.2, "alt_baro": 35000, "gs": 450, "t": "A20N"}]} if url.endswith("IGO2134") else {"ac": []}
        t = trips.Trips({"agenda": ag}, fetch=fake)
        run(t.poll())
        s = t.snapshot()["trips"]
        self.assertEqual([x["flight"] for x in s], ["6E 2134", "AI 101"])
        self.assertEqual((s[0]["live"]["status"], s[0]["live"]["alt_ft"]), ("airborne", 35000))
        self.assertEqual(s[1]["live"]["status"], "not visible")                    # undated, recent mail → checked; never guessed
        old = SimpleNamespace(subject="Booking confirmed - AI 101 e-ticket", snippet="", received=datetime.now() - timedelta(days=5), source="Gmail")
        t2 = trips.Trips({"agenda": SimpleNamespace(events=[], emails=[old])}, fetch=fake)
        run(t2.poll())
        self.assertIsNone(t2.snapshot()["trips"][0]["live"])                        # old undated booking → not polled
        self.assertIn("6E 2134", t.summary())


class BriefT(unittest.TestCase):
    def test_compose_uses_live_sections_and_skips_empty(self):
        import brief
        st = {"zones": SimpleNamespace(summary=lambda: "No watch zones are set."),
              "correlate": SimpleNamespace(summary=lambda: "1 open incident(s): Taiwan (HIGH)."),
              "doomsentinel": SimpleNamespace(summary=lambda: "DOOM DEFCON 5 (NORMAL).")}
        d = tmp()
        b = brief.Brief(st, hist=d / "h.json", settings=d / "s.json")
        out = run(b.compose("test"))
        keys = [s["key"] for s in out["sections"]]
        self.assertEqual(keys, ["incidents", "security"])
        self.assertTrue(all(s["source"] for s in out["sections"]))
        self.assertFalse(b.set_settings({"morning": "25:99"})["ok"])
        self.assertTrue(b.set_settings({"morning": "07:30", "speak": False})["ok"])


class Motion(unittest.TestCase):
    def test_motion_score(self):
        from PIL import Image
        import devicemesh as dm

        def jpg(box):
            im = Image.new("L", (320, 240), 30)
            if box:
                im.paste(220, box)
            b = io.BytesIO()
            im.save(b, "JPEG")
            return b.getvalue()
        still = dm.motion_score(jpg(None), jpg(None))
        moved = dm.motion_score(jpg(None), jpg((60, 40, 200, 200)))
        self.assertLess(still, dm.motion_threshold(10))
        self.assertGreater(moved, dm.motion_threshold(5))
        self.assertEqual(dm.motion_threshold(1), 0.09)


class NoTilt(unittest.TestCase):
    def test_no_pointer_tilt_or_hover_shift(self):
        js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("Tilt3D", js)
        for f in (ROOT / "static").glob("*.css"):
            css = f.read_text(encoding="utf-8")
            self.assertFalse(re.search(r":hover[^{}]*\{[^}]*transform:\s*translate", css), f.name)
            self.assertNotIn(".tilt-3d", css)


if __name__ == "__main__":
    unittest.main()
