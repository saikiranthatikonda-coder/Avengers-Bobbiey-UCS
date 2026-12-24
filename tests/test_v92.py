"""v9.2: OSINT THEATRE (military ADS-B, GDELT pulse + surge, cables at risk, country risk), DEVICE MESH
(function grouping, IP cameras with LAN-only vetting, ONVIF probe parsing, pulse), fresh-install fixes,
and the website (roadmap replaced by live features, new loader). Offline: providers faked."""
import asyncio
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import devicemesh as dm  # noqa: E402
import osint  # noqa: E402

run = asyncio.run


class Osint(unittest.TestCase):
    def test_military_grouping_and_emergencies(self):
        p = {"now": 1, "ac": [
            {"hex": "ae117c", "flight": "RCH661 ", "t": "C17", "lat": 25.2, "lon": 51.3, "alt_baro": 31000, "gs": 450, "squawk": "1234"},
            {"hex": "ae5555", "flight": "GOLD11", "t": "K35R", "lat": 50.0, "lon": 10.0, "alt_baro": 28000, "squawk": "7700"},
            {"hex": "43c111", "t": "RC135", "lat": 54.0, "lon": 20.0, "alt_baro": 33000},
            {"hex": "aaaaaa", "t": "C17", "lat": 33.0, "lon": -117.0, "alt_baro": "ground"},
            {"hex": "nolatlon", "t": "F16"}]}
        m = osint.parse_mil(p)
        self.assertEqual(m["airborne"], 3)
        self.assertEqual(m["by_theatre"], {"Europe": 2, "Middle East": 1})
        self.assertEqual(m["by_role"], {"transport": 1, "tanker": 1, "ISR / recon": 1})
        self.assertEqual([(e["cs"], e["emergency"]) for e in m["emergencies"]], [("GOLD11", "general emergency")])

    def test_countries_and_surge(self):
        self.assertEqual(osint.countries_in("Houthis strike as Kyiv and Moscow trade fire; US warns"),
                         {"Yemen", "Ukraine", "Russia", "United States"})
        self.assertEqual(osint.countries_in("Nigerian startup raises money"), set())
        flat = {"timeline": [{"data": [{"value": 1.0}] * 264 + [{"value": 3.0}] * 24}]}
        self.assertEqual(osint.surge(flat)["ratio"], 3.0)
        self.assertIsNone(osint.surge({"timeline": [{"data": [{"value": 1}] * 5}]}))

    def test_artlist_parse_and_risk_index(self):
        arts = osint.parse_artlist({"articles": [
            {"title": "Missile strike hits Kyiv", "url": "https://news.example/a", "seendate": "20261130T080000Z", "domain": "news.example", "sourcecountry": "UK"},
            {"title": "no url", "url": "javascript:alert(1)"}]})
        self.assertEqual([a["mentions"] for a in arts], [["Ukraine"]])
        pulse = {"conflict": {"articles": arts * 3}, "cyber": {"articles": [{"mentions": ["United States"]}] * 3}}
        dis = [{"title": "M6.1 - Hokkaido, Japan", "category": "physical", "severity": 3, "type": "earthquake"},
               {"title": "Internet outage", "detail": "Iran national connectivity drop", "type": "outage", "category": "digital"}]
        r = {x["country"]: x for x in osint.risk_index(pulse, dis)}
        self.assertEqual((r["Ukraine"]["score"], r["Ukraine"]["level"]), (36, "WATCH"))      # 3 conflict headlines outweigh 3 cyber ones
        self.assertLess(r["United States"]["score"], r["Ukraine"]["score"])
        # v10: a fixed scale. The country on top is not "100, HIGH" because nobody else is there
        self.assertEqual([(x["country"], x["score"], x["level"]) for x in osint.risk_index({}, dis)], [("Iran", 10, "WATCH"), ("Japan", 7, "WATCH")])
        war = osint.risk_index({"conflict": {"articles": [{"mentions": ["Ukraine"]}] * 19}}, [])[0]
        self.assertEqual((war["score"], war["level"]), (94, "HIGH"))
        self.assertEqual(r["Iran"]["factors"], {"internet outages": 1})
        self.assertEqual(r["Japan"]["factors"], {"disaster alerts (≥ medium)": 1})
        # v9.5 bias correction: cyber-only coverage carries no conflict pressure
        self.assertLess(r["United States"]["score"], 40)
        # with ≥3 days of history a country's usual coverage damps its score
        loud = osint.risk_index({"conflict": {"articles": [{"mentions": ["Ukraine"]}] * 6}}, [], {"Ukraine": {"cp_avg": 10.0, "days": 5}})
        quiet = osint.risk_index({"conflict": {"articles": [{"mentions": ["Ukraine"]}] * 6}}, [], {"Ukraine": {"cp_avg": 0.5, "days": 5}})
        self.assertIn("usual 10.0/day", next(iter(loud[0]["factors"])))
        self.assertIn("×4.0", next(iter(quiet[0]["factors"])))
        self.assertLess(loud[0]["score"], quiet[0]["score"])

    def test_baseline_keeps_daily_max_and_14_days(self):
        hist = {}
        p = {"conflict": {"articles": [{"mentions": ["Sudan"]}] * 4}}
        for d in range(20):
            osint.update_baseline(hist, p, f"2026-11-{d + 1:02d}")
        self.assertEqual(len(hist["days"]), 14)
        avg = osint.update_baseline(hist, {"conflict": {"articles": [{"mentions": ["Sudan"]}] * 2}}, "2026-11-20")
        self.assertEqual(hist["days"]["2026-11-20"]["Sudan"], 4)                 # the day's max is kept
        self.assertEqual((avg["Sudan"]["cp_avg"], avg["Sudan"]["days"]), (4.0, 13))

    def test_cables_at_risk(self):
        geo = {"features": [{"properties": {"id": "x", "name": "TEST-CABLE"}, "geometry": {"type": "MultiLineString",
                "coordinates": [[[140.0, 35.0], [141.0, 35.5], [142.0, 36.0], [150.0, 40.0]]]}}]}
        idx = osint.cable_index(geo)
        near = osint.cables_at_risk(idx, [{"title": "M6.8 off Japan", "lat": 35.6, "lon": 141.2, "sev_label": "HIGH"},
                                          {"title": "far away", "lat": -30.0, "lon": 20.0}])
        self.assertEqual(len(near), 1)
        self.assertEqual(near[0]["cables"][0]["name"], "TEST-CABLE")
        self.assertLess(near[0]["cables"][0]["km"], 250)

    def test_gdelt_is_paced_and_backs_off(self):
        calls, codes = [], iter([429, 200])

        async def fake(url, params):
            calls.append(params["mode"])
            return next(codes), {"articles": []}
        o = osint.Osint({}, fetch=fake)
        with mock.patch.object(osint.asyncio, "sleep", new=mock.AsyncMock()) as sl:
            run(o._gdelt({"query": "x", "mode": "artlist"}))
        self.assertEqual(len(calls), 2)
        self.assertIn(30, [c.args[0] for c in sl.await_args_list])

    def test_a_topic_without_an_answer_is_asked_again_soon_and_nobody_calls_it_fresh(self):
        import truth
        asked, busy, clock = [], {"cyberattack"}, [50_000.0]

        async def fake(url, params):
            asked.append(params["query"])
            if any(w in params["query"] for w in busy):
                return 429, "too many"
            return 200, {"articles": [], "timeline": []}
        o = osint.Osint({}, fetch=fake, now=lambda: clock[0])
        o.pulse, o.pulse_meta = {}, {"status": "pending"}
        grade = lambda: next(r for r in truth.r_osint({"pulse_meta": o.snapshot()["pulse_meta"]}, 0) if r["id"] == "osint-pulse")
        with mock.patch.object(osint.asyncio, "sleep", new=mock.AsyncMock()), mock.patch.object(osint.Osint, "_save_state"), mock.patch.object(truth.time, "time", lambda: clock[0]):
            run(o.refresh_pulse())
            m = o.pulse_meta
            self.assertEqual((m["status"], m["failed"], m["next_try"] - clock[0]), ("ok", ["cyber"], 300))
            self.assertIn("1 of 5 topics", m["error"])
            self.assertIn("no answer yet for cyber", o.summary())
            self.assertEqual(grade()["grade"], truth.AGING)
            run(o.refresh_pulse(m["failed"]))                      # still busy: ten minutes now
            self.assertEqual(o.pulse_meta["next_try"] - clock[0], 600)
            busy.clear(); asked.clear()
            run(o.refresh_pulse(o.pulse_meta["failed"]))
        self.assertTrue(asked and all("cyberattack" in q for q in asked))      # only the missing one
        self.assertEqual((o.pulse_meta["failed"], o.pulse_meta.get("next_try")), ([], None))
        with mock.patch.object(truth.time, "time", lambda: clock[0]):
            self.assertEqual(grade()["grade"], truth.FRESH)

    def test_demand_driven(self):
        o = osint.Osint({}, now=lambda: 10_000.0)
        self.assertFalse(o.wanted())
        o.touch()
        self.assertTrue(o.wanted())


