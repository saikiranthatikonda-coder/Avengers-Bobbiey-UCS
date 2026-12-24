"""v9.9 · TRAVEL MODE · SURROUNDINGS. Offline: every network call goes to a fake; the trip store is a temp file.
Fixture places are public city centres, never the owner's location."""
import asyncio
import json
import pathlib
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import disaster  # noqa: E402
import intents  # noqa: E402
import radar  # noqa: E402
import travel as T  # noqa: E402

PUNE = (18.520430, 73.856743)


def run(c):
    return asyncio.run(c)


class Clock:
    def __init__(self):
        self.t = 2_000_000_000.0

    def __call__(self):
        return self.t


OVERPASS = {"elements": [
    {"type": "node", "id": 1, "lat": 18.53, "lon": 73.86, "tags": {"amenity": "hospital", "name": "City Hospital", "emergency": "yes"}},
    {"type": "way", "id": 2, "center": {"lat": 18.60, "lon": 73.86}, "tags": {"amenity": "clinic", "name": "Far Clinic"}},
    {"type": "node", "id": 3, "lat": 18.521, "lon": 73.857, "tags": {"amenity": "pharmacy", "name": "Corner Chemist", "opening_hours": "24/7"}},
    {"type": "node", "id": 4, "lat": 18.521, "lon": 73.857, "tags": {"amenity": "pharmacy", "name": "Corner Chemist", "opening_hours": "24/7"}},
    {"type": "node", "id": 5, "lat": 18.52, "lon": 73.87, "tags": {"railway": "station", "name": "Pune Junction"}},
    {"type": "node", "id": 6, "lat": 18.52, "lon": 73.87, "tags": {"amenity": "bench"}},
    {"type": "node", "id": 7, "tags": {"amenity": "atm"}},
]}
WEATHER = {"timezone": "Asia/Kolkata", "utc_offset_seconds": 19800, "elevation": 560.0,
           "current": {"temperature_2m": 24.6, "apparent_temperature": 25.1, "relative_humidity_2m": 61, "wind_speed_10m": 9.4, "weather_code": 2, "is_day": 1},
           "daily": {"time": ["2026-12-06", "2026-12-07"], "weather_code": [2, 61], "temperature_2m_max": [29.1, 27.0], "temperature_2m_min": [14.2, 15.0],
                     "precipitation_probability_max": [5, 70], "precipitation_sum": [0.0, 6.2], "uv_index_max": [6.1, 4.0],
                     "sunrise": ["2026-12-06T06:58", "2026-12-07T06:59"], "sunset": ["2026-12-06T17:59", "2026-12-07T17:59"], "wind_speed_10m_max": [14, 20]}}
AIR = {"current": {"us_aqi": 132, "pm2_5": 48.2, "pm10": 90.1, "ozone": 40, "nitrogen_dioxide": 20}}
PHOTON = {
    "amenity:hospital": [{"geometry": {"coordinates": [73.866, 18.53]}, "properties": {"name": "Ruby Hall Clinic", "osm_value": "hospital", "osm_type": "W", "osm_id": 11}},
                         {"geometry": {"coordinates": [74.5, 19.5]}, "properties": {"name": "Too Far Hospital", "osm_value": "hospital", "osm_type": "N", "osm_id": 12}}],
    "amenity:pharmacy": [{"geometry": {"coordinates": [73.857, 18.521]}, "properties": {"name": "Corner Chemist", "osm_value": "pharmacy", "osm_type": "N", "osm_id": 13}},
                         {"geometry": {"coordinates": [73.857, 18.521]}, "properties": {"name": "Corner Chemist", "osm_value": "pharmacy", "osm_type": "N", "osm_id": 14}}],
}
NEWS = """<?xml version="1.0"?><rss><channel>
<item><title>Pune metro line opens &amp; more</title><link>https://example.org/a</link><source url="https://example.org">Example Times</source><pubDate>Sat, 05 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>bad link</title><link>javascript:alert(1)</link></item>
</channel></rss>"""


