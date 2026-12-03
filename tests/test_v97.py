"""v9.7 · AUDIO LINK: Bluetooth microphone and headphones. Every device here is a stand-in: no
registry read, no recording and no playback happens in these tests."""
import asyncio
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import audiodevices as A  # noqa: E402
import intents  # noqa: E402


def run(c):
    return asyncio.run(c)


def ep(guid, flow, name, dev, bus, state=1):
    return A.make_endpoint(guid, flow, name, dev, bus, state)


LAPTOP = [ep("m1", "input", "Microphone Array", "Intel Smart Sound", "INTELAUDIO"),
          ep("m2", "input", "Stereo Mix", "Realtek(R) Audio", "INTELAUDIO"),
          ep("s1", "output", "Speakers", "Realtek(R) Audio", "INTELAUDIO"),
          ep("u1", "output", "Speakers", "Yamaha YVC-1000", "USB", 8)]
HEADSET = [ep("b1", "input", "Headset", "WH-1000XM5 Hands-Free AG Audio", "BTHHFENUM"),
           ep("b2", "output", "Headset", "WH-1000XM5 Hands-Free AG Audio", "BTHHFENUM"),
           ep("b3", "output", "Headphones", "WH-1000XM5 Stereo", "BTHENUM")]


class Sandbox(unittest.TestCase):
    def setUp(self):
        self._pref = A.PREF_FILE
        A.PREF_FILE = pathlib.Path(tempfile.mkdtemp()) / "audio_devices.json"   # never the real .update file

    def tearDown(self):
        A.PREF_FILE = self._pref


class Endpoints(Sandbox):
    def test_bluetooth_detection(self):
        b1, b3 = HEADSET[0], HEADSET[2]
        self.assertTrue(b1["bluetooth"] and b1["hands_free"])
        self.assertTrue(b3["bluetooth"] and not b3["hands_free"])
        self.assertEqual(b1["headset"], "WH-1000XM5")
        self.assertEqual(b3["headset"], "WH-1000XM5")
        self.assertFalse(LAPTOP[0]["bluetooth"])

    def test_visible_hides_loopback_and_unplugged_wired(self):
        names = [e["name"] for e in A.visible(LAPTOP)]
        self.assertNotIn("Stereo Mix (Realtek(R) Audio)", names)
        self.assertNotIn("Speakers (Yamaha YVC-1000)", names)          # unplugged USB
        off = [dict(e, state="unplugged", connected=False) for e in HEADSET]
        self.assertEqual(len(A.visible(off)), 3)                        # paired Bluetooth stays visible

    def test_pick_modes(self):
        eps = LAPTOP + HEADSET
        self.assertIsNone(A.pick(eps, "input", "system"))
        inp = A.pick(eps, "input", "bluetooth")
        self.assertEqual(inp["id"], "b1")
        # talking through the headset mic: replies go to the same headset's hands-free endpoint
        self.assertEqual(A.pick(eps, "output", "bluetooth", inp)["id"], "b2")
        # listening only: the stereo endpoint (better sound)
        self.assertEqual(A.pick(eps, "output", "bluetooth", None)["id"], "b3")
        self.assertEqual(A.pick(eps, "output", "speakers (realtek(r) audio)")["id"], "s1")
        self.assertIsNone(A.pick(LAPTOP, "input", "bluetooth"))         # none connected → default
        self.assertIsNone(A.pick(LAPTOP, "input", "Gone Mic (USB)"))

    def test_portaudio_name_match_prefers_mme(self):
        devs = [{"name": "Microphone Array (Intel Smart So", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0},
                {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2},
                {"name": "Microphone Array (Intel Smart Sound)", "hostapi": 1, "max_input_channels": 2, "max_output_channels": 0}]
        apis = [{"name": "MME"}, {"name": "Windows WASAPI"}]
        self.assertEqual(A.pa_match(devs, apis, "Microphone Array (Intel Smart Sound)", "input"), 0)
        self.assertEqual(A.pa_match(devs, apis, "Speakers (Realtek(R) Audio)", "output"), 1)
        self.assertIsNone(A.pa_match(devs, apis, "Headset (Nope)", "input"))


