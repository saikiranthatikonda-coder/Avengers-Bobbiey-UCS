"""TACTICAL ANALYSIS (tactical.py): the sum behind every rank, what changed since the last look, silent sources, options, rival explanations,
what the AI may see, and what others than the commander see. Real section objects with made-up data around Pune; no network, no state of this computer."""

import asyncio
import json
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import agenda  # noqa: E402
import correlate  # noqa: E402
import disaster  # noqa: E402
import horizon  # noqa: E402
import rights  # noqa: E402
import tactical as T  # noqa: E402
import trips  # noqa: E402
import zones  # noqa: E402

PUNE = {"lat": 18.52, "lon": 73.86, "name": "Pune, India", "source": "travel"}


class Clock:
    def __init__(self, t=None):
        self.t = t or time.time()

    def __call__(self):
        return self.t


def quake(i, mag, lat, lon, t, title=None):
    sev = 4 if mag >= 7 else 3 if mag >= 6 else 2 if mag >= 5 else 1
    return disaster._item(id=f"usgs:{i}", category="physical", type="earthquake", title=title or f"M {mag} quake {i}", detail=f"M{mag}", severity=sev, mag=mag, lat=lat, lon=lon, time=t, source="USGS", link="https://example.org/q")


class Travel:
    def active(self):
        return {**PUNE, "source": "coords", "pinned": True}


