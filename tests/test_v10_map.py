"""v10 GLOBAL ACTIVITY MAP: what the planet computes (run for real in Node), a start that waits for neither the map library
nor the feeds, the spoken live tour, saved places with every layer, whole regions on the side maps. Offline."""

import ast
import asyncio
import json
import re
import shutil
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import globalmap  # noqa: E402
import intents  # noqa: E402

read = lambda *p: ROOT.joinpath(*p).read_text(encoding="utf-8")  # noqa: E731
PLANET, MAP, REGION, INDEX, CSS = (read("static", f) for f in ("planet.js", "globalmap.js", "regionmap.js", "index.html", "globalmap.css"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PlanetMaths(unittest.TestCase):
    def node(self, body: str):
        prog = ("const kept={};globalThis.window=globalThis;globalThis.localStorage={getItem:k=>kept[k]??null,setItem:(k,v)=>{kept[k]=String(v)}};"
                "require('vm').runInThisContext(require('fs').readFileSync(process.argv[1],'utf8'));(async()=>{" + body + "})().catch(e=>{console.error(e);process.exit(1)});")
        r = subprocess.run(["node", "-e", prog, str(ROOT / "static" / "planet.js")], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_the_sun_stands_where_it_really_stands(self):
        # the four turning points of 2026 (UTC), from the published tables: the sun's latitude there is known exactly
        at = {"march": ("2026-03-20T14:46:00Z", 0.0), "june": ("2026-06-21T08:24:00Z", 23.44), "september": ("2026-09-23T00:05:00Z", 0.0), "december": ("2026-12-21T20:50:00Z", -23.44)}
        out = self.node("console.log(JSON.stringify(%s.map(t=>Planet.sunAt(Date.parse(t)/1000))))" % json.dumps([v[0] for v in at.values()]))
        for (name, (_, lat)), got in zip(at.items(), out):
            self.assertAlmostEqual(got["lat"], lat, delta=0.06, msg=name)
        self.assertAlmostEqual(out[1]["lon"], 54.4, delta=0.6)            # 08:24 UTC, equation of time -1.8 min

    def test_places_become_directions(self):
        out = self.node("console.log(JSON.stringify([Planet.vec(0,0),Planet.vec(0,90),Planet.vec(90,0),Planet.vec(0,180,2)]))")
        for got, want in zip(out, ([0, 0, 1], [1, 0, 0], [0, 1, 0], [0, 0, -2])):
            for a, b in zip(got, want):
                self.assertAlmostEqual(a, b, places=9)

    def test_the_last_cloud_picture_is_used_at_once_and_the_newest_only_on_request(self):
        out = self.node("""
          const asked=[],NEW=new Date(Date.now()-36e5).toISOString().slice(0,14)+'00:00Z',OLD=new Date(Date.now()-144e5).toISOString().slice(0,14)+'00:00Z';
          globalThis.fetch=async u=>{asked.push(/GetCapabilities/.test(u)?'times':decodeURIComponent(u.split('time=')[1]));
            return {ok:true,text:async()=>`<Dimension name="time" default="${NEW}" units="ISO8601">x</Dimension>`,blob:async()=>'picture',clone(){return this}}};
          localStorage.setItem('gm.cloudtime',OLD);
          const a=await Planet.clouds(),first=asked.splice(0),b=await Planet.clouds(true),second=asked.splice(0);
          console.log(JSON.stringify({first,second,a:a.time*1000===Date.parse(OLD),b:b.time*1000===Date.parse(NEW),kept:localStorage.getItem('gm.cloudtime')===NEW,source:b.source}))""")
        self.assertEqual(len(out["first"]), 1)                              # no question about newer ones: the picture this browser has
        self.assertNotEqual(out["first"][0], "times")
        self.assertEqual(out["second"][0], "times")
        self.assertTrue(out["a"] and out["b"] and out["kept"])
        self.assertIn("EUMETSAT", out["source"])


class PlanetFile(unittest.TestCase):
    def test_loaded_before_the_map_that_uses_it(self):
        at = [INDEX.index(f"/static/{f}") for f in ("planet.js", "globalmap.js")]
        self.assertLess(*at)

    def test_no_library_and_only_named_picture_sources(self):
        self.assertNotRegex(PLANET, r"\bimport\s*\(|importScripts|createElement\(\"script\"\)")
        self.assertEqual({re.match(r"https?://([^/`\"]+)", u).group(1) for u in re.findall(r"https?://[^\s`\"']+", PLANET)}, {"gibs.earthdata.nasa.gov", "view.eumetsat.int"})

    def test_nothing_is_made_up(self):
        for name, text in (("planet.js", PLANET), ("globalmap.js", MAP), ("regionmap.js", REGION)):
            self.assertNotIn("Math.random", text, name)

    def test_pictures_carry_their_real_age(self):
        self.assertIn("NASA Blue Marble (archive)", MAP)
        self.assertIn("city lights 2016", MAP)
        self.assertRegex(MAP, r"clouds: EUMETSAT \$\{")


class MapStart(unittest.TestCase):
    def test_a_late_library_does_not_leave_an_empty_map(self):
        # v9 noted the size before the library was there, so the real call found "nothing changed" and the 2D map stayed empty
        size = MAP[MAP.index("  function resize() {"):MAP.index("  function reproject() {")]
        skip = re.search(r"if \(cw === W && ch === H[^\n]*return;", size).group(0)
        self.assertIn("(proj || !refPath)", skip)

    def test_the_first_view_waits_for_neither_library_nor_feeds(self):
        boot = MAP[MAP.index("// ───────── boot"):]
        self.assertLess(boot.index("setMode(m)"), boot.index("await geoDone"))
        self.assertLess(boot.index("await geoDone"), boot.index("await feeds"))

    def test_every_view_has_its_button(self):
        for mode in ("2d", "3d", "orbit", "sat"):
            self.assertIn(f'data-mode="{mode}"', MAP)
        for lens in ("earth", "sat", "hybrid", "terrain", "city", "night", "today", "topo", "dark", "live"):
            self.assertRegex(MAP, rf'\["{lens}", "[^"]+"\]')

    def test_small_screens_have_their_own_layout(self):
        self.assertRegex(CSS, r"@media \(max-width: 1100px\)")
        self.assertRegex(CSS, r"@media \(max-width: 560px\)")
        self.assertIn("prefers-reduced-motion", CSS)


class RegionMaps(unittest.TestCase):
    def test_the_limit_follows_the_panel_so_the_region_is_never_cut(self):
        self.assertIn("cameraForBounds(bb", REGION)
        self.assertRegex(REGION, r'fence\(M\); M\.on\("resize"')

    def test_labels_look_for_a_free_place(self):
        self.assertRegex(REGION, r'M\.on\("moveend", settle\)')


class Voice(unittest.TestCase):
    def ui(self, text):
        r = asyncio.run(intents.i_ui({}, text, text))
        return ((r or {}).get("ui") or [None])[0]

    def test_live_tour_by_voice(self):
        for t in ("start the live tour", "take me on a world tour", "tour the world", "give me a tour of the planet", "fly me around the world"):
            self.assertEqual(self.ui(t), {"type": "ui", "action": "map-tour", "on": True}, t)
        for t in ("stop the live tour", "end the world tour"):
            self.assertEqual(self.ui(t), {"type": "ui", "action": "map-tour", "on": False}, t)
        for t in ("tour india", "what does our tourism report say", "book a tour of the taj mahal"):
            self.assertNotEqual((self.ui(t) or {}).get("action"), "map-tour", t)

    def test_the_page_knows_the_command(self):
        self.assertIn('m.action === "map-tour"', read("static", "agentlink.js"))
        self.assertRegex(MAP, r"\n    tour\(on\)")

    def test_no_command_hides_another_one(self):
        # two functions with one name: the later one wins silently and the first command is gone
        names = Counter(n.name for n in ast.parse(read("intents.py")).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
        self.assertEqual([n for n, c in names.items() if c > 1], [])
        self.assertEqual(len(intents.HANDLERS), len(set(intents.HANDLERS)))


class SavedPlaces(unittest.TestCase):
    def test_a_place_remembers_the_maps_own_layers(self):
        p, err = globalmap.Places(None).add({"name": "Pune", "lat": 18.52, "lon": 73.86, "zoom": 9, "layers": {"quakes": True, "clouds": False, "daynight": True, "fleet": False, "secret": True}},
                                            globalmap.PLACE_LAYERS)
        self.assertIsNone(err)
        self.assertEqual(p["layers"], {"quakes": True, "clouds": False, "daynight": True, "fleet": False})


if __name__ == "__main__":
    unittest.main()