class Fake:
    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)

    async def __call__(self, kind, url, params, data):
        self.calls.append((kind, url, params, data))
        if kind in self.fail:
            raise TimeoutError("simulated outage")
        if kind == "photon":
            feats = [f for k, v in params if k == "osm_tag" for f in PHOTON.get(v, [])]
            return 200, {"features": feats}
        if kind == "nominatim":
            return 200, ([{"lat": "18.522", "lon": "73.858", "name": "Shivajinagar Police Station", "type": "police",
                           "osm_type": "node", "osm_id": 77}] if params.get("amenity") == "police" else [])
        return {"weather": (200, WEATHER), "air": (200, AIR), "essentials": (200, OVERPASS), "news": (200, NEWS),
                "reverse": (200, {"address": {"city": "Pune", "state": "Maharashtra", "country": "India"}})}[kind]


def engine(clock=None, fetch=None, state=None):
    return T.Travel(state if state is not None else {}, store=pathlib.Path(tempfile.mkdtemp()) / "travel.json",
                    now=clock or Clock(), fetch=fetch or Fake())


class Trip(unittest.TestCase):
    def test_start_expire_and_persist(self):
        clk = Clock()
        e = engine(clk)
        self.assertIsNone(e.active())
        r = e.start("Pune, Maharashtra, India", *PUNE, days=3)
        self.assertTrue(r["ok"])
        self.assertEqual(r["trip"]["left_label"], "3 days 0 h left")
        g = e.geo()
        self.assertEqual((g["city"], g["region"], g["country"], g["source"]), ("Pune", "Maharashtra", "India", "travel"))
        e2 = T.Travel({}, store=e.store, now=clk)               # survives a restart
        self.assertEqual(e2.active()["name"], "Pune, Maharashtra, India")
        clk.t += 3 * 86400 + 1                                  # ends on its own
        self.assertIsNone(e2.active())
        self.assertIsNone(json.loads(e2.store.read_text(encoding="utf-8"))["trip"])
        self.assertIsNone(e2.geo())

    def test_validation(self):
        e = engine()
        self.assertFalse(e.start("x", 200, 10)["ok"])
        self.assertFalse(e.start("x", 0, 0)["ok"])
        self.assertFalse(e.start("x", "nan", 10)["ok"])
        self.assertTrue(e.start("x", *PUNE, days=0)["trip"]["pinned"])      # v9.10: 0 days = pinned until changed
        self.assertFalse(e.start("x", *PUNE, days=-1)["ok"])
        self.assertFalse(e.start("x", *PUNE, days=T.MAX_DAYS + 1)["ok"])
        self.assertEqual(e.start("", *PUNE, days=1)["trip"]["name"], "18.52, 73.86")
        self.assertEqual(e.start("<b>x</b>" * 40, *PUNE)["trip"]["name"].__len__(), 80)

    def test_extend_shorten_end(self):
        clk = Clock()
        e = engine(clk)
        self.assertFalse(e.extend(1)["ok"])
        e.start("Pune", *PUNE, days=2)
        self.assertEqual(e.extend(1)["trip"]["days"], 3)
        self.assertEqual(e.extend(-1)["trip"]["days"], 2)
        self.assertFalse(e.extend(-5)["ok"])                    # would end in the past
        self.assertFalse(e.extend(T.MAX_DAYS)["ok"])
        self.assertTrue(e.end()["ended"])
        self.assertFalse(e.end()["ended"])


