"""v9.18 · GOOGLE 3D EARTH (optional key) + STREET VIEW + LOCATE ME, GPS-FIRST location, website
(dashboard × agents, DOOM mask, mobile globe fallback). No real Google calls, no real GPS, no devices."""
import asyncio
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import devicefix  # noqa: E402
import earth  # noqa: E402
from travel import dashboard_location  # noqa: E402

read = lambda p: (ROOT / p).read_text(encoding="utf-8")
CORE = set("""#02060d #000206 #c8e6ff #6b94b4 #50fa7b #ffb86c #ff5555 #00d9ff #4dffff #ff7a00
#c084fc #818cf8 #0d3a5a #1f6fa8 #0b2540 #000 #000000 #fff #ffffff""".split())
AGENT_COLS = set("#3b82f6 #ff6b00 #c74545 #a78bfa #22c55e #facc15 #e879f9 #2bd46f #f2c14e".split())
DOOM_COLS = set("#3a4a40 #1a2620 #0c1410 #1f8a4c #0a110d".split())
# v9.19: the close-up mask is steel, so it may use neutral greys and the hood's own shades
DOOM_COLS |= set("#7d868c #f4f7f8 #aab3b8 #e3e8ea #596167 #8d969c #30373b #6d767c #05080a #020304 #0c3a20 #7df0aa #c9f7da".split())
HEX = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")


class Trip:
    def __init__(self, trip=None): self.trip = trip
    def active(self): return self.trip


class Store:
    def __init__(self, data): self.data = data


class GpsFirst(unittest.TestCase):
    def setUp(self):
        devicefix.FILE = Path(tempfile.mkdtemp()) / "location.json"

    def st(self):
        return {"travel": Trip({"lat": 12.97, "lon": 77.59, "name": "Bengaluru", "pinned": True}),
                "corestore": Store({"weather_location": {"lat": 22.5, "lon": 88.3, "name": "Kolkata"}}),
                "geo": {"lat": 1, "lon": 2, "city": "X", "source": "ip-geo"}}

    def test_device_fix_wins_by_default(self):
        st = self.st()
        self.assertEqual(dashboard_location(st)["source"], "travel")          # no fix yet
        self.assertTrue(devicefix.accept(st, 18.5204, 73.8567, 25, "Pune, Maharashtra, India")["ok"])
        h = dashboard_location(st)
        self.assertEqual((h["source"], h["name"], h["accuracy_m"]), ("gps", "Pune, Maharashtra, India", 25))

    def test_manual_choice_beats_gps_until_switched_back(self):
        st = self.st()
        devicefix.accept(st, 18.52, 73.86, 25)
        devicefix.set_mode(st, "manual")
        self.assertEqual(dashboard_location(st)["source"], "travel")
        self.assertEqual(devicefix.mode({}), "manual")                        # the choice survives a restart
        devicefix.set_mode(st, "gps")
        self.assertEqual(dashboard_location(st)["source"], "gps")

    def test_coarse_and_invalid_fixes_are_refused(self):
        st = {}
        self.assertFalse(devicefix.accept(st, 18.5, 73.8, 9000)["ok"])
        self.assertFalse(devicefix.accept(st, 95, 73.8, 20)["ok"])
        self.assertFalse(devicefix.accept(st, 18.5, 73.8, 0)["ok"])
        self.assertIsNone(st.get("device_fix"))

    def test_stale_fix_expires(self):
        st = {}
        devicefix.accept(st, 18.5, 73.8, 30)
        st["device_fix"]["ts"] -= devicefix.FRESH_S + 5
        self.assertIsNone(devicefix.fix(st))

    def test_explicit_places_switch_modes(self):
        self.assertIn('devicefix.set_mode(state, "manual" if loc else "gps")', read("coreedit.py"))
        tv = read("travel.py")
        self.assertIn('devicefix.set_mode(st, "manual")', tv)
        self.assertIn('devicefix.set_mode(st, "gps")', tv)

    def test_every_consumer_knows_gps(self):
        self.assertIn("devicefix.winning(state)", read("main.py"))
        self.assertIn("devicefix.winning(self.state)", read("disaster.py"))
        self.assertIn('"gps": "this device', read("awareness.py"))
        self.assertIn('"gps": "this device', read("livefacts.py"))
        self.assertIn('gps: "DEVICE GPS"', read("static/mind.js"))

    def test_browser_reports_its_own_fix(self):
        app = read("static/app.js")
        self.assertIn("/api/geo/device", app)
        self.assertIn("enableHighAccuracy: true", app)
        self.assertIn("isSecureContext", app)           # honest about http on other devices
        self.assertIn("USE MY GPS", app)
        self.assertNotIn('g.source === "travel" || g.source === "set")) return', app)


