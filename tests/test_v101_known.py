"""v10.1 · BUCS says what it knows, and says when it doesn't: places, "where am I", weather with gaps, hazards from silent feeds, the radar,
the forecast card, and words a person understands instead of a program's own errors."""

import ast
import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import brief  # noqa: E402
import disaster  # noqa: E402
import facts  # noqa: E402
import pagefiles  # noqa: E402
import places  # noqa: E402
import plain  # noqa: E402
import radar  # noqa: E402
import regionmap  # noqa: E402
import services  # noqa: E402
import travel  # noqa: E402
import weather  # noqa: E402
import alwayson  # noqa: E402


def run(c):
    return asyncio.run(c)


def own_file(name="state.json"):
    """A file of the test's own: the parts keep their state in .update/, and that belongs to the operator."""
    return Path(tempfile.mkdtemp(prefix="bucs-v101-")) / name


def trip_mode(st):
    return travel.Travel(st, store=own_file())


def part_of_main(*names, **ns):
    """Functions of main.py by themselves: importing main would start a dashboard's worth of state."""
    tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if getattr(n, "name", None) in names]
    for n in nodes:
        n.decorator_list = []
    exec(compile(ast.Module(nodes, []), "main.py", "exec"), ns)
    return ns


def osm(name, state, country, kind, weight, lat=1.0, lon=2.0):
    return {"name": name, "lat": str(lat), "lon": str(lon), "addresstype": kind, "importance": weight, "address": {"state": state, "country": country}}


class Places(unittest.TestCase):
    """The answers of the services are made up here; tools used by hand ask the real ones."""

    OSM = {"goa": [osm("Goa", None, "India", "state", .65)],
           "salem": [osm("Salem", "Oregon", "United States", "city", .585), osm("Salem", "Tamil Nadu", "India", "state_district", .522)],
           "bombay": [osm("Mumbai", "Maharashtra", "India", "city", .72)], "python": [osm("Saint-Python", "Hauts-de-France", "France", "village", .38)], "nowhere": []}

    def setUp(self):
        places._cache.clear()
        self.asked = []
        self.down = set()

        async def once(url, params):
            q = (params.get("q") or params.get("name")).lower()
            self.asked.append((url, q))
            if url in self.down:
                raise httpx.ConnectTimeout("")
            return self.OSM.get(q, []) if url == places.NOMINATIM else {"features": [], "results": []}
        p = mock.patch.object(places, "_once", once)
        p.start()
        self.addCleanup(p.stop)

    def test_states_and_older_names_are_known(self):
        self.assertEqual(run(places.find("Goa"))["name"], "Goa, India")
        self.assertEqual(run(places.find("Bombay"))["name"], "Mumbai, Maharashtra, India")
        self.assertIsNone(run(places.find("nowhere")))

    def test_a_namesake_in_your_own_country_wins(self):
        self.assertIn("Oregon", run(places.find("Salem"))["name"])
        places._cache.clear()
        self.assertIn("Tamil Nadu", run(places.find("Salem", home="India"))["name"])

    def test_a_word_from_a_sentence_must_be_the_name_of_a_place(self):
        for q in ("python", "summer", "seconds", "my city", "the office", "general"):
            self.assertIsNone(run(places.find(q, sure=True)), q)
        self.assertIsNotNone(run(places.find("goa", sure=True)))

    def test_silence_is_not_no_such_place(self):
        self.down = {places.NOMINATIM}
        with self.assertRaises(places.Unreachable):                     # the other two know no Ooty; that proves nothing
            run(places.search("Ooty"))
        self.assertEqual(places._cache, {})
        self.down = set()
        self.assertEqual(run(places.search("nowhere")), [])

    def test_one_question_is_asked_once(self):
        run(places.find("Goa"))
        run(places.find("goa"))
        self.assertEqual(len(self.asked), 1)

    def test_a_connection_that_hangs_gets_a_second_try(self):
        n = []

        async def once(url, params):
            n.append(1)
            if len(n) == 1:
                await asyncio.sleep(30)
            return self.OSM["goa"]
        with mock.patch.object(places, "_once", once), mock.patch.object(places, "AGAIN", .05):
            t = time.perf_counter()
            self.assertEqual(run(places.find("Goa"))["name"], "Goa, India")
            self.assertLess(time.perf_counter() - t, 3)
        self.assertEqual(len(n), 2)

    def test_only_the_name_leaves_the_computer(self):
        run(places.search("Salem", home="India"))
        self.assertEqual({q for _, q in self.asked}, {"salem"})
        self.assertNotIn("home", (ROOT / "places.py").read_text(encoding="utf-8").split("async def _nominatim")[1].split("async def search")[0])


