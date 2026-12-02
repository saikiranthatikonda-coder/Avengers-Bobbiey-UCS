"""v9.6 · voice commands that really act, surroundings radar, offline AI, header tool actions,
operator view. No network and no real device actions: every external call is a stand-in."""
import asyncio
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import intents  # noqa: E402
import offlineai  # noqa: E402
import radar  # noqa: E402


def run(c):
    return asyncio.run(c)


class SpokenCommands(unittest.TestCase):
    """The owner's real 2026-12-02 morning utterances (voice diagnostics). Each one used to miss the
    fast path and reach the LLM, which then claimed to have acted without doing anything."""

    def ui(self, text):
        r = run(intents.match({}, text))
        self.assertIsNotNone(r, text)
        return (r.get("ui") or [{}])[0]

    def test_fillers_names_and_mishearings(self):
        self.assertEqual(self.ui("Okay, scroll to the top.")["to"], "top")
        self.assertEqual(self.ui("Bobbie scroll to the bottom.")["to"], "bottom")
        self.assertEqual(self.ui("School up.")["to"], "up")
        self.assertEqual(self.ui("Scrooge more.")["to"], "down")
        r = run(intents.match({}, "Okay, give me the morning grave."))
        self.assertEqual(r["intent"], "intel93")

    def test_scroll_to_a_section_goes_there(self):
        u = self.ui("Scroll down to the global activity map.")
        self.assertEqual((u["type"], u["target"]), ("dash-cmd", "globalmap"))
        self.assertEqual(self.ui("take me to the disaster map")["target"], "disaster")

    def test_full_screen_any_section_and_exit(self):
        u = self.ui("I need the global activity map and full screen view.")
        self.assertEqual((u["action"], u["target"], u["on"]), ("fullscreen", "globalmap", True))
        u = self.ui("exit full screen")
        self.assertEqual((u["action"], u["on"]), ("fullscreen", False))

    def test_operator_view(self):
        self.assertEqual(self.ui("View from the camera.")["action"], "operator-view")
        self.assertFalse(self.ui("close the operator view")["on"])

    def test_small_scroll_and_sections(self):
        self.assertEqual(self.ui("scroll down a bit")["amount"], 0.4)
        self.assertEqual(self.ui("next section")["dir"], 1)

    def test_normaliser_keeps_real_requests(self):
        self.assertIsNone(run(intents.match({}, "No.")))
        self.assertEqual(intents.normalize("Jarvis, can you please scroll up"), "scroll up")
        self.assertTrue(intents.looks_like_command("Okay jarvis scroll down"))
        self.assertFalse(intents.looks_like_command("my vision for the team is clear"))

    def test_llm_may_never_claim_an_action(self):
        import realtime
        self.assertIn("Never say or imply you did", realtime.ACTION_HONESTY)
        src = (ROOT / "realtime.py").read_text(encoding="utf-8")
        self.assertIn("prompt = ACTION_HONESTY + cmd.text", src)


class Voice(unittest.TestCase):
    def test_faster_decode_and_end_of_speech(self):
        src = (ROOT / "voice.py").read_text(encoding="utf-8")
        self.assertIn("beam_size=1, best_of=1", src)
        self.assertIn('JARVIS_END_SILENCE_MS", "700"', src)

    def test_quiet_mic_detected(self):
        import voice
        v = voice.VoiceLoop.__new__(voice.VoiceLoop)
        v._peaks = [357, 456, 699]
        self.assertTrue(v.mic_quiet())
        v._peaks = [357, 9000, 699]
        self.assertFalse(v.mic_quiet())