def forecast(now, rain=10):
    t0 = int(now // 3600) * 3600
    ts = [t0 + 3600 * i for i in range(48)]
    n = len(ts)
    return {"hourly": {"time": ts, "temperature_2m": [25] * n, "apparent_temperature": [26] * n, "precipitation_probability": [rain] * n, "precipitation": [0] * n, "weather_code": [1] * n, "wind_speed_10m": [8] * n, "wind_gusts_10m": [15] * n,
                       "uv_index": [3] * n, "is_day": [1] * n, "cloud_cover": [10] * n}}


def world(clock, items=(), dead=()):
    """A BUCS with the sections this module reads; feeds in `dead` have never answered."""
    tmp = Path(tempfile.mkdtemp(prefix="bucs-tac-"))
    st: dict = {"travel": Travel()}
    d = st["disaster"] = disaster.Disaster(st, store=tmp / "disaster.json")
    for k, c in d.cache.items():
        if k not in dead:
            c.update(last_ok=time.time(), status="ok")
    d.cache["usgs"]["items"] = list(items)
    st["zones"] = zones.Zones(st, store=tmp / "zones.json", now=clock)
    st["correlate"] = correlate.Correlator(st, now=clock)
    st["correlate"].ran_at = clock()
    st["agenda"] = agenda.Agenda()
    st["horizon"] = horizon.Horizon(st)
    st["trips"] = trips.Trips(st, now=clock)
    st["mesh"] = NS(_items=lambda: list(st["_mesh"]), motion={})
    st["_mesh"] = []
    return st, tmp


def engine(st, tmp, clock, young=False):
    e = T.Tactical(st, store=tmp / "tactical.json", now=clock)
    if not young:
        e.born -= 1000
    st["tactical"] = e
    return e


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = Clock()
        self.now = self.clock.t

    async def look(self, e, since="look", full=True):
        e.pic = None
        return e.view(await e.fresh(), since, full)


class Sum(Base):
    async def test_every_rank_is_the_sum_it_shows(self):
        st, tmp = world(self.clock, [quake("near", 5.2, 18.9, 74.2, self.now - 600), quake("far", 6.4, -20, -70, self.now - 7000), quake("small", 4.1, 18.6, 73.9, self.now - 100000)])
        st["agenda"].set_events([{"title": "Site visit", "start": datetime.now() + timedelta(minutes=40), "duration_min": 60, "attendees": [], "location": "Baner"}])
        v = await self.look(engine(st, tmp, self.clock))
        self.assertGreaterEqual(len(v["items"]), 4)
        for i in v["items"]:
            self.assertEqual(i["score"], sum(p["pts"] for p in i["sum"]), i["title"])
            self.assertTrue(0 <= i["score"] <= 100)
            self.assertTrue(all(p["why"] for p in i["sum"]))
            for p in i["sum"]:
                if p["k"] in T.MOST:
                    self.assertLessEqual(p["pts"], T.MOST[p["k"]])
        self.assertEqual([i["score"] for i in v["items"]], sorted((i["score"] for i in v["items"]), reverse=True))
        self.assertEqual([i["n"] for i in v["items"]], list(range(1, len(v["items"]) + 1)))
        near, far = (next(i for i in v["items"] if i["id"] == f"hazards:usgs:{k}") for k in ("near", "far"))
        self.assertGreater(near["score"], far["score"])            # M5.2 at 55 km before M6.4 on another continent
        self.assertIn("km NE of Pune", near["sum"][1]["why"])
        self.assertEqual(near["dir"], "NE")

    async def test_a_zone_counts_and_the_same_event_is_not_told_twice(self):
        q = quake("z", 5.4, 18.6, 73.9, self.now - 600)
        st, tmp = world(self.clock, [q])
        del st["travel"]                                            # at home: a trip would count as "yours" already
        st["disaster"].location = lambda: {"lat": 18.52, "lon": 73.86, "label": "Pune", "source": "saved home"}
        before = (await self.look(engine(st, tmp, self.clock)))["items"][0]["score"]
        z = st["zones"].add("Workshop", 18.6, 73.9, 20)["zone"]
        st["zones"]._fire(z, "ev:usgs:z", "hazard", f"{q['title']} (0 km from the centre)", 2, q["lat"], q["lon"], "USGS")
        st["zones"]._fire(z, "wx:rain:1", "weather", "heavy rain 9 mm/h (≥ 7.5)", 2, 18.6, 73.9, "Open-Meteo")
        v = await self.look(engine(st, tmp, self.clock))
        self.assertEqual(v["items"][0]["id"], "hazards:usgs:z")
        self.assertEqual(v["items"][0]["score"], before + 20)
        self.assertIn("inside your zone Workshop", [p["why"] for p in v["items"][0]["sum"]])
        self.assertEqual(sum("quake z" in i["title"] for i in v["items"]), 1)
        self.assertTrue(any(i["src"] == "zones" and "heavy rain" in i["title"] for i in v["items"]))

    def test_an_estimated_place_counts_half_and_doubt_never_goes_below_zero(self):
        s = T.sig("incidents", "x", "incident", "x", 0, self.now - 9e6, conf="LOW", km=100, dir="N", brg=0)
        exact, est = {"name": "Pune", "basis": "exact"}, {"name": "Pune", "basis": "estimate"}
        a, b = T.score({**s, "conf": ""}, exact, self.now)[0], T.score({**s, "conf": ""}, est, self.now)[0]
        self.assertEqual((a, b), (18, 9))
        total, parts = T.score({**s, "km": 9000}, exact, self.now)
        self.assertEqual((total, sum(p["pts"] for p in parts)), (0, 0))

    async def test_rain_during_an_appointment_outdoors_names_it(self):
        st, tmp = world(self.clock)
        st["horizon"].cache["18.52,73.86"] = (self.now, forecast(self.now, 80), None)
        st["agenda"].set_events([{"title": "Site visit", "start": datetime.fromtimestamp(self.now) + timedelta(hours=2), "duration_min": 60, "attendees": [], "location": "Baner"},
                                 {"title": "Web call", "start": datetime.fromtimestamp(self.now) + timedelta(hours=5), "duration_min": 30, "attendees": [], "meet_link": "https://meet.example.com/x"}])
        v = await self.look(engine(st, tmp, self.clock))
        rain = [i for i in v["items"] if i["kind"] == "weather"]
        self.assertEqual(len(rain), 1)
        self.assertIn("Site visit", rain[0]["title"])
        self.assertIn("80%", rain[0]["title"])
        self.assertIn("Move", rain[0]["options"][0]["title"])


class ByHand(unittest.TestCase):
    def test_one_rank_added_up_by_hand(self):
        s = T.sig("hazards", "x", "hazard", "Flood", 3, 1000.0, km=20.0)
        total, parts = T.score({**s, "touch": "your zone"}, {"name": "Pune", "basis": "exact"}, 1000.0)
        pts = {p["k"]: p["pts"] for p in parts}
        self.assertEqual((pts["severity"], pts["yours"], pts["nearness"], total), (30, 20, next(v for km, v in T.NEAR if 20 <= km), sum(pts.values())))

    def test_far_away_nothing_comes_closer(self):
        a = {"sev": 2, "val": None, "km": 6000.0}
        self.assertEqual(T.move(a, {**a, "km": 4000.0}), "")
        self.assertEqual(T.move({**a, "km": 600.0}, {**a, "km": 400.0}), "closer")


class Whole(Base):
    async def test_a_long_pattern_is_not_cut_in_a_word(self):
        st, _ = world(self.clock)
        text = "Tropical Cyclone With A Long Name gained 30 knots of wind in 24 hours. From 30 knots in a day on, the US hurricane centre calls that rapid intensification. " + "More words. " * 9
        st["movement"] = NS(_kept={"storms": (self.now, {"storms": [{"id": "s", "active": True, "at": self.now, "pts": [(self.now, 10.0, 80.0, 60)], "found": [{"kind": "stronger", "text": text.strip()}]}]})})
        r = T.r_movement(st, None, self.now)["rows"][0]
        self.assertEqual(r["title"], "Tropical Cyclone With A Long Name gained 30 knots of wind in 24 hours")
        self.assertIn("rapid intensification", r["detail"])


class Overlaps(Base):
    async def test_a_long_appointment_overlaps_with_all_it_covers(self):
        st, _ = world(self.clock)
        day = datetime.fromtimestamp(self.now)
        st["agenda"].set_events([{"title": n, "start": day + timedelta(minutes=a), "duration_min": m, "attendees": [], "location": ""} for n, a, m in (("Workshop", 60, 180), ("Call", 90, 30), ("Dentist", 180, 30))])
        rows = [r["title"] for r in T.r_agenda(st, None, self.now)["rows"] if r["kind"] == "clash"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(any("Workshop" in r and "Dentist" in r for r in rows))


class Changes(Base):
    async def test_new_worse_better_gone_since_the_last_look(self):
        a, b, c = quake("a", 5.1, 18.9, 74.2, self.now - 600), quake("b", 5.6, 19.2, 74.0, self.now - 600), quake("c", 5.0, 19.3, 74.4, self.now - 600)
        st, tmp = world(self.clock, [a, b, c])
        e = engine(st, tmp, self.clock)
        v = await self.look(e)
        self.assertEqual(v["changes"], [])                          # the first picture is the start of the record, not news
        self.assertIsNotNone(v["first"])
        self.clock.t += 60
        e.mark(self.clock.t)
        self.clock.t += 60
        st["disaster"].cache["usgs"]["items"] = [{**a, "severity": 3, "mag": 6.2}, {**b, "severity": 1, "mag": 4.9}, quake("d", 5.3, 18.7, 73.8, self.now)]
        v = await self.look(e)
        self.assertEqual({x["id"].split(":")[-1]: x["kind"] for x in v["changes"]}, {"a": "worse", "b": "better", "c": "gone", "d": "new"})
        w = next(x for x in v["changes"] if x["kind"] == "worse")
        self.assertIn("MEDIUM → HIGH", w["how"])
        self.assertEqual(next(i for i in v["items"] if i["id"].endswith(":d"))["change"], "new")
        self.assertTrue(any(p["k"] == "change" and p["pts"] == 5 for p in next(i for i in v["items"] if i["id"].endswith(":d"))["sum"]))
        e.mark(v["generated"])
        self.assertEqual((await self.look(e))["changes"], [])
        self.assertEqual(len((await self.look(e, "24h"))["changes"]), 4)       # the record is still there for a longer view

    async def test_came_and_went_and_there_and_back(self):
        st, tmp = world(self.clock, [quake("a", 5.1, 18.9, 74.2, self.now)])
        e = engine(st, tmp, self.clock)
        await self.look(e)
        q = st["disaster"].cache["usgs"]
        a = q["items"][0]
        for items in ([a, quake("t", 5, 18.8, 74, self.now)], [{**a, "severity": 3}], [a]):
            self.clock.t += 60
            q["items"] = items
            v = await self.look(e)
        self.assertEqual([x["kind"] for x in v["changes"]], ["passed"])

    async def test_a_silent_source_is_named_and_nothing_is_called_gone(self):
        st, tmp = world(self.clock, [quake("a", 5.1, 18.9, 74.2, self.now)])
        e = engine(st, tmp, self.clock)
        await self.look(e)
        self.clock.t += 60
        for c in st["disaster"].cache.values():
            c.update(last_ok=None, items=[])
        v = await self.look(e)
        self.assertIn("DISASTER RESPONSE", v["dark"])
        self.assertEqual([x["kind"] for x in v["changes"] if x["src"] == "hazards"], ["silent"])
        self.assertIn("hazards:usgs:a", e.last)
        self.assertNotIn("hazards:usgs:a", [i["id"] for i in v["items"]])
        for c in st["disaster"].cache.values():
            c.update(last_ok=time.time())
        st["disaster"].cache["usgs"]["items"] = [quake("a", 5.1, 18.9, 74.2, self.now)]
        self.clock.t += 60
        v = await self.look(e)
        self.assertEqual(v["changes"], [])                          # silent and back again: nothing to tell

    async def test_one_dead_feed_does_not_make_its_events_gone(self):
        g = disaster._item(id="gdacs:TC:1", category="physical", type="cyclone", title="Cyclone Vaya", severity=3, lat=15, lon=70, time=self.now, source="GDACS")
        st, tmp = world(self.clock, [])
        st["disaster"].cache["gdacs"]["items"] = [g]
        e = engine(st, tmp, self.clock)
        await self.look(e)
        st["disaster"].cache["gdacs"].update(items=[], last_ok=None)       # as after a restart: USGS answered, GDACS not yet
        self.clock.t += 60
        self.assertEqual((await self.look(e))["changes"], [])
        st["disaster"].cache["gdacs"].update(last_ok=time.time())
        self.clock.t += 60
        self.assertEqual([x["kind"] for x in (await self.look(e))["changes"]], ["gone"])

    async def test_a_restart_keeps_the_record_and_waits_for_the_feeds(self):
        st, tmp = world(self.clock, [quake("a", 5.1, 18.9, 74.2, self.now)])
        e = engine(st, tmp, self.clock)
        await self.look(e)
        e.mark(self.clock.t)
        st["disaster"].cache["usgs"]["items"] = []
        self.clock.t += 30
        e2 = engine(st, tmp, self.clock, young=True)
        v = await self.look(e2)
        self.assertEqual(v["changes"], [])                          # too early to say that anything is over
        self.clock.t += T.WARM_S + 1
        self.assertEqual([x["kind"] for x in (await self.look(e2))["changes"]], ["gone"])
        self.assertEqual(e2.seen, e.seen)

    async def test_an_unknown_device_is_not_back(self):
        st, tmp = world(self.clock)
        cam = {"id": "cam:1", "function": "see", "name": "Gate camera", "online": False, "at": None}
        st["_mesh"] = [cam]
        e = engine(st, tmp, self.clock)
        await self.look(e)
        st["_mesh"] = [{**cam, "online": None}]
        self.clock.t += 60
        self.assertEqual((await self.look(e))["changes"], [])
        st["_mesh"] = [{**cam, "online": True}]
        self.clock.t += 60
        self.assertEqual([x["kind"] for x in (await self.look(e))["changes"]], ["gone"])

    def test_small_steps_add_up_and_a_journey_moves_no_storm(self):
        mk = lambda v, km: {"x:1": {**T.sig("x", "1", "storm", "s", 2, 1.0, val=v, step=0.3), "km": km}}
        reads = {"x": T.said("ok")}
        keep, log = T.step({}, reads, mk(5.0, 900), 1.0)
        for v in (5.1, 5.2):
            keep, log = T.step(keep, reads, mk(v, 900), 2.0)
            self.assertEqual(log, [])
        keep, log = T.step(keep, reads, mk(5.3, 900), 3.0)
        self.assertEqual(log[0]["kind"], "worse")
        keep, log = T.step(keep, reads, mk(5.3, 500), 4.0)
        self.assertEqual(log[0]["kind"], "closer")

    async def test_another_place_makes_nothing_closer(self):
        st, tmp = world(self.clock, [quake("a", 6.1, 28.6, 77.2, self.now)])
        e = engine(st, tmp, self.clock)
        await self.look(e)
        st["travel"].active = lambda: {"lat": 28.5, "lon": 77.0, "name": "Delhi", "source": "search"}
        self.clock.t += 60
        v = await self.look(e)
        self.assertEqual(v["changes"], [])
        self.assertLess(v["items"][0]["km"], 40)

    async def test_the_record_does_not_grow_for_ever(self):
        st, tmp = world(self.clock)
        e = engine(st, tmp, self.clock)
        e.last = {}
        e.log = [{"ts": self.now - 8 * 86400, "id": "x", "kind": "new", "a": None, "b": {"src": "x"}}] + [{"ts": self.now, "id": f"y{i}", "kind": "new", "a": None, "b": {"src": "x"}} for i in range(900)]
        st["disaster"].cache["usgs"]["items"] = [quake("a", 6.1, 28.6, 77.2, self.now)]
        await self.look(e)
        self.assertEqual(len(e.log), T.LOG_MOST)
        self.assertGreater(min(x["ts"] for x in e.log), self.now - T.LOG_DAYS * 86400)

    async def test_seen_never_runs_into_the_future_or_backwards(self):
        st, tmp = world(self.clock)
        e = engine(st, tmp, self.clock)
        self.assertEqual(e.mark(self.now + 9999)["seen"], self.now)
        self.assertEqual(e.mark(self.now - 9999)["seen"], self.now)


class Honest(Base):
    async def test_nothing_known_is_not_nothing_there(self):
        e = engine({}, Path(tempfile.mkdtemp()), self.clock)
        v = await self.look(e)
        self.assertEqual((v["items"], v["answering"], v["place"]), ([], 0, None))
        self.assertIn("nothing is known", v["head"])

    async def test_the_radar_is_read_never_asked(self):
        st, tmp = world(self.clock)

        async def never(*a):
            raise AssertionError("this section must not spend the allowance of the radar")
        import radar
        st["radar"] = radar.Radar(st, fetch=never, now=self.clock)
        v = await self.look(engine(st, tmp, self.clock))
        self.assertEqual(next(s for s in v["sources"] if s["key"] == "radar")["state"], "rest")
        ac = {"hex": "abc123", "flight": "TST1", "lat": 18.6, "lon": 73.9, "alt_baro": 9000, "gs": 200, "track": 90, "squawk": "7700", "seen_pos": 1}
        st["radar"].air[(18.5, 73.9, 90)] = {"t": self.now, "payload": {"ac": [ac, {**ac, "hex": "def456", "squawk": "1200"}]}}
        v = await self.look(engine(st, tmp, self.clock))
        self.assertEqual([i["src"] for i in v["items"]], ["radar"])
        self.assertIn("general emergency", v["items"][0]["title"])
        self.assertEqual(len(v["dots"]), 2)

    async def test_a_broken_section_does_not_take_the_others_down(self):
        st, tmp = world(self.clock, [quake("a", 6.1, 28.6, 77.2, self.now)])
        st["trips"] = NS(snapshot=lambda: 1 / 0)
        v = await self.look(engine(st, tmp, self.clock))
        self.assertIn("MY TRIPS", v["dark"])
        self.assertEqual(len(v["items"]), 1)
        self.assertNotIn("ZeroDivision", json.dumps(v))

    async def test_a_guest_learns_neither_the_place_nor_the_day(self):
        near = quake("near", 5.2, 18.9, 74.2, self.now - 600, "M 5.2 near Ahmednagar")
        st, tmp = world(self.clock, [near, quake("far", 6.4, 28.6, 77.2, self.now)])
        st["agenda"].set_events([{"title": "Secret dinner", "start": datetime.now() + timedelta(minutes=40), "duration_min": 60, "attendees": [], "location": "Baner"}])
        st["zones"].add("Workshop", 18.9, 74.2, 20)
        e = engine(st, tmp, self.clock)
        await self.look(e)
        st["disaster"].cache["usgs"]["items"][0] = {**near, "severity": 3}
        self.clock.t += 60
        full, guest = await self.look(e), await self.look(e, full=False)
        self.assertEqual(len(full["changes"]), 1)
        self.assertIn("Secret dinner", json.dumps(full))
        t = json.dumps(guest)
        for w in ("Secret dinner", "Workshop", "Pune", "Ahmednagar", '"brg": 1'):
            self.assertNotIn(w, t)
        self.assertNotRegex(t, r"(?<!\d)18\.5")                       # the place; a time may end in 18.5, too
        self.assertGreaterEqual(guest["hidden"], 1)
        self.assertEqual((guest["zones"], guest["items"][0]["km"], guest["items"][0]["dir"], guest["changes"]), ([], 1500, "", []))

    async def test_the_same_picture_is_made_once(self):
        st, tmp = world(self.clock)
        e = engine(st, tmp, self.clock)
        n = []
        real = e.build
        e.build = lambda: (n.append(1), real())[1]
        await asyncio.gather(*(e.fresh() for _ in range(20)))
        self.assertEqual(len(n), 1)


class Movement(Base):
    async def test_patterns_are_read_and_no_vehicle_is_followed(self):
        import movement
        st, tmp = world(self.clock)
        m = st["movement"] = movement.Movement(st, private=None, storm_file=None, now=self.clock)
        self.assertEqual(T.r_movement(st, T.place_of(st), self.now)["state"], "rest")
        await m.found()                                             # nothing kept yet: an empty answer, no silence
        r = T.r_movement(st, T.place_of(st), self.now)
        self.assertEqual((r["state"], r["rows"], r["whole"]), ("ok", [], False))
        p = {"id": "mil:x:circling", "src": "mil", "kind": "circling", "text": "Something made 3 turns.", "sure": "possible", "lat": 19.0, "lon": 74.0, "ts": self.now}
        m._kept["found"] = (self.now, {"near": [{**p, "id": "air:y:orbit", "src": "air"}], "found": [p, {**p, "id": "mil:z:circling", "lat": 60.0}]})
        m._kept["storms"] = (self.now, {"storms": [{"id": "E1", "active": True, "at": self.now, "pts": [(self.now, 15.0, 70.0, 80)], "found": [{"kind": "stronger", "text": "Vaya gained 35 knots."}]}]})
        v = await self.look(engine(st, tmp, self.clock))
        self.assertEqual({i["id"] for i in v["items"]}, {"movement:mil:x:circling", "movement:air:y:orbit", "movement:storm:E1:stronger"})
        self.assertTrue(next(i for i in v["items"] if "air:" in i["id"])["private"])
        self.assertTrue(any(p["k"] == "doubt" for i in v["items"] for p in i["sum"]))      # "possible" is not "measured"


class Doing(Base):
    async def test_options_and_moves(self):
        st, tmp = world(self.clock, [quake("near", 5.2, 18.9, 74.2, self.now - 600), quake("far", 6.4, -20, -70, self.now)])
        st["_mesh"] = [{"id": "cam:1", "function": "see", "name": "Gate camera", "online": False, "at": self.now - 600}]
        st["decisions"] = NS(proposals={"k": {"id": "d1", "ts": 1, "title": "Start a deep-work session", "rationale": "a gap"}})
        v = await self.look(engine(st, tmp, self.clock))
        for i in v["items"]:
            self.assertTrue(2 <= len(i["options"]) <= 3, i["title"])
            for o in i["options"]:
                self.assertTrue(o["title"] and o["cost"] and o["unknown"] and o["undo"])
                self.assertLessEqual(set(o["do"]), {"say", "go", "link", "wire", "rival", "note"})
            self.assertIn("wire", i["options"][-1]["do"])
        near = next(i for i in v["items"] if i["id"].endswith("near"))
        self.assertIn("DROP, COVER", near["options"][0]["title"])
        self.assertIn("NDMA", near["options"][0]["do"]["note"])
        self.assertEqual(len(v["moves"]), 6)
        self.assertEqual(v["moves"][0]["do"], {"decide": "d1"})
        self.assertEqual(len({json.dumps(m["do"]) for m in v["moves"]}), 6)

    async def test_every_fixed_sentence_is_harmless(self):
        """What a button says must be a question or a jump, never an order that changes something."""
        import intents
        st, tmp = world(self.clock)
        v = await self.look(engine(st, tmp, self.clock))
        texts = {m["do"]["say"] for m in v["moves"] if "say" in m["do"]}
        for kind in ("earthquake", "service", "weather", "clash", "soon", "flight", "threat", "surge", "aircraft"):
            for src in ("hazards", "horizon", "agenda", "trips", "threats", "osint"):
                s = {**T.sig(src, "x", kind, "Something happened", 2, self.now), "event": "Site visit", "topic": "conflict"}
                texts |= {o["do"]["say"] for o in T.options(s, disaster.PREPAREDNESS) if "say" in o["do"]}
        self.assertGreater(len(texts), 8)
        for t in texts:
            self.assertFalse(rights.order(t), t)
            self.assertRegex(t.lower(), r"^(?:what|how|any|is|are|brief|scout|which)\b")

    def test_ach_counts_what_speaks_against(self):
        ev = [{"cells": [T.C, T.I]}, {"cells": [T.C, T.C]}, {"cells": [T.N, T.I]}]
        r = T.ach(["one", "two"], ev)
        self.assertEqual([(x["name"], x["against"]) for x in r["rank"]], [("one", 0), ("two", 2)])
        self.assertTrue(ev[1]["mute"])
        self.assertFalse(r["tie"])
        self.assertTrue(T.ach(["one", "two"], [{"cells": [T.C, T.C]}])["tie"])

    async def test_rivals_of_a_slow_line(self):
        st, tmp = world(self.clock)
        st["net"] = NS(last_latency_ms=400.0, loss_pct=6.0, probed_at=self.now, speed={})
        st["sysmon"] = NS(latest={"cpu": 12.0})
        r = T.rivals(st, [], {}, "internet", self.now)
        self.assertTrue(r["ok"])
        self.assertIn(r["rank"][0]["i"], (0, 1))                    # slow and lossy, processor at rest: the line, not the PC and not one service
        self.assertEqual({r["rank"][2]["i"], r["rank"][3]["i"]}, {2, 3})
        self.assertIn("-".join(map(str, sorted(r["top"]))), r["checks"])
        self.assertTrue(all(len(e["cells"]) == 4 and e["source"] for e in r["evidence"]))
        st["net"] = NS(last_latency_ms=20.0, loss_pct=0.0, probed_at=self.now, speed={})
        st["sysmon"].latest["cpu"] = 97.0
        r = T.rivals(st, [], {}, "internet", self.now)             # a fast line and a full processor: the PC or the service, and it says that it can't tell which
        self.assertTrue(r["tie"])
        self.assertEqual({x["i"] for x in r["rank"][:2]}, {2, 3})
        st["net"].probed_at = self.now - 4000
        self.assertFalse(T.rivals(st, [], {}, "internet", self.now)["ok"])       # old measurements are no evidence

    async def test_rivals_of_a_silent_device_and_an_incident(self):
        st, tmp = world(self.clock)
        cam = lambda i, on: {"id": f"cam:{i}", "function": "see", "name": f"Camera {i}", "online": on, "at": self.now - 600}
        st["_mesh"] = [cam(1, False), cam(2, True), cam(3, True)]
        e = engine(st, tmp, self.clock)
        p = await e.fresh()
        r = T.rivals(st, p["sigs"], p["reads"], "device:mesh:cam:1", self.now)
        self.assertEqual(r["rank"][0]["i"] in (0, 2), True)          # the others answer, so not the network and not the area
        self.assertEqual({x["i"] for x in r["rank"] if x["against"]}, {1, 3})
        inc = {"id": "i1", "rule": "disaster-outage", "title": "A and B", "severity": 2, "confidence": "LOW", "lat": None, "lon": None, "evidence": [{"source": "USGS", "time": self.now - 3 * 86400}, {"source": "IODA", "time": self.now - 600}]}
        st["correlate"].incidents["i1"] = inc
        r = T.rivals(st, p["sigs"], p["reads"], "incident:i1", self.now)
        self.assertNotEqual(r["rank"][0]["i"], 0)                    # three days between them: one cause is the most contradicted
        self.assertFalse(T.rivals(st, [], {}, "device:gone", self.now)["ok"])


class Brain:
    mode, provider, force_local, cloud_locked = "llm", None, False, False

    def __init__(self, reply):
        self.reply, self.got = reply, []

    async def think(self, prompt, system=None, agent="", timeout=0, fast=False):
        self.got.append(prompt)
        return self.reply


class Ai(Base):
    async def asyncSetUp(self):
        self.st, tmp = world(self.clock, [quake("near", 5.2, 18.9, 74.2, self.now - 600, "M 5.2 quake near Ahmednagar"), quake("far", 6.4, -20, -70, self.now - 600, "M 6.4 quake off northern Chile")])
        self.st["agenda"].set_events([{"title": "Secret dinner", "start": datetime.now() + timedelta(minutes=40), "duration_min": 60, "attendees": [], "location": "Baner"}])
        self.st["zones"].add("Workshop", 18.9, 74.2, 20)
        self.e = engine(self.st, tmp, self.clock)

    async def test_the_cloud_gets_no_place_and_no_day_unless_asked(self):
        b = self.st["brain"] = Brain("An M 6.4 quake off northern Chile has high severity [S1]. It killed 40 people [S1]. All is fine. Rain comes [S9].")
        r = await self.e.explain()
        self.assertTrue(r["ok"] and r["ai"])
        for w in ("Secret dinner", "Workshop", "Pune", "Ahmednagar", "km NE", "km N"):
            self.assertNotIn(w, b.got[0])
        self.assertIn("stayed on this PC", r["note"])
        self.assertEqual([x["text"] for x in r["lines"]], ["An M 6.4 quake off northern Chile has high severity."])
        self.assertEqual(r["lines"][0]["refs"][0]["id"], "hazards:usgs:far")
        self.assertEqual(len(r["struck"]), 3)                       # an invented figure, no source, a source that does not exist
        await self.e.explain()
        self.assertEqual(len(b.got), 1)                             # the same picture is not asked twice
        await self.e.explain(mine=True)
        self.assertIn("Secret dinner", b.got[1])
        self.assertIn("Ahmednagar", b.got[1])

    async def test_without_an_ai_everything_else_stands(self):
        r = await self.e.explain()
        self.assertEqual((r["ok"], r["ai"]), (True, False))
        self.assertIn("complete without one", r["note"])

    async def test_a_failing_ai_is_said_in_plain_words(self):
        b = self.st["brain"] = Brain("")

        async def boom(*a, **k):
            raise RuntimeError("[Errno 11001] getaddrinfo failed")
        self.assertFalse((await self.e.explain())["ok"])
        b.think = boom
        r = await self.e.explain()
        self.assertNotIn("Errno", r["error"])


class Spoken(Base):
    async def test_sentences(self):
        st, tmp = world(self.clock, [quake("near", 5.2, 18.9, 74.2, self.now - 600)])
        engine(st, tmp, self.clock)
        yes = ["tactical analysis", "Jarvis, give me a tactical report", "what changed since I last looked?", "What’s changed since my last look", "what matters most right now?", "what are my tactical options?", "what is my next tactical move?", "next tactical moves"]
        no = ["what are my options?", "what is my next move?", "next move", "what changed in Python 3.13?", "what matters in a marriage?", "what are my options for a phone plan?", "tactical nuclear weapons", "situational awareness", "what is the next train", "explain tactical analysis in football"]
        for q in yes:
            r = await T.intent(st, q, q.lower())
            self.assertIsNotNone(r, q)
            self.assertEqual(r["action"]["name"], "tactical.report")
            self.assertNotIn("do", r)
            self.assertNotRegex(await r["run"](), r"[!→]|\(s\)|—")
        for q in no:
            self.assertIsNone(await T.intent(st, q, q.lower()), q)

    async def test_the_spoken_words_say_why(self):
        st, tmp = world(self.clock, [quake("near", 5.2, 18.9, 74.2, self.now - 600)], dead=["ioda"])
        e = engine(st, tmp, self.clock)
        st["trips"] = NS(snapshot=lambda: 1 / 0)
        s = e.say(await self.look(e), "matters")
        self.assertIn("of 100 points", s)
        self.assertIn("No answer from My Trips", s)


class Routes(Base):
    async def asyncSetUp(self):
        import httpx
        from fastapi import FastAPI
        self.st, tmp = world(self.clock, [quake("near", 5.2, 18.9, 74.2, self.now - 600)])
        engine(self.st, tmp, self.clock)
        self.role, self.audit, app = True, [], FastAPI()

        async def audit(a, d=""):
            self.audit.append((a, d))
        app.include_router(T.build_router({"state": self.st, "commander": lambda: self.role, "audit": audit}))

        async def quiet():
            return None
        self.st["tactical"].warm = quiet
        self.c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.c.aclose)

    async def test_the_way_of_the_page(self):
        v = (await self.c.get("/api/tactical")).json()
        self.assertTrue(v["ok"] and v["full"])
        iid = v["items"][0]["id"]
        r = (await self.c.get(f"/api/tactical/item/{iid}")).json()
        self.assertEqual(r["item"]["score"], v["items"][0]["score"])
        self.assertEqual((await self.c.get("/api/tactical/item/hazards:nope")).status_code, 404)
        self.assertEqual((await self.c.get("/api/tactical?since=<script>")).json()["since"], "look")
        self.assertTrue((await self.c.post("/api/tactical/seen", json={"at": v["generated"]})).json()["ok"])
        self.assertFalse((await self.c.get("/api/tactical/rivals?case=x")).json()["ok"])
        self.assertLess(len(json.dumps(v)), 60000)

    async def test_others_see_the_public_part_only(self):
        self.role = False
        self.assertFalse((await self.c.get("/api/tactical")).json()["full"])
        for u in ("seen", "explain"):
            self.assertEqual((await self.c.post("/api/tactical/" + u, json={})).status_code, 403)
        self.assertEqual((await self.c.get("/api/tactical/rivals")).status_code, 403)
        self.role = True
        tok = rights.ORIGIN.set(("p1", "a phone", False))           # a signed-in phone without FULL CONTROL
        try:
            self.assertFalse((await self.c.get("/api/tactical")).json()["full"])
            self.assertEqual((await self.c.post("/api/tactical/seen", json={})).status_code, 403)
        finally:
            rights.ORIGIN.reset(tok)


class Page(unittest.TestCase):
    def test_the_page_keeps_the_house_rules(self):
        js, css = ((ROOT / "static" / f"tactical.{x}").read_text(encoding="utf-8") for x in ("js", "css"))
        self.assertNotIn("Math.random", js)
        self.assertNotIn("position: fixed", css)
        for block in css.replace("}", "}\n").splitlines():
            if ":hover" in block:
                self.assertNotRegex(block, r"transform|translate|scale\(")
        for attr in ("data-wire", "data-decide", 'data-act="arm"'):      # what decides something is marked as the operator's own press
            for i in range(js.count(attr)):
                at = -1
                for _ in range(i + 1):
                    at = js.index(attr, at + 1)
                around = js[max(0, at - 40):at]
                if around.rstrip().endswith("querySelectorAll('["):
                    continue
                self.assertIn("data-own", around, js[at - 60:at + 40])


if __name__ == "__main__":
    unittest.main()
