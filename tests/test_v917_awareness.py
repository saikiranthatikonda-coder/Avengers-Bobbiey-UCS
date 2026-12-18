"""v9.17 · BASIC AWARENESS: one location everywhere, honest agenda answers, every section readable by the agents,
AGENT MIND panel, muted-mic warning, website demo. No real AI, no real devices, no network beyond the local server."""
import asyncio
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import awareness  # noqa: E402
import dashboard_context as dc  # noqa: E402
import intents  # noqa: E402
from local_brain import LocalBrain  # noqa: E402
from travel import dashboard_location  # noqa: E402

read = lambda p: (ROOT / p).read_text(encoding="utf-8")
run = lambda c: asyncio.run(c)
CORE = set("""#02060d #000206 #c8e6ff #6b94b4 #50fa7b #ffb86c #ff5555 #00d9ff #4dffff #ff7a00
#c084fc #818cf8 #0d3a5a #1f6fa8 #0b2540 #000 #000000 #fff #ffffff""".split())
AGENT_COLS = set("#3b82f6 #ff6b00 #c74545 #a78bfa #22c55e #facc15 #e879f9 #2bd46f #f2c14e".split())
HEX = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")


class Trip:
    def __init__(self, trip=None): self.trip = trip
    def active(self): return self.trip


class Store:
    def __init__(self, data): self.data = data


class Agenda:
    def __init__(self, **snap):
        base = {"source": "local", "sources": [], "events": [], "local_events": 0, "tasks": [], "emails": [], "intel": {}}
        base.update(snap); self.snap = base
    def snapshot(self): return self.snap


PUNE = {"lat": 18.52, "lon": 73.86, "name": "Pune, Maharashtra, India"}
BLR = {"lat": 12.97, "lon": 77.59, "name": "Bengaluru, Karnataka, India"}
GEO = {"lat": 22.5, "lon": 88.3, "city": "Kolkata", "region": "West Bengal", "country": "India", "source": "ip-geo"}


class OneLocation(unittest.TestCase):
    def test_priority_travel_then_set_then_detected(self):
        st = {"travel": Trip(dict(PUNE, pinned=True)), "corestore": Store({"weather_location": BLR}), "geo": GEO}
        self.assertEqual(dashboard_location(st)["source"], "travel")
        self.assertTrue(dashboard_location(st)["pinned"])
        st["travel"] = Trip(None)
        h = dashboard_location(st)
        self.assertEqual((h["source"], h["name"]), ("set", BLR["name"]))
        st["corestore"] = Store({})
        h = dashboard_location(st)
        self.assertEqual((h["source"], h["name"]), ("ip-geo", "Kolkata, West Bengal, India"))
        self.assertIsNone(dashboard_location({}))

    def test_every_consumer_uses_the_one_rule(self):
        for f in ("livefacts.py", "dashboard_context.py", "disaster.py", "awareness.py"):
            self.assertIn("dashboard_location", read(f), f)
        self.assertIn('in ("travel", "set")', read("horizon.py"))
        self.assertIn('state["geo"]', read("main.py"))      # /api/geo records the detected place

    def test_screens_refresh_when_the_place_changes(self):
        app = read("static/app.js")
        self.assertIn("bucs:location-changed", app)
        self.assertIn('g.mode === "manual"', app)          # v9.18: a chosen place pauses GPS (GPS first otherwise)
        self.assertIn("bucs:location-changed", read("static/orchestra.js"))
        self.assertIn("bucs:location-changed", read("static/mind.js"))
        ce = read("coreedit.py")
        self.assertIn("_location_moved", ce)
        self.assertIn('"moved": True', ce)


