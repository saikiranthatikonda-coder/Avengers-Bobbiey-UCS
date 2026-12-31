"""SKY WINDOW (skywindow.py, static/skywindow.js): the bodies against NASA/JPL Horizons, the stars against ESA's Hipparcos catalogue, the orbits against satellite.js,
JPL's own ISS and Vallado's published vector, the page's sums against ours, and who may hear where the operator's sky is. The places are made up. Nothing here asks the internet."""
import asyncio
import calendar
import json
import math
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import dashboard_context as dc  # noqa: E402
import intents  # noqa: E402
import rights  # noqa: E402
import skywindow as sw  # noqa: E402
import travel  # noqa: E402

NODE = shutil.which("node")
PLACES = {"pune": (18.52, 73.86), "sydney": (-33.87, 151.21)}
PUNE = {"lat": 18.52, "lon": 73.86, "name": "Pune", "source": "set"}
ISS = ("1 25544U 98067A   26364.53800415  .00009054  00000-0  16600-3 0  9991", "2 25544  51.6326  48.2203 0006412 184.6044 175.4887 15.50065009602193")     # AMSAT, 30 December 2026
FOUR = [ISS, ("1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753", "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667"),
        ("1 20580U 90037B   26363.90000000  .00005000  00000-0  25000-3 0  9990", "2 20580  28.4700 100.0000 0002500 120.0000 240.0000 15.10000000  1230"),
        ("1 44714U 19074B   26364.25001157 -.00001234  00000-0 -61234-4 0  9995", "2 44714  53.0543 303.1123 0001425  89.7711 270.3447 15.06391789  1237")]


def ut(s: str) -> float:
    return calendar.timegm(time.strptime(s, "%Y-%m-%d %H:%M" + (":%S" if s.count(":") == 2 else "")))


def rows(name: str) -> list[list[str]]:
    return [x.split("|") for x in (ROOT / "tests" / "fixtures" / name).read_text(encoding="utf-8").splitlines() if x and x[0] != "#"]


NIGHT = ut("2026-12-31 15:30")                                                       # 21:00 in Pune


class Map:
    """The GLOBAL MAP as this section sees it."""
    cache: dict = {}

    def __init__(self, sats=({"id": "25544", "name": "ISS", "group": "stations", "l1": ISS[0], "l2": ISS[1]},), status="ok"):
        self.sats, self.status = list(sats), status

    def touch(self, layer):
        pass

    def kick(self):
        pass

    def layer(self, _name):
        return {"sats": self.sats, "status": self.status, "source": {"last_ok": NIGHT - 60}, "meta": {"provider": "AMSAT"}}