class Here(unittest.TestCase):
    """Nobody's place is made up. Until v10.0 a failed lookup claimed one Indian city for an hour."""

    ANSWER = {"status": "success", "city": "Pune", "regionName": "Maharashtra", "country": "India", "lat": 18.52, "lon": 73.86, "isp": "X", "query": "203.0.113.5"}

    def lookup(self, ok, last=None):
        class Client:
            def __init__(self, **k): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *a): pass

            async def get(self, url):
                if not ok:
                    raise httpx.ConnectError("no internet")
                return NS(raise_for_status=lambda: None, json=lambda: Here.ANSWER)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(httpx, "AsyncClient", Client):
            f = Path(d) / ".update" / "geo_last.json"
            if last:
                f.parent.mkdir()
                f.write_text(json.dumps(last), encoding="utf-8")
            ns = part_of_main("_resolve_geo", "_detected_geo", GEO_LAST=f, _geo_cache={"ts": 0.0, "data": None}, state={}, json=json, time=time)
            g = run(ns["_detected_geo"]())
            return g, ns["state"], f.exists()

    def test_found_kept_and_remembered(self):
        g, st, kept = self.lookup(True)
        self.assertEqual((g["city"], g["source"], kept), ("Pune", "ip-geo", True))
        self.assertEqual(travel.dashboard_location(st)["name"], "Pune, Maharashtra, India")

    def test_without_internet_the_last_place_and_it_says_so(self):
        g, st, _ = self.lookup(False, {**{k: v for k, v in self.lookup(True)[0].items()}, "ts": 1})
        self.assertEqual((g["city"], g["source"]), ("Pune", "last-known"))
        self.assertEqual(travel.dashboard_location(st)["source"], "last-known")

    def test_never_seen_before_and_no_internet_is_unknown(self):
        g, st, _ = self.lookup(False)
        self.assertEqual((g["city"], g["lat"], g["source"]), (None, None, "unknown"))
        self.assertIsNone(travel.dashboard_location(st))

    def test_the_built_in_city_is_nobodys_home(self):
        w = weather.WeatherService()
        self.assertFalse(w.chosen)
        self.assertTrue(weather.WeatherService(lat=18.5, lon=73.9, city="Pune").chosen)
        st = {"weather": w}
        self.assertIsNone(run(travel.dashboard_weather(st)))
        self.assertIsNone(radar.Radar(st).centre())
        self.assertFalse(run(trip_mode(st).surroundings())["ok"])
        self.assertIsNone((disaster.Disaster(st, store=own_file()).location() or {}).get("lat"))
        self.assertIn("don't know where you are", run(facts.answer(st, "how is the weather?"))["say"])
        ns = part_of_main("weather", state=st, _travel_geo=lambda: None)
        self.assertEqual(run(ns["weather"]())["location_mode"], "unknown")

    def test_distances_say_what_they_are_measured_from(self):
        self.assertEqual([travel.basis(s) for s in ("gps", "coords", "search", "voice", "set", "ip-geo", "last-known")],
                         ["exact", "exact", "centre", "centre", "centre", "estimate", "estimate"])
        g = run(trip_mode({"geo": {"lat": 18.5, "lon": 73.9, "city": "Pune", "source": "ip-geo"}})._home_geo())
        self.assertEqual(g["basis"], "estimate")

    def test_the_server_looks_up_its_place_without_an_open_page(self):
        s = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("tasks.append(asyncio.create_task(_place_loop()))", s)


def open_meteo(**cur):
    d = [f"2026-12-{24 + i}" for i in range(7)]
    return {"utc_offset_seconds": 19800, "current": {"temperature_2m": 24.0, "apparent_temperature": 25.0, "relative_humidity_2m": 50, "wind_speed_10m": 8, **cur},
            "daily": {"time": d, "weather_code": [0, 61, 3, None, 0, 0, 0], "temperature_2m_max": [30] * 7, "temperature_2m_min": [18] * 7, "precipitation_probability_max": [0, 80, 10, None, 0, 0, 0],
                      "precipitation_sum": [0, 6, 0, 0, 0, 0, 0], "uv_index_max": [6] * 7, "sunrise": [x + "T06:50" for x in d], "sunset": [x + "T17:58" for x in d], "wind_speed_10m_max": [9] * 7}}