class Surroundings(unittest.TestCase):
    def test_brief_and_privacy_rounding(self):
        f = Fake(fail={"photon", "nominatim"})
        e = engine(fetch=f)
        e.start("Pune, Maharashtra, India", *PUNE)
        s = run(e.surroundings())
        self.assertTrue(s["ok"])
        self.assertEqual(s["mode"], "travel")
        self.assertEqual(s["place"]["rounded"], [18.52, 73.86])
        # no third party ever sees more than 2 decimals; news sees only the place name
        for kind, url, params, data in f.calls:
            blob = json.dumps([url, params, data])
            self.assertNotIn("18.5204", blob, kind)
            self.assertNotIn("73.8567", blob, kind)
        news_url = next(u for k, u, _p, _d in f.calls if k == "news")
        self.assertIn("Pune", news_url)
        self.assertNotIn("18.5", news_url)
        w = s["weather"]["data"]
        self.assertEqual((w["temp_c"], w["timezone"], w["days"][1]["rain_pct"]), (24.6, "Asia/Kolkata", 70))
        a = s["air"]["data"]
        self.assertEqual(a["band"]["label"], "UNHEALTHY FOR SENSITIVE")
        cats = {c["key"]: c for c in s["essentials"]["data"]["categories"]}
        self.assertEqual(cats["medical"]["nearest"][0]["name"], "City Hospital")            # nearest first
        self.assertTrue(cats["medical"]["nearest"][0]["emergency"])
        self.assertEqual(cats["pharmacy"]["count"], 1)                                     # duplicate dropped
        self.assertTrue(cats["pharmacy"]["nearest"][0]["open_24_7"])
        self.assertEqual(cats["transit"]["nearest"][0]["name"], "Pune Junction")
        self.assertEqual(cats["cash"]["count"], 0)                                         # no position → skipped
        self.assertEqual([n["title"] for n in s["news"]["data"]], ["Pune metro line opens & more"])
        self.assertEqual(s["essentials"]["source"], "OpenStreetMap (Photon · Nominatim · Overpass)")
        self.assertEqual(s["essentials"]["data"]["server"], "overpass-api.de")

    def test_photon_is_tried_first(self):
        f = Fake()
        e = engine(fetch=f)
        e.start("Pune", *PUNE)
        s = run(e.surroundings())
        d = s["essentials"]["data"]
        self.assertEqual(d["server"], "photon.komoot.io")
        cats = {c["key"]: c for c in d["categories"]}
        self.assertEqual([r["name"] for r in cats["medical"]["nearest"]], ["Ruby Hall Clinic"])   # >5 km dropped
        self.assertEqual(cats["pharmacy"]["count"], 1)                                          # duplicate dropped
        self.assertEqual(cats["medical"]["nearest"][0]["osm"], "https://www.openstreetmap.org/way/11")
        self.assertFalse([k for k, *_ in f.calls if k == "essentials"])                           # Overpass not needed
        for k, u, params, _d in f.calls:
            if k == "photon":
                self.assertIn(("lat", 18.52), params)

    def test_cache_and_outages_are_honest(self):
        clk = Clock()
        f = Fake(fail={"air"})
        e = engine(clk, f)
        e.start("Pune", *PUNE)
        s = run(e.surroundings())
        self.assertEqual(s["air"]["status"], "unavailable")
        self.assertIsNone(s["air"]["data"])
        self.assertIn("no answer in time", s["air"]["error"])
        self.assertEqual(s["weather"]["status"], "ok")
        n = len(f.calls)
        run(e.surroundings())                                   # cached: only the failed source retries
        self.assertEqual([k for k, *_ in f.calls[n:]], ["air"])
        f.fail = {"weather"}
        clk.t += T.TTL["weather"] + 1
        s = run(e.surroundings())
        self.assertEqual(s["weather"]["status"], "stale")       # last good copy kept, marked stale
        self.assertEqual(s["weather"]["data"]["temp_c"], 24.6)

    def test_unreachable_source_is_skipped_fast_and_nominatim_answers(self):
        f = Fake(fail={"photon"})
        e = engine(fetch=f)
        e.start("Pune", *PUNE)
        s = run(e.surroundings())
        d = s["essentials"]["data"]
        self.assertEqual(d["server"], "nominatim.openstreetmap.org")
        self.assertEqual(sum(1 for k, *_ in f.calls if k == "photon"), 1)        # one failure, not 7 x 2
        cats = {c["key"]: c for c in d["categories"]}
        self.assertEqual(cats["police"]["nearest"][0]["name"], "Shivajinagar Police Station")
        self.assertEqual(cats["medical"]["count"], 0)
        for k, _u, params, _d in f.calls:                                     # the search box is built from the rounded point
            if k == "nominatim":
                self.assertTrue(all(len(v.split(".")[1]) <= 3 for v in params["viewbox"].split(",")))

    def test_a_failed_category_is_never_reported_as_none(self):
        class F(Fake):
            async def __call__(self, kind, url, params, data):
                if kind == "photon" and ("osm_tag", "amenity:police") in params:
                    self.calls.append((kind, url, params, data))
                    raise ConnectionError("refused")
                return await super().__call__(kind, url, params, data)
        clk = Clock()
        f = F()
        e = engine(clk, f)
        e.start("Pune", *PUNE)
        s = run(e.surroundings())
        cats = {c["key"]: c for c in s["essentials"]["data"]["categories"]}
        self.assertIsNone(cats["police"]["count"])                    # unknown, not zero
        self.assertEqual(cats["ev"]["count"], 0)                      # a real empty answer stays 0
        self.assertTrue(s["essentials"]["data"]["partial"])
        self.assertEqual(sum(1 for k, _u, p, _d in f.calls if k == "photon" and ("osm_tag", "amenity:police") in p), 2)  # retried once
        n = len(f.calls)
        clk.t += T.PARTIAL_TTL + 1
        run(e.surroundings())
        self.assertTrue(any(k == "photon" for k, *_ in f.calls[n:]))   # partial results are retried soon
        r = run(intents.match({"travel": e}, "nearest police station"))
        self.assertIn("couldn't load", r["say"])

    def test_overpass_falls_back_to_the_next_server(self):
        class F(Fake):
            async def __call__(self, kind, url, params, data):
                if kind == "essentials" and "overpass-api.de" in url:
                    self.calls.append((kind, url, params, data))
                    return 200, "<html>runtime error: server at capacity</html>"    # an error page is not data
                return await super().__call__(kind, url, params, data)
        f = F(fail={"photon", "nominatim"})
        e = engine(fetch=f)
        e.start("Pune", *PUNE)
        s = run(e.surroundings())
        self.assertEqual(s["essentials"]["status"], "ok")
        self.assertEqual(s["essentials"]["data"]["server"], T.OVERPASS_URLS[1].split("/")[2])
        hosts = [u.split("/")[2] for k, u, *_ in f.calls if k == "essentials"]
        self.assertEqual(hosts[:2], [T.OVERPASS_URLS[0].split("/")[2], T.OVERPASS_URLS[1].split("/")[2]])

    def test_slow_places_finish_in_the_background(self):
        gate = asyncio.Event()

        class Slow(Fake):
            async def __call__(self, kind, url, params, data):
                if kind == "photon":
                    await gate.wait()
                return await super().__call__(kind, url, params, data)

        async def go():
            old = T.BG_WAIT
            T.BG_WAIT = 0.05
            try:
                e = engine(fetch=Slow())
                e.start("Pune", *PUNE)
                s1 = await e.surroundings()
                self.assertEqual(s1["essentials"]["status"], "loading")
                self.assertEqual(s1["weather"]["status"], "ok")            # the rest did not wait
                gate.set()
                await asyncio.sleep(0.05)
                s2 = await e.surroundings()
                self.assertEqual(s2["essentials"]["status"], "ok")
                # a place change while a search runs never shows the old place's results
                e.start("Bengaluru", 12.97, 77.59)
                gate.clear()
                s3 = await e.surroundings()
                self.assertEqual(s3["essentials"]["status"], "loading")
                self.assertIsNone(s3["essentials"]["data"])
                gate.set()
                await asyncio.sleep(0.05)
            finally:
                T.BG_WAIT = old
        run(go())

    def test_home_mode_without_trip(self):
        class W:
            lat, lon, city = 12.97, 77.59, "Bengaluru"
        e = engine(state={"weather": W()})
        s = run(e.surroundings())
        self.assertEqual((s["mode"], s["place"]["name"], s["trip"]), ("home", "Bengaluru", None))
        self.assertFalse(run(engine().surroundings())["ok"])

    def test_gps_name_lookup_is_rounded(self):
        f = Fake()
        e = engine(fetch=f)
        self.assertEqual(run(e.resolve_name(*PUNE)), "Pune, Maharashtra, India")
        self.assertEqual(f.calls[0][2]["lat"], 18.52)

    def test_hazards_follow_the_trip(self):
        st = {}
        e = engine(state=st)
        st["travel"] = e
        d = disaster.Disaster(st)
        d.cache["usgs"] = {**d.cache.get("usgs", {}), "key": "usgs", "label": "USGS", "category": "physical", "status": "ok", "items": [
            {"id": "q1", "title": "M 5.1 near Pune", "type": "earthquake", "category": "physical", "severity": 3, "sev_label": "HIGH",
             "source": "USGS", "lat": 18.9, "lon": 73.9, "ts": 1, "url": "https://earthquake.usgs.gov/x"},
            {"id": "q2", "title": "M 6.0 far away", "type": "earthquake", "category": "physical", "severity": 3, "sev_label": "HIGH",
             "source": "USGS", "lat": 35.0, "lon": 139.0, "ts": 1, "url": None}], "fetched_at": 1, "last_ok": 1, "error": None, "home": None, "meta": None, "services": None}
        st["disaster"] = d
        e.start("Pune", *PUNE)
        self.assertEqual(d.location()["source"], "travel")                       # disaster "near you" follows
        self.assertEqual(radar.Radar(st).centre()["source"], "travel")           # and so does the radar
        h = e.hazards(*PUNE)
        self.assertEqual([i["id"] for i in h["items"]], ["q1"])
        self.assertLess(h["items"][0]["distance_km"], T.HAZARD_KM)
        e.end()
        self.assertNotEqual((d.location() or {}).get("source"), "travel")