class HonestAgenda(unittest.TestCase):
    def _ask(self, agenda, q="what's on my agenda today"):
        return run(intents.match({"agenda": agenda}, q))

    def test_local_events_are_not_reported_as_no_calendar(self):
        ev = {"title": "Site visit", "minutes_until": 30}
        r = self._ask(Agenda(events=[ev], local_events=1, intel={"meetings_today": 1}))
        self.assertIsNotNone(r)
        txt = str(r.get("reply") or r.get("text") or r)
        self.assertNotIn("No calendar is connected", txt)
        self.assertIn("Site visit", txt)

    def test_outlook_or_ics_counts_as_connected(self):
        txt = str(self._ask(Agenda(sources=["outlook"])))
        self.assertNotIn("No calendar is connected", txt)
        self.assertIn("clear", txt)

    def test_truly_empty_says_so_once(self):
        txt = str(self._ask(Agenda()))
        self.assertIn("No calendar is connected and nothing is on your BUCS agenda", txt)

    def test_inbox_with_mail_is_not_called_unconnected(self):
        r = run(intents.match({"agenda": Agenda(emails=[{"subject": "x", "priority": "priority"}])}, "check my inbox"))
        self.assertNotIn("No mailbox is connected", str(r))

    def test_agenda_reader_counts_local_events(self):
        st = {"agenda": Agenda(events=[{"title": "Standup", "minutes_until": 10}], local_events=1)}
        dc.bind(st) if hasattr(dc, "bind") else None
        out = run(dc.SECTIONS["agenda"][1](st, "agenda", None))
        self.assertTrue(out.get("connected") or out.get("events_added_in_bucs"))
        self.assertEqual(out.get("events_added_in_bucs"), 1)


class SectionReaders(unittest.TestCase):
    def test_new_sections_are_readable(self):
        for k in ("truth", "horizon", "swarm", "hyperdrive", "frontier", "arena", "forge"):
            self.assertIn(k, dc.SECTIONS, k)

    def test_routing_reaches_new_sections(self):
        cases = {"what's my truth score": "truth", "what's new in ai": "frontier", "what routines do i have scheduled": "forge"}
        for q, want in cases.items():
            self.assertIn(want, dc.route(q), q)

    def test_hyperdrive_reader_is_honest_before_first_use(self):
        out = run(dc.SECTIONS["hyperdrive"][1]({}, "hyperdrive", None))
        self.assertFalse(out.get("used"))
        self.assertIn("No HYPERDRIVE command", out.get("note", ""))

    def test_slow_readers_warm_in_background(self):
        src = read("dashboard_context.py")
        self.assertIn("async def _warm(", src)
        self.assertIn('_warm("truth"', src)
        self.assertIn('_warm("frontier"', src)


class Voice(unittest.TestCase):
    def test_new_sections_are_voice_targets(self):
        for phrase, key in (("hyperdrive", "hyperdrive"), ("routine forge", "forge"), ("ai frontier", "frontier"),
                            ("model arena", "arena"), ("mission swarm", "swarm"), ("agent mind", "mind")):
            self.assertEqual(intents.VOICE_SECTIONS.get(phrase), key, phrase)
        self.assertIn('mind: "#mind-mount"', read("static/app.js"))

    def test_explain_triggers_lens_but_agenda_question_does_not(self):
        r = run(intents.match({}, "explain the truth engine"))
        self.assertIsNotNone(r)
        self.assertIn("lens", str(r.get("ui")))
        r2 = run(intents.match({}, "what's on my agenda"))
        self.assertNotIn("lens", str((r2 or {}).get("ui")))
        self.assertIn('m.action === "lens"', read("static/agentlink.js"))


class AwarenessBlock(unittest.TestCase):
    def setUp(self):
        awareness._cache.update(t=0.0, key=None, text="")

    def test_block_states_facts_and_discipline(self):
        st = {"travel": Trip(None), "corestore": Store({"weather_location": BLR}), "rbac": {"role": "commander"},
              "agenda": Agenda(events=[{"title": "x"}], local_events=1)}
        b = awareness.block(st)
        self.assertIn("[BUCS AWARENESS", b)
        self.assertIn("Bengaluru", b)
        self.assertIn("set by the operator on the dashboard", b)
        self.assertIn("1 added in BUCS itself", b)
        self.assertIn("HYPERDRIVE", b)
        self.assertIn("ROUTINE FORGE", b)
        self.assertIn("Answer the question that was asked first", b)
        self.assertIn("Never say a service is not connected", b)
        self.assertLess(len(b), 2600)                       # one compact paragraph

    def test_observer_gets_no_agenda_details(self):
        st = {"rbac": {"role": "observer"}, "agenda": Agenda(events=[{"title": "secret"}], local_events=1)}
        b = awareness.block(st)
        self.assertNotIn("secret", b)
        self.assertNotIn("1 added", b)

    def test_muted_mic_is_reported(self):
        class V:
            def diagnostics(self): return {"status": "listening", "noise_rms": 0}
        b = awareness.block({"voice": V()})
        self.assertIn("pure silence", b)

    def test_offline_brain_never_echoes_the_block(self):
        b = awareness.block({"corestore": Store({"weather_location": BLR})})
        self.assertEqual(LocalBrain.user_text(b + "what is on my agenda"), "what is on my agenda")

    def test_wired_into_both_reply_paths(self):
        self.assertIn("awareness.block(self.state)", read("realtime.py"))
        self.assertIn("awareness.block(", read("agents.py"))
        self.assertIn('"awareness"', read("main.py"))

    def test_never_raises(self):
        class Bad:
            def snapshot(self): raise RuntimeError("x")
        self.assertIsInstance(awareness.block({"agenda": Bad(), "travel": object()}), str)
        self.assertEqual(awareness.block(None), "")