class GoogleEarth(unittest.TestCase):
    def test_key_format(self):
        self.assertTrue(earth.valid_format("AIza" + "A" * 35))
        for bad in ("", "hello", "AIza123", "AIza" + "A" * 34 + "!"):
            self.assertFalse(earth.valid_format(bad), bad)

    def test_check_key_reads_google_answer(self):
        class R:
            def __init__(self, code, body): self.status_code, self.body = code, body
            def json(self): return self.body

        class C:
            def __init__(self, r): self.r, self.calls = r, []
            async def get(self, url, params=None, headers=None):
                self.calls.append((url, params, headers)); return self.r

        ok = C(R(200, {}))
        self.assertTrue(asyncio.run(earth.check_key("k", ok, origin="http://127.0.0.1:8765"))["ok"])
        self.assertEqual(ok.calls[0][2], {"Referer": "http://127.0.0.1:8765/"})    # restricted keys still validate
        off = C(R(403, {"error": {"message": "Map Tiles API has not been used in project 1 before or it is disabled"}}))
        res = asyncio.run(earth.check_key("k", off))
        self.assertFalse(res["ok"])
        self.assertIn("Map Tiles API is not enabled", res["error"])
        junk = C(R(200, {}))
        asyncio.run(earth.check_key("k", junk, origin="javascript:alert(1)"))
        self.assertEqual(junk.calls[0][2], {})                                        # never forwards a junk origin

    def test_key_is_private(self):
        self.assertIn('".update" / "earth.json"', read("earth.py"))
        gi = read(".gitignore")
        self.assertTrue(".update" in gi)
        self.assertIn('if has and commander():', read("earth.py"))

    def test_dashboard_wiring(self):
        html = read("static/index.html")
        self.assertIn("/static/earth3d.js?v=", html)
        self.assertIn('"earth", "devicefix"', read("main.py"))
        js = read("static/earth3d.js")
        self.assertIn("createGooglePhotorealistic3DTileset", js)
        self.assertIn("GoogleMaps.defaultApiKey", js)
        self.assertIn("maps/embed/v1/streetview", js)
        self.assertIn("map_action=pano", js)              # keyless Street View fallback
        self.assertIn("globe: false", js)                 # no Cesium ion account needed
        self.assertNotIn("Math.random", js)
        self.assertNotIn("ion.cesium.com", js)

    def test_overlay_css_uses_core_palette(self):
        for h in HEX.findall(read("static/earth3d.css")):
            self.assertIn(h.lower(), CORE, h)


class Website(unittest.TestCase):
    def setUp(self):
        self.html = read("docs/index.html")

    def test_dashboard_first_message_and_visual(self):
        self.assertIn('id="dashboard"', self.html)
        self.assertIn('id="dash-agents"', self.html)
        self.assertIn("A live command dashboard with 40+ sections", self.html)
        self.assertRegex(self.html, r'href="#dashboard">.*?Dashboard</a>')
        js = read("docs/assets/bucs-dash.js")
        self.assertNotIn("Math.random", js)
        for h in HEX.findall(js + read("docs/assets/bucs-dash.css")):
            self.assertIn(h.lower(), CORE | AGENT_COLS, h)
        self.assertIn("Ten agents who can read all of it", re.sub(r"<[^>]+>", "", self.html))

    def test_doom_is_the_orb_with_a_quantum_chip(self):
        self.assertNotIn("de-mask", self.html)
        self.assertIn('data-orb="doom"', self.html)
        self.assertIn('id="doom-emblem"', self.html)
        self.assertIn("quantum", read("agents.py").split("DOOM_SYS")[1][:1400])       # the site says DOOM knows quantum

    def test_mobile_globe_fixes(self):
        self.assertIn('id="imm-earth"', self.html)
        self.assertTrue((ROOT / "docs/assets/earth.webp").stat().st_size > 10000)
        js = read("docs/assets/bucs-immersive.js")
        self.assertIn('matchMedia("(pointer: coarse)")', js)
        self.assertIn('e.sourceId === "imagery" && e.tile', js)     # shows on the first tile, not after every tile
        self.assertIn("mobile ? 60000 : 30000", js)
        self.assertIn("!mobile && c.zoom > 9.5", js)
        css = read("docs/assets/bucs-immersive.css")
        self.assertIn("html.imm-on #imm-earth{opacity:0}", css)


class LiveServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from harness import IsolatedServer
        cls.s = IsolatedServer(owner=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def test_gps_first_flow(self):
        s = self.s
        self.assertEqual(s.get("/api/geo/mode")["mode"], "gps")
        self.assertFalse(s.post("/api/geo/device", {"lat": 18.52, "lon": 73.86, "accuracy": 9000})["ok"])
        self.assertTrue(s.post("/api/geo/device", {"lat": 18.5204, "lon": 73.8567, "accuracy": 25,
                                                    "name": "Pune, Maharashtra, India", "device": "phone"})["used"])
        g = s.get("/api/geo")
        self.assertEqual((g["source"], g["city"], g["device"]), ("gps", "Pune", "phone"))
        self.assertTrue(s.post("/api/travel/start", {"name": "Bengaluru, Karnataka, India", "lat": 12.97, "lon": 77.59, "days": 0})["ok"])
        g = s.get("/api/geo")
        self.assertEqual((g["source"], g["mode"]), ("travel", "manual"))
        s.post("/api/geo/mode", {"mode": "gps"})
        self.assertEqual(s.get("/api/geo")["source"], "gps")
        s.post("/api/travel/end", {})
        self.assertEqual(s.get("/api/awareness")["location"]["source"], "gps")

    def test_earth_without_key(self):
        e = self.s.get("/api/earth")
        self.assertEqual((e["ok"], e["google"]), (True, False))
        self.assertNotIn("key", e)
        self.assertFalse(self.s.post("/api/earth/key", {"key": "nope"})["ok"])


if __name__ == "__main__":
    unittest.main()