class Bodies(unittest.TestCase):
    def test_sun_moon_and_planets_stand_where_jpl_says(self):
        xs = rows("sky_horizons.txt")
        self.assertEqual(len(xs), 70)
        for p, b, when, az, el, mag, lit, off in xs:
            t, (lat, lon) = calendar.timegm(time.strptime(when, "%Y-%b-%d %H:%M")), PLACES[p]
            r = sw.body(b, t, lat, lon)
            h, a = sw.altaz(r["ra"], r["dec"], lat, lon, t)
            self.assertLess(sw.apart((a, h), (float(az), float(el))), 0.1, (p, b, when))
            self.assertLess(abs(r["mag"] - float(mag)), 0.3, (p, b, when))
            self.assertLess(abs(r["lit"] - float(lit)), 1, (p, b, when))
            self.assertLess(abs(r["off"] - float(off)), 1 if b == "moon" else 0.15, (p, b, when))

    def test_rising_and_setting_within_two_minutes(self):
        for p, b, day, want in (("pune", "sun", "2026-12-31", ("rise 01:37", "set 12:39")), ("pune", "sun", "2027-01-01", ("rise 01:37", "set 12:40")), ("pune", "sun", "2027-06-21", ("rise 00:29", "set 13:44")),
                                ("sydney", "sun", "2026-12-31", ("set 09:10", "rise 18:48")), ("pune", "moon", "2026-12-31", ("set 07:03", "rise 19:58")), ("sydney", "moon", "2026-12-31", ("set 02:23", "rise 13:49")),
                                ("pune", "jupiter", "2026-12-31", ("set 04:44", "rise 16:00")), ("pune", "venus", "2026-12-31", ("set 09:33", "rise 22:10"))):
            t = ut(day + " 00:00")
            got = {k: x for x, k in sw.crossings(b, t, t + 86400, *PLACES[p])}
            for w in want:
                k, hm = w.split()
                self.assertLess(abs(got[k] - ut(f"{day} {hm}")), 120, (p, b, day, w))

    def test_the_night_and_places_without_one(self):
        n = sw.night(NIGHT, *PLACES["pune"])
        self.assertEqual(n["kind"], "night")
        self.assertLess(abs(n["from"] - ut("2026-12-31 12:39")), 120)
        self.assertLess(abs(n["to"] - ut("2027-01-01 01:37")), 120)
        self.assertEqual(sw.night(ut("2027-06-21 12:00"), 69.65, 18.96)["kind"], "light")
        self.assertEqual(sw.night(ut("2026-12-21 12:00"), 78.2, 15.6)["kind"], "dark")
        self.assertEqual(sw.tonight(ut("2027-06-21 12:00"), 69.65, 18.96, {"kind": "light", "from": 0, "to": 86400}, []), [])

    def test_every_star_is_the_star_of_the_catalogue(self):
        cat = {int(r[0]): [float(x) for x in r[1:]] for r in rows("stars_hipparcos.txt")}
        self.assertGreaterEqual(len(sw.STARS), 100)
        for b, s in sw.STARS.items():
            ra, dec, mag, pr, pd = cat[s["hip"]]
            k = 8.75 / 3.6e6                                                          # from the catalogue's 1991.25 to 2000
            self.assertLess(sw.apart((s["ra"], s["dec"]), (ra + pr * k / math.cos(math.radians(dec)), dec + pd * k)), 0.01, b)
            self.assertLess(abs(s["mag"] - mag), 0.15, b)
        for k, (_n, _o, pairs) in sw.LINES.items():
            for x in re.split("[-,]", pairs):
                self.assertIn(x, sw.STARS, k)

    def test_the_words(self):
        self.assertEqual(sw.spot(44, 135), "in the south-east, about 44 degrees up")
        self.assertEqual(sw.spot(1, 359), "low in the north, about 1 degree up")
        self.assertIn("almost straight above", sw.spot(80, 10))
        self.assertIn("four fists", sw.find(41, 90))
        self.assertTrue(sw.elsewhere(151.2, NIGHT) != sw.elsewhere(sw.zone(NIGHT) / 240, NIGHT) or abs(sw.zone(NIGHT) - 36300) < 12600)
        self.assertFalse(sw.elsewhere(sw.zone(NIGHT) / 240, NIGHT))