class Weather(unittest.TestCase):
    def ask(self, payload):
        class Client:
            def __init__(self, **k): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *a): pass
            async def get(self, *a, **k): return NS(raise_for_status=lambda: None, json=lambda: payload)
        with mock.patch.object(weather.httpx, "AsyncClient", Client):
            return run(weather.WeatherService(lat=18.5, lon=73.9, city="Pune").get())

    def test_day_night_and_unknown(self):
        self.assertEqual((self.ask(open_meteo(weather_code=0, is_day=1))["glyph"], self.ask(open_meteo(weather_code=0, is_day=0))["glyph"]), ("☀", "🌙"))
        d = self.ask(open_meteo(is_day=1))
        self.assertEqual((d["code"], d["label"], d["glyph"]), (None, "—", "◐"), "no weather code is not a clear sky")

    def test_seven_days_with_their_gaps(self):
        d = self.ask(open_meteo(weather_code=0, is_day=1))["daily"]
        self.assertEqual((len(d), d[0]["day"], d[1]["label"], d[1]["rain_pct"], d[0]["sunrise"]), (7, "Thursday", "Light rain", 80, "06:50"))
        self.assertEqual((d[3]["label"], d[3]["rain_pct"]), (None, None))

    def test_nothing_is_said_about_a_sky_the_service_left_out(self):
        d = self.ask(open_meteo())
        st = {"weather": NS(chosen=True, get=mock.AsyncMock(return_value=d)), "geo": {"lat": 18.5, "lon": 73.9, "city": "Pune"}}
        say = run(facts.answer(st, "how is the weather?"))["say"]
        self.assertIn("24 degrees, feels like 25", say)
        self.assertNotIn("clear", say.lower())
        self.assertIn("doesn't say right now whether it rains", run(facts.answer(st, "is it raining?"))["say"])


class Hazards(unittest.TestCase):
    """"No hazards near you" needs a feed that has answered."""

    def state(self, answered):
        st = {"geo": {"lat": 18.5, "lon": 73.9, "city": "Pune"}}
        st["disaster"] = d = disaster.Disaster(st, store=own_file())
        for i, c in enumerate(d.cache.values()):
            c["last_ok"] = time.time() if answered == "all" or answered == "some" and i else 0
        return st

    def test_everybody_who_reports_hazards(self):
        for answered, known in (("none", False), ("some", True), ("all", True)):
            st = self.state(answered)
            self.assertEqual(disaster.known(st), known, answered)
            say = run(facts.hazards(st, near=True))["say"]
            t = trip_mode(st).hazards(18.5, 73.9)
            self.assertEqual("unknown" in say, not known, say)
            self.assertEqual(t["status"], "ok" if known else "unavailable")
            self.assertEqual(regionmap.RegionMaps(st).events("india")["ok"], known)
        self.assertEqual(disaster.gap(self.state("all")), "")
        self.assertIn("did not answer", disaster.gap(self.state("some")))

    def test_the_brief_says_an_unknown_once(self):
        st = self.state("none")
        st["correlate"] = NS(summary=lambda: "Incidents are unknown.")
        out = run(brief.Brief(st, hist=own_file("briefs.json"), settings=own_file("brief.json")).compose("status"))
        self.assertEqual(out["spoken"].lower().count("unknown"), 1, out["spoken"])
        self.assertEqual([s["title"] for s in out["sections"] if s.get("known") is False], ["HAZARDS AND INCIDENTS"])