class Mesh(unittest.TestCase):
    def setUp(self):
        self.store = Path(tempfile.mkdtemp(prefix="mesh-")) / "devicemesh.json"

    def test_onvif_probe_match(self):
        x = ('<e:Envelope><d:ProbeMatch><d:XAddrs>http://192.168.1.64/onvif/device_service</d:XAddrs>'
             '<d:Scopes>onvif://www.onvif.org/name/Front%20Door onvif://www.onvif.org/hardware/DS-2CD</d:Scopes></d:ProbeMatch></e:Envelope>')
        self.assertEqual(dm.parse_probe_match(x), {"host": "192.168.1.64", "xaddrs": ["http://192.168.1.64/onvif/device_service"],
                                                   "name": "Front Door", "hardware": "DS-2CD", "kind": "onvif"})
        self.assertIsNone(dm.parse_probe_match("<x/>"))

    def test_camera_must_be_lan_and_secret_never_shown(self):
        import httpx
        jpeg = b"\xff\xd8" + b"0" * 2000 + b"\xff\xd9"

        def handler(req):
            if req.headers.get("authorization", "").startswith("Basic"):
                return httpx.Response(200, content=jpeg, headers={"content-type": "image/jpeg"})
            return httpx.Response(401)
        m = dm.Mesh({}, store=self.store, transport=httpx.MockTransport(handler))
        with mock.patch.object(dm.devices_net, "vet_host", side_effect=ValueError("8.8.8.8 is not a private-LAN address")):
            r = run(m.add_camera("Public", "http://8.8.8.8/snap.jpg"))
        self.assertFalse(r["ok"])
        self.assertIn("own network", r["error"])
        self.assertFalse(run(m.add_camera("x", "http://admin:pw@192.168.1.5/s.jpg"))["ok"])        # creds in URL refused
        with mock.patch.object(dm.devices_net, "vet_host", return_value="192.168.1.64"):
            r = run(m.add_camera("Front door", "http://cam.lan/ISAPI/picture", "admin", "s3cret-pass"))
        self.assertTrue(r["ok"], r)
        self.assertNotIn("s3cret-pass", json.dumps(m.snapshot()))
        self.assertIn("s3cret-pass", self.store.read_text())                    # kept only in the git-ignored store
        see = next(g for g in m.snapshot()["groups"] if g["key"] == "see")
        self.assertEqual((see["total"], see["online"]), (1, 1))

    def test_pulse_reports_offline_and_back(self):
        import devices
        m = dm.Mesh({}, store=self.store)
        dev = {"id": "d1", "kind": "shelly", "name": "Porch light", "host": "192.168.1.9"}
        with mock.patch.dict(devices._devices, {"d1": dev}, clear=True), mock.patch.dict(devices._status, {"d1": {"online": True}}, clear=True):
            m.diff()                                                             # baseline
            devices._status["d1"] = {"online": False, "detail": "timeout"}
            m.diff()
            devices._status["d1"] = {"online": True}
            m.diff()
        self.assertEqual([(p["kind"], p["text"]) for p in m.pulse], [("offline", "Porch light is OFFLINE"), ("online", "Porch light is back online")])

    def test_browser_items_sanitised(self):
        m = dm.Mesh({}, store=self.store)
        m.set_browser([{"name": "Polar H10", "kind": "Bluetooth LE", "function": "sense", "reading": "♥ 72 bpm"}, {"function": "evil<script>"}, "junk"])
        items = m.snapshot()["groups"][1]["items"]
        self.assertEqual([(i["name"], i["detail"]) for i in items], [("Polar H10", "♥ 72 bpm"), ("device", "linked in this browser")])