class Voice(unittest.TestCase):
    def ctx(self):
        async def geo(q):
            return {"name": "Pune, Maharashtra, India", "lat": PUNE[0], "lon": PUNE[1]} if "pune" in q else None
        return {"travel": engine(), "_geocode": geo}

    def test_set_brief_and_end(self):
        c = self.ctx()
        r = run(intents.match(c, "Jarvis, I'm in Pune for 2 days"))
        self.assertEqual(r["action"]["name"], "travel.start")
        self.assertEqual(c["travel"].active()["days"], 2)
        self.assertEqual(c["travel"].active()["source"], "voice")
        r = run(intents.match(c, "what's around me"))
        self.assertIn("Pune", r["say"])
        self.assertIn("No active hazards", r["say"]) if "hazard" in r["say"] else None
        r = run(intents.match(c, "nearest pharmacy"))
        self.assertIn("Corner Chemist", r["say"])
        r = run(intents.match(c, "I'm back home"))
        self.assertEqual(r["action"]["name"], "travel.end")
        self.assertIsNone(c["travel"].active())

    def test_unknown_place_and_non_places(self):
        c = self.ctx()
        r = run(intents.match(c, "I am working from Atlantis for 3 days"))
        self.assertIn("couldn't find", r["say"])
        self.assertIsNone(c["travel"].active())
        r = run(intents.match(c, "I'm in a meeting"))
        self.assertFalse(r and (r.get("action") or {}).get("name") == "travel.start")
        u = run(intents.match({}, "scroll to travel mode"))["ui"][0]
        self.assertEqual(u["target"], "travel")