class MicWarning(unittest.TestCase):
    def test_voice_loop_flags_pure_silence(self):
        v = read("voice.py")
        self.assertIn('"mic-silent"', v)
        self.assertIn("_silent_since", v)
        self.assertIn('msg.event === "mic-silent"', read("static/app.js"))


class AgentMindPanel(unittest.TestCase):
    def test_mounted_and_linked(self):
        html = read("static/index.html")
        self.assertIn('id="mind-mount"', html)
        self.assertIn("/static/mind.js?v=", html)
        self.assertIn("/static/mind.css?v=", html)

    def test_no_randomness_and_core_palette(self):
        js, css = read("static/mind.js"), read("static/mind.css")
        self.assertNotIn("Math.random", js)
        for h in HEX.findall(css):
            self.assertIn(h.lower(), CORE | AGENT_COLS, h)

    def test_uses_real_engine_events(self):
        js = read("static/mind.js")
        self.assertIn('m.type !== "cmd"', js)
        self.assertIn('"grounding"', js)
        self.assertIn("/api/awareness", js)

    def test_facts_endpoint_shape(self):
        st = {"corestore": Store({"weather_location": PUNE}), "rbac": {"role": "commander"}}
        f = awareness.facts(st)
        self.assertEqual(f["location"]["source"], "set")
        self.assertGreaterEqual(len(f["readers"]), 40)
        f2 = awareness.facts(dict(st, rbac={"role": "observer"}))
        self.assertNotIn("name", f2["location"] or {})


class Website(unittest.TestCase):
    def test_mind_demo_is_labelled_and_deterministic(self):
        html, js, css = read("docs/index.html"), read("docs/assets/bucs-mind.js"), read("docs/assets/bucs-mind.css")
        self.assertIn('id="mind-demo"', html)
        self.assertIn('id="hud-progress"', html)
        self.assertIn("assets/bucs-mind.js", html)
        self.assertIn("SCRIPTED EXAMPLES", js)
        self.assertNotIn("Math.random", js)
        for h in HEX.findall(css + js):
            self.assertIn(h.lower(), CORE | AGENT_COLS, h)
        for bad in ("product hunt", "netlify", "testimonial"):
            self.assertNotIn(bad, (js + css).lower())


class LiveServer(unittest.TestCase):
    """The weather-card place reaches /api/geo, AGENT MIND, and moves an active trip."""

    @classmethod
    def setUpClass(cls):
        from harness import IsolatedServer
        cls.s = IsolatedServer(owner=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def test_set_place_and_trip_move(self):
        s = self.s
        self.assertTrue(s.post("/api/travel/start", dict(PUNE, days=2)).get("ok"))
        self.assertEqual(s.get("/api/awareness")["location"]["source"], "travel")
        s.post("/api/prefs", {"weather_location": BLR})
        trip = s.get("/api/travel")["trip"]
        self.assertEqual(trip["name"], BLR["name"])          # the active trip moved with it
        s.post("/api/travel/end", {})
        geo = s.get("/api/geo")
        self.assertEqual(geo.get("source"), "set")
        self.assertEqual(geo.get("city"), "Bengaluru")
        a = s.get("/api/awareness")
        self.assertEqual((a["location"]["source"], a["location"]["name"]), ("set", BLR["name"]))
        self.assertGreaterEqual(len(a["readers"]), 40)


if __name__ == "__main__":
    unittest.main()