class Orbits(unittest.TestCase):
    def test_vallados_published_vector(self):
        o = sw.Orbit(*FOUR[1])
        self.assertLess(math.dist(o.at(o.epoch), (7022.46529266, -1400.08296755, 0.03995155)), 0.001)

    def test_passes_agree_with_jpls_own_iss(self):
        o, (lat, lon) = sw.Orbit(*ISS), PLACES["pune"]
        ps = sw.passes(o, lat, lon, o.epoch, o.epoch + 6 * 86400)
        self.assertEqual([p["el"] for p in ps], [15, 65, 28])
        for when, az, el in (("2027-01-01 01:05:54", 7.788, 10.020), ("2027-01-01 01:07:57", 46.189, 15.361), ("2027-01-03 01:04:29", 328.335, 10.089), ("2027-01-03 01:07:45", 49.486, 64.712), ("2027-01-03 01:11:02", 133.850, 10.041), ("2027-01-04 00:22:08", 109.755, 10.051)):
            x = o.look(ut(when), lat, lon)
            self.assertLess(sw.apart((x["az"], x["el"]), (az, el)), 0.7, when)
            self.assertTrue(x["lit"])
        for p in ps:                                                                  # only while the sky is dark and the Sun shines on it
            for t in (p["from"], p["top"], p["to"]):
                self.assertLessEqual(sw.height("sun", t, lat, lon), -5.99)
                self.assertTrue(o.look(t, lat, lon)["lit"])
            self.assertIn("possible", sw.pass_text(p, NIGHT))

    def test_the_shadow_of_the_earth(self):
        s = sw.vector(*sw.to_equator(sw.sun(sw.century(NIGHT))[0], 0, sw.tilt(sw.century(NIGHT))))
        self.assertTrue(sw.sunlit(tuple(6800 * x for x in s), NIGHT))
        self.assertFalse(sw.sunlit(tuple(-6800 * x for x in s), NIGHT))

    @unittest.skipUnless(NODE, "node is not here")
    def test_the_same_as_satellite_js(self):
        js = """const s=require(%s),T=%s;console.log(JSON.stringify(T.map(([a,b])=>{const r=s.twoline2satrec(a,b);return [0,37.5,1440,4320,-720].map(m=>{const p=s.sgp4(r,m).position;return [m,p.x,p.y,p.z]})})))""" % (json.dumps((ROOT / "static/vendor/satellite.min.js").as_posix()), json.dumps(FOUR))
        out = subprocess.run([NODE, "-e", js], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        for l, xs in zip(FOUR, json.loads(out.stdout), strict=True):
            o = sw.Orbit(*l)
            for m, *p in xs:
                self.assertLess(math.dist(o.at(o.epoch + m * 60), p), 0.05, (l[0][:8], m))


class Page(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is not here")
    def test_the_page_computes_the_same(self):
        asks = [[200.5, -11.2, 18.52, 73.86, NIGHT], [10.1, 80, -33.87, 151.21, NIGHT + 40000], [101.3, -16.7, 60, -120, NIGHT + 9e6]]
        js = """globalThis.window=globalThis;globalThis.document={getElementById:()=>null};require("vm").runInThisContext(require("fs").readFileSync(%s,"utf8"));const M=SkyWindow.math,A=%s;
        const f=(a,b,g,t,o)=>{const p=M.phone(a,b,g,t,o);return [...M.back(p.f),...p.u]};
        const all=M.view(M.aim(180,90)),v=(e,a)=>M.project(M.vec(e,a),all);
        console.log(JSON.stringify({a:A.map(x=>M.altaz(...x)),g:A.map(x=>M.gmst(x[4])),w:[[44,135],[1,359],[80,10],[60,200]].map(x=>[M.spot(...x),M.find(...x)]),
        p:[f(0,90,0),f(90,90,0),f(0,130,0),f(0,90,0,0,30),f(0,0,0)],l:f(0,90,-90,90),d:[v(0,0),v(0,90),v(90,0),v(30,180)]}))""" % (json.dumps((ROOT / "static/skywindow.js").as_posix()), json.dumps(asks))
        out = subprocess.run([NODE, "-e", js], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(out.stderr, "")
        d = json.loads(out.stdout)
        for q, a, g in zip(asks, d["a"], d["g"], strict=True):
            e = sw.altaz(*q)
            self.assertAlmostEqual(a[0], e[0], places=5)
            self.assertAlmostEqual(a[1], e[1], places=5)
            self.assertAlmostEqual(g, sw.gmst(q[4]), places=5)
        self.assertEqual(d["w"], [[sw.spot(*x), sw.find(*x)] for x in ((44, 135), (1, 359), (80, 10), (60, 200))])

        def points(x, el, az):
            self.assertLess(sw.apart((x[1], x[0]), (az, el)), 1e-3, x)
        points(d["p"][0], 0, 0)                                                       # held upright: what is behind it, to the north
        points(d["p"][1], 0, 270)                                                     # turned to the left: the west
        points(d["p"][2], 40, 0)                                                      # tipped back: up
        points(d["p"][3], 0, 30)                                                      # the correction goes the way a compass counts
        points(d["p"][4], -90, 0)                                                     # flat on the table: the ground
        self.assertGreater(d["p"][0][4], 0.99)                                        # and its upper edge is up
        n, e, z, s = d["d"]
        self.assertAlmostEqual(n[1], 2)                                               # the whole sky: north above, east on the LEFT, the zenith in the middle
        self.assertAlmostEqual(e[0], -2)
        self.assertLess(abs(z[0]) + abs(z[1]), 1e-9)
        self.assertLess(s[1], 0)

    def test_the_rules_of_the_page(self):
        js, css = (ROOT / "static/skywindow.js").read_text(encoding="utf-8"), (ROOT / "static/skywindow.css").read_text(encoding="utf-8")
        for bad in ("Math.random", "setInterval(paint", "adsb.lol", "http://", '"wheel"'):
            self.assertNotIn(bad, js, bad)
        self.assertNotIn("transform", " ".join(re.findall(r":hover[^{]*\{[^}]*\}", css)))
        self.assertIn("requestPermission", js)
        self.assertIn("isSecureContext", js)
        self.assertIn("Direction not known", js)
        for f, what in (("index.html", 'id="skywindow-mount"'), ("index.html", "/static/skywindow.js?v="), ("index.html", "/static/skywindow.css?v="), ("mobile.html", "/static/skywindow.js?v="), ("mobile.html", "/static/skywindow.css?v="),
                        ("app.js", 'skywindow: "#skywindow-mount"'), ("mobile.js", "window.SkyWindow.mount(s, { phone: true })")):
            self.assertIn(what, (ROOT / "static" / f).read_text(encoding="utf-8"), what)


class World(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.where = PUNE
        p = mock.patch.object(travel, "dashboard_location", lambda _s: self.where)
        p.start()
        self.addCleanup(p.stop)
        self.now = NIGHT
        self.st = {"globalmap": Map()}
        self.e = self.st["skywindow"] = sw.Sky(self.st, now=lambda: self.now)

    async def say(self, q):
        m = await sw.intent(self.st, q, q.lower())
        return m and (await m["run"]() if m.get("run") else m["say"])

    async def test_answers(self):
        up = await self.say("what is above me?")
        self.assertRegex(up, r"^Above you now: Saturn")
        self.assertIn("Clouds are not known.", up)
        self.assertIn("rises", await self.say("where is Jupiter?"))
        iss = await self.say("when can I see the ISS?")
        self.assertIn("possible pass", iss)
        self.assertIn("Clouds are not known", iss)
        self.assertIn("Saturn", await self.say("what's in the sky tonight?"))
        self.assertIn("percent lit", await self.say("what is the moon phase?"))
        self.now = ut("2026-12-31 06:30")
        self.assertIn("Never look at the Sun", await self.say("where is the Sun?"))
        self.assertIsNone(await self.say("where is Mercury Records?"))

    async def test_tonight_is_dark_enough_and_high_enough(self):
        p = await self.e.picture()
        self.assertTrue(p["tonight"])
        for x in p["tonight"]:
            self.assertGreaterEqual(x["best"], NIGHT - 1)
            self.assertLessEqual(x["best"], p["night"]["to"])
            self.assertGreater(x["el"], 4)
            if x["kind"] == "planet":
                self.assertLessEqual(sw.height("sun", x["best"], 18.52, 73.86), -2.9, x["title"])
        self.assertEqual([x["best"] for x in p["tonight"]], sorted(x["best"] for x in p["tonight"]))
        json.dumps(p)

    async def test_without_a_place_it_asks_and_invents_none(self):
        self.where = None
        self.assertEqual(await self.say("what is above me?"), sw.NO_PLACE)
        self.assertIsNone(await self.e.picture())
        with self.assertRaisesRegex(dc.Unavailable, "no place"):
            await dc.r_skywindow(self.st, "", NS(host=True))

    async def test_no_orbits_is_not_known(self):
        self.st["globalmap"] = Map((), "error")
        self.assertIn("not known", await self.say("when can I see the ISS?"))
        self.assertEqual([x for x in (await self.e.picture())["tonight"] if x["kind"] == "iss"], [])
        self.now = NIGHT + 40 * 86400                                                # an orbit that is too old gives no pass
        self.st["globalmap"] = Map()
        self.assertIn("too old", await self.say("when can I see the ISS?"))

    async def test_clouds_come_from_the_hook_or_are_not_known(self):
        async def soon(lat, lon, t):
            return 40

        def boom(*a):
            raise RuntimeError
        for ask, want in ((None, None), (lambda *a: 70, 70), (soon, 40), (lambda *a: None, None), (lambda *a: 140, None), (lambda *a: "many", None), (lambda *a: True, None), (boom, None)):
            self.st["weather"] = NS(clouds=ask) if ask else NS()
            self.assertEqual(await self.e.clouds(18.52, 73.86, NIGHT), want)
            self.e._kept = None
            p = await self.e.picture()
            self.assertEqual({x["clouds"] for x in p["tonight"]}, {want})
            self.assertEqual(bool(p["clouds"]["say"]), want is None)

    async def test_aircraft_only_from_what_is_held(self):
        self.assertFalse(self.e.air(self.e.place())["known"])
        self.st["globalmap"].cache = {"opensky": {"last_ok": NIGHT - 20, "extra": {"rows": [("abc123", "TEST1", "", 73.9, 18.6, 10000, 200, 90, 0, NIGHT - 20), ("abc124", "OLD", "", 73.9, 18.6, 10000, 200, 90, 0, NIGHT - 900), ("abc125", "FAR", "", 75.3, 19.9, 9000, 200, 90, 0, NIGHT - 20)]}}}
        a = self.e.air(self.e.place())
        self.assertEqual([x["name"] for x in a["rows"]], ["TEST1"])
        self.assertGreater(a["rows"][0]["el"], 40)
        src = (ROOT / "skywindow.py").read_text(encoding="utf-8")
        for bad in ("import adsbgate", "httpx", "urllib", "requests", "nethttp.get", "Math.random", "import random"):
            self.assertNotIn(bad, src, bad)

    async def test_only_the_commander_hears_it(self):
        for role, origin in (("observer", ("", "", True)), ("commander", ("phone-1", "A phone", False))):
            self.st["rbac"] = {"role": role}
            tok = rights.ORIGIN.set(origin)
            try:
                for q in ("what is above me?", "where is Jupiter?", "when can I see the ISS?", "what's in the sky tonight?"):
                    r = await sw.intent(self.st, q, q.lower())
                    self.assertNotIn("run", r)
                    self.assertNotRegex(json.dumps(r, default=str), r"degrees|Pune|\d\d:\d\d")
                with self.assertRaises(dc.Unavailable):
                    await dc.r_skywindow(self.st, "", NS(host=True))
            finally:
                rights.ORIGIN.reset(tok)

    async def test_the_agents_get_no_place(self):
        d = await dc.r_skywindow(self.st, "", NS(host=True))
        self.assertNotRegex(json.dumps(d), r"Pune|18\.5|73\.8")
        self.assertTrue(d["worth_a_look"])

    async def test_the_routes(self):
        import httpx
        from fastapi import FastAPI
        ok = [True]
        app = FastAPI()
        app.include_router(sw.build_router({"state": self.st, "commander": lambda: ok[0], "host_only": lambda r: True, "audit": None}))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as c:
            d = (await c.get("/api/skywindow")).json()
            self.assertEqual((d["place"]["name"], len(d["bodies"]), d["sats"]["n"]), ("Pune", 7, 1))
            n = d["night"]
            for b in d["bodies"]:                                                      # the page can go through the whole night
                self.assertLessEqual(d["t0"], min(n["from"], d["now"]))
                self.assertGreaterEqual(d["t0"] + (len(b["track"]) - 1) * d["step"], n["to"])
            self.assertEqual((await c.get("/api/skywindow/air")).status_code, 200)
            self.where = None
            self.assertIsNone((await c.get("/api/skywindow")).json()["place"])
            ok[0], self.where = False, PUNE
            self.assertEqual(set((await c.get("/api/skywindow")).json()), {"ok", "mine", "say"})
            self.assertEqual((await c.get("/api/skywindow/air")).status_code, 403)

    async def test_the_line_between_the_points_of_a_track_is_true(self):
        """The page draws straight on between two points half an hour apart; the Moon moves most."""
        p = await self.e.picture()
        for b in p["bodies"]:
            for i in range(0, len(b["track"]) - 1, 7):
                (r0, d0), (r1, d1) = b["track"][i], b["track"][i + 1]
                x = sw.body(b["id"], p["t0"] + (i + .5) * p["step"], 18.52, 73.86)
                self.assertLess(sw.apart(((r0 + ((r1 - r0 + 180) % 360 - 180) / 2) % 360, (d0 + d1) / 2), (x["ra"], x["dec"])), 0.05, b["id"])


class Understood(unittest.TestCase):
    def test_whole_sentences_only(self):
        for q, want in (("what is above me", ("up", "moon", "")), ("Jarvis, where's Jupiter right now?", ("where", "jupiter", "")), ("when can I see the ISS", ("when", "iss", "")), ("what is in the sky tonight", ("tonight", "moon", "")),
                        ("when does the moon set?", ("edge", "moon", "set")), ("where is the big dipper", None), ("which planets are visible tonight", ("planets", "moon", ""))):
            got = sw.understand(q)
            if want is None:
                self.assertEqual(got[0], "where", q)
            else:
                self.assertEqual(got, want, q)
        for q in ("what is above me in the org chart", "where is saturn sold", "when is sunset?", "what is the sun", "any planes overhead?", "where is my phone", "is jupiter a gas giant", "", "where is"):
            self.assertIsNone(sw.understand(q), q)

    def test_it_is_registered(self):
        self.assertIn("i_skywindow", [h.__name__ for h in intents.HANDLERS])
        self.assertIn("skywindow", dc.SECTIONS)
        self.assertIn('"skywindow"', (ROOT / "main.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    asyncio.run(asyncio.sleep(0))
    unittest.main()
