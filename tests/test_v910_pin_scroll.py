"""v9.10 · pin the dashboard's location until changed + full-height sections.
Offline. Fixture places are public city centres (Pune / Bengaluru), never the owner's location."""
import asyncio
import json
import pathlib
import re
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import intents  # noqa: E402
import travel as T  # noqa: E402

PUNE = (18.520430, 73.856743)
BLR = (12.971599, 77.594566)
STATIC = ROOT / "static"


def run(c):
    return asyncio.run(c)


class Clock:
    def __init__(self):
        self.t = 2_000_000_000.0

    def __call__(self):
        return self.t


class PinnedLocation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = pathlib.Path(self.tmp.name) / "travel.json"
        self.clock = Clock()

    def tearDown(self):
        self.tmp.cleanup()

    def test_pin_never_expires_and_persists(self):
        t = T.Travel(store=self.store, now=self.clock)
        r = t.start("Pune, Maharashtra, India", *PUNE, days=0)
        self.assertTrue(r["ok"])
        self.assertTrue(r["trip"]["pinned"])
        self.assertIsNone(r["trip"]["until"])
        self.assertEqual(r["trip"]["left_label"], "pinned until you change it")
        self.clock.t += 400 * 86400                          # a year later: still pinned
        t2 = T.Travel(store=self.store, now=self.clock)
        self.assertIsNotNone(t2.active())
        self.assertEqual(t2.geo()["source"], "travel")
        self.assertEqual(t2.geo()["city"], "Pune")
        self.assertFalse(t2.extend(1)["ok"])                  # a pin has no days to add
        self.assertTrue(t2.end()["ended"])
        self.assertIsNone(T.Travel(store=self.store, now=self.clock).active())

    def test_days_trip_still_expires(self):
        t = T.Travel(store=self.store, now=self.clock)
        self.assertFalse(t.start("Pune", *PUNE, days=3)["trip"]["pinned"])
        self.clock.t += 3 * 86400 + 1
        self.assertIsNone(t.active())
        self.assertFalse(t.start("Pune", *PUNE, days=-1)["ok"])

    def test_coordinates_and_recent_places(self):
        self.assertEqual(T.place_lookup("18.5204, 73.8567")[0]["note"], "exact coordinates you entered")
        self.assertEqual(T.place_lookup("12.9716 77.5946")[0]["lat"], 12.9716)
        self.assertEqual(T.place_lookup("95, 10"), [])        # not a position
        t = T.Travel(store=self.store, now=self.clock)
        t.start("Pune, Maharashtra, India", *PUNE, days=0)
        t.start("Bengaluru, Karnataka, India", *BLR, days=2)
        t.start("12.97160, 77.59457", *BLR, days=2, source="coords")   # bare coordinates are not remembered
        names = [r["name"] for r in T.Travel(store=self.store, now=self.clock).recent]
        self.assertEqual(names, ["Bengaluru, Karnataka, India", "Pune, Maharashtra, India"])
        hit = T.place_lookup("pune", t.recent)
        self.assertEqual(hit[0]["note"], "a place you set before")
        self.assertEqual((hit[0]["lat"], hit[0]["lon"]), (round(PUNE[0], 5), round(PUNE[1], 5)))
        self.assertEqual(T.place_lookup("pu", t.recent), [])  # too short to match

    def test_no_owner_place_is_hardcoded(self):
        src = (ROOT / "travel.py").read_text(encoding="utf-8")
        self.assertNotIn("PLACE_ALIASES", src)
        self.assertNotIn("Future City", src)

    def test_voice_pin(self):
        t = T.Travel(store=self.store, now=self.clock)

        async def geo(q):
            return {"name": "Pune, Maharashtra, India", "lat": PUNE[0], "lon": PUNE[1]}

        async def go():
            return await intents.i_travel({"travel": t, "_geocode": geo}, "pin my location to pune", "pin my location to pune")
        r = run(go())
        self.assertIn("pinned until you change it", r["reply"] if isinstance(r, dict) and "reply" in r else json.dumps(r))
        self.assertTrue(t.active()["pinned"])


class LocationEverywhere(unittest.TestCase):
    def test_browser_and_maps_follow_the_set_location(self):
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("accuracy > 5000", app)                 # a coarse Wi-Fi/IP guess never replaces the location
        gm = (STATIC / "globalmap.js").read_text(encoding="utf-8")
        self.assertIn('g.source === "travel"', gm)
        self.assertIn("S.op.pinned && (!pos || pos.coords.accuracy > 1000)", gm)
        self.assertIn('m.type !== "travel"', gm)
        rm = (STATIC / "regionmap.js").read_text(encoding="utf-8")
        self.assertIn("placeYou", rm)
        self.assertIn('"/api/geo"', rm)
        self.assertIn(".rm-you", (STATIC / "immersivemap.css").read_text(encoding="utf-8"))
        tv = (STATIC / "travel.js").read_text(encoding="utf-8")
        self.assertIn('<option value="0">', tv)
        self.assertIn('"coords"', tv)


class FullHeightSections(unittest.TestCase):
    def test_sections_are_full_height_by_default(self):
        css = (STATIC / "sectionshell.css").read_text(encoding="utf-8")
        base = re.search(r"\n\.ss-sec \{([^}]*)\}", css).group(1)
        self.assertNotIn("max-height", base)
        self.assertNotIn("overflow", base)
        self.assertIn(".ss-shell:not(.ss-is-tall) > .ss-sec", css)   # compact only on request
        js = (STATIC / "sectionshell.js").read_text(encoding="utf-8")
        self.assertIn("tall: !saved.compact.includes(id)", js)
        self.assertIn('"bucs.sectionshell.v2"', js)

    def test_short_lists_no_longer_scroll(self):
        oi = re.search(r"\n\.oi-list \{([^}]*)\}", (STATIC / "openintel.css").read_text(encoding="utf-8")).group(1)
        self.assertNotIn("max-height", oi)
        orch = re.search(r"\n\.orch-list \{([^}]*)\}", (STATIC / "style.css").read_text(encoding="utf-8")).group(1)
        self.assertNotIn("max-height", orch)


if __name__ == "__main__":
    unittest.main()