class Radar(unittest.TestCase):
    def test_inbound_means_it_passes_close_to_you(self):
        """The tile, the list, the picture and the spoken answer count the same aircraft."""
        ac = [{"hex": "at", "lat": 18.4, "lon": 78.4867, "alt_baro": 9000, "gs": 250, "track": 180}, {"hex": "past", "lat": 18.4, "lon": 78.4867, "alt_baro": 9000, "gs": 250, "track": 200},
              {"hex": "away", "lat": 18.4, "lon": 78.4867, "alt_baro": 9000, "gs": 250, "track": 0}, {"hex": "nospeed", "lat": 17.6, "lon": 78.4867, "alt_baro": 9000, "track": 180},
              {"hex": "hover", "lat": 17.6, "lon": 78.4867, "alt_baro": 900, "gs": 4, "track": 180}]
        rows = {r["id"]: r for r in radar.parse_aircraft({"ac": ac}, 17.385, 78.4867, 150)}
        self.assertEqual({k: r["inbound"] for k, r in rows.items()}, {"at": True, "past": False, "away": False, "nospeed": True, "hover": False})
        self.assertEqual(rows["at"]["eta_min"], rows["at"]["cpa_min"])

        async def fetch(url):
            return 200, {"ac": ac}
        s = run(radar.Radar({"weather": NS(lat=17.385, lon=78.4867, city="Testville")}, fetch=fetch).snapshot(150))
        self.assertEqual(s["summary"]["inbound"], sum(r["inbound"] for r in s["aircraft"]["rows"]))

    def test_it_says_what_the_distances_are_measured_from(self):
        """"7 km from you" only when BUCS knows where you are; otherwise from the centre of the place."""
        async def fetch(url):
            return 200, {"ac": []}
        trip = lambda source: NS(active=lambda: {"lat": 18.5, "lon": 73.8, "name": "Pune", "source": source})   # noqa: E731
        for state, want in (({"weather": NS(lat=18.5, lon=73.8, city="Pune")}, "centre"), ({"geo": {"lat": 18.5, "lon": 73.8, "city": "Pune", "source": "ip-geo"}}, "estimate"),
                            ({"geo": {"lat": 18.5, "lon": 73.8, "city": "Pune", "source": "last-known"}}, "estimate"), ({"travel": trip("search")}, "centre"), ({"travel": trip("gps")}, "exact")):
            tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, tmp, True)
            st = dict(state); st["disaster"] = disaster.Disaster(st, store=tmp / "d.json")
            self.assertEqual(run(radar.Radar(st, fetch=fetch).snapshot(150))["centre"]["basis"], want, state)
        self.assertEqual([radar.Radar({}).basis(x) for x in ("device GPS", "dashboard", "saved home", None)], ["exact", "exact", "centre", "estimate"])
        self.assertIn('data.centre.basis !== "exact" ? "the centre" : "you"', (ROOT / "static" / "radar.js").read_text(encoding="utf-8"))

    def test_the_page_passes_on_only_its_own_gps_position(self):
        """The estimated town used to be sent back as "browser location" and counted as GPS."""
        js = {n: (ROOT / "static" / f"{n}.js").read_text(encoding="utf-8") for n in ("app", "radar", "disaster", "globalmap", "regionmap")}
        self.assertIn("userLat = g.lat; userLon = g.lon; userFix = false;", js["app"])
        self.assertIn("userLat = latitude; userLon = longitude; userFix = true;", js["app"])
        for n in ("radar", "disaster", "globalmap"):
            self.assertRegex(js[n], r"userFix\)", n); self.assertNotIn("userLat != null", js[n], n)
        for n in ("radar", "disaster", "globalmap", "regionmap"):
            self.assertIn("placeFrom(", js[n], n)


class Words(unittest.TestCase):
    def test_why(self):
        def of(code):
            r = httpx.Response(code, request=httpx.Request("GET", "https://example.org"))
            return httpx.HTTPStatusError("x", request=r.request, response=r)
        for e, words in ((httpx.ConnectError("[Errno 11001] getaddrinfo failed"), "not reachable (no internet connection?)"), (httpx.ReadTimeout(""), "no answer in time"),
                         (of(429), "too many requests, the service asks to wait (HTTP 429)"), (of(503), "the service has a problem of its own (HTTP 503)"), (RuntimeError("HTTP 404"), "the service doesn't have it (HTTP 404)"),
                         (RuntimeError("no flight on radar"), "no flight on radar")):
            self.assertEqual(plain.why(e), words)
        self.assertNotRegex(plain.why(KeyError("current")), r"KeyError|Error|\[|'")

    def test_one_and_many(self):
        self.assertEqual([plain.many(n, "alert") for n in (0, 1, 2)], ["0 alerts", "1 alert", "2 alerts"])
        self.assertEqual(plain.many(1, "new program or script", "new programs or scripts"), "1 new program or script")

    def test_no_text_says_alert_s_any_more(self):
        """BUCS reads these aloud."""
        bad = []
        for p in ROOT.glob("*.py"):
            bad += [f"{p.name}: {m.group(0)}" for m in re.finditer(r"\{[^{}]+\}(?: [a-z][a-z-]*){1,4}\(s\)", p.read_text(encoding="utf-8")) if "http(s)" not in m.group(0)]
        for p in (ROOT / "static").glob("*.js"):
            bad += [f"{p.name}: {m.group(0)}" for m in re.finditer(r"\$\{[^{}`]+\}(?: [a-z][a-z-]*){1,4}\(s\)", p.read_text(encoding="utf-8"))]
        self.assertEqual(bad, [])