class Wiring(unittest.TestCase):
    def test_module_page_and_privacy(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn('"travel")', main)
        self.assertIn("tg = _travel_geo()", main)
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        for s in ('id="travel-mount"', "travel.js", "travel.css"):
            self.assertIn(s, html)
        self.assertEqual(T.STORE.parent.name, ".update")
        src = (ROOT / "travel.py").read_text(encoding="utf-8")
        for route in ("/api/travel/start", "/api/travel/extend", "/api/travel/end"):
            i = src.index(f'@r.post("{route}")')
            self.assertIn("_gate(request)", src[i:i + 300])
        app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("latitude.toFixed(2)", app)             # GPS rounded before reverse geocoding
        self.assertIn('g.mode === "manual"', app)          # a trip switches to manual: browser GPS never overrides it (v9.18)


class IsolatedHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from harness import IsolatedServer
        cls.srv = IsolatedServer(owner=True)
        cls.srv.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.srv.base + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_trip_drives_geo_and_is_gated(self):
        st, r = self.req("POST", "/api/travel/start", {"name": "Pune, Maharashtra, India", "lat": PUNE[0], "lon": PUNE[1], "days": 3})
        self.assertEqual(st, 200, r)
        self.assertTrue(r["ok"])
        try:
            st, g = self.req("GET", "/api/geo")
            self.assertEqual((g["source"], g["city"]), ("travel", "Pune"))
            self.assertTrue((self.srv.dir / ".update" / "travel.json").exists())
            self.assertTrue(self.req("POST", "/api/role", {"role": "observer"})[1].get("ok"))
            try:
                st, r = self.req("POST", "/api/travel/end", {})
                self.assertEqual(st, 403)
            finally:
                self.req("POST", "/api/role", {"role": "commander"})
        finally:
            st, r = self.req("POST", "/api/travel/end", {})
        self.assertTrue(r["ended"])
        st, g = self.req("GET", "/api/geo")
        self.assertNotEqual(g.get("source"), "travel")


if __name__ == "__main__":
    unittest.main()
