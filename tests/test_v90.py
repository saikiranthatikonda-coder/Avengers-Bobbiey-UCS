"""v9.0: GitHub Pages is the only website (Netlify removed), Google-Earth-style EARTH mode + globe,
LIVE TRACK (position never leaves the browser), region-map 3D data + search, voice. Offline."""
import asyncio
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
STATIC = ROOT / "static"
run = asyncio.run


class NoNetlify(unittest.TestCase):
    def test_no_netlify_anywhere_that_ships_or_links(self):
        tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
        self.assertFalse([f for f in tracked if f.startswith("site/") or "netlify" in f.lower()])
        for f in ("README.md", "static/index.html", "intents.py", "open_news.py", "tools/release.py", "docs/index.html"):
            self.assertNotIn("netlify.app", (ROOT / f).read_text(encoding="utf-8"), f)
        self.assertIn("saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS", (ROOT / "README.md").read_text(encoding="utf-8"))


class LiveTrackPrivacy(unittest.TestCase):
    def test_position_never_leaves_the_browser(self):
        js = (STATIC / "livetrack.js").read_text(encoding="utf-8")
        code = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
        for bad in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "localStorage", "sessionStorage", "indexedDB", "location.href", "history.pushState"):
            self.assertNotIn(bad, code, bad)
        self.assertIn("enableHighAccuracy: true", code)
        self.assertIn("watchPosition", code)

    def test_screen_report_carries_no_coordinates(self):
        gm = (STATIC / "globalmap.js").read_text(encoding="utf-8")
        line = next(l for l in gm.splitlines() if "live_tracking:" in l)
        self.assertNotRegex(line, r"\b(lat|lon|latitude|longitude|p\[0\])\b")


class EarthMode(unittest.TestCase):
    def test_earth_is_default_and_globe_is_wired(self):
        gm = (STATIC / "globalmap.js").read_text(encoding="utf-8")
        self.assertIn('["earth", "🌍 EARTH"]', gm)
        self.assertIn('store("satmode") : "earth"', gm)
        self.assertIn('setProjection({ type: want })', gm)
        self.assertIn('data-sa="livetrack"', gm)
        self.assertIn("EARTH_TERRAIN_UNTIL", gm)

    def test_engine_and_region_maps_have_tracking_and_3d(self):
        im = (STATIC / "immersivemap.js").read_text(encoding="utf-8")
        rm = (STATIC / "regionmap.js").read_text(encoding="utf-8")
        self.assertIn('data-ic="track"', im)
        self.assertIn("document.body.appendChild(host)", im)            # fullscreen fallback escapes the panel
        self.assertIn('"fill-extrusion"', rm)
        self.assertIn("rm-find", rm)
        idx = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertLess(idx.index("livetrack.js"), idx.index("immersivemap.js"))


class Voice(unittest.TestCase):
    def test_phrases(self):
        import intents
        cases = {"track my location live": ("live-track", True), "start navigation mode": ("live-track", True),
                 "stop tracking": ("live-track", False)}
        for t, (act, on) in cases.items():
            r = run(intents.match({}, t))
            self.assertEqual((r["ui"][0]["action"], r["ui"][0]["on"]), (act, on), t)
        self.assertTrue(run(intents.match({}, "start navigation mode"))["ui"][0]["nav"])
        self.assertEqual(run(intents.match({}, "switch the map to earth"))["ui"][0]["mode"], "sat:earth")
        r = run(intents.match({}, "show the telangana map in 3d"))
        self.assertEqual(r["ui"][0], {"type": "ui", "action": "region-d3", "region": "telangana"})
        self.assertIsNone(run(intents.match({}, "track my parcel")))


if __name__ == "__main__":
    unittest.main()