class Forecast(unittest.TestCase):
    def test_half_an_hour_in_steps_of_ten_seconds(self):
        m = services.SystemMonitor(None)
        for i in range(1, 1201):
            m.remember(1000 + 2 * i, 10 + (i % 5), 70)
        t = [p[0] for p in m.history]
        self.assertEqual((len(t), {round(b - a) for a, b in zip(t, t[1:])}), (180, {10}))
        self.assertEqual(m.history[-1][1:], (12.0, 70.0))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_a_trend_is_only_named_when_there_is_one(self):
        prog = r"""
const src = require("fs").readFileSync(process.argv[1], "utf8"), cut = (a, b) => src.slice(src.indexOf(a), src.indexOf(b));
eval((cut("const FC_STEP", "const metricHist") + cut("function trendOf", "function updateForecast")).replace(/const (FC_|trend)/g, "var $1"));
let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647, row = (n, f) => Array.from({ length: n }, (_, i) => f(i));
const S = { noise: row(90, () => 10 + 30 * rnd()), rise: row(90, i => 60 + i / 6 + rnd()), fall: row(60, i => 80 - i * .85 + 6 * rnd()), step: row(90, i => (i < 45 ? 20 : 80) + 3 * rnd()),
            peak: row(90, i => i > 80 ? 95 : 12 + 5 * rnd()), steady: row(40, () => 71 + rnd()), full: row(90, i => 90 + i / 10), short: row(24, () => 50) };
const out = {}; for (const k in S) { const t = trendOf(S[k], 15); out[k] = t && { clear: t.clear, up: t.slope > 0, next: t.next, ahead: t.ahead }; }
console.log(JSON.stringify(out));"""
        r = subprocess.run(["node", "-e", prog, str(ROOT / "static" / "app.js")], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        d = json.loads(r.stdout)
        self.assertIsNone(d["short"], "four minutes are not enough")
        self.assertEqual({k for k, t in d.items() if t and t["clear"]}, {"rise", "fall", "full"})
        self.assertTrue(d["rise"]["up"] and not d["fall"]["up"])
        self.assertLessEqual(d["full"]["next"], 100)
        self.assertLessEqual(d["fall"]["ahead"], 10, "never further ahead than BUCS has looked back")


class Battery(unittest.TestCase):
    def test_a_warning_at_each_step_and_none_on_the_mains(self):
        now = {"percent": 40, "plugged": False, "left": 3600}
        w = alwayson.BatteryWatch(read=lambda: dict(now))
        said = []
        for pct, plugged in ((40, False), (15, False), (14, False), (5, False), (4, False), (6, True), (15, False)):
            now.update(percent=pct, plugged=plugged)
            said.append(bool(w.check()))
        self.assertEqual(said[:2], [False, True])
        self.assertFalse(said[2], "the same step is said once")
        self.assertFalse(said[5], "nothing to warn about on the mains")
        self.assertTrue(said[6], "unplugged again: it may be said again")


class PageFiles(unittest.TestCase):
    """Every file of the page has its own time in its address: kept for good while it is unchanged, new as soon as it is not."""

    def test_every_file_of_the_page_is_stamped(self):
        for name in ("index.html", "display.html"):
            html = pagefiles.page(name); refs = re.findall(r"(/static/[\w./-]+)\?v=([\w.-]+)", html)
            self.assertGreater(len(refs), 2, name)
            for path, v in refs:
                self.assertRegex(v, r"^\d+\.\d+\.\d+-[0-9a-f]+$", path)
                self.assertEqual(pagefiles.cache_control(path, v), pagefiles.KEEP, path)

    def test_a_changed_file_gets_a_new_address(self):
        d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d, True)
        (d / "x.html").write_text('<script src="/static/a.js?v=1.0.0"></script><script src="/static/gone.js?v=1.0.0"></script>', encoding="utf-8"); (d / "a.js").write_text("1")
        with mock.patch.object(pagefiles, "STATIC", d):
            one = pagefiles.page("x.html"); v = re.search(r"a\.js\?v=([\w.-]+)", one)[1]
            self.assertEqual(pagefiles.cache_control("/static/a.js", v), pagefiles.KEEP)
            self.assertIn("/static/gone.js?v=1.0.0\"", one)                                       # a missing file keeps its plain address
            import os; os.utime(d / "a.js", (1, 1_700_000_000))
            self.assertNotEqual(pagefiles.page("x.html"), one)
            self.assertEqual(pagefiles.cache_control("/static/a.js", v), pagefiles.ASK)            # the old address is never kept again

    def test_only_an_exact_address_is_kept(self):
        for path, v in (("/static/app.js", ""), ("/static/app.js", "10.0.0"), ("/static/app.js", "10.0.0-abc"), ("/static/../main.py", "1-1"), ("/", "1-1"), ("/api/health", "1-1")):
            self.assertEqual(pagefiles.cache_control(path, v), pagefiles.ASK, path)