class Agents(unittest.TestCase):
    def test_voice_and_context(self):
        import dashboard_context as dc
        import intents
        r = run(intents.match({"osint": osint.Osint({})}, "give me an intel brief"))
        self.assertEqual((r["intent"], r["agent"]), ("osint_mesh", "doom"))
        r = run(intents.match({"mesh": dm.Mesh({}, store=Path(tempfile.mkdtemp()) / "m.json")}, "is anything offline?"))
        self.assertEqual(r["agent"], "jarvis")
        self.assertIn("osint", dc.route("any military aircraft over the Middle East?"))
        self.assertIn("mesh", dc.route("are my cameras online?"))


class FreshInstall(unittest.TestCase):
    def test_requirements_install_cleanly(self):
        req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        active = [l.split("#")[0].strip() for l in req.splitlines() if l.split("#")[0].strip()]
        self.assertFalse([l for l in active if l.lower().startswith("anthropic")])    # deep paths broke pip on Windows
        self.assertTrue(any(re.match(r"setuptools>=7[8-9]|setuptools>=[89]\d", l) for l in active))
        self.assertIn("pip install --upgrade pip setuptools", (ROOT / "run.ps1").read_text(encoding="utf-8"))


class Website(unittest.TestCase):
    def test_roadmap_replaced_and_loader(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('id="roadmap"', html)
        self.assertNotIn("5-YEAR VISION", html)
        self.assertIn('id="ex"', html)                          # v9.20: the 27 cards became one explorer with real screenshots
        self.assertIn('<canvas id="boot-cv">', html)
        self.assertIn("setTimeout(leave, 6000)", html)                           # the loader can never trap the page


if __name__ == "__main__":
    unittest.main()