class Link(Sandbox):
    class Voice:
        status, _peaks, input_in_use = "listening", [900], "Windows default"

        def __init__(self):
            self.calls = []

        def set_input(self, name, why="", rescan=True):
            self.calls.append((name, rescan))

    class Speaker:
        enabled, output_in_use = True, "Windows default"

        def __init__(self):
            self.outs, self.said = [], []

        def set_output(self, name, rescan=False):
            self.outs.append(name)

        async def say(self, text, channel="ambient"):
            self.said.append(text)

    class Hub:
        def __init__(self):
            self.msgs = []

        async def broadcast(self, m):
            self.msgs.append(m)

    def test_select_routes_voice_and_speaker_and_persists(self):
        v, t = self.Voice(), self.Speaker()
        al = A.AudioLink({"voice": v, "tts": t}, read=lambda: LAPTOP + HEADSET)
        r = al.set_pref("bluetooth", "bluetooth")
        self.assertEqual(v.calls[-1][0], "Headset (WH-1000XM5 Hands-Free AG Audio)")
        self.assertEqual(t.outs[-1], "Headset (WH-1000XM5 Hands-Free AG Audio)")
        self.assertIn("hands-free", r["warning"])
        self.assertEqual(A.load_pref(), {"input": "bluetooth", "output": "bluetooth"})
        al.set_pref("system", "system")
        self.assertEqual((v.calls[-1][0], t.outs[-1]), (None, None))

    def test_watch_switches_when_a_headset_connects(self):
        devices = {"now": list(LAPTOP)}
        v, t, hub = self.Voice(), self.Speaker(), self.Hub()
        al = A.AudioLink({"voice": v, "tts": t, "hub": hub}, read=lambda: devices["now"])
        al.pref = {"input": "bluetooth", "output": "bluetooth"}
        orig = A.WATCH_S
        A.WATCH_S = 0.01

        async def go():
            task = asyncio.create_task(al.watch())
            await asyncio.sleep(0.05)
            self.assertEqual(v.calls[-1], (None, False))                 # start: default, no rescan
            devices["now"] = LAPTOP + HEADSET
            await asyncio.sleep(0.08)
            devices["now"] = list(LAPTOP)
            await asyncio.sleep(0.08)
            task.cancel()
        try:
            run(go())
        finally:
            A.WATCH_S = orig
        names = [c[0] for c in v.calls]
        self.assertIn("Headset (WH-1000XM5 Hands-Free AG Audio)", names)
        self.assertIsNone(names[-1])                                     # disconnected → back to default
        logs = " ".join(m.get("msg", "") for m in hub.msgs)
        self.assertIn("Bluetooth connected: WH-1000XM5", logs)
        self.assertIn("Bluetooth disconnected: WH-1000XM5", logs)
        self.assertTrue(any("connected" in s for s in t.said))

    def test_open_settings_allow_list(self):
        self.assertFalse(A.open_settings("ms-settings:privacy")["ok"])
        self.assertFalse(A.open_settings("calc.exe")["ok"])


class VoiceCommands(Sandbox):
    def ctx(self, eps):
        return {"audiolink": A.AudioLink({}, read=lambda: eps)}

    def test_use_my_headset(self):
        c = self.ctx(LAPTOP + HEADSET)
        r = run(intents.match(c, "Jarvis, use my headset."))
        self.assertEqual(r["intent"], "audio")
        self.assertIn("WH-1000XM5", r["say"])
        self.assertEqual(c["audiolink"].pref, {"input": "bluetooth", "output": "bluetooth"})
        r = run(intents.match(c, "switch back to the laptop mic"))
        self.assertEqual(c["audiolink"].pref["input"], "system")

    def test_headset_not_connected_waits_for_it(self):
        c = self.ctx(LAPTOP)
        r = run(intents.match(c, "use my bluetooth headset"))
        self.assertIn("automatically", r["say"])
        self.assertEqual(c["audiolink"].pref["input"], "bluetooth")

    def test_status_and_navigation(self):
        r = run(intents.match(self.ctx(LAPTOP), "audio status"))
        self.assertIn("No Bluetooth headset", r["say"])
        u = run(intents.match({}, "scroll to audio link"))["ui"][0]
        self.assertEqual((u["type"], u["target"]), ("dash-cmd", "audio"))


class Wiring(unittest.TestCase):
    def test_panel_module_and_private_settings(self):
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        for s in ('id="audio-mount"', "audiolink.js", "audiolink.css"):
            self.assertIn(s, html)
        self.assertIn('"audiodevices"', (ROOT / "main.py").read_text(encoding="utf-8"))
        self.assertIn('audio: "#audio-mount"', (ROOT / "static" / "app.js").read_text(encoding="utf-8"))
        self.assertIn('audio: "#audio-mount"', (ROOT / "static" / "agentlink.js").read_text(encoding="utf-8"))
        self.assertEqual(A.PREF_FILE.parent.name, ".update")
        # /api/audio is the speech volume API (main.py); the audio link must not shadow it
        src = (ROOT / "audiodevices.py").read_text(encoding="utf-8")
        self.assertNotIn('r.get("/api/audio")', src)
        self.assertIn('r.get("/api/audiolink")', src)
        gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertTrue(".update" in gi)

    def test_voice_and_speaker_can_switch_devices(self):
        import tts
        import voice
        self.assertTrue(hasattr(voice.VoiceLoop, "set_input"))
        t = tts.TTSPlayer()
        t.set_output("Headphones (X)")
        self.assertEqual(t.output_name, "Headphones (X)")
        t.set_output(None)
        self.assertEqual(t.output_in_use, "Windows default")
        self.assertIn("SetOutputToWaveFile", t._ps_script())
        v = voice.VoiceLoop.__new__(voice.VoiceLoop)
        v.input_name, v._reopen, v._rescan = None, False, False
        v.set_input("Headset (X)", "test")
        self.assertTrue(v._reopen and v._rescan)


if __name__ == "__main__":
    unittest.main()