class Resting(unittest.TestCase):
    """What nobody sees does not make the browser draw."""

    def setUp(self):
        r = lambda n: (ROOT / "static" / n).read_text(encoding="utf-8")   # noqa: E731
        self.app, self.css, self.shell, self.map, self.orb = r("app.js"), r("style.css"), r("sectionshell.js"), r("globalmap.js"), r("orb.js")

    def test_sections_off_the_screen_rest(self):
        self.assertRegex(self.css, r"\.is-away \*.*animation-play-state: paused !important; transition: none !important")
        self.assertIn('classList.toggle("is-away", !e.isIntersecting && !fills(e.target))', self.shell)
        for block in (".ss-shell", ".map-row > *", "main.hud-grid > section > *"):
            self.assertIn(block, self.shell)

    def test_the_globe_waits_for_the_screen(self):
        self.assertIn("if (S.visible) P.play()", self.map)
        self.assertEqual(self.map.count("P.play()"), 2)          # when the view is chosen and when the map comes into view, both only while it is visible

    def test_one_beat_for_everything_that_only_breathes(self):
        loop = self.app[self.app.index("function onBeat"):self.app.index("// ── voice waveform")]
        self.assertEqual(loop.count("requestAnimationFrame("), 1)          # one request for all drawings of a beat
        self.assertIn("title-shimmer", self.css); self.assertIn("on-beat", loop)
        self.assertIn('typeof onBeat === "function" ? onBeat(loop)', self.orb)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_beat_keeps_time_and_survives_a_broken_drawing(self):
        code = self.app[self.app.index("const beat ="):self.app.index("// draws on the beat while")]
        run = """let now=1000,frames=0;const timers=[];globalThis.performance={now:()=>now};console.error=()=>{};
          globalThis.setTimeout=(f,ms)=>{timers.push([now+ms,f]);return timers.length};const asked=[];globalThis.requestAnimationFrame=f=>{asked.push(f);return 1};
          """ + code + """
          let a=0,b=0;const A=()=>{a++;onBeat(A)},B=()=>{b++;onBeat(B)};onBeat(A);onBeat(()=>{throw 1});onBeat(B);
          while(now<2000){now+=1000/60;while(timers.length&&timers[0][0]<=now)timers.shift()[1]();if(asked.length){frames++;for(const f of asked.splice(0))f(now)}}
          process.stdout.write(JSON.stringify([a,b,frames]))"""
        a, b, frames = json.loads(subprocess.run(["node", "-e", run], capture_output=True, text=True, timeout=30, check=True).stdout)
        self.assertEqual(a, b)
        self.assertTrue(27 <= frames <= 31, frames)                         # 30 frames a second, however many drawings share them
        self.assertEqual(a, frames)


class Page(unittest.TestCase):
    def test_hidden_is_hidden(self):
        self.assertIn("[hidden] { display: none !important; }", (ROOT / "static" / "style.css").read_text(encoding="utf-8"))

    def test_no_city_is_built_into_the_weather_card(self):
        self.assertIn('id="weather-city">WEATHER<', (ROOT / "static" / "index.html").read_text(encoding="utf-8"))
        self.assertIn('let weatherCity = "";', (ROOT / "static" / "app.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