class Radar(unittest.TestCase):
    PAYLOAD = {"ac": [
        {"hex": "a1", "flight": "IGO1 ", "t": "A21N", "lat": 17.50, "lon": 78.49, "alt_baro": 4000, "gs": 250, "track": 180},   # north, flying south → inbound
        {"hex": "a2", "flight": "AIC2", "t": "B788", "lat": 17.39, "lon": 79.40, "alt_baro": 35000, "gs": 480, "track": 90},    # east, flying away
        {"hex": "a3", "flight": "FAR", "t": "B738", "lat": 25.0, "lon": 78.49, "alt_baro": 30000, "gs": 450, "track": 0},       # out of range
        {"hex": "a4", "flight": "GND", "lat": 17.24, "lon": 78.43, "alt_baro": "ground", "gs": 5},
    ]}

    def test_parse_bearing_distance_inbound(self):
        rows = radar.parse_aircraft(self.PAYLOAD, 17.385, 78.4867, 150)
        self.assertEqual([r["id"] for r in rows], ["a1", "a4", "a2"])
        a1 = rows[0]
        self.assertEqual(a1["dir"], "N")
        self.assertTrue(a1["inbound"])
        self.assertIsNotNone(a1["eta_min"])
        self.assertFalse(rows[2]["inbound"])
        self.assertTrue(rows[1]["ground"])

    def test_snapshot_rounds_the_query_position_and_never_simulates(self):
        seen = []

        async def fetch(url):
            seen.append(url)
            return 200, self.PAYLOAD

        class W:
            lat, lon, city = 17.38512, 78.48671, "Testville"
        r = radar.Radar({"weather": W()}, fetch=fetch)
        s = run(r.snapshot(150))
        self.assertIn("/17.4/78.5/", seen[0])                     # 0.1° only, never the precise position
        self.assertEqual(s["summary"]["aircraft"], 2)
        self.assertEqual(s["summary"]["inbound"], 1)
        self.assertIn("Testville", r.summary_text(s))

        async def broken(url):
            return 503, "down"
        s = run(radar.Radar({"weather": W()}, fetch=broken).snapshot(50))
        self.assertEqual(s["aircraft"]["status"], "error")
        self.assertEqual(s["aircraft"]["rows"], [])
        self.assertIn("unavailable", radar.Radar({}).summary_text(s))

    def test_no_location(self):
        self.assertEqual(run(radar.Radar({}).snapshot()).get("status"), "no-location")


class OfflineAI(unittest.TestCase):
    def test_recommendation_fits_memory(self):
        self.assertEqual(offlineai.recommend(4)["name"], "llama3.2:1b")
        self.assertEqual(offlineai.recommend(16.6)["name"], "llama3.2:3b")
        self.assertTrue(all(m["name"] in offlineai.CATALOG_NAMES for m in offlineai.CATALOG))

    def test_pull_only_catalog_models(self):
        o = offlineai.OfflineAI({})
        self.assertFalse(run(o.pull("evil; rm -rf /"))["ok"])

    def test_next_step_guides_the_user(self):
        o = offlineai.OfflineAI({})

        async def down():
            return False
        o.running = down
        orig = offlineai.find_ollama
        try:
            offlineai.find_ollama = lambda: None
            self.assertEqual(run(o.status())["next_step"]["do"], "install")
            offlineai.find_ollama = lambda: "C:/x/ollama.exe"
            self.assertEqual(run(o.status())["next_step"]["do"], "start")
        finally:
            offlineai.find_ollama = orig


class Dashboard(unittest.TestCase):
    def test_new_scripts_and_panel_wired(self):
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        for s in ("operatorview.js", "radar.js", "toolactions.js", "fx.js", "radar.css"):
            self.assertIn(s, html)
        self.assertIn('id="radar-mount"', html)
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        for m in ('"radar"', '"offlineai"', '"toolactions"'):
            self.assertIn(m, main)

    def test_every_header_card_has_actions(self):
        js = (ROOT / "static" / "toolactions.js").read_text(encoding="utf-8")
        for k in ("ai-diagnostics", "satellite-feed", "threat-scanner", "mission-files", "security-logs", "network-activity"):
            self.assertIn(f'"{k}"', js)

    def test_radar_and_operator_view_stay_private(self):
        js = (ROOT / "static" / "radar.js").read_text(encoding="utf-8")
        self.assertNotIn("Math.random", js)
        ov = (ROOT / "static" / "operatorview.js").read_text(encoding="utf-8")
        self.assertNotIn("fetch(", ov)                           # the camera never leaves the browser


if __name__ == "__main__":
    unittest.main()
